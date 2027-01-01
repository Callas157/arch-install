//! O GitHub Copilot não aceita chave de API como as outras IAs. O caminho permitido é o
//! programa oficial dele, que fica rodando escondido e conversa por JSON-RPC, como no SDK
//! do Copilot. A conta entra pelo navegador e as ações continuam sendo as deste aplicativo.

use crate::{
    providers::{ApiError, Kind, Limit, ModelInfo, Net, Pid, Reply, Request, Turn, moment},
    store::{Attachment, Call, Role, new_id},
    voice,
};
use serde_json::{Value, json};
use std::{
    collections::VecDeque,
    fs,
    io::{BufRead, BufReader, Read, Write},
    path::{Path, PathBuf},
    process::{Child, ChildStdin, Command, Stdio},
    sync::{
        Mutex,
        atomic::{AtomicBool, AtomicU32, Ordering},
        mpsc::{Receiver, RecvTimeoutError, channel},
    },
    time::{Duration, Instant},
};

/// Versão conferida. Para trocar: novo `sha256` e o teste com o programa de verdade (AGENTS.md).
const VERSION: &str = "1.0.129";
pub const SHA256: &str = "5ba0ebcdd6c60e35137f17396b1dd7eaf9d1c00cd86e0b9b98295c2e1ddf903a";
pub const MEGABYTES: u32 = 190;
/// Valor do andamento quando o download acabou e falta confirmar no navegador.
pub const BROWSER: u32 = 101;
/// Tempo sem nenhuma notícia do programa até desistir.
const SILENCE: Duration = Duration::from_secs(600);

fn program(dir: &Path) -> PathBuf {
    dir.join(format!("copilot-{VERSION}"))
}

fn broken(e: impl std::fmt::Display) -> ApiError {
    ApiError::new(Kind::Other, format!("Não consegui usar o programa do Copilot: {e}"))
}

fn offline() -> ApiError {
    ApiError::new(Kind::Offline, "O programa do Copilot parou de responder.")
}

/// Baixa o programa oficial uma vez só e confere antes de usar.
fn install(net: &Net, percent: &AtomicU32, cancel: &AtomicBool) -> Result<(), ApiError> {
    static ONE: Mutex<()> = Mutex::new(());
    let _one = ONE.lock().unwrap_or_else(|e| e.into_inner());
    let (dir, path) = (&net.copilot, program(&net.copilot));
    if path.is_file() {
        return Ok(());
    }
    let new = dir.join("baixando");
    let _ = fs::remove_dir_all(&new);
    fs::create_dir_all(&new).map_err(broken)?;
    let done = (|| {
        let pack = new.join("copilot.tgz");
        let url = format!("{}/copilot-linux-x64-{VERSION}.tgz", net.copilot_files);
        voice::fetch(&url, &pack, MEGABYTES, &net.copilot_sha256, percent, cancel).map_err(|e| {
            let kind = if cancel.load(Ordering::Relaxed) { Kind::Stopped } else { Kind::Offline };
            ApiError::new(kind, format!("Programa do Copilot: {e}"))
        })?;
        let tar = Command::new("tar").args(["-xzf", "copilot.tgz", "--no-same-owner", "package/copilot", "package/LICENSE.md"]).current_dir(&new).output().map_err(broken)?;
        if !tar.status.success() {
            return Err(broken(String::from_utf8_lossy(&tar.stderr).trim()));
        }
        // As versões anteriores saem só depois de a nova estar inteira.
        for e in fs::read_dir(dir).map_err(broken)?.flatten() {
            if e.file_name().to_string_lossy().starts_with("copilot-") {
                let _ = fs::remove_file(e.path());
            }
        }
        fs::rename(new.join("package/LICENSE.md"), dir.join("LICENSE.md")).map_err(broken)?;
        fs::rename(new.join("package/copilot"), &path).map_err(broken)
    })();
    let _ = fs::remove_dir_all(&new);
    done
}

/// O programa com tudo dele dentro da pasta do aplicativo, longe de um Copilot já instalado.
fn command(dir: &Path) -> Result<Command, ApiError> {
    let (home, work) = (dir.join("conta"), dir.join("trabalho"));
    for d in [&home, &work] {
        fs::create_dir_all(d).map_err(broken)?;
    }
    // Sem isto ele pede o cofre de senhas do sistema, que pode abrir uma janela de senha a cada uso.
    let settings = home.join("settings.json");
    if !settings.is_file() {
        fs::write(settings, "{\"storeTokenPlaintext\": true}").map_err(broken)?;
    }
    let mut c = Command::new(program(dir));
    c.current_dir(work).env("COPILOT_HOME", home).env("COPILOT_CACHE_HOME", dir.join("cache")).env("COPILOT_AUTO_UPDATE", "false");
    // Uma chave solta no sistema não pode passar na frente da conta que a pessoa escolheu.
    for k in ["COPILOT_GITHUB_TOKEN", "GH_TOKEN", "GITHUB_TOKEN", "COPILOT_GH_HOST", "GH_HOST", "COPILOT_MODEL"] {
        c.env_remove(k);
    }
    Ok(c)
}

/// As senhas que o programa guardou, para nunca aparecerem na conversa.
pub fn secrets(dir: &Path) -> Vec<String> {
    let text = fs::read_to_string(dir.join("conta/config.json")).unwrap_or_default();
    text.split(|c: char| !c.is_ascii_alphanumeric() && c != '_')
        .filter(|w| w.len() > 20 && (w.starts_with("github_pat_") || w.starts_with("gh") && w[2..].starts_with(['o', 'u', 'p', 'r', 's'])))
        .map(str::to_string)
        .collect()
}

/// Sai da conta e apaga o programa e tudo que ele guardou.
pub fn forget(dir: &Path) {
    let _ = fs::remove_dir_all(dir);
}

/// Abre o navegador para a pessoa confirmar e devolve o nome da conta e os modelos dela.
pub fn login(net: &Net, percent: &AtomicU32, cancel: &AtomicBool) -> Result<(String, Vec<ModelInfo>), ApiError> {
    install(net, percent, cancel)?;
    percent.store(BROWSER, Ordering::Relaxed);
    let _ = fs::remove_dir_all(net.copilot.join("conta"));
    let log = net.copilot.join("entrada.txt");
    let out = fs::File::create(&log).map_err(broken)?;
    let mut child = command(&net.copilot)?
        .args(["login", "--web-flow"])
        .stdin(Stdio::null())
        .stdout(out.try_clone().map_err(broken)?)
        .stderr(out)
        .spawn()
        .map_err(broken)?;
    let start = Instant::now();
    let done = loop {
        if let Some(s) = child.try_wait().map_err(broken)? {
            break s.success();
        }
        if cancel.load(Ordering::Relaxed) || start.elapsed() > SILENCE {
            let _ = child.kill();
            let _ = child.wait();
            let _ = fs::remove_file(&log);
            return Err(if cancel.load(Ordering::Relaxed) {
                ApiError::new(Kind::Stopped, "")
            } else {
                ApiError::new(Kind::Auth, "Ninguém confirmou no navegador. Clique em entrar de novo.")
            });
        }
        std::thread::sleep(Duration::from_millis(100));
    };
    let said = fs::read_to_string(&log).unwrap_or_default();
    let _ = fs::remove_file(&log);
    if !done {
        let why = said.lines().rev().find(|l| !l.trim().is_empty()).unwrap_or("O navegador não confirmou a entrada.");
        return Err(ApiError::new(Kind::Auth, why.trim().chars().take(300).collect::<String>()));
    }
    let mut s = Session::open(net, cancel)?;
    let who = s.call("auth.getStatus", json!({}), cancel)?["login"].as_str().unwrap_or("GitHub").to_string();
    Ok((who, s.models(cancel)?))
}

/// Os modelos do plano da conta. Também é o teste de que a entrada vale.
pub fn list_models(net: &Net) -> Result<Vec<ModelInfo>, ApiError> {
    let cancel = AtomicBool::new(false);
    Session::open(net, &cancel)?.models(&cancel)
}

/// Uma conversa com o programa. Ao sair de uso, ele fecha e o que gravou dela é apagado.
pub struct Session {
    child: Child,
    input: ChildStdin,
    from: Receiver<Value>,
    queue: VecDeque<Value>,
    last: u64,
    id: String,
    folder: PathBuf,
    /// O pedido de ação que espera resultado.
    asked: String,
}

impl Drop for Session {
    fn drop(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
        let _ = fs::remove_dir_all(&self.folder);
    }
}

fn read_frames(out: impl Read, mut each: impl FnMut(Value) -> bool) {
    let mut r = BufReader::new(out);
    loop {
        let mut len = 0;
        loop {
            let mut h = String::new();
            if !matches!(r.read_line(&mut h), Ok(1..)) {
                return;
            }
            if h.trim().is_empty() {
                break;
            }
            if let Some((k, v)) = h.split_once(':')
                && k.eq_ignore_ascii_case("content-length")
            {
                len = v.trim().parse().unwrap_or(0);
            }
        }
        // Um tamanho absurdo não pode reservar memória à toa.
        let mut body = Vec::new();
        if len > 256 << 20 || !matches!(r.by_ref().take(len).read_to_end(&mut body), Ok(n) if n as u64 == len) {
            return;
        }
        if let Ok(v) = serde_json::from_slice(&body)
            && !each(v)
        {
            return;
        }
    }
}

/// Traduz o erro do programa. `kind` é a categoria dele, que nem sempre vem.
fn failure(kind: &str, message: &str) -> ApiError {
    let low = message.to_lowercase();
    let has = |w: &[&str]| w.iter().any(|w| low.contains(w));
    let (k, retry) = match kind {
        "authentication" | "authorization" => (Kind::Auth, None),
        "quota" | "session_limits" => (Kind::Limit, Some(3600)),
        "rate_limit" => (Kind::Limit, None),
        "context_limit" => (Kind::Context, None),
        "capacity" => (Kind::Offline, None),
        _ if has(&["not authenticated", "no_account", "401", "unauthorized", "not licensed", "no access to copilot"]) => (Kind::Auth, None),
        _ if has(&["model"]) && has(&["not available", "not found", "not supported"]) => (Kind::Model, None),
        _ if has(&["fetch", "network", "connect", "timed out", "timeout", "dns"]) => (Kind::Offline, None),
        _ => (Kind::Other, None),
    };
    ApiError { kind: k, message: message.chars().take(400).collect(), retry }
}

/// A cota do mês, das que têm fim.
fn quota(v: &Value) -> Option<Limit> {
    let all = v.as_object()?.values().filter(|q| q["isUnlimitedEntitlement"] != true);
    let one = |q: &Value| {
        let left = q["remainingPercentage"].as_f64()? as f32;
        let day = q["resetDate"].as_str()?;
        let reset = if day.contains('T') { moment(day) } else { moment(&format!("{day}T00:00:00Z")) };
        Some(Limit { used: (1.0 - left / 100.0).clamp(0.0, 1.0), reset: reset? })
    };
    all.filter_map(one).max_by(|a, b| a.used.total_cmp(&b.used))
}

impl Session {
    fn open(net: &Net, cancel: &AtomicBool) -> Result<Self, ApiError> {
        install(net, &AtomicU32::new(0), cancel)?;
        let mut child = command(&net.copilot)?
            .args(["--headless", "--stdio", "--no-auto-update", "--log-level", "none"])
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .spawn()
            .map_err(broken)?;
        let (input, out) = (child.stdin.take().unwrap(), child.stdout.take().unwrap());
        let (tx, from) = channel();
        std::thread::spawn(move || read_frames(out, |v| tx.send(v).is_ok()));
        let id = new_id();
        let folder = net.copilot.join("conta/session-state").join(&id);
        let mut s = Self { child, input, from, queue: VecDeque::new(), last: 0, id, folder, asked: String::new() };
        s.call("connect", json!({}), cancel)?;
        Ok(s)
    }

    fn receive(&mut self, cancel: &AtomicBool) -> Result<Value, ApiError> {
        let start = Instant::now();
        loop {
            if cancel.load(Ordering::Relaxed) {
                return Err(ApiError::new(Kind::Stopped, ""));
            }
            match self.from.recv_timeout(Duration::from_millis(100)) {
                Ok(v) => return Ok(v),
                Err(RecvTimeoutError::Timeout) if start.elapsed() < SILENCE => {}
                Err(_) => return Err(offline()),
            }
        }
    }

    fn write(&mut self, method: &str, params: Value) -> Result<u64, ApiError> {
        self.last += 1;
        let body = json!({"jsonrpc": "2.0", "id": self.last, "method": method, "params": params}).to_string();
        write!(self.input, "Content-Length: {}\r\n\r\n{body}", body.len()).and_then(|()| self.input.flush()).map_err(|_| offline())?;
        Ok(self.last)
    }

    /// Faz um pedido e espera a resposta. O que chegar no meio fica na fila.
    fn call(&mut self, method: &str, params: Value, cancel: &AtomicBool) -> Result<Value, ApiError> {
        let id = self.write(method, params)?;
        loop {
            let mut v = self.receive(cancel)?;
            if v["id"] == id && v.get("method").is_none() {
                if let Some(e) = v.get("error") {
                    let m = e["message"].as_str().unwrap_or("erro sem explicação");
                    return Err(failure("", m.split_once("failed with message: ").map_or(m, |x| x.1)));
                }
                return Ok(v["result"].take());
            }
            self.queue.push_back(v);
        }
    }

    fn models(&mut self, cancel: &AtomicBool) -> Result<Vec<ModelInfo>, ApiError> {
        let v = self.call("models.list", json!({}), cancel)?;
        let auto = Pid::Copilot.default_model();
        // No plano grátis só existe a escolha automática.
        let mut all = vec![ModelInfo { name: "Copilot automático".into(), ..ModelInfo::guess(Pid::Copilot, auto) }];
        for m in v["models"].as_array().into_iter().flatten() {
            let Some(id) = m["id"].as_str().filter(|id| *id != auto && m["policy"]["state"] != "disabled") else { continue };
            let mut info = ModelInfo::guess(Pid::Copilot, id);
            if let Some(n) = m["name"].as_str() {
                info.name = n.into();
            }
            let l = &m["capabilities"]["limits"];
            if let Some(n) = l["max_prompt_tokens"].as_u64().or(l["max_context_window_tokens"].as_u64()).filter(|n| *n > 0) {
                info.context = n as usize;
            }
            all.push(info);
        }
        Ok(all)
    }

    /// Lê até a IA terminar ou pedir uma ação.
    fn read(&mut self, cancel: &AtomicBool, on_text: &mut dyn FnMut(&str)) -> Result<Reply, ApiError> {
        let mut r = Reply { note: String::new(), calls: vec![], raw: None, tokens: 0, limit: None };
        let (mut wrote, mut streamed) = (false, false);
        loop {
            let v = match self.queue.pop_front() {
                Some(v) => v,
                None => self.receive(cancel)?,
            };
            if v["method"] != "session.event" || v["params"]["sessionId"] != *self.id {
                continue;
            }
            let (e, d) = (&v["params"]["event"], &v["params"]["event"]["data"]);
            match e["type"].as_str().unwrap_or("") {
                "assistant.message_delta" => {
                    if let Some(t) = d["deltaContent"].as_str().filter(|t| !t.is_empty()) {
                        (wrote, streamed) = (true, true);
                        on_text(t);
                    }
                }
                "assistant.usage" => {
                    r.tokens += d["inputTokens"].as_u64().unwrap_or(0) + d["outputTokens"].as_u64().unwrap_or(0);
                    r.limit = quota(&d["quotaSnapshots"]).or(r.limit);
                }
                "assistant.message" => {
                    if let Some(t) = d["content"].as_str().filter(|t| !t.is_empty() && !streamed) {
                        wrote = true;
                        on_text(t);
                    }
                    streamed = false;
                }
                // Uma de cada vez, e só as que ele aceitou: pedido malfeito ele mesmo devolve para a IA corrigir.
                "external_tool.requested" => {
                    let text = |k: &str| d[k].as_str().unwrap_or("").to_string();
                    let args = if d["arguments"].is_object() { d["arguments"].clone() } else { json!({"invalido": d["arguments"].to_string()}) };
                    self.asked = text("requestId");
                    r.calls = vec![Call { id: text("toolCallId"), name: text("toolName"), args, output: String::new(), ok: None }];
                    return Ok(r);
                }
                "session.error" => return Err(failure(d["errorType"].as_str().unwrap_or(""), d["message"].as_str().unwrap_or("erro sem explicação"))),
                "session.idle" if wrote => return Ok(r),
                "session.idle" => return Err(ApiError::new(Kind::Other, "A resposta veio vazia.")),
                _ => {}
            }
        }
    }

    /// Entrega o resultado da ação e segue na mesma conversa, sem mandar tudo de novo.
    pub fn answer(&mut self, calls: &[Call], cancel: &AtomicBool, on_text: &mut dyn FnMut(&str)) -> Result<Reply, ApiError> {
        for c in calls {
            let kind = if c.ok == Some(true) { "success" } else { "failure" };
            self.call(
                "session.tools.handlePendingToolCall",
                json!({"sessionId": self.id, "requestId": self.asked, "result": {"textResultForLlm": c.output, "resultType": kind}}),
                cancel,
            )?;
        }
        self.read(cancel, on_text)
    }
}

/// A conversa inteira num texto só: o programa começa vazio e recebe uma mensagem da pessoa.
fn prompt(turns: &[Turn]) -> (String, Vec<&Attachment>) {
    let images = turns.iter().flat_map(|t| &t.images).collect();
    let Some((last, before)) = turns.split_last() else { return (String::new(), images) };
    let (before, ask) = if last.role == Role::User { (before, last.text.as_str()) } else { (turns, "Continue o trabalho de onde parou.") };
    if before.is_empty() {
        return (ask.into(), images);
    }
    let mut s = String::from("<conversa_ate_aqui>\n");
    for t in before {
        if !t.text.trim().is_empty() {
            s += &format!("{}: {}\n\n", if t.role == Role::User { "Pessoa" } else { "Assistente" }, t.text);
        }
        for c in &t.calls {
            s += &format!("[Ação {} {}]\n{}\n\n", c.name, c.args, c.output);
        }
    }
    (s + "</conversa_ate_aqui>\n\n" + ask, images)
}

/// Começa uma conversa com tudo que já foi dito. A sessão serve para entregar as ações pedidas.
pub fn ask(net: &Net, q: &Request, cancel: &AtomicBool, on_text: &mut dyn FnMut(&str)) -> Result<(Reply, Session), ApiError> {
    let mut s = Session::open(net, cancel)?;
    let tools: Vec<Value> = q
        .tools
        .iter()
        // Quem pergunta se pode é este aplicativo, e por isso o programa não pergunta também.
        .map(|t| json!({"name": t.name, "description": t.about, "parameters": t.schema, "skipPermission": true, "hasHandler": true}))
        .collect();
    let create = json!({
        "sessionId": s.id,
        "clientName": "central-ia",
        "model": q.model.id,
        "streaming": true,
        "systemMessage": {"mode": "replace", "content": q.system},
        // Só as ações daqui: as dele passariam por cima da permissão da pessoa.
        "tools": {"definitions": tools, "availableTools": ["custom:*"], "largeOutput": {"enabled": false}},
        "instructions": {"skipCustomInstructions": true},
        "github": {"telemetryEnabled": false},
    });
    s.call("session.create", create, cancel)?;
    let (text, images) = prompt(q.turns);
    let images: Vec<Value> = images.iter().map(|a| json!({"type": "blob", "data": a.data, "mimeType": a.mime, "displayName": a.name})).collect();
    s.call("session.send", json!({"sessionId": s.id, "prompt": text, "attachments": images}), cancel)?;
    let r = s.read(cancel, on_text)?;
    Ok((r, s))
}
