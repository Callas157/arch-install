//! Tudo o que a Central IA guarda, em arquivos dentro de ~/.local/share/canto.
//! Cada conversa é um arquivo; as chaves ficam separadas e só o dono lê.

use crate::{
    plugins::{self, Plugin},
    providers::{ModelInfo, Pid},
};
use serde::{Deserialize, Serialize, de::DeserializeOwned};
use serde_json::Value;
use std::{
    collections::{BTreeMap, BTreeSet},
    fs,
    io::{self, Write},
    os::unix::fs::{DirBuilderExt, OpenOptionsExt, PermissionsExt},
    path::{Path, PathBuf},
    sync::atomic::{AtomicU64, Ordering},
    time::{SystemTime, UNIX_EPOCH},
};

#[derive(Clone, Copy, PartialEq, Eq, Debug, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Role {
    User,
    Assistant,
}

#[derive(Clone, PartialEq, Debug, Serialize, Deserialize)]
pub struct Attachment {
    pub name: String,
    /// Vazio para texto; "image/png" e afins para imagem.
    #[serde(default)]
    pub mime: String,
    /// Texto puro, ou base64 quando é imagem.
    pub data: String,
}

/// Uma ação que a IA fez no computador e o que voltou dela.
#[derive(Clone, PartialEq, Debug, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct Call {
    pub id: String,
    pub name: String,
    pub args: Value,
    pub output: String,
    /// Vazio enquanto não terminou.
    pub ok: Option<bool>,
}

/// O que a IA escreveu antes de agir e as ações que fez de uma vez.
#[derive(Clone, PartialEq, Debug, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct Round {
    pub text: String,
    pub calls: Vec<Call>,
}

/// O quanto as IAs podem mexer no computador.
#[derive(Clone, Copy, PartialEq, Eq, Debug, Default, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Access {
    Off,
    #[default]
    Ask,
    Full,
}

#[derive(Clone, PartialEq, Debug, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct GitHub {
    pub token: String,
    pub login: String,
    pub id: u64,
}

impl GitHub {
    /// Faz o git usar a chave só com o github.com, sem gravar nada na configuração da pessoa.
    /// Com `repo` ("dono/nome"), a chave só serve para ele: o git não envia a mais nenhum.
    pub fn env(&self, repo: &str) -> Vec<(String, String)> {
        let helper = "!f() { echo username=x-access-token; echo \"password=$GH_TOKEN\"; }; f";
        let mut config: Vec<(String, String)> = vec![("credential.https://github.com.helper".into(), String::new())];
        if repo.is_empty() {
            config.push(("credential.https://github.com.helper".into(), helper.into()));
        } else {
            for end in ["", ".git"] {
                config.push((format!("credential.https://github.com/{repo}{end}.helper"), helper.into()));
            }
        }
        let known = std::process::Command::new("git").args(["config", "--global", "user.email"]).output();
        if !known.is_ok_and(|o| o.status.success() && !o.stdout.is_empty()) {
            config.push(("user.name".into(), self.login.clone()));
            config.push(("user.email".into(), format!("{}+{}@users.noreply.github.com", self.id, self.login)));
        }
        let mut env = vec![("GH_TOKEN".into(), self.token.clone()), ("GIT_CONFIG_COUNT".into(), config.len().to_string())];
        for (n, (k, v)) in config.into_iter().enumerate() {
            env.push((format!("GIT_CONFIG_KEY_{n}"), k));
            env.push((format!("GIT_CONFIG_VALUE_{n}"), v));
        }
        env
    }
}

impl Attachment {
    pub fn is_image(&self) -> bool {
        !self.mime.is_empty()
    }
}

#[derive(Clone, PartialEq, Debug, Serialize, Deserialize)]
pub struct Message {
    pub id: u64,
    pub role: Role,
    pub text: String,
    #[serde(default)]
    pub attachments: Vec<Attachment>,
    #[serde(default)]
    pub provider: Option<Pid>,
    #[serde(default)]
    pub model: String,
    /// Aviso de troca de IA, mostrado acima da resposta.
    #[serde(default)]
    pub notice: String,
    /// Observação no fim da resposta (interrompida, cortada...).
    #[serde(default)]
    pub note: String,
    /// O que foi feito no computador antes do texto final.
    #[serde(default)]
    pub rounds: Vec<Round>,
    /// Quanto tempo a IA levou.
    #[serde(default)]
    pub seconds: u64,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct Chat {
    pub id: String,
    pub title: String,
    pub project: Option<String>,
    pub pinned: bool,
    /// Resposta que a pessoa ainda não viu, ou marcada por ela.
    pub unread: bool,
    pub updated: u64,
    pub provider: Option<Pid>,
    pub model: String,
    pub messages: Vec<Message>,
    /// Resumo da parte antiga, até a mensagem `summary_upto` inclusive.
    pub summary: String,
    pub summary_upto: u64,
    /// Resposta em andamento. Só continua no disco se o aplicativo fechou no meio dela.
    pub working: Option<Working>,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct Working {
    /// Quantas mensagens ficam antes da resposta.
    pub keep: usize,
    /// Quantas vezes seguidas foi retomada sem avançar.
    pub tries: u8,
    pub done: Option<Message>,
}

impl Chat {
    /// Corta a conversa. Se o corte entra na parte resumida, o resumo cai.
    pub fn truncate(&mut self, keep: usize) {
        self.messages.truncate(keep);
        let last = self.messages.last().map_or(0, |m| m.id);
        if last < self.summary_upto {
            self.summary.clear();
            self.summary_upto = 0;
        }
    }

    pub fn next_id(&self) -> u64 {
        self.messages.last().map_or(0, |m| m.id).max(self.summary_upto) + 1
    }
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct Project {
    pub id: String,
    pub name: String,
    pub description: String,
    pub instructions: String,
    /// Pasta onde as IAs trabalham neste projeto. Vazia: a pasta pessoal.
    pub folder: String,
    /// Único repositório do GitHub deste projeto, como "dono/nome".
    pub repo: String,
    /// Nome do desenho; vazio é a pasta.
    pub icon: String,
    /// IA das conversas novas. Sem ela, a última usada.
    pub provider: Option<Pid>,
    pub model: String,
    pub files: Vec<Attachment>,
    pub pinned: bool,
    pub unread: bool,
    pub updated: u64,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(default)]
pub struct Settings {
    pub dark: bool,
    pub name: String,
    pub preferences: String,
    pub auto_switch: bool,
    pub order: Vec<Pid>,
    pub disabled: BTreeSet<Pid>,
    pub models: BTreeMap<Pid, String>,
    pub last: Option<Pid>,
    pub sidebar: bool,
    pub access: Access,
    /// Ditado com o modelo maior, mais certeiro e mais lento.
    pub voice_precise: bool,
    /// Última versão aberta aqui. Vazia em quem já usava antes de existirem as Novidades.
    #[serde(default)]
    pub seen: String,
}

impl Default for Settings {
    fn default() -> Self {
        Self {
            dark: true,
            name: String::new(),
            preferences: String::new(),
            auto_switch: true,
            order: Pid::ALL.to_vec(),
            disabled: BTreeSet::new(),
            models: BTreeMap::new(),
            last: None,
            sidebar: true,
            access: Access::Ask,
            voice_precise: false,
            seen: env!("CARGO_PKG_VERSION").into(),
        }
    }
}

pub fn now() -> u64 {
    SystemTime::now().duration_since(UNIX_EPOCH).map_or(0, |d| d.as_secs())
}

/// Data e hora daqui: ano, mês, dia, hora, minuto e dia da semana (0 é segunda).
pub fn local(time: u64) -> [i32; 6] {
    let mut t: libc::tm = unsafe { std::mem::zeroed() };
    unsafe { libc::localtime_r(&(time as libc::time_t), &mut t) };
    [t.tm_year + 1900, t.tm_mon + 1, t.tm_mday, t.tm_hour, t.tm_min, (t.tm_wday + 6) % 7]
}

fn day(time: u64) -> u32 {
    let [y, m, d, ..] = local(time);
    (y * 10_000 + m * 100 + d) as u32
}

/// Tokens gastos por IA em cada dia, contados por este aplicativo.
pub type Spent = BTreeMap<Pid, BTreeMap<u32, u64>>;

pub fn new_id() -> String {
    static N: AtomicU64 = AtomicU64::new(0);
    let nanos = SystemTime::now().duration_since(UNIX_EPOCH).map_or(0, |d| d.as_nanos());
    format!("{nanos:x}-{:x}", N.fetch_add(1, Ordering::Relaxed))
}

pub struct Store {
    pub dir: PathBuf,
    pub settings: Settings,
    pub keys: BTreeMap<Pid, String>,
    pub github: Option<GitHub>,
    pub models: BTreeMap<Pid, Vec<ModelInfo>>,
    pub projects: Vec<Project>,
    pub plugins: Vec<Plugin>,
    pub spent: Spent,
    pub chats: Vec<Chat>,
    /// Última falha de gravação, para a janela avisar.
    pub problem: Option<String>,
}

pub fn data_dir() -> PathBuf {
    std::env::var_os("XDG_DATA_HOME")
        .map(PathBuf::from)
        .filter(|p| p.is_absolute())
        .unwrap_or_else(|| PathBuf::from(std::env::var_os("HOME").unwrap_or_default()).join(".local/share"))
        .join("canto")
}

/// Grava num arquivo ao lado e troca de uma vez: queda de energia não corrompe.
fn write_atomic(path: &Path, data: &[u8]) -> io::Result<()> {
    let tmp = path.with_extension("tmp");
    let mut f = fs::OpenOptions::new().write(true).create(true).truncate(true).mode(0o600).open(&tmp)?;
    f.set_permissions(fs::Permissions::from_mode(0o600))?;
    f.write_all(data)?;
    f.sync_all()?;
    fs::rename(tmp, path)
}

impl Store {
    pub fn open(dir: PathBuf) -> io::Result<Self> {
        fs::DirBuilder::new().recursive(true).mode(0o700).create(dir.join("conversas"))?;
        for d in [&dir, &dir.join("conversas")] {
            fs::set_permissions(d, fs::Permissions::from_mode(0o700))?;
        }
        let mut problem = None;
        let mut chats: Vec<Chat> = Vec::new();
        for e in fs::read_dir(dir.join("conversas"))?.flatten() {
            let p = e.path();
            if p.extension().is_some_and(|x| x == "json") {
                match load::<Chat>(&p) {
                    Ok(Some(c)) if !c.id.is_empty() => chats.push(c),
                    _ => problem = Some(format!("Não consegui ler {}. O arquivo foi mantido.", p.display())),
                }
            }
        }
        chats.sort_by_key(|c| std::cmp::Reverse(c.updated));
        let mut s = Self {
            settings: read(&dir, "ajustes.json", &mut problem),
            keys: read(&dir, "chaves.json", &mut problem),
            github: read(&dir, "github.json", &mut problem),
            models: read(&dir, "modelos.json", &mut problem),
            projects: read(&dir, "projetos.json", &mut problem),
            plugins: read(&dir, "plugins.json", &mut problem),
            spent: read(&dir, "uso.json", &mut problem),
            chats,
            dir,
            problem,
        };
        for p in Pid::ALL {
            if !s.settings.order.contains(&p) {
                s.settings.order.push(p);
            }
        }
        Ok(s)
    }

    fn write<T: Serialize>(&mut self, name: &str, value: &T) {
        let done = serde_json::to_vec(value)
            .map_err(io::Error::other)
            .and_then(|d| write_atomic(&self.dir.join(name), &d));
        if let Err(e) = done {
            self.problem = Some(format!("Não consegui salvar: {e}"));
        }
    }

    pub fn save_settings(&mut self) {
        let v = self.settings.clone();
        self.write("ajustes.json", &v);
    }
    pub fn save_keys(&mut self) {
        let v = self.keys.clone();
        self.write("chaves.json", &v);
    }
    pub fn save_github(&mut self) {
        let v = self.github.clone();
        self.write("github.json", &v);
    }
    pub fn save_models(&mut self) {
        let v = self.models.clone();
        self.write("modelos.json", &v);
    }
    pub fn save_projects(&mut self) {
        let v = self.projects.clone();
        self.write("projetos.json", &v);
    }
    pub fn save_plugins(&mut self) {
        let v = self.plugins.clone();
        self.write("plugins.json", &v);
    }
    pub fn remove_plugin(&mut self, id: &str) {
        self.plugins.retain(|p| p.id != id);
        self.save_plugins();
        let _ = fs::remove_dir_all(plugins::folder(&self.dir, id));
    }

    pub fn spend(&mut self, p: Pid, tokens: u64) {
        let days = self.spent.entry(p).or_default();
        *days.entry(day(now())).or_default() += tokens;
        while days.len() > 14 {
            days.pop_first();
        }
        let v = self.spent.clone();
        self.write("uso.json", &v);
    }
    /// Gasto de hoje e desde segunda-feira.
    pub fn spent(&self, p: Pid) -> (u64, u64) {
        let Some(days) = self.spent.get(&p) else { return (0, 0) };
        let (today, monday) = (day(now()), day(now() - local(now())[5] as u64 * 86_400));
        (days.get(&today).copied().unwrap_or(0), days.range(monday..).map(|d| d.1).sum())
    }

    pub fn save_chat(&mut self, id: &str) {
        if let Some(c) = self.chat(id).cloned() {
            self.write(&format!("conversas/{id}.json"), &c);
        }
    }

    pub fn chat(&self, id: &str) -> Option<&Chat> {
        self.chats.iter().find(|c| c.id == id)
    }
    pub fn chat_mut(&mut self, id: &str) -> Option<&mut Chat> {
        self.chats.iter_mut().find(|c| c.id == id)
    }
    /// Marca como a mais recente e grava.
    pub fn touch_chat(&mut self, id: &str) {
        if let Some(c) = self.chat_mut(id) {
            c.updated = now();
        }
        self.chats.sort_by_key(|c| std::cmp::Reverse(c.updated));
        self.save_chat(id);
    }
    pub fn delete_chat(&mut self, id: &str) {
        match fs::remove_file(self.dir.join(format!("conversas/{id}.json"))) {
            Err(e) if e.kind() != io::ErrorKind::NotFound => {
                self.problem = Some(format!("Não consegui excluir: {e}"));
            }
            _ => self.chats.retain(|c| c.id != id),
        }
    }

    pub fn project(&self, id: &str) -> Option<&Project> {
        self.projects.iter().find(|p| p.id == id)
    }
    pub fn project_mut(&mut self, id: &str) -> Option<&mut Project> {
        self.projects.iter_mut().find(|p| p.id == id)
    }
    /// Troca de lugar com o vizinho do mesmo grupo (fixados ou não).
    pub fn shift_project(&mut self, id: &str, up: bool) {
        let Some(n) = self.projects.iter().position(|p| p.id == id) else { return };
        let same = |p: &Project| p.pinned == self.projects[n].pinned;
        let other = if up { self.projects[..n].iter().rposition(same) } else { self.projects[n + 1..].iter().position(same).map(|i| n + 1 + i) };
        if let Some(m) = other {
            self.projects.swap(n, m);
            self.save_projects();
        }
    }
    /// Exclui o projeto; as conversas dele continuam no histórico.
    pub fn delete_project(&mut self, id: &str) {
        self.projects.retain(|p| p.id != id);
        self.save_projects();
        let ids: Vec<String> =
            self.chats.iter().filter(|c| c.project.as_deref() == Some(id)).map(|c| c.id.clone()).collect();
        for c in ids {
            if let Some(c) = self.chat_mut(&c) {
                c.project = None;
            }
            self.save_chat(&c);
        }
    }
}

fn load<T: DeserializeOwned>(path: &Path) -> io::Result<Option<T>> {
    match fs::read(path) {
        Ok(b) => serde_json::from_slice(&b).map(Some).map_err(io::Error::other),
        Err(e) if e.kind() == io::ErrorKind::NotFound => Ok(None),
        Err(e) => Err(e),
    }
}

/// Arquivo ilegível é guardado de lado, nunca sobrescrito em silêncio.
fn read<T: DeserializeOwned + Default>(dir: &Path, name: &str, problem: &mut Option<String>) -> T {
    let path = dir.join(name);
    match load(&path) {
        Ok(v) => v.unwrap_or_default(),
        Err(_) => {
            let aside = path.with_extension("ilegivel");
            let _ = fs::rename(&path, &aside);
            *problem = Some(format!("{name} estava ilegível e foi guardado em {}.", aside.display()));
            T::default()
        }
    }
}
