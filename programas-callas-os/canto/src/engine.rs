//! Escolhe a IA, passa para a próxima quando uma falha e mantém a conversa
//! dentro do tamanho que cada modelo aguenta.

use crate::{
    copilot,
    plugins::{self, Plugin},
    providers::{self, ApiError, Kind, Limit, ModelInfo, Net, Pid, Reply, Request, Turn},
    store::{Access, Call, Chat, GitHub, Message, Project, Role, Round, Settings},
    tools::{self, Desk},
};
use serde_json::Value;
use std::{
    collections::{BTreeMap, HashMap},
    path::PathBuf,
    sync::{
        Mutex,
        atomic::{AtomicBool, Ordering},
        mpsc::{RecvTimeoutError, Sender, channel},
    },
    time::{Duration, Instant},
};

/// IAs que falharam há pouco, até quando esperar e por quê.
#[derive(Default)]
pub struct Cooldowns(Mutex<HashMap<Pid, (Instant, Kind)>>);

impl Cooldowns {
    pub fn get(&self, p: Pid) -> Option<(Duration, Kind)> {
        let map = self.0.lock().unwrap();
        let (until, kind) = map.get(&p)?;
        until.checked_duration_since(Instant::now()).filter(|d| !d.is_zero()).map(|d| (d, *kind))
    }
    pub fn clear(&self, p: Pid) {
        self.0.lock().unwrap().remove(&p);
    }
    fn punish(&self, p: Pid, e: &ApiError) {
        let secs = match e.kind {
            Kind::Limit => e.retry.unwrap_or(60),
            Kind::Credit => 1800,
            Kind::Auth => 86_400,
            Kind::Offline => e.retry.unwrap_or(30),
            _ => return,
        };
        let until = Instant::now() + Duration::from_secs(secs.clamp(1, 86_400));
        self.0.lock().unwrap().insert(p, (until, e.kind));
    }
}

/// Fotografia de tudo que a resposta precisa; a janela segue livre.
pub struct Job {
    pub settings: Settings,
    pub keys: BTreeMap<Pid, String>,
    pub models: BTreeMap<Pid, Vec<ModelInfo>>,
    /// Conversa terminando na mensagem da pessoa.
    pub chat: Chat,
    pub project: Option<Project>,
    pub github: Option<GitHub>,
    /// Só os ligados, de todas as IAs.
    pub plugins: Vec<Plugin>,
    /// Onde o aplicativo guarda os dados.
    pub data: PathBuf,
}

impl Job {
    fn plugins(&self, p: Pid) -> Vec<&Plugin> {
        self.plugins.iter().filter(|x| x.pid == p).collect()
    }
    fn repo(&self) -> &str {
        self.project.as_ref().map_or("", |p| &p.repo)
    }
    fn desk<'a>(&'a self, net: &'a Net, cancel: &'a AtomicBool, plugins: Vec<&'a Plugin>) -> Desk<'a> {
        let folder = tools::project_folder(&self.data, self.project.as_ref());
        Desk {
            folder: if folder.is_dir() { folder } else { tools::home() },
            net,
            github: self.github.as_ref(),
            repo: self.repo(),
            // No lugar da chave, o Copilot tem só o nome da conta; a senha fica com o programa dele.
            secrets: self
                .keys
                .iter()
                .filter(|k| *k.0 != Pid::Copilot)
                .map(|k| k.1.clone())
                .chain(self.github.iter().map(|g| g.token.clone()))
                .chain(copilot::secrets(&net.copilot))
                .collect(),
            cancel,
            plugins,
            data: &self.data,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub enum Answer {
    Yes,
    /// Sim, e não perguntar mais.
    Always,
    No,
}

#[derive(Debug, Clone)]
pub enum Event {
    /// Uma IA começou. O que veio antes, se veio, é descartado.
    Start { pid: Pid, model: String, notice: String },
    Text(String),
    /// A IA vai agir: o texto que veio até aqui fica junto das ações.
    Round(Round),
    /// Espera a pessoa deixar.
    Ask { call: usize, reply: Sender<Answer> },
    /// Terminou a ação deste número, da última rodada.
    Result { call: usize, output: String, ok: bool },
    /// O que esta ida gastou e como ficou o limite da chave.
    Used { pid: Pid, tokens: u64, limit: Option<Limit> },
    /// Está baixando o repositório do projeto pela primeira vez.
    Fetching(String),
    /// Está resumindo a parte antiga.
    Summarizing,
    Summary { text: String, upto: u64 },
    Done { note: String },
    Failed(Vec<(Pid, ApiError)>),
}

pub fn usable(s: &Settings, keys: &BTreeMap<Pid, String>) -> Vec<Pid> {
    s.order.iter().copied().filter(|p| keys.contains_key(p) && !s.disabled.contains(p)).collect()
}

fn candidates(job: &Job, cool: &Cooldowns) -> Vec<Pid> {
    let mut all = usable(&job.settings, &job.keys);
    if let Some(chosen) = job.chat.provider.filter(|p| all.contains(p)) {
        if !job.settings.auto_switch {
            return vec![chosen];
        }
        all.sort_by_key(|p| *p != chosen);
    }
    if !job.settings.auto_switch {
        all.truncate(1);
        return all;
    }
    let ready: Vec<Pid> = all.iter().copied().filter(|p| cool.get(*p).is_none()).collect();
    if ready.is_empty() { all } else { ready }
}

pub fn model_for(
    p: Pid,
    chat: &Chat,
    s: &Settings,
    models: &BTreeMap<Pid, Vec<ModelInfo>>,
) -> ModelInfo {
    let list = models.get(&p).map(Vec::as_slice).unwrap_or_default();
    let wanted = if chat.provider == Some(p) && !chat.model.is_empty() {
        Some(chat.model.as_str())
    } else {
        s.models.get(&p).map(String::as_str)
    };
    wanted
        .and_then(|w| list.iter().find(|m| m.id == w))
        .or_else(|| list.first())
        .cloned()
        .unwrap_or_else(|| ModelInfo::guess(p, wanted.unwrap_or(p.default_model())))
}

/// Como uma IA assina o que publica: o modelo e, no Copilot, por onde ele veio.
pub fn signature(p: Pid, model: &ModelInfo) -> String {
    if p == Pid::Copilot { format!("{} ({})", model.name, p.name()) } else { model.name.clone() }
}

/// Quem fez a atualização, quando o texto veio do Copiar do Histórico da Central (`repair_request`).
pub fn update_author(text: &str) -> Option<&str> {
    let at = text.find("[Atualização da Central Callas OS ")?;
    text[at..].lines().nth(1)?.trim().strip_prefix("Feita por: ").map(str::trim)
}

/// A mesma IA e o mesmo modelo que assinaram, se a pessoa ainda os tem. De várias, vale a última.
pub fn same_ai(author: &str, s: &Settings, keys: &BTreeMap<Pid, String>, models: &BTreeMap<Pid, Vec<ModelInfo>>) -> Option<(Pid, String)> {
    let plain = |t: &str| t.chars().filter(|c| c.is_alphanumeric()).collect::<String>().to_lowercase();
    author.split(" e ").collect::<Vec<_>>().into_iter().rev().find_map(|name| {
        let (name, by_copilot) = name.strip_suffix(" (GitHub Copilot)").map_or((name, false), |n| (n, true));
        let wanted = plain(name);
        let mut all = usable(s, keys);
        // O mesmo modelo pode existir direto e pelo Copilot: primeiro, o caminho que foi usado.
        all.sort_by_key(|p| (*p == Pid::Copilot) != by_copilot);
        all.into_iter().find_map(|p| {
            let m = models.get(&p)?.iter().find(|m| plain(&m.name) == wanted || plain(&m.id) == wanted)?;
            Some((p, m.id.clone()))
        })
    })
}

fn tokens(s: &str) -> usize {
    s.len() / 3 + 4
}

fn message_text(m: &Message) -> String {
    let mut t = String::new();
    for a in m.attachments.iter().filter(|a| !a.is_image()) {
        t += &format!("<arquivo nome=\"{}\">\n{}\n</arquivo>\n\n", a.name, a.data);
    }
    t + &m.text
}

fn round_cost(r: &Round) -> usize {
    tokens(&r.text) + r.calls.iter().map(|c| tokens(&c.args.to_string()) + tokens(&c.output)).sum::<usize>()
}

fn cost(m: &Message) -> usize {
    tokens(&message_text(m)) + m.rounds.iter().map(round_cost).sum::<usize>() + m.attachments.iter().filter(|a| a.is_image()).count() * 1600
}

fn system(job: &Job, pid: Pid, summary: &str) -> String {
    let mut s = String::from(
        "Você é um assistente dentro da Central IA, um aplicativo em que várias IAs dividem a mesma conversa. \
         Respostas anteriores podem ter sido escritas por outro modelo: continue o trabalho naturalmente, \
         sem comentar a troca. Responda no idioma da pessoa e use Markdown quando ajudar.",
    );
    let mut add = |title: &str, body: &str| {
        if !body.trim().is_empty() {
            s += &format!("\n\n## {title}\n{}", body.trim());
        }
    };
    add("Nome da pessoa", &job.settings.name);
    add("Preferências da pessoa", &job.settings.preferences);
    if let Some(p) = &job.project {
        add("Projeto", &format!("{}\n{}", p.name, p.description));
        if !p.repo.is_empty() {
            add("Repositório do projeto", &format!("https://github.com/{}", p.repo));
        }
        add("Instruções do projeto", &p.instructions);
        let files: String = p
            .files
            .iter()
            .filter(|f| !f.is_image())
            .map(|f| format!("<arquivo nome=\"{}\">\n{}\n</arquivo>\n", f.name, f.data))
            .collect();
        add("Arquivos do projeto", &files);
    }
    if job.settings.access != Access::Off {
        let folder = tools::project_folder(&job.data, job.project.as_ref());
        add("O computador", &tools::briefing(&folder, job.settings.access == Access::Full, job.github.as_ref(), job.repo(), &signature(pid, &model_for(pid, &job.chat, &job.settings, &job.models))));
    }
    add("Plugins", &plugins::briefing(&job.plugins(pid)));
    add("Resumo da parte anterior desta conversa", summary);
    s
}

/// Junta falas seguidas do mesmo lado, tira vazias e começa pela pessoa.
pub fn turns(messages: &[Message]) -> Vec<Turn> {
    let mut out: Vec<Turn> = Vec::new();
    for m in messages {
        let started = !out.is_empty();
        for r in m.rounds.iter().filter(|_| started) {
            // Do que já passou basta o essencial; se precisar, a IA olha de novo.
            let calls = r.calls.iter().map(|c| Call { output: tools::shorten(&c.output, 4_100), ..c.clone() }).collect();
            out.push(Turn { calls, ..Turn::new(Role::Assistant, r.text.clone()) });
        }
        let text = message_text(m);
        let images: Vec<_> = m.attachments.iter().filter(|a| a.is_image()).cloned().collect();
        if text.trim().is_empty() && images.is_empty() || out.is_empty() && m.role == Role::Assistant {
            continue;
        }
        match out.last_mut() {
            Some(l) if l.role == m.role && l.calls.is_empty() => {
                l.text += "\n\n";
                l.text += &text;
                l.images.extend(images);
            }
            _ => out.push(Turn { images, ..Turn::new(m.role, text) }),
        }
    }
    out
}

struct Runner<'a> {
    job: &'a Job,
    net: &'a Net,
    cancel: &'a AtomicBool,
    send: &'a dyn Fn(Event),
    summary: String,
    upto: u64,
    /// A pessoa liberou tudo, nos Ajustes ou durante esta resposta.
    full: bool,
    /// O que já foi feito nesta resposta. Se uma IA cair, a próxima continua daqui.
    work: Vec<Done>,
    /// O programa do Copilot esperando o resultado das ações que pediu.
    copilot: Option<copilot::Session>,
}

struct Done {
    round: Round,
    /// Resposta original e de qual modelo; só ele entende.
    raw: Option<(Pid, String, Value)>,
}

/// Rodadas de ações numa resposta só. Passou disso, a pessoa decide se segue.
const ROUNDS: usize = 150;

impl Runner<'_> {
    fn pending(&self) -> &[Message] {
        let m = &self.job.chat.messages;
        &m[m.iter().position(|m| m.id > self.upto).unwrap_or(m.len())..]
    }

    /// Resume a parte antiga até a conversa caber em `budget`.
    fn shrink(&mut self, pid: Pid, key: &str, model: &ModelInfo, budget: usize) -> Result<(), ApiError> {
        let fixed = tokens(&system(self.job, pid, &self.summary));
        let msgs = self.pending().to_vec();
        if fixed + msgs.iter().map(cost).sum::<usize>() <= budget {
            return Ok(());
        }
        // O fim da conversa fica inteiro, sempre a partir de uma fala da pessoa.
        let room = budget.saturating_sub(fixed) / 2;
        let (mut start, mut used) = (msgs.len(), 0);
        for (i, m) in msgs.iter().enumerate().rev() {
            used += cost(m);
            if used > room && start < msgs.len() {
                break;
            }
            if m.role == Role::User {
                start = i;
            }
        }
        if start == 0 || start >= msgs.len() {
            return Ok(());
        }
        (self.send)(Event::Summarizing);
        // Pedaços que cabem no próprio modelo que resume.
        let piece = (budget / 2).max(2_000) * 3;
        let mut chunk = String::new();
        let mut summary = self.summary.clone();
        let mut flush = |chunk: &mut String| -> Result<(), ApiError> {
            if chunk.is_empty() {
                return Ok(());
            }
            let ask = format!(
                "Resumo até aqui:\n{}\n\nContinuação da conversa:\n{chunk}\n\nEscreva o resumo atualizado.",
                if summary.is_empty() { "(nenhum)" } else { &summary }
            );
            let t = [Turn::new(Role::User, ask)];
            let mut out = String::new();
            let q = Request {
                pid,
                key,
                model,
                system: "Resuma a conversa para que outra IA continue o trabalho sem perder nada importante: \
                         objetivo, decisões, fatos, nomes, trechos de código e caminhos exatos, e o que falta fazer. \
                         Responda só com o resumo, no idioma da conversa.",
                turns: &t,
                tools: &[],
            };
            let r = providers::stream(self.net, &q, self.cancel, &mut |t| out.push_str(t))?;
            (self.send)(Event::Used { pid, tokens: r.tokens, limit: r.limit });
            if out.trim().is_empty() {
                return Err(ApiError::new(Kind::Other, "O resumo da conversa veio vazio."));
            }
            summary = out;
            chunk.clear();
            Ok(())
        };
        for m in &msgs[..start] {
            let who = if m.role == Role::User { "Pessoa" } else { "Assistente" };
            let mut line = format!("{who}: {}\n\n", message_text(m));
            for c in m.rounds.iter().rev().flat_map(|r| r.calls.iter().rev()) {
                line.insert_str(0, &format!("[Ação: {}]\n{}\n\n", tools::describe(c), tools::shorten(&c.output, 1_500)));
            }
            while chunk.len() + line.len() > piece {
                let mut cut = piece.saturating_sub(chunk.len());
                while !line.is_char_boundary(cut) {
                    cut -= 1;
                }
                chunk.push_str(&line[..cut]);
                line.drain(..cut);
                flush(&mut chunk)?;
            }
            chunk.push_str(&line);
        }
        flush(&mut chunk)?;
        self.summary = summary;
        self.upto = msgs[start - 1].id;
        (self.send)(Event::Summary { text: self.summary.clone(), upto: self.upto });
        Ok(())
    }

    /// Conversa mais o que já foi feito agora, com o raciocínio original se ele ainda serve inteiro.
    fn all_turns(&self, pid: Pid, model: &ModelInfo) -> Vec<Turn> {
        let mut t = turns(self.pending());
        let same = self.work.iter().all(|d| d.raw.as_ref().is_some_and(|r| r.0 == pid && r.1 == model.id));
        for d in &self.work {
            let raw = d.raw.as_ref().filter(|_| same).map(|r| r.2.clone());
            t.push(Turn { calls: d.round.calls.clone(), raw, ..Turn::new(Role::Assistant, d.round.text.clone()) });
        }
        t
    }

    /// Tira as saídas mais antigas desta resposta até ela caber.
    fn trim(&mut self, room: usize) {
        let mut total: usize = self.work.iter().map(|d| round_cost(&d.round)).sum();
        if total <= room {
            return;
        }
        // Mudou o passado: o raciocínio assinado deixa de valer.
        self.work.iter_mut().for_each(|d| d.raw = None);
        let last = self.work.len() - 1;
        for (n, d) in self.work.iter_mut().enumerate() {
            for c in &mut d.round.calls {
                if total <= room * 2 / 3 {
                    return;
                }
                let before = tokens(&c.output);
                c.output = tools::shorten(&c.output, if n == last { 6_000 } else { 200 });
                total -= before - tokens(&c.output).min(before);
            }
        }
    }

    fn ask(&mut self, pid: Pid, model: &ModelInfo) -> Result<(String, Reply), ApiError> {
        let key = &self.job.keys[&pid];
        let mut budget = model.context * 7 / 10;
        let mut tools = if self.job.settings.access == Access::Off { vec![] } else { tools::all() };
        if !self.job.plugins(pid).is_empty() {
            tools.push(plugins::tool());
        }
        // O Copilot continua de onde parou: ele guarda a própria conversa enquanto age.
        if pid == Pid::Copilot
            && let Some(mut s) = self.copilot.take()
            && let Some(d) = self.work.last()
        {
            let mut said = String::new();
            let r = s.answer(&d.round.calls, self.cancel, &mut |t| {
                said.push_str(t);
                (self.send)(Event::Text(t.into()));
            })?;
            (self.send)(Event::Used { pid, tokens: r.tokens, limit: r.limit });
            self.copilot = Some(s);
            return Ok((said, r));
        }
        for attempt in 0.. {
            let mut said = String::new();
            let done = self.shrink(pid, key, model, budget).and_then(|()| {
                let sys = system(self.job, pid, &self.summary);
                let used = tokens(&sys) + self.pending().iter().map(cost).sum::<usize>();
                self.trim(budget.saturating_sub(used).max(budget / 4));
                let t = self.all_turns(pid, model);
                let q = Request { pid, key, model, system: &sys, turns: &t, tools: &tools };
                let mut on_text = |t: &str| {
                    said.push_str(t);
                    (self.send)(Event::Text(t.into()));
                };
                if pid == Pid::Copilot {
                    let (r, s) = copilot::ask(self.net, &q, self.cancel, &mut on_text)?;
                    self.copilot = Some(s);
                    return Ok(r);
                }
                providers::stream(self.net, &q, self.cancel, &mut on_text)
            });
            match done {
                Err(e) if e.kind == Kind::Context && attempt < 2 => {
                    budget /= 2;
                    self.work.iter_mut().for_each(|d| d.raw = None);
                }
                other => {
                    return other.map(|r| {
                        (self.send)(Event::Used { pid, tokens: r.tokens, limit: r.limit });
                        (said, r)
                    });
                }
            }
        }
        unreachable!()
    }

    fn allowed(&mut self, call: usize) -> bool {
        if self.full {
            return true;
        }
        let (reply, wait) = channel();
        (self.send)(Event::Ask { call, reply });
        loop {
            match wait.recv_timeout(Duration::from_millis(100)) {
                Ok(a) => {
                    self.full = a == Answer::Always;
                    return a != Answer::No;
                }
                Err(RecvTimeoutError::Timeout) if !self.cancel.load(Ordering::Relaxed) => {}
                Err(_) => return false,
            }
        }
    }

    fn answer(&mut self, pid: Pid, model: &ModelInfo) -> Result<String, ApiError> {
        let desk = self.job.desk(self.net, self.cancel, self.job.plugins(pid));
        loop {
            let (text, reply) = self.ask(pid, model)?;
            if reply.calls.is_empty() {
                return Ok(reply.note);
            }
            let raw = reply.raw.map(|r| (pid, model.id.clone(), r));
            let round = Round { text, calls: reply.calls };
            (self.send)(Event::Round(round.clone()));
            let mut calls = round.calls;
            for (n, c) in calls.iter_mut().enumerate() {
                let (output, ok) = if c.args.get("invalido").is_some() {
                    ("Os campos chegaram incompletos. Mande a ação de novo.".into(), false)
                } else if c.name == "usar_habilidade" || self.allowed(n) {
                    desk.run(c)
                } else {
                    ("A pessoa não autorizou esta ação.".into(), false)
                };
                if self.cancel.load(Ordering::Relaxed) {
                    return Err(ApiError::new(Kind::Stopped, ""));
                }
                (self.send)(Event::Result { call: n, output: output.clone(), ok });
                (c.output, c.ok) = (output, Some(ok));
            }
            self.work.push(Done { round: Round { text: round.text, calls }, raw });
            if self.work.len() >= ROUNDS {
                return Ok(format!("Parei depois de {ROUNDS} passos. Escreva “continue” para seguir."));
            }
        }
    }
}

pub fn run(job: &Job, net: &Net, cool: &Cooldowns, cancel: &AtomicBool, send: &dyn Fn(Event)) {
    if job.settings.access != Access::Off && !job.repo().is_empty() {
        let folder = tools::project_folder(&job.data, job.project.as_ref());
        if !folder.is_dir() {
            send(Event::Fetching(job.repo().into()));
            // Sem a cópia a conversa segue: a IA é avisada e tenta de novo.
            let _ = job.desk(net, cancel, vec![]).fetch_repo(&folder);
            if cancel.load(Ordering::Relaxed) {
                return;
            }
        }
    }
    let list = candidates(job, cool);
    let mut failures: Vec<(Pid, ApiError)> = Vec::new();
    let mut runner = Runner {
        job,
        net,
        cancel,
        send,
        summary: job.chat.summary.clone(),
        upto: job.chat.summary_upto,
        full: job.settings.access == Access::Full,
        work: vec![],
        copilot: None,
    };
    // A escolhida está de castigo desde antes: contar por que não foi ela.
    let mut why = job
        .chat
        .provider
        .filter(|p| !list.contains(p))
        .and_then(|p| Some(format!("{} {}.", p.short(), cool.get(p)?.1.reason())))
        .unwrap_or_default();
    // Trabalho pela metade não se joga fora por um limite de um minuto: espera e tenta de novo.
    for attempt in 0.. {
        for pid in list.iter().copied() {
            let model = model_for(pid, &job.chat, &job.settings, &job.models);
            let notice = if why.is_empty() { String::new() } else { format!("{why} {} continuou a conversa.", pid.short()) };
            send(Event::Start { pid, model: model.name.clone(), notice });
            match runner.answer(pid, &model) {
                Ok(note) => {
                    cool.clear(pid);
                    return send(Event::Done { note });
                }
                Err(e) if e.kind == Kind::Stopped => return,
                Err(e) => {
                    cool.punish(pid, &e);
                    if !why.is_empty() {
                        why.push(' ');
                    }
                    why += &format!("{} {}.", pid.short(), e.kind.reason());
                    failures.push((pid, e));
                }
            }
        }
        let pause = failures.iter().filter(|f| matches!(f.1.kind, Kind::Limit | Kind::Offline)).map(|f| f.1.retry.unwrap_or(30)).min();
        let Some(secs) = pause.filter(|s| *s <= 90 && attempt < 3 && !runner.work.is_empty()) else { break };
        let until = Instant::now() + Duration::from_secs(secs.max(1));
        while Instant::now() < until {
            if cancel.load(Ordering::Relaxed) {
                return;
            }
            std::thread::sleep(Duration::from_millis(100));
        }
        why.clear();
        failures.clear();
    }
    send(Event::Failed(failures));
}
