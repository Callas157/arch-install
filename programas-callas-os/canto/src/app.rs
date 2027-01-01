//! O estado do aplicativo e o que cada ação faz. O desenho fica em `view`.

use crate::{
    copilot,
    engine::{self, Answer, Cooldowns, Event, Job},
    md,
    plugins::{self, Plugin},
    providers::{self, ApiError, Limit, ModelInfo, Net, Pid, Repo},
    store::{self, Attachment, Chat, GitHub, Message, Project, Role, Round, Store},
    theme, tools, update,
    voice::{self, Dictation, Ear},
};
use base64::{Engine as _, engine::general_purpose::STANDARD as B64};
use eframe::egui::{self, Context, TextureHandle};
use std::{
    collections::{HashMap, HashSet},
    io::Cursor,
    path::{Path, PathBuf},
    sync::{
        Arc,
        atomic::{AtomicBool, AtomicU32, Ordering},
        mpsc::{Receiver, Sender, TryRecvError, channel},
    },
    time::{Duration, Instant},
};

#[derive(Clone, PartialEq, Debug)]
pub enum View {
    New,
    Chat(String),
    Projects,
    Project(String),
    Library,
    Plugins,
    Settings,
}

#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Tab {
    General,
    Ai,
    Computer,
    News,
}

#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Kind {
    All,
    Images,
    Files,
    /// Feitos pelas IAs no computador.
    Made,
}

/// O ditado, do clique no microfone até virar texto.
pub enum Voice {
    Loading(Arc<AtomicU32>, Arc<AtomicBool>),
    Recording(Dictation),
    /// Virando texto; `true` quando é para enviar logo depois.
    Thinking(Dictation, bool),
}

/// Uma resposta em andamento.
pub struct Run {
    rx: Receiver<Event>,
    cancel: Arc<AtomicBool>,
    /// Quantas mensagens ficam; a resposta nova entra depois delas.
    pub keep: usize,
    pub text: String,
    pub rounds: Vec<Round>,
    /// Ação esperando a pessoa deixar.
    pub ask: Option<(usize, Sender<Answer>)>,
    pub pid: Option<Pid>,
    pub model: String,
    pub notice: String,
    pub summarizing: bool,
    /// Repositório que está sendo baixado.
    pub fetching: String,
    pub start: Instant,
}

impl Run {
    fn message(&self, id: u64, note: &str) -> Message {
        Message {
            id,
            role: Role::Assistant,
            text: self.text.clone(),
            attachments: vec![],
            provider: self.pid,
            model: self.model.clone(),
            notice: self.notice.clone(),
            note: note.into(),
            rounds: self.rounds.clone(),
            seconds: self.start.elapsed().as_secs().max(1),
        }
    }
}

#[derive(Default)]
pub struct Draft {
    pub text: String,
    pub files: Vec<Attachment>,
    /// Texto copiado do Histórico da Central: quem fez aquela atualização e quem vai corrigir.
    pub fix: Option<(String, Option<(Pid, String)>)>,
}

pub enum Dialog {
    Rename(String, String),
    DeleteChat(String),
    DeleteProject(String),
    RenameProject(String, String),
    /// As configurações dele. Sem id é projeto novo.
    Project(Box<Project>),
    RemoveKey(Pid),
    /// Baixar o reconhecimento de voz antes do primeiro ditado.
    GetVoice(String),
    /// Fechar com IA trabalhando; `true` é reiniciar na versão nova.
    Leave(bool),
}

pub enum Bg {
    Files(String, Vec<Result<Attachment, String>>),
    Key(Pid, String, Result<Vec<ModelInfo>, ApiError>),
    GitHub(Result<GitHub, String>),
    Folder(String, PathBuf),
    Repos(Result<Vec<Repo>, String>),
    VoiceReady(String, Result<(), String>),
    Heard(Result<String, String>),
    Updated(Result<String, String>),
    /// Uma versão nova já está no disco ou foi publicada.
    Ready(String),
    Published(String),
    /// De onde veio o pedido: link ou "ia/nome" do catálogo.
    Installed(String, Result<Plugin, String>),
    /// O aplicativo foi aberto de novo: trazer esta janela para a frente.
    Focus,
    /// A Central pediu para fechar antes de desinstalar.
    Quit,
}

pub enum Act {
    Go(View),
    Open(Dialog),
    Send(String),
    Attach(String),
    Pick(Pid, String),
    /// Atalho de uma novidade.
    Show(update::Place),
    /// Quem corrige a atualização colada no campo desta conversa.
    Fix(String, (Pid, String)),
    Stop(String),
    Regenerate(String),
    StartEdit(String, u64),
    SaveEdit,
    Pin(String),
    PinProject(String),
    /// Marca como lida ou não lida.
    Unread(String, bool),
    UnreadProject(String, bool),
    /// Sobe (`true`) ou desce na lista.
    Shift(String, bool),
    /// Busca a lista de repositórios do GitHub.
    Repos,
    SetRepo(String, String),
    /// Abre a conversa na própria tela do projeto.
    OpenThread(String),
    /// Volta ao começo do projeto, para uma conversa nova.
    NewThread,
    Move(String, Option<String>),
    SaveKey(Pid),
    /// Entra na conta do Copilot pelo navegador, ou desiste.
    Enter,
    CancelEnter,
    Refresh(Pid),
    Answer(String, Answer),
    Retry(String),
    /// Começa a gravar ou, se já está gravando, transforma em texto.
    Mic(String),
    MicSend,
    MicCancel,
    GetVoice(String),
    SaveGitHub,
    PickFolder(String),
    Update,
    Restart,
    /// Instala do catálogo.
    Install(Pid, plugins::Source),
    /// Instala do link colado, na IA escolhida.
    InstallLink(Pid),
    TogglePlugin(String),
    RemovePlugin(String),
    OpenFile(PathBuf),
}

pub struct App {
    pub st: Store,
    pub net: Net,
    pub cool: Arc<Cooldowns>,
    pub view: View,
    pub runs: HashMap<String, Run>,
    pub errors: HashMap<String, String>,
    pub drafts: HashMap<String, Draft>,
    pub dialog: Option<Dialog>,
    pub md: md::Cache,
    pub edit: Option<(String, u64, String)>,
    pub search: String,
    pub hits: (String, HashSet<String>),
    pub key_inputs: HashMap<Pid, String>,
    pub key_state: HashMap<Pid, Result<(), String>>,
    pub checking: HashSet<Pid>,
    /// Entrando na conta do Copilot: andamento do download e o botão de cancelar.
    pub entering: Option<(Arc<AtomicU32>, Arc<AtomicBool>)>,
    /// Chaves à mostra e chaves sendo trocadas; some ao sair dos Ajustes.
    pub shown: HashSet<Pid>,
    pub changing: HashSet<Pid>,
    pub tab: Tab,
    pub voice: Option<(String, Voice)>,
    /// O que já estava no campo antes do ditado.
    pub before: String,
    pub ear: Arc<Ear>,
    pub recorders: Vec<Vec<String>>,
    pub github_input: String,
    /// Conferindo a chave do GitHub, ou por que ela não serviu.
    pub github_state: Option<Result<(), String>>,
    /// Repositórios da conta; `None` enquanto ninguém pediu.
    pub repos: Option<Result<Vec<Repo>, String>>,
    pub listing: bool,
    pub repo_search: String,
    /// Conversa aberta na tela do projeto. A pessoa não sai dela para ler.
    pub project_chat: Option<String>,
    /// 0 = Threads, 1 = Contexto.
    pub rail: u8,
    pub updating: bool,
    /// IA mostrada em Plugins, o link colado e o que está baixando.
    pub plugin_pid: Pid,
    pub plugin_link: String,
    pub catalog: Vec<(Pid, plugins::Source)>,
    pub installing: HashSet<String>,
    pub limits: HashMap<Pid, Limit>,
    /// Filtro da Biblioteca.
    pub kind: Kind,
    /// Versão nova já instalada, esperando reiniciar.
    pub ready: Option<String>,
    /// Versão que saiu e ainda não está instalada, e a que a pessoa mandou esconder do canto.
    pub published: Option<String>,
    pub hidden: String,
    /// A pessoa já confirmou que pode fechar.
    pub leaving: bool,
    /// De qual versão esta veio, para destacar o que é novo.
    pub came_from: Option<String>,
    /// Cartão de IA para onde a tela de Ajustes rola.
    pub reveal: Option<Pid>,
    pub focus: bool,
    pub toast: Option<(String, Instant)>,
    pub heights: HashMap<(String, u64), (f32, f32)>,
    pub images: HashMap<u64, Option<TextureHandle>>,
    pub bg: (Sender<Bg>, Receiver<Bg>),
}

pub const NEW: &str = "novo";

pub fn project_key(id: &str) -> String {
    format!("p:{id}")
}

impl App {
    pub fn new(ctx: &Context, st: Store, net: Net) -> Self {
        theme::setup(ctx);
        theme::apply(ctx, st.settings.dark);
        let mut app = Self {
            st,
            net,
            cool: Default::default(),
            view: View::New,
            runs: HashMap::new(),
            errors: HashMap::new(),
            drafts: HashMap::new(),
            dialog: None,
            md: Default::default(),
            edit: None,
            search: String::new(),
            hits: Default::default(),
            key_inputs: HashMap::new(),
            key_state: HashMap::new(),
            checking: HashSet::new(),
            entering: None,
            shown: HashSet::new(),
            changing: HashSet::new(),
            tab: Tab::General,
            voice: None,
            before: String::new(),
            ear: Default::default(),
            recorders: voice::recorders(),
            github_input: String::new(),
            github_state: None,
            repos: None,
            listing: false,
            repo_search: String::new(),
            project_chat: None,
            rail: 0,
            updating: false,
            plugin_pid: Pid::Claude,
            plugin_link: String::new(),
            catalog: plugins::catalog(),
            installing: HashSet::new(),
            limits: HashMap::new(),
            kind: Kind::All,
            ready: None,
            published: None,
            hidden: String::new(),
            leaving: false,
            came_from: None,
            reveal: None,
            focus: true,
            toast: None,
            heights: HashMap::new(),
            images: HashMap::new(),
            bg: channel(),
        };
        let now = env!("CARGO_PKG_VERSION");
        if app.st.settings.seen != now {
            app.came_from = Some(std::mem::replace(&mut app.st.settings.seen, now.into()));
            app.st.save_settings();
            (app.view, app.tab) = (View::Settings, Tab::News);
        }
        app.resume(ctx);
        app
    }

    /// Continua as respostas que pararam porque o aplicativo fechou.
    fn resume(&mut self, ctx: &Context) {
        let stopped: Vec<_> = self.st.chats.iter_mut().filter_map(|c| Some((c.id.clone(), c.working.take()?))).collect();
        for (id, w) in stopped {
            // Três vezes sem avançar: algo fecha o aplicativo, e insistir repetiria isso.
            let again = w.tries < 3;
            let mut keep = w.keep;
            if let (Some(m), Some(c)) = (w.done, self.st.chat_mut(&id)) {
                c.truncate(keep);
                let mut m = Message { id: c.next_id(), note: "O aplicativo fechou no meio desta resposta.".into(), ..m };
                for call in m.rounds.iter_mut().flat_map(|r| &mut r.calls).filter(|c| c.ok.is_none()) {
                    (call.output, call.ok) = ("O aplicativo fechou antes do fim desta ação. Ela pode ter sido feita, toda ou em parte: confira antes de repetir.".into(), Some(false));
                }
                c.messages.push(m);
                if again {
                    c.messages.push(Message {
                        id: c.next_id(),
                        role: Role::User,
                        text: "Continue de onde parou.".into(),
                        attachments: vec![],
                        provider: None,
                        model: String::new(),
                        notice: String::new(),
                        note: String::new(),
                        rounds: vec![],
                        seconds: 0,
                    });
                }
                keep = c.messages.len();
            }
            self.st.save_chat(&id);
            if again {
                self.start(ctx, &id, keep);
                if let Some(w2) = self.st.chat_mut(&id).and_then(|c| c.working.as_mut()) {
                    w2.tries = w.tries + 1;
                }
                self.st.save_chat(&id);
            }
        }
    }

    /// Guarda no disco até onde a resposta chegou, sem encerrá-la.
    fn keep_progress(&mut self, id: &str) {
        let Some(run) = self.runs.get(id) else { return };
        let done = (!run.rounds.is_empty() || !run.text.trim().is_empty()).then(|| run.message(0, ""));
        if let Some(w) = self.st.chat_mut(id).and_then(|c| c.working.as_mut()) {
            if done.is_some() {
                w.tries = 0;
            }
            w.done = done;
            self.st.save_chat(id);
        }
    }

    /// Nada que um reinício interrompa.
    fn idle(&self) -> bool {
        self.runs.is_empty()
            && self.voice.is_none()
            && self.dialog.is_none()
            && self.edit.is_none()
            && self.entering.is_none()
            && self.drafts.values().all(|d| d.text.trim().is_empty() && d.files.is_empty())
    }

    pub fn say(&mut self, t: impl Into<String>) {
        self.toast = Some((t.into(), Instant::now()));
    }

    /// Recebe o que as tarefas de fundo produziram desde o último quadro.
    pub fn poll(&mut self, ctx: &Context) {
        if let Some(p) = self.st.problem.take() {
            self.say(p);
        }
        while let Ok(m) = self.bg.1.try_recv() {
            match m {
                Bg::Files(key, list) => {
                    for f in list {
                        match f {
                            Ok(a) => {
                                let project = key.strip_prefix("arquivos:").map(str::to_string);
                                match project {
                                    Some(id) => {
                                        if a.is_image() {
                                            self.say("Nos arquivos do projeto entram só textos e código.");
                                        } else if let Some(p) = self.st.project_mut(&id) {
                                            p.files.push(a);
                                            self.st.save_projects();
                                        }
                                    }
                                    None => self.drafts.entry(key.clone()).or_default().files.push(a),
                                }
                            }
                            Err(e) => self.say(e),
                        }
                    }
                }
                Bg::Key(p, key, result) => {
                    self.checking.remove(&p);
                    if p == Pid::Copilot && self.entering.take().is_some() {
                        // A pessoa estava no navegador: trazer de volta.
                        if result.is_ok() {
                            self.say("Copilot conectado.");
                            ctx.send_viewport_cmd(egui::ViewportCommand::Focus);
                        }
                        ctx.send_viewport_cmd(egui::ViewportCommand::RequestUserAttention(egui::UserAttentionType::Informational));
                    }
                    match result {
                        Err(e) if e.kind == providers::Kind::Stopped => {}
                        Ok(models) => {
                            self.st.models.insert(p, models);
                            self.st.save_models();
                            self.st.keys.insert(p, key);
                            self.st.save_keys();
                            self.st.settings.disabled.remove(&p);
                            self.st.save_settings();
                            self.cool.clear(p);
                            self.key_inputs.remove(&p);
                            self.changing.remove(&p);
                            self.key_state.insert(p, Ok(()));
                        }
                        Err(e) => {
                            self.key_state.insert(p, Err(format!("{} {}. {}", p.short(), e.kind.reason(), e.message)));
                        }
                    }
                }
                Bg::GitHub(Ok(g)) => {
                    self.say(format!("GitHub conectado como {}.", g.login));
                    self.st.github = Some(g);
                    self.st.save_github();
                    self.github_input.clear();
                    self.github_state = None;
                    self.repos = None;
                }
                Bg::GitHub(Err(e)) => self.github_state = Some(Err(e)),
                Bg::Folder(id, path) => {
                    if let Some(p) = self.st.project_mut(&id) {
                        p.folder = path.to_string_lossy().into_owned();
                        self.st.save_projects();
                    }
                }
                Bg::Repos(list) => {
                    self.listing = false;
                    self.repos = Some(list);
                }
                Bg::VoiceReady(key, done) => {
                    self.voice = None;
                    match done {
                        Ok(()) => self.record(ctx, key),
                        Err(e) => self.say(e),
                    }
                }
                Bg::Heard(done) => {
                    let Some((key, v)) = self.voice.take() else { continue };
                    match done {
                        Ok(t) => self.heard(ctx, &key, &t, matches!(v, Voice::Thinking(_, true))),
                        Err(e) => self.say(e),
                    }
                }
                Bg::Updated(done) => {
                    self.updating = false;
                    match done {
                        Ok(v) => self.ready = Some(v),
                        Err(e) => self.say(e),
                    }
                }
                Bg::Installed(what, done) => {
                    self.installing.remove(&what);
                    match done {
                        Ok(p) => {
                            self.say(format!("{} instalado no {}.", p.source.name, p.pid.short()));
                            if what == self.plugin_link {
                                self.plugin_link.clear();
                            }
                            self.st.plugins.push(p);
                            self.st.save_plugins();
                        }
                        Err(e) => self.say(e),
                    }
                }
                Bg::Ready(v) => {
                    self.ready = Some(v);
                    ctx.send_viewport_cmd(egui::ViewportCommand::RequestUserAttention(egui::UserAttentionType::Informational));
                }
                Bg::Published(v) => self.published = Some(v),
                // Chamada pelo ícone com a versão nova no disco: abre já nela.
                Bg::Focus if self.ready.is_some() && self.idle() => self.act(ctx, Act::Restart),
                Bg::Quit => {
                    self.leaving = true;
                    ctx.send_viewport_cmd(egui::ViewportCommand::Close);
                }
                Bg::Focus => {
                    ctx.send_viewport_cmd(egui::ViewportCommand::Minimized(false));
                    ctx.send_viewport_cmd(egui::ViewportCommand::Focus);
                    ctx.send_viewport_cmd(egui::ViewportCommand::RequestUserAttention(
                        egui::UserAttentionType::Informational,
                    ));
                }
            }
        }
        if let Some((key, Voice::Recording(d) | Voice::Thinking(d, _))) = &self.voice {
            let (key, text) = (key.clone(), d.text());
            self.dictated(&key, &text);
        }
        let ids: Vec<String> = self.runs.keys().cloned().collect();
        for id in ids {
            loop {
                let run = self.runs.get_mut(&id).unwrap();
                match run.rx.try_recv() {
                    Ok(Event::Start { pid, model, notice }) => {
                        run.text.clear();
                        run.summarizing = false;
                        run.fetching.clear();
                        (run.pid, run.model, run.notice) = (Some(pid), model, notice);
                    }
                    Ok(Event::Text(t)) => {
                        run.summarizing = false;
                        run.text += &t;
                    }
                    Ok(Event::Round(r)) => {
                        run.text.clear();
                        run.rounds.push(r);
                        self.keep_progress(&id);
                    }
                    Ok(Event::Ask { call, reply }) => {
                        run.ask = Some((call, reply));
                        ctx.send_viewport_cmd(egui::ViewportCommand::RequestUserAttention(egui::UserAttentionType::Informational));
                    }
                    Ok(Event::Result { call, output, ok }) => {
                        run.ask = None;
                        if let Some(c) = run.rounds.last_mut().and_then(|r| r.calls.get_mut(call)) {
                            // A tela e o histórico ficam com o essencial; a IA recebeu tudo.
                            (c.output, c.ok) = (tools::shorten(&output, 4_000), Some(ok));
                            if ok && c.name == "atualizar_canto" {
                                let v = std::fs::read_to_string(update::folder().join("VERSION")).unwrap_or_default();
                                self.ready = Some(v.trim().into());
                            }
                        }
                        self.keep_progress(&id);
                    }
                    Ok(Event::Used { pid, tokens, limit }) => {
                        self.st.spend(pid, tokens);
                        if let Some(l) = limit {
                            self.limits.insert(pid, l);
                        }
                    }
                    Ok(Event::Fetching(repo)) => run.fetching = repo,
                    Ok(Event::Summarizing) => run.summarizing = true,
                    Ok(Event::Summary { text, upto }) => {
                        if let Some(c) = self.st.chat_mut(&id) {
                            (c.summary, c.summary_upto) = (text, upto);
                        }
                        self.st.save_chat(&id);
                    }
                    Ok(Event::Done { note }) => {
                        self.finish(&id, &note);
                        break;
                    }
                    Ok(Event::Failed(list)) => {
                        // O que já foi feito no computador fica registrado na conversa.
                        run.text.clear();
                        self.finish(&id, "");
                        let lines: Vec<String> =
                            list.iter().map(|(p, e)| format!("{} {}.\n{}", p.name(), e.kind.reason(), e.message)).collect();
                        self.errors.insert(id.clone(), lines.join("\n\n"));
                        break;
                    }
                    Err(TryRecvError::Empty) => break,
                    Err(TryRecvError::Disconnected) => {
                        self.finish(&id, "Resposta interrompida.");
                        break;
                    }
                }
            }
        }
    }

    /// Fecha a resposta: o que chegou vira mensagem da conversa.
    fn finish(&mut self, id: &str, note: &str) {
        let Some(run) = self.runs.remove(id) else { return };
        run.cancel.store(true, Ordering::Relaxed);
        if self.st.chat_mut(id).is_some_and(|c| c.working.take().is_some()) {
            self.st.save_chat(id);
        }
        if run.text.trim().is_empty() && note.is_empty() && run.rounds.is_empty() || run.pid.is_none() {
            return;
        }
        let seen = self.view == View::Chat(id.into()) || matches!(&self.view, View::Project(pid) if self.project_chat.as_deref() == Some(id) && self.st.chat(id).is_some_and(|c| c.project.as_deref() == Some(pid.as_str())));
        if let Some(c) = self.st.chat_mut(id) {
            c.unread = !seen;
            c.truncate(run.keep);
            let m = run.message(c.next_id(), note);
            self.heights.remove(&(id.to_string(), m.id));
            c.messages.push(m);
            self.st.touch_chat(id);
        }
    }

    fn start(&mut self, ctx: &Context, id: &str, keep: usize) {
        if engine::usable(&self.st.settings, &self.st.keys).is_empty() {
            self.errors.insert(id.into(), "Nenhuma IA conectada. Conecte uma nos Ajustes.".into());
            return;
        }
        let Some(mut chat) = self.st.chat(id).cloned() else { return };
        chat.truncate(keep);
        self.errors.remove(id);
        if let Some(c) = self.st.chat_mut(id) {
            c.working = Some(store::Working { keep, ..Default::default() });
        }
        self.st.save_chat(id);
        let project = chat.project.as_deref().and_then(|p| self.st.project(p)).cloned();
        let job = Job {
            settings: self.st.settings.clone(),
            keys: self.st.keys.clone(),
            models: self.st.models.clone(),
            chat,
            project,
            github: self.st.github.clone(),
            plugins: self.st.plugins.iter().filter(|p| p.on).cloned().collect(),
            data: self.st.dir.clone(),
        };
        let (tx, rx) = channel();
        let cancel = Arc::new(AtomicBool::new(false));
        let (net, cool, stop, ctx) = (self.net.clone(), self.cool.clone(), cancel.clone(), ctx.clone());
        std::thread::spawn(move || {
            engine::run(&job, &net, &cool, &stop, &|e| {
                // Texto chega em rajadas; uns 20 quadros por segundo bastam.
                let wait = if matches!(e, Event::Text(_)) { 50 } else { 0 };
                let _ = tx.send(e);
                ctx.request_repaint_after(Duration::from_millis(wait));
            });
            drop(tx);
            ctx.request_repaint();
        });
        let run = Run {
            rx,
            cancel,
            keep,
            text: String::new(),
            rounds: vec![],
            ask: None,
            pid: None,
            model: String::new(),
            notice: String::new(),
            summarizing: false,
            fetching: String::new(),
            start: Instant::now(),
        };
        self.runs.insert(id.into(), run);
    }

    pub fn act(&mut self, ctx: &Context, a: Act) {
        match a {
            Act::Go(v) => {
                self.edit = None;
                self.shown.clear();
                self.changing.clear();
                // Trocar de tela com o microfone aberto gravaria sem a pessoa ver.
                if matches!(self.voice, Some((_, Voice::Recording(_)))) {
                    self.voice = None;
                }
                self.focus = true;
                match &v {
                    View::Chat(id) if self.st.chat(id).is_some_and(|c| c.unread) => self.act(ctx, Act::Unread(id.clone(), false)),
                    View::Project(id) => {
                        if self.project_chat.as_ref().is_some_and(|c| self.st.chat(c).is_some_and(|x| x.project.as_deref() != Some(id.as_str()))) {
                            self.project_chat = None;
                        }
                        if let Some(p) = self.st.project_mut(id).filter(|p| p.unread) {
                            p.unread = false;
                            self.st.save_projects();
                        }
                    }
                    _ => {}
                }
                self.view = v;
            }
            Act::Open(d) => {
                self.focus = true;
                self.dialog = Some(d);
            }
            Act::Send(key) => self.send(ctx, &key),
            Act::Attach(key) => self.pick_files(ctx, key),
            Act::Fix(key, who) => {
                if let Some(f) = self.drafts.get_mut(&key).and_then(|d| d.fix.as_mut()) {
                    f.1 = Some(who);
                }
            }
            Act::Pick(p, model) if self.composer_key().and_then(|k| self.drafts.get(&k)).is_some_and(|d| d.fix.is_some()) => {
                // Vale só para este pedido: não muda a IA do projeto nem a das próximas conversas.
                self.cool.clear(p);
                if let Some(key) = self.composer_key() {
                    self.act(ctx, Act::Fix(key, (p, model)));
                }
            }
            Act::Pick(p, model) if self.composer_key().is_some_and(|k| k.starts_with("p:")) => {
                let Some(id) = self.composer_key().and_then(|k| k.strip_prefix("p:").map(str::to_string)) else { return };
                if let Some(x) = self.st.project_mut(&id) {
                    (x.provider, x.model) = (Some(p), model);
                }
                self.st.save_projects();
                self.cool.clear(p);
            }
            Act::Pick(p, model) => {
                if let Some(id) = self.composer_key().filter(|k| self.st.chat(k).is_some()) {
                    if let Some(c) = self.st.chat_mut(&id) {
                        (c.provider, c.model) = (Some(p), model.clone());
                    }
                    self.st.save_chat(&id);
                }
                // Escolher à mão é pedir para tentar de novo, mesmo de castigo.
                self.cool.clear(p);
                self.st.settings.last = Some(p);
                self.st.settings.models.insert(p, model);
                self.st.save_settings();
            }
            Act::Stop(id) => self.finish(&id, "Resposta interrompida."),
            Act::Regenerate(id) => {
                let keep = self.st.chat(&id).and_then(|c| c.messages.iter().rposition(|m| m.role == Role::User));
                if let Some(k) = keep.filter(|_| !self.runs.contains_key(&id)) {
                    self.start(ctx, &id, k + 1);
                }
            }
            Act::StartEdit(id, m) => {
                let t = self.st.chat(&id).and_then(|c| c.messages.iter().find(|x| x.id == m)).map(|m| m.text.clone());
                self.edit = t.map(|t| (id, m, t));
                self.focus = true;
            }
            Act::SaveEdit => {
                let Some((id, mid, text)) = self.edit.take() else { return };
                if let Some(run) = self.runs.remove(&id) {
                    run.cancel.store(true, Ordering::Relaxed);
                }
                let Some(c) = self.st.chat_mut(&id) else { return };
                let Some(n) = c.messages.iter().position(|m| m.id == mid) else { return };
                let mut m = c.messages[n].clone();
                m.text = text.trim().into();
                c.truncate(n);
                c.messages.push(m);
                self.heights.retain(|k, _| k.0 != id);
                self.st.touch_chat(&id);
                self.start(ctx, &id, n + 1);
            }
            Act::Pin(id) => {
                if let Some(c) = self.st.chat_mut(&id) {
                    c.pinned = !c.pinned;
                }
                self.st.save_chat(&id);
            }
            Act::PinProject(id) => {
                if let Some(p) = self.st.project_mut(&id) {
                    p.pinned = !p.pinned;
                }
                self.st.save_projects();
            }
            Act::Unread(id, on) => {
                if let Some(c) = self.st.chat_mut(&id) {
                    c.unread = on;
                }
                self.st.save_chat(&id);
            }
            Act::UnreadProject(id, on) => {
                if let Some(p) = self.st.project_mut(&id) {
                    p.unread = on;
                }
                self.st.save_projects();
                if !on {
                    let list: Vec<String> = self.st.chats.iter().filter(|c| c.unread && c.project.as_ref() == Some(&id)).map(|c| c.id.clone()).collect();
                    for c in list {
                        self.act(ctx, Act::Unread(c, false));
                    }
                }
            }
            Act::Shift(id, up) => self.st.shift_project(&id, up),
            Act::Repos => {
                if let Some(g) = self.st.github.clone().filter(|_| !std::mem::replace(&mut self.listing, true)) {
                    self.repos = None;
                    let net = self.net.clone();
                    self.background(ctx, move || Bg::Repos(providers::repos(&net, &g.token)));
                }
            }
            Act::SetRepo(id, repo) => {
                self.say(if repo.is_empty() { "Este projeto não está mais preso a um repositório.".into() } else { format!("Este projeto agora trabalha só em {repo}.") });
                if let Some(p) = self.st.project_mut(&id) {
                    p.repo = repo;
                }
                self.st.save_projects();
            }
            Act::OpenThread(id) => {
                self.project_chat = Some(id.clone());
                if self.st.chat(&id).is_some_and(|c| c.unread) {
                    self.act(ctx, Act::Unread(id, false));
                }
                self.focus = true;
            }
            Act::NewThread => {
                self.project_chat = None;
                self.focus = true;
            }
            Act::Move(id, p) => {
                if let Some(c) = self.st.chat_mut(&id) {
                    c.project = p;
                }
                self.st.save_chat(&id);
            }
            Act::SaveKey(p) => {
                // Uma chave colada costuma trazer espaço ou quebra de linha.
                let k: String =
                    self.key_inputs.get(&p).map(|k| k.split_whitespace().collect()).unwrap_or_default();
                if !k.is_empty() && k.is_ascii() {
                    self.check_key(ctx, p, k);
                } else {
                    self.key_state.insert(p, Err("Cole uma chave de API válida.".into()));
                }
            }
            Act::Enter => {
                if self.checking.insert(Pid::Copilot) {
                    self.key_state.remove(&Pid::Copilot);
                    let (percent, cancel): (Arc<AtomicU32>, Arc<AtomicBool>) = Default::default();
                    self.entering = Some((percent.clone(), cancel.clone()));
                    let net = self.net.clone();
                    self.background(ctx, move || match copilot::login(&net, &percent, &cancel) {
                        Ok((who, models)) => Bg::Key(Pid::Copilot, who, Ok(models)),
                        Err(e) => Bg::Key(Pid::Copilot, String::new(), Err(e)),
                    });
                }
            }
            Act::CancelEnter => {
                if let Some((_, cancel)) = &self.entering {
                    cancel.store(true, Ordering::Relaxed);
                }
            }
            Act::Answer(id, a) => {
                self.focus = true;
                if a == Answer::Always {
                    self.st.settings.access = store::Access::Full;
                    self.st.save_settings();
                }
                if let Some((_, reply)) = self.runs.get_mut(&id).and_then(|r| r.ask.take()) {
                    let _ = reply.send(a);
                }
            }
            Act::Retry(id) => {
                // Com trabalho pela metade, continua dele em vez de fazer tudo outra vez.
                if self.st.chat(&id).and_then(|c| c.messages.last()).is_some_and(|m| m.role == Role::Assistant) {
                    let draft = std::mem::take(self.drafts.entry(id.clone()).or_default());
                    self.drafts.insert(id.clone(), Draft { text: "Continue de onde parou.".into(), ..Default::default() });
                    self.send(ctx, &id);
                    self.drafts.insert(id, draft);
                } else {
                    self.act(ctx, Act::Regenerate(id));
                }
            }
            Act::Mic(key) => match self.voice.take() {
                Some((key, Voice::Recording(d))) => self.understand(key, d, false),
                None if voice::model(self.st.settings.voice_precise).path(&self.st.dir).is_file() => self.record(ctx, key),
                None => self.dialog = Some(Dialog::GetVoice(key)),
                busy => self.voice = busy,
            },
            Act::MicSend => match self.voice.take() {
                Some((key, Voice::Recording(d))) => self.understand(key, d, true),
                other => self.voice = other,
            },
            Act::MicCancel => {
                if let Some((_, Voice::Loading(_, cancel))) = &self.voice {
                    cancel.store(true, Ordering::Relaxed);
                } else if let Some((key, Voice::Recording(_))) = self.voice.take_if(|v| matches!(v.1, Voice::Recording(_))) {
                    self.drafts.entry(key).or_default().text = std::mem::take(&mut self.before);
                }
            }
            Act::GetVoice(key) => {
                let (percent, cancel): (Arc<AtomicU32>, Arc<AtomicBool>) = Default::default();
                self.voice = Some((key.clone(), Voice::Loading(percent.clone(), cancel.clone())));
                let (dir, base, model) = (self.st.dir.clone(), self.net.voice.clone(), voice::model(self.st.settings.voice_precise));
                self.background(ctx, move || Bg::VoiceReady(key, model.download(&dir, &base, &percent, &cancel)));
            }
            Act::SaveGitHub => {
                let token: String = self.github_input.split_whitespace().collect();
                if token.is_empty() || !token.is_ascii() {
                    self.github_state = Some(Err("Cole uma chave do GitHub.".into()));
                } else if self.github_state != Some(Ok(())) {
                    self.github_state = Some(Ok(()));
                    let net = self.net.clone();
                    self.background(ctx, move || Bg::GitHub(providers::github(&net, &token)));
                }
            }
            Act::PickFolder(id) => {
                let (tx, ctx) = (self.bg.0.clone(), ctx.clone());
                std::thread::spawn(move || {
                    if let Some(p) = rfd::FileDialog::new().set_title("Pasta do projeto").pick_folder() {
                        let _ = tx.send(Bg::Folder(id, p));
                        ctx.request_repaint();
                    }
                });
            }
            Act::Update => {
                if !std::mem::replace(&mut self.updating, true) {
                    let net = self.net.clone();
                    self.background(ctx, move || Bg::Updated(update::install_published(&net, &update::folder())));
                }
            }
            Act::Install(pid, source) => {
                if self.installing.insert(format!("{pid:?}/{}", source.name)) {
                    let (net, dir, what) = (self.net.clone(), self.st.dir.clone(), format!("{pid:?}/{}", source.name));
                    self.background(ctx, move || Bg::Installed(what, plugins::install(&net, &dir, pid, source)));
                }
            }
            Act::InstallLink(pid) => {
                let link = self.plugin_link.clone();
                if !link.trim().is_empty() && self.installing.insert(link.clone()) {
                    let (net, dir) = (self.net.clone(), self.st.dir.clone());
                    self.background(ctx, move || {
                        let done = plugins::from_link(&net, &link).and_then(|s| plugins::install(&net, &dir, pid, s));
                        Bg::Installed(link, done)
                    });
                }
            }
            Act::TogglePlugin(id) => {
                if let Some(p) = self.st.plugins.iter_mut().find(|p| p.id == id) {
                    p.on = !p.on;
                }
                self.st.save_plugins();
            }
            Act::RemovePlugin(id) => self.st.remove_plugin(&id),
            Act::OpenFile(path) => {
                if let Err(e) = std::process::Command::new("xdg-open").arg(path).spawn() {
                    self.say(format!("Não consegui abrir: {e}"));
                }
            }
            Act::Restart if !self.runs.is_empty() && !self.leaving => self.dialog = Some(Dialog::Leave(true)),
            Act::Show(place) => {
                self.view = match place {
                    update::Place::Conversa => View::New,
                    update::Place::Projetos => View::Projects,
                    update::Place::Biblioteca => View::Library,
                    update::Place::Plugins => View::Plugins,
                    update::Place::Copilot | update::Place::Computador => View::Settings,
                };
                self.tab = if place == update::Place::Computador { Tab::Computer } else { Tab::Ai };
                self.reveal = (place == update::Place::Copilot).then_some(Pid::Copilot);
                self.focus = true;
            }
            Act::Restart => {
                self.leaving = true;
                update::RESTART.store(true, Ordering::Relaxed);
                ctx.send_viewport_cmd(egui::ViewportCommand::Close);
            }
            Act::Refresh(p) => {
                if let Some(k) = self.st.keys.get(&p).cloned() {
                    self.check_key(ctx, p, k);
                }
            }
        }
    }

    fn background(&self, ctx: &Context, work: impl FnOnce() -> Bg + Send + 'static) {
        let (tx, ctx) = (self.bg.0.clone(), ctx.clone());
        std::thread::spawn(move || {
            let _ = tx.send(work());
            ctx.request_repaint();
        });
    }

    fn record(&mut self, ctx: &Context, key: String) {
        let path = voice::model(self.st.settings.voice_precise).path(&self.st.dir);
        let (tx, ctx, again) = (self.bg.0.clone(), ctx.clone(), ctx.clone());
        let done = move |r| {
            let _ = tx.send(Bg::Heard(r));
            ctx.request_repaint();
        };
        match Dictation::start(&self.recorders, self.ear.clone(), path, move || again.request_repaint(), done) {
            Ok(d) => {
                self.before = self.drafts.entry(key.clone()).or_default().text.clone();
                self.voice = Some((key, Voice::Recording(d)));
            }
            Err(e) => self.say(e),
        }
    }

    fn understand(&mut self, key: String, mut d: Dictation, send: bool) {
        d.stop();
        self.voice = Some((key, Voice::Thinking(d, send)));
    }

    /// O texto do ditado entra depois do que já estava escrito.
    fn dictated(&mut self, key: &str, text: &str) {
        let space = if self.before.is_empty() || self.before.ends_with(char::is_whitespace) || text.is_empty() { "" } else { " " };
        self.drafts.entry(key.into()).or_default().text = format!("{}{space}{text}", self.before);
    }

    /// O ditado acabou: o texto fica no campo e, se foi pedido, já vai.
    pub fn heard(&mut self, ctx: &Context, key: &str, text: &str, send: bool) {
        self.dictated(key, text);
        self.before.clear();
        self.focus = true;
        // Sem IA pronta, o texto espera no campo.
        if send && self.current(key).is_some() {
            self.send(ctx, key);
        }
    }

    fn check_key(&mut self, ctx: &Context, p: Pid, key: String) {
        if !self.checking.insert(p) {
            return;
        }
        self.key_state.remove(&p);
        let (net, tx, ctx) = (self.net.clone(), self.bg.0.clone(), ctx.clone());
        std::thread::spawn(move || {
            let r = providers::list_models(&net, p, &key);
            let _ = tx.send(Bg::Key(p, key, r));
            ctx.request_repaint();
        });
    }

    fn send(&mut self, ctx: &Context, key: &str) {
        if self.runs.contains_key(key) {
            return;
        }
        let d = self.drafts.entry(key.into()).or_default();
        if d.text.trim().is_empty() && d.files.is_empty() {
            return;
        }
        let d = std::mem::take(d);
        let text = d.text.trim().to_string();
        let id = if self.st.chat(key).is_some() {
            key.to_string()
        } else {
            let first = text.lines().find(|l| !l.trim().is_empty()).unwrap_or(d.files.first().map_or("", |f| &f.name));
            let mut title: String = first.trim().chars().take(60).collect();
            if first.trim().chars().count() > 60 {
                title.push('…');
            }
            let c = Chat { id: store::new_id(), title, ..self.blank(key) };
            let id = c.id.clone();
            self.st.chats.push(c);
            id
        };
        let c = self.st.chat_mut(&id).unwrap();
        if let Some((_, Some((p, model)))) = d.fix {
            (c.provider, c.model) = (Some(p), model);
        }
        c.messages.push(Message {
            id: c.next_id(),
            role: Role::User,
            text,
            attachments: d.files,
            provider: None,
            model: String::new(),
            notice: String::new(),
            note: String::new(),
            rounds: vec![],
            seconds: 0,
        });
        let keep = c.messages.len();
        self.st.touch_chat(&id);
        let stay = self.st.chat(&id).and_then(|c| c.project.clone()).filter(|pid| key.starts_with("p:") || matches!(&self.view, View::Project(cur) if cur == pid));
        if let Some(pid) = stay {
            self.project_chat = Some(id.clone());
            self.view = View::Project(pid);
        } else {
            self.view = View::Chat(id.clone());
        }
        self.focus = true;
        self.start(ctx, &id, keep);
    }

    /// Como nasce uma conversa: com a IA do projeto ou a última usada.
    pub(crate) fn blank(&self, key: &str) -> Chat {
        let s = &self.st.settings;
        let ready = |p: &Pid| self.st.keys.contains_key(p) && !s.disabled.contains(p);
        let project = key.strip_prefix("p:").and_then(|p| self.st.project(p));
        let (provider, model) = match project.and_then(|p| Some((p.provider.filter(ready)?, p.model.clone()))) {
            Some((p, m)) => (Some(p), m),
            None => {
                let p = s.last.filter(ready);
                (p, p.and_then(|p| s.models.get(&p).cloned()).unwrap_or_default())
            }
        };
        Chat { project: project.map(|p| p.id.clone()), provider, model, ..Default::default() }
    }

    fn pick_files(&self, ctx: &Context, key: String) {
        let (tx, ctx) = (self.bg.0.clone(), ctx.clone());
        std::thread::spawn(move || {
            if let Some(list) = rfd::FileDialog::new().set_title("Anexar arquivos").pick_files() {
                let _ = tx.send(Bg::Files(key, list.iter().map(|p| attachment(p)).collect()));
                ctx.request_repaint();
            }
        });
    }

    pub fn add_paths(&self, ctx: &Context, key: String, list: Vec<PathBuf>) {
        let (tx, ctx) = (self.bg.0.clone(), ctx.clone());
        std::thread::spawn(move || {
            let _ = tx.send(Bg::Files(key, list.iter().map(|p| attachment(p)).collect()));
            ctx.request_repaint();
        });
    }

    /// Imagem colada com Ctrl+V.
    pub fn add_picture(&self, ctx: &Context, key: String, img: Arc<egui::ColorImage>) {
        let (tx, ctx) = (self.bg.0.clone(), ctx.clone());
        std::thread::spawn(move || {
            let raw = img.pixels().iter().flat_map(|p| p.to_srgba_unmultiplied()).collect();
            let mut out = Cursor::new(Vec::new());
            let done = image::RgbaImage::from_raw(img.resolution()[0] as u32, img.resolution()[1] as u32, raw)
                .and_then(|i| i.write_to(&mut out, image::ImageFormat::Png).ok());
            let a = match done {
                Some(()) => prepare("imagem.png".into(), out.into_inner()),
                None => Err("Não consegui colar esta imagem.".into()),
            };
            let _ = tx.send(Bg::Files(key, vec![a]));
            ctx.request_repaint();
        });
    }

    pub fn delete_chat(&mut self, id: &str) {
        if let Some(r) = self.runs.remove(id) {
            r.cancel.store(true, Ordering::Relaxed);
        }
        self.st.delete_chat(id);
        self.drafts.remove(id);
        self.errors.remove(id);
        if self.view == View::Chat(id.into()) {
            self.view = View::New;
        }
    }

    /// Grava as configurações. Instruções, arquivos e pasta mudam direto na tela do projeto.
    pub fn save_project(&mut self, new: Project) {
        let id = if new.id.is_empty() { store::new_id() } else { new.id };
        if self.st.project(&id).is_none() {
            self.st.projects.insert(0, Project { id: id.clone(), ..Default::default() });
        }
        if let Some(p) = self.st.project_mut(&id) {
            (p.name, p.description, p.updated) = (new.name.trim().into(), new.description.trim().into(), store::now());
            (p.icon, p.repo, p.provider, p.model) = (new.icon, new.repo, new.provider, new.model);
        }
        self.st.save_projects();
        self.focus = true;
        self.view = View::Project(id);
    }

    /// Ao fechar, o que já tinha chegado não se perde.
    pub fn close(&mut self) {
        let ids: Vec<String> = self.runs.keys().cloned().collect();
        let busy = !ids.is_empty();
        for id in ids {
            self.keep_progress(&id);
            // O resto do trabalho fica para quando o aplicativo abrir de novo.
            if let Some(run) = self.runs.remove(&id) {
                run.cancel.store(true, Ordering::Relaxed);
            }
        }
        if busy {
            // Tempo de encerrar o comando que a IA estava executando.
            std::thread::sleep(Duration::from_millis(200));
        }
        self.st.save_projects();
        self.st.save_settings();
    }

    pub fn texture(&mut self, ctx: &Context, a: &Attachment) -> Option<TextureHandle> {
        use std::hash::{DefaultHasher, Hash, Hasher};
        let mut h = DefaultHasher::new();
        (a.data.len(), &a.name, a.data.get(..4096.min(a.data.len())), a.data.get(a.data.len().saturating_sub(4096)..)).hash(&mut h);
        self.images
            .entry(h.finish())
            .or_insert_with(|| {
                let img = image::load_from_memory(&B64.decode(&a.data).ok()?).ok()?.thumbnail(480, 480).to_rgba8();
                let size = [img.width() as usize, img.height() as usize];
                let img = egui::ColorImage::from_rgba_unmultiplied(size, img.as_raw());
                Some(ctx.load_texture(&a.name, img, Default::default()))
            })
            .clone()
    }
}

const MAX_TEXT: u64 = 1024 * 1024;
const MAX_IMAGE: usize = 3_500_000;

/// Lê um anexo. Foto grande é reduzida para caber no limite das APIs.
pub fn attachment(path: &Path) -> Result<Attachment, String> {
    let name = path.file_name().map(|n| n.to_string_lossy().into_owned()).unwrap_or_default();
    let fail = |why: &str| format!("{name}: {why}");
    let meta = std::fs::metadata(path).map_err(|e| fail(&e.to_string()))?;
    if !meta.is_file() {
        return Err(fail("não é um arquivo."));
    }
    if meta.len() > 60 * MAX_TEXT {
        return Err(fail("é grande demais."));
    }
    prepare(name.clone(), std::fs::read(path).map_err(|e| fail(&e.to_string()))?)
}

fn prepare(name: String, data: Vec<u8>) -> Result<Attachment, String> {
    let fail = |why: &str| format!("{name}: {why}");
    if let Ok(f) = image::guess_format(&data) {
        use image::ImageFormat as F;
        let img = image::load_from_memory(&data).map_err(|_| fail("não consegui abrir esta imagem."))?;
        let known = matches!(f, F::Png | F::Jpeg | F::WebP | F::Gif);
        if known && data.len() <= MAX_IMAGE && img.width().max(img.height()) <= 4000 {
            return Ok(Attachment { name, mime: f.to_mime_type().into(), data: B64.encode(data) });
        }
        let mut out = Cursor::new(Vec::new());
        img.thumbnail(2000, 2000)
            .to_rgb8()
            .write_to(&mut out, F::Jpeg)
            .map_err(|_| fail("não consegui reduzir esta imagem."))?;
        return Ok(Attachment { name, mime: "image/jpeg".into(), data: B64.encode(out.into_inner()) });
    }
    if data.len() as u64 > MAX_TEXT {
        return Err(fail("passa de 1 MB."));
    }
    match String::from_utf8(data) {
        Ok(t) if !t.contains('\0') => Ok(Attachment { name, mime: String::new(), data: t }),
        _ => Err(fail("só dá para anexar imagens, textos e código.")),
    }
}
