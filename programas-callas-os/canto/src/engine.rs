//! Escolhe a IA, passa para a próxima quando uma falha e mantém a conversa
//! dentro do tamanho que cada modelo aguenta.

use crate::{
    providers::{self, ApiError, Kind, ModelInfo, Net, Pid, Request, Turn},
    store::{Chat, Message, Project, Role, Settings},
};
use std::{
    collections::{BTreeMap, HashMap},
    sync::{Mutex, atomic::AtomicBool},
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
}

#[derive(Debug, Clone)]
pub enum Event {
    /// Uma IA começou. O que veio antes, se veio, é descartado.
    Start { pid: Pid, model: String, notice: String },
    Text(String),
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

fn cost(m: &Message) -> usize {
    tokens(&message_text(m)) + m.attachments.iter().filter(|a| a.is_image()).count() * 1600
}

fn system(job: &Job, summary: &str) -> String {
    let mut s = String::from(
        "Você é um assistente dentro do Canto, um aplicativo em que várias IAs dividem a mesma conversa. \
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
        add("Instruções do projeto", &p.instructions);
        let files: String = p
            .files
            .iter()
            .filter(|f| !f.is_image())
            .map(|f| format!("<arquivo nome=\"{}\">\n{}\n</arquivo>\n", f.name, f.data))
            .collect();
        add("Arquivos do projeto", &files);
    }
    add("Resumo da parte anterior desta conversa", summary);
    s
}

/// Junta falas seguidas do mesmo lado, tira vazias e começa pela pessoa.
pub fn turns(messages: &[Message]) -> Vec<Turn> {
    let mut out: Vec<Turn> = Vec::new();
    for m in messages {
        let text = message_text(m);
        let images: Vec<_> = m.attachments.iter().filter(|a| a.is_image()).cloned().collect();
        if text.trim().is_empty() && images.is_empty() || out.is_empty() && m.role == Role::Assistant {
            continue;
        }
        match out.last_mut() {
            Some(l) if l.role == m.role => {
                l.text += "\n\n";
                l.text += &text;
                l.images.extend(images);
            }
            _ => out.push(Turn { role: m.role, text, images }),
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
}

impl Runner<'_> {
    fn pending(&self) -> &[Message] {
        let m = &self.job.chat.messages;
        &m[m.iter().position(|m| m.id > self.upto).unwrap_or(m.len())..]
    }

    /// Resume a parte antiga até a conversa caber em `budget`.
    fn shrink(&mut self, pid: Pid, key: &str, model: &ModelInfo, budget: usize) -> Result<(), ApiError> {
        let fixed = tokens(&system(self.job, &self.summary));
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
            let t = [Turn { role: Role::User, text: ask, images: vec![] }];
            let mut out = String::new();
            let q = Request {
                pid,
                key,
                model,
                system: "Resuma a conversa para que outra IA continue o trabalho sem perder nada importante: \
                         objetivo, decisões, fatos, nomes, trechos de código e caminhos exatos, e o que falta fazer. \
                         Responda só com o resumo, no idioma da conversa.",
                turns: &t,
            };
            providers::stream(self.net, &q, self.cancel, &mut |t| out.push_str(t))?;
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

    fn answer(&mut self, pid: Pid, model: &ModelInfo) -> Result<String, ApiError> {
        let key = &self.job.keys[&pid];
        let mut budget = model.context * 7 / 10;
        for attempt in 0.. {
            let done = self.shrink(pid, key, model, budget).and_then(|()| {
                let sys = system(self.job, &self.summary);
                let t = turns(self.pending());
                let q = Request { pid, key, model, system: &sys, turns: &t };
                providers::stream(self.net, &q, self.cancel, &mut |t| (self.send)(Event::Text(t.into())))
            });
            match done {
                Err(e) if e.kind == Kind::Context && attempt < 2 => budget /= 2,
                other => return other,
            }
        }
        unreachable!()
    }
}

pub fn run(job: &Job, net: &Net, cool: &Cooldowns, cancel: &AtomicBool, send: &dyn Fn(Event)) {
    let list = candidates(job, cool);
    let mut failures: Vec<(Pid, ApiError)> = Vec::new();
    let mut runner =
        Runner { job, net, cancel, send, summary: job.chat.summary.clone(), upto: job.chat.summary_upto };
    // A escolhida está de castigo desde antes: contar por que não foi ela.
    let mut why = job
        .chat
        .provider
        .filter(|p| !list.contains(p))
        .and_then(|p| Some(format!("{} {}.", p.short(), cool.get(p)?.1.reason())))
        .unwrap_or_default();
    for pid in list {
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
    send(Event::Failed(failures));
}
