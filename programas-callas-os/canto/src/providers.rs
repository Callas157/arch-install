//! Conversa com as APIs e traduz os erros delas para o mesmo idioma. O Copilot fica em `copilot`.

use crate::{
    copilot,
    store::{Attachment, Call, GitHub, Role, now},
    tools::{Tool, shorten},
};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::{
    io::{BufRead, BufReader},
    path::PathBuf,
    sync::atomic::{AtomicBool, Ordering},
    time::Duration,
};

#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Hash, Debug, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Pid {
    Claude,
    Openai,
    Gemini,
    Grok,
    Copilot,
}

impl Pid {
    pub const ALL: [Pid; 5] = [Pid::Claude, Pid::Openai, Pid::Gemini, Pid::Grok, Pid::Copilot];

    pub fn name(self) -> &'static str {
        match self {
            Pid::Claude => "Claude",
            Pid::Openai => "ChatGPT / Codex",
            Pid::Gemini => "Gemini",
            Pid::Grok => "Grok",
            Pid::Copilot => "GitHub Copilot",
        }
    }
    pub fn short(self) -> &'static str {
        match self {
            Pid::Openai => "ChatGPT",
            Pid::Copilot => "Copilot",
            _ => self.name(),
        }
    }
    pub fn key_url(self) -> &'static str {
        match self {
            Pid::Claude => "https://platform.claude.com/settings/keys",
            Pid::Openai => "https://platform.openai.com/api-keys",
            Pid::Gemini => "https://aistudio.google.com/apikey",
            Pid::Grok => "https://console.x.ai",
            // Não tem chave: é onde a conta liga o Copilot.
            Pid::Copilot => "https://github.com/settings/copilot",
        }
    }
    pub fn billing_url(self) -> &'static str {
        match self {
            Pid::Claude => "https://platform.claude.com/settings/billing",
            Pid::Openai => "https://platform.openai.com/settings/organization/billing/overview",
            Pid::Gemini => "https://aistudio.google.com/usage",
            Pid::Grok => "https://console.x.ai",
            Pid::Copilot => "https://github.com/settings/copilot",
        }
    }
    pub fn default_model(self) -> &'static str {
        match self {
            Pid::Claude => "claude-opus-5-6",
            Pid::Openai => "gpt-6.2-sol",
            Pid::Gemini => "gemini-3.8-flash",
            Pid::Grok => "grok-4.7",
            Pid::Copilot => "auto",
        }
    }
    fn context(self) -> usize {
        match self {
            Pid::Claude | Pid::Openai => 200_000,
            Pid::Gemini => 900_000,
            Pid::Grok | Pid::Copilot => 128_000,
        }
    }
}

#[derive(Clone, PartialEq, Debug, Serialize, Deserialize)]
pub struct ModelInfo {
    pub id: String,
    pub name: String,
    pub context: usize,
    pub max_out: usize,
}

impl ModelInfo {
    pub fn guess(p: Pid, id: &str) -> Self {
        Self { id: id.into(), name: id.into(), context: p.context(), max_out: 32_000 }
    }
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Kind {
    Limit,
    Credit,
    Auth,
    Context,
    Model,
    Offline,
    Other,
    /// A pessoa mandou parar.
    Stopped,
}

impl Kind {
    pub fn reason(self) -> &'static str {
        match self {
            Kind::Limit => "atingiu o limite de uso",
            Kind::Credit => "está sem crédito",
            Kind::Auth => "recusou a chave ou a conta",
            Kind::Context => "não comporta uma conversa deste tamanho",
            Kind::Model => "não encontrou o modelo escolhido",
            Kind::Offline => "está fora do ar ou sem conexão",
            Kind::Other => "devolveu um erro",
            Kind::Stopped => "foi interrompido",
        }
    }
}

#[derive(Clone, Debug)]
pub struct ApiError {
    pub kind: Kind,
    pub message: String,
    pub retry: Option<u64>,
}

impl ApiError {
    pub fn new(kind: Kind, message: impl Into<String>) -> Self {
        Self { kind, message: message.into(), retry: None }
    }
}

/// Endereços das APIs. Só os testes trocam.
#[derive(Clone)]
pub struct Net {
    pub claude: String,
    pub openai: String,
    pub gemini: String,
    pub grok: String,
    pub github_api: String,
    pub github_raw: String,
    pub github_files: String,
    /// De onde o git baixa os repositórios.
    pub github_git: String,
    /// De onde vem o modelo do ditado.
    pub voice: String,
    /// Pasta do programa do Copilot, de onde ele vem e o que o arquivo tem de ser.
    pub copilot: PathBuf,
    pub copilot_files: String,
    pub copilot_sha256: String,
    pub agent: ureq::Agent,
}

impl Default for Net {
    fn default() -> Self {
        let agent = ureq::Agent::config_builder()
            .http_status_as_error(false)
            // As chaves vão em cabeçalho: nunca seguir redirecionamento com elas.
            .max_redirects(0)
            .user_agent("canto")
            .timeout_connect(Some(Duration::from_secs(20)))
            .timeout_recv_response(Some(Duration::from_secs(600)))
            .timeout_per_read(Some(Duration::from_secs(600)))
            .build()
            .into();
        Self {
            claude: "https://api.anthropic.com".into(),
            openai: "https://api.openai.com".into(),
            gemini: "https://generativelanguage.googleapis.com/v1beta/openai".into(),
            grok: "https://api.x.ai/v1".into(),
            github_api: "https://api.github.com".into(),
            github_raw: "https://raw.githubusercontent.com".into(),
            github_files: "https://codeload.github.com".into(),
            github_git: "https://github.com".into(),
            voice: "https://huggingface.co/ggerganov/whisper.cpp/resolve/5359861c739e955e79d9a303bcbc70fb988958b1".into(),
            copilot: crate::store::data_dir().join("copilot"),
            copilot_files: "https://registry.npmjs.org/@github/copilot-linux-x64/-".into(),
            copilot_sha256: copilot::SHA256.into(),
            agent,
        }
    }
}

/// Mensagem neutra, que qualquer uma das IAs entende depois de convertida.
#[derive(Clone, Debug)]
pub struct Turn {
    pub role: Role,
    pub text: String,
    pub images: Vec<Attachment>,
    /// Ações desta fala, já com o resultado. Só em falas da IA.
    pub calls: Vec<Call>,
    /// A mesma fala no formato original da API, com o raciocínio assinado.
    pub raw: Option<Value>,
}

impl Turn {
    pub fn new(role: Role, text: String) -> Self {
        Self { role, text, images: vec![], calls: vec![], raw: None }
    }
}

/// O que veio de uma resposta, além do texto.
#[derive(Default)]
pub struct Reply {
    pub note: String,
    pub calls: Vec<Call>,
    pub raw: Option<Value>,
    /// Tokens desta ida e volta.
    pub tokens: u64,
    pub limit: Option<Limit>,
}

/// Quanto do limite da chave já foi, de 0 a 1, e quando ele zera.
#[derive(Clone, Copy, PartialEq, Debug)]
pub struct Limit {
    pub used: f32,
    pub reset: u64,
}

/// O limite mais perto de acabar, entre os que a API conta nos cabeçalhos.
fn limit(h: &ureq::http::HeaderMap) -> Option<Limit> {
    let get = |k: String| h.get(k)?.to_str().ok().map(str::trim);
    let all = ["tokens", "requests", "input-tokens", "output-tokens"].iter().flat_map(|k| {
        [
            [format!("anthropic-ratelimit-{k}-limit"), format!("anthropic-ratelimit-{k}-remaining"), format!("anthropic-ratelimit-{k}-reset")],
            [format!("x-ratelimit-limit-{k}"), format!("x-ratelimit-remaining-{k}"), format!("x-ratelimit-reset-{k}")],
        ]
    });
    all.filter_map(|[total, left, reset]| {
        let (total, left): (f32, f32) = (get(total)?.parse().ok()?, get(left)?.parse().ok()?);
        let reset = get(reset).and_then(moment).unwrap_or_else(|| now() + 60);
        (total > 0.0).then(|| Limit { used: (1.0 - left / total).clamp(0.0, 1.0), reset })
    })
    .max_by(|a, b| a.used.total_cmp(&b.used))
}

/// Aceita data completa (Claude), duração como `1h2m3.5s` (OpenAI) ou segundos.
pub(crate) fn moment(t: &str) -> Option<u64> {
    if let Some((date, time)) = t.split_once('T') {
        let n = |s: &str| s.parse::<i64>().ok();
        let mut d = date.split('-').map(n);
        let (y, m, d) = (d.next()??, d.next()??, d.next()??);
        let mut c = time.get(..8)?.split(':').map(n);
        let s = c.next()?? * 3600 + c.next()?? * 60 + c.next()??;
        // Dias desde 1970 pelo calendário civil, com o ano começando em março.
        let (y, m) = if m > 2 { (y, m - 3) } else { (y - 1, m + 9) };
        let days = 365 * y + y / 4 - y / 100 + y / 400 + (153 * m + 2) / 5 + d - 1 - 719_468;
        return u64::try_from(days * 86_400 + s).ok();
    }
    if let Ok(s) = t.parse::<f64>() {
        let s = s.max(0.0).ceil() as u64;
        return Some(if s > 1_000_000_000 { s } else { now() + s });
    }
    let (mut total, mut number, mut unit) = (0.0, String::new(), String::new());
    for c in t.chars().chain(['0']) {
        if c.is_ascii_digit() || c == '.' {
            if !unit.is_empty() {
                let size = match unit.as_str() { "d" => 86_400.0, "h" => 3600.0, "m" => 60.0, "s" => 1.0, "ms" => 0.001, _ => return None };
                total += number.parse::<f64>().ok()? * size;
                (number, unit) = Default::default();
            }
            number.push(c);
        } else {
            unit.push(c);
        }
    }
    Some(now() + total.ceil() as u64)
}

/// Tokens contados num pedaço da resposta. O último valor vale.
fn count(p: Pid, v: &Value, io: &mut [u64; 2]) {
    let n = |u: &Value, k: &str| u[k].as_u64().unwrap_or(0);
    match p {
        Pid::Claude => {
            let u = &v["message"]["usage"];
            if u.is_object() {
                io[0] = n(u, "input_tokens") + n(u, "cache_creation_input_tokens") + n(u, "cache_read_input_tokens");
            }
            io[1] = io[1].max(n(&v["usage"], "output_tokens"));
        }
        Pid::Openai => io[0] = io[0].max(n(&v["response"]["usage"], "total_tokens")),
        Pid::Gemini | Pid::Grok => io[0] = io[0].max(n(&v["usage"], "total_tokens")),
        Pid::Copilot => {}
    }
}

pub struct Request<'a> {
    pub pid: Pid,
    pub key: &'a str,
    pub model: &'a ModelInfo,
    pub system: &'a str,
    pub turns: &'a [Turn],
    pub tools: &'a [Tool],
}

/// Pega código e mensagem de qualquer formato: a Gemini embrulha numa lista,
/// a Grok manda `error` como texto.
fn error_parts(v: &Value) -> (String, String) {
    let v = v.get(0).unwrap_or(v);
    let e = v.get("error").unwrap_or(v);
    if let Some(t) = e.as_str() {
        return (text(v, "code"), t.into());
    }
    let code = [text(e, "code"), text(e, "type"), text(e, "status")].join(" ");
    let msg = text(e, "message");
    (code, if msg.is_empty() { text(v, "message") } else { msg })
}

fn text(v: &Value, k: &str) -> String {
    match v.get(k) {
        Some(Value::String(s)) => s.clone(),
        Some(Value::Number(n)) => n.to_string(),
        _ => String::new(),
    }
}

fn retry_in(msg: &str) -> Option<u64> {
    let rest = &msg[msg.find("retry in ")? + 9..];
    let n: String = rest.chars().take_while(|c| c.is_ascii_digit() || *c == '.').collect();
    n.trim_end_matches('.').parse::<f64>().ok().map(|s| s.ceil() as u64)
}

pub fn classify(status: u16, retry: Option<u64>, body: &str) -> ApiError {
    let parsed: Option<Value> = serde_json::from_str(body).ok();
    let (code, msg) = parsed.as_ref().map(error_parts).unwrap_or_default();
    let all = format!("{code} {msg}").to_lowercase();
    let has = |words: &[&str]| words.iter().any(|w| all.contains(w));

    let kind = if has(&["perminute", "per minute", "retry in ", "rate_limit", "rate limit"]) {
        Kind::Limit
    } else if status == 402
        || has(&["credit balance", "insufficient_quota", "billing", "no credits", "out of credits", "spending limit"])
    {
        Kind::Credit
    } else if matches!(status, 401 | 403)
        || has(&["valid api key", "incorrect api key", "invalid api key", "invalid x-api-key", "authentication_error", "api_key_invalid"])
    {
        Kind::Auth
    } else if status == 413
        || has(&["context_length", "context length", "context window", "too long", "maximum context", "prompt length", "input token count", "request_too_large"])
    {
        Kind::Context
    } else if status == 429 || has(&["resource_exhausted", "quota"]) {
        Kind::Limit
    } else if status == 404 || has(&["model_not_found", "not_found_error"]) {
        Kind::Model
    } else if status >= 500 || has(&["overloaded", "server_error", "api_error", "unavailable"]) {
        Kind::Offline
    } else {
        Kind::Other
    };
    let message = if msg.is_empty() { format!("Erro {status}") } else { msg };
    let retry = retry.or_else(|| retry_in(&message.to_lowercase()));
    ApiError { kind, message: message.chars().take(400).collect(), retry }
}

type Resp = ureq::http::Response<ureq::Body>;

/// Erros nunca carregam a chave, mesmo que a API a repita.
fn hide(mut e: ApiError, key: &str) -> ApiError {
    if !key.is_empty() {
        e.message = e.message.replace(key, "•••");
    }
    e
}

fn check(r: Result<Resp, ureq::Error>) -> Result<Resp, ApiError> {
    let mut r = r.map_err(|e| ApiError::new(Kind::Offline, format!("Sem conexão: {e}")))?;
    let status = r.status().as_u16();
    if (200..300).contains(&status) {
        return Ok(r);
    }
    let retry = r
        .headers()
        .get("retry-after")
        .and_then(|h| h.to_str().ok())
        .and_then(|s| s.trim().parse::<f64>().ok())
        .filter(|s| *s >= 0.0)
        .map(|s| s.ceil() as u64);
    let body = r.body_mut().read_to_string().unwrap_or_default();
    Err(classify(status, retry, &body))
}

const CLAUDE_VERSION: &str = "2026-10-21";

fn dated(id: &str) -> Option<&str> {
    for (len, dashes) in [(9, 1), (11, 3)] {
        if id.len() > len && id.is_char_boundary(id.len() - len) {
            let (base, tail) = id.split_at(id.len() - len);
            if tail.starts_with('-')
                && tail.matches('-').count() == dashes
                && tail.chars().all(|c| c == '-' || c.is_ascii_digit())
            {
                return Some(base);
            }
        }
    }
    None
}

fn is_chat_model(p: Pid, id: &str) -> bool {
    const NOT: [&str; 26] = [
        "embed", "whisper", "tts", "dall-e", "image", "audio", "realtime", "moderation", "transcri", "translat",
        "instruct", "babbage", "davinci", "sora", "video", "veo", "imagen", "aqa", "live", "robotics",
        "computer-use", "lyria", "banana", "search", "deep-research", "imagine",
    ];
    let id = id.to_lowercase();
    if NOT.iter().any(|w| id.contains(w)) {
        return false;
    }
    match p {
        Pid::Openai => {
            let b = id.as_bytes();
            id.starts_with("gpt-")
                || id.contains("codex")
                || id.starts_with("chat")
                || (b.len() > 1 && b[0] == b'o' && b[1].is_ascii_digit())
        }
        Pid::Gemini => id.starts_with("gemini"),
        _ => true,
    }
}

/// Lista os modelos da conta. Também é o teste de que a chave funciona.
pub fn list_models(net: &Net, p: Pid, key: &str) -> Result<Vec<ModelInfo>, ApiError> {
    if p == Pid::Copilot {
        return copilot::list_models(net);
    }
    let get = |url: String| net.agent.get(url);
    let r = match p {
        Pid::Claude => get(format!("{}/v1/models?limit=100", net.claude))
            .header("x-api-key", key)
            .header("anthropic-version", CLAUDE_VERSION)
            .call(),
        Pid::Openai => get(format!("{}/v1/models", net.openai)).header("authorization", format!("Bearer {key}")).call(),
        Pid::Gemini => get(format!("{}/models", net.gemini)).header("authorization", format!("Bearer {key}")).call(),
        Pid::Grok => get(format!("{}/models", net.grok)).header("authorization", format!("Bearer {key}")).call(),
        Pid::Copilot => unreachable!(),
    };
    let mut r = check(r).map_err(|e| hide(e, key))?;
    let v: Value = r
        .body_mut()
        .read_json()
        .map_err(|e| ApiError::new(Kind::Other, format!("Resposta inesperada: {e}")))?;
    let mut found: Vec<(i64, ModelInfo)> = Vec::new();
    for m in v["data"].as_array().into_iter().flatten() {
        let id = text(m, "id");
        let id = id.strip_prefix("models/").unwrap_or(&id);
        if id.is_empty() || !is_chat_model(p, id) {
            continue;
        }
        let mut info = ModelInfo::guess(p, id);
        let shown = text(m, "display_name");
        if !shown.is_empty() {
            info.name = shown;
        }
        for (k, slot) in [("max_input_tokens", &mut info.context), ("max_tokens", &mut info.max_out)] {
            if let Some(n) = m[k].as_u64().filter(|n| *n > 0) {
                *slot = n as usize;
            }
        }
        found.push((m["created"].as_i64().unwrap_or(0), info));
    }
    let ids: Vec<String> = found.iter().map(|(_, m)| m.id.clone()).collect();
    found.retain(|(_, m)| !dated(&m.id).is_some_and(|b| ids.iter().any(|i| i == b)));
    match p {
        Pid::Claude => {}
        Pid::Gemini => found.sort_by(|a, b| b.1.id.cmp(&a.1.id)),
        _ => found.sort_by_key(|(t, _)| std::cmp::Reverse(*t)),
    }
    // O modelo padrão abre a lista.
    found.sort_by_key(|(_, m)| m.id != p.default_model());
    if found.is_empty() {
        return Err(ApiError::new(Kind::Model, "Esta chave não dá acesso a nenhum modelo de conversa."));
    }
    Ok(found.into_iter().map(|(_, m)| m).collect())
}

fn data_url(a: &Attachment) -> String {
    format!("data:{};base64,{}", a.mime, a.data)
}

fn role(r: Role) -> &'static str {
    match r {
        Role::User => "user",
        Role::Assistant => "assistant",
    }
}

fn has_fallback(model: &str) -> bool {
    ["claude-fable-5-2", "claude-fable-5-1", "claude-opus-5-6", "claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-6", "claude-sonnet-5-5"]
        .contains(&model)
}

fn result(c: &Call) -> &str {
    if c.output.is_empty() { "(interrompido antes de terminar)" } else { &c.output }
}

fn claude_body(q: &Request) -> Value {
    let mut messages: Vec<Value> = Vec::new();
    for t in q.turns {
        let mut c: Vec<Value> = t
            .images
            .iter()
            .map(|a| json!({"type":"image","source":{"type":"base64","media_type":a.mime,"data":a.data}}))
            .collect();
        if !t.text.trim().is_empty() {
            c.push(json!({"type":"text","text":t.text}));
        }
        c.extend(t.calls.iter().map(|k| json!({"type":"tool_use","id":k.id,"name":k.name,"input":k.args})));
        messages.push(json!({"role": role(t.role), "content": t.raw.clone().unwrap_or(json!(c))}));
        if !t.calls.is_empty() {
            let r: Vec<Value> = t
                .calls
                .iter()
                .map(|k| json!({"type":"tool_result","tool_use_id":k.id,"content":result(k),"is_error":k.ok != Some(true)}))
                .collect();
            messages.push(json!({"role":"user","content":r}));
        }
    }
    let mut b = json!({
        "model": q.model.id,
        "max_tokens": q.model.max_out.min(64_000),
        "system": q.system,
        "messages": messages,
        "stream": true,
        "cache_control": {"type": "ephemeral"},
    });
    if !q.tools.is_empty() {
        b["tools"] = q.tools.iter().map(|t| json!({"name":t.name,"description":t.about,"input_schema":t.schema})).collect();
    }
    if has_fallback(&q.model.id) {
        b["fallbacks"] = json!("default");
    }
    b
}

fn openai_body(q: &Request) -> Value {
    let mut input: Vec<Value> = Vec::new();
    for t in q.turns {
        if let Some(Value::Array(items)) = &t.raw {
            input.extend(items.iter().cloned());
        } else {
            let mut c: Vec<Value> =
                t.images.iter().map(|a| json!({"type":"input_image","image_url":data_url(a)})).collect();
            if !t.text.trim().is_empty() {
                let kind = if t.role == Role::User { "input_text" } else { "output_text" };
                c.push(json!({"type":kind,"text":t.text}));
            }
            if !c.is_empty() {
                input.push(json!({"role": role(t.role), "content": c}));
            }
            input.extend(
                t.calls.iter().map(|k| json!({"type":"function_call","call_id":k.id,"name":k.name,"arguments":k.args.to_string()})),
            );
        }
        input.extend(t.calls.iter().map(|k| json!({"type":"function_call_output","call_id":k.id,"output":result(k)})));
    }
    let mut b = json!({"model": q.model.id, "instructions": q.system, "input": input, "stream": true, "store": false});
    if !q.tools.is_empty() {
        b["tools"] = q
            .tools
            .iter()
            .map(|t| json!({"type":"function","name":t.name,"description":t.about,"parameters":t.schema,"strict":false}))
            .collect();
        // Sem guardar nada na OpenAI, o raciocínio entre uma ação e outra volta cifrado por aqui.
        b["include"] = json!(["reasoning.encrypted_content"]);
    }
    b
}

fn chat_body(q: &Request) -> Value {
    let mut messages = vec![json!({"role":"system","content":q.system})];
    for t in q.turns {
        if !t.calls.is_empty() {
            let calls = t.raw.clone().unwrap_or_else(|| {
                t.calls
                    .iter()
                    .map(|k| {
                        let mut c = json!({"id":k.id,"type":"function","function":{"name":k.name,"arguments":k.args.to_string()}});
                        if q.pid == Pid::Gemini {
                            // A Gemini exige a assinatura dela; este valor é o previsto para ações feitas por outra IA.
                            c["extra_content"] = json!({"google":{"thought_signature":"skip_thought_signature_validator"}});
                        }
                        c
                    })
                    .collect()
            });
            messages.push(json!({"role":"assistant","content":t.text,"tool_calls":calls}));
            messages.extend(t.calls.iter().map(|k| json!({"role":"tool","tool_call_id":k.id,"content":result(k)})));
            continue;
        }
        let content = if t.images.is_empty() {
            json!(t.text)
        } else {
            let mut c: Vec<Value> =
                t.images.iter().map(|a| json!({"type":"image_url","image_url":{"url":data_url(a)}})).collect();
            if !t.text.is_empty() {
                c.push(json!({"type":"text","text":t.text}));
            }
            json!(c)
        };
        messages.push(json!({"role": role(t.role), "content": content}));
    }
    let mut b = json!({"model": q.model.id, "messages": messages, "stream": true, "stream_options": {"include_usage": true}});
    if !q.tools.is_empty() {
        b["tools"] = q
            .tools
            .iter()
            .map(|t| json!({"type":"function","function":{"name":t.name,"description":t.about,"parameters":t.schema}}))
            .collect();
    }
    b
}

/// Junta os pedaços das ações que a IA pediu, no formato de cada API.
#[derive(Default)]
struct Parts {
    /// Claude: blocos da resposta. OpenAI: itens. As outras: chamadas.
    items: Vec<Value>,
    /// Argumentos ainda em texto, um por item.
    args: Vec<String>,
    /// Só com o fim normal da resposta as ações estão completas.
    act: bool,
}

fn append(v: &mut Value, more: &str) {
    if let Value::String(s) = v {
        s.push_str(more);
    } else {
        *v = json!(more);
    }
}

impl Parts {
    fn slot(&mut self, n: usize) -> usize {
        // Um índice absurdo não pode reservar memória à toa.
        let n = n.min(255);
        while self.items.len() <= n {
            self.items.push(Value::Null);
            self.args.push(String::new());
        }
        n
    }

    fn feed(&mut self, p: Pid, v: &Value) {
        let kind = v["type"].as_str().unwrap_or("");
        match p {
            Pid::Claude => match kind {
                "content_block_start" => {
                    let n = self.slot(v["index"].as_u64().unwrap_or(0) as usize);
                    self.items[n] = v["content_block"].clone();
                }
                "content_block_delta" => {
                    let n = self.slot(v["index"].as_u64().unwrap_or(0) as usize);
                    let d = &v["delta"];
                    match d["type"].as_str() {
                        Some("text_delta") => append(&mut self.items[n]["text"], &text(d, "text")),
                        Some("thinking_delta") => append(&mut self.items[n]["thinking"], &text(d, "thinking")),
                        Some("signature_delta") => append(&mut self.items[n]["signature"], &text(d, "signature")),
                        Some("input_json_delta") => self.args[n] += &text(d, "partial_json"),
                        _ => {}
                    }
                }
                "message_delta" => self.act = v["delta"]["stop_reason"] == "tool_use",
                _ => {}
            },
            Pid::Openai => match kind {
                "response.output_item.done" => {
                    let n = self.slot(v["output_index"].as_u64().unwrap_or(0) as usize);
                    self.args[n] = text(&v["item"], "arguments");
                    self.items[n] = v["item"].clone();
                }
                "response.completed" => self.act = true,
                _ => {}
            },
            Pid::Copilot => {}
            Pid::Gemini | Pid::Grok => {
                let c = &v["choices"][0];
                for d in c["delta"]["tool_calls"].as_array().into_iter().flatten() {
                    let id = text(d, "id");
                    let mut n = d["index"].as_u64().unwrap_or(0) as usize;
                    // A Gemini às vezes repete o índice para ações diferentes.
                    let other = |i: &Value| !id.is_empty() && !i["id"].is_null() && i["id"] != *id;
                    if self.items.get(n).is_some_and(other) {
                        n = self.items.iter().position(|i| i["id"] == *id).unwrap_or(self.items.len());
                    }
                    let n = self.slot(n);
                    let item = &mut self.items[n];
                    if item.is_null() {
                        *item = json!({"type":"function","id":id,"function":{"name":""}});
                    }
                    append(&mut item["function"]["name"], &text(&d["function"], "name"));
                    if let Some(x) = d.get("extra_content") {
                        item["extra_content"] = x.clone();
                    }
                    self.args[n] += &text(&d["function"], "arguments");
                }
                if let Some(end) = c["finish_reason"].as_str() {
                    self.act = matches!(end, "tool_calls" | "stop" | "function_call");
                }
            }
        }
    }

    fn close(mut self, p: Pid) -> (Vec<Call>, Option<Value>) {
        let mut calls = Vec::new();
        for (n, item) in self.items.iter_mut().enumerate() {
            let args = if self.args[n].trim().is_empty() { "{}" } else { &self.args[n] };
            let parsed: Value = serde_json::from_str(args).ok().filter(Value::is_object).unwrap_or_else(|| json!({"invalido": shorten(args, 500)}));
            let (id, name) = match p {
                Pid::Claude if item["type"] == "tool_use" => {
                    item["input"] = parsed.clone();
                    (text(item, "id"), text(item, "name"))
                }
                Pid::Openai if item["type"] == "function_call" => (text(item, "call_id"), text(item, "name")),
                Pid::Gemini | Pid::Grok if !item.is_null() => {
                    item["function"]["arguments"] = json!(parsed.to_string());
                    if text(item, "id").is_empty() {
                        item["id"] = json!(format!("acao_{}", crate::store::new_id()));
                    }
                    (text(item, "id"), text(&item["function"], "name"))
                }
                _ => continue,
            };
            calls.push(Call { id, name, args: parsed, output: String::new(), ok: None });
        }
        if !self.act || calls.is_empty() {
            return (vec![], None);
        }
        self.items.retain(|i| !i.is_null() && !(i["type"] == "text" && text(i, "text").is_empty()));
        // Depois de uma troca interna de modelo, o raciocínio de antes não vale mais: segue só o conteúdo.
        let whole = !self.items.iter().any(|i| i["type"] == "fallback");
        (calls, whole.then_some(Value::Array(self.items)))
    }
}

const CUT: &str = "A resposta parou no tamanho máximo do modelo.";

enum Step {
    Text(String),
    Note(String),
    End,
    Fail(ApiError),
    Nothing,
}

fn step(p: Pid, v: &Value) -> Vec<Step> {
    let kind = v["type"].as_str().unwrap_or("");
    let failed = |v: &Value| Step::Fail(classify(0, None, &v.to_string()));
    match p {
        Pid::Claude => match kind {
            "content_block_delta" => vec![Step::Text(text(&v["delta"], "text"))],
            "message_delta" => match v["delta"]["stop_reason"].as_str() {
                Some("max_tokens") => vec![Step::Note(CUT.into())],
                Some("model_context_window_exceeded") => vec![Step::Note(CUT.into())],
                Some("refusal") => vec![Step::Note("O Claude recusou este pedido.".into())],
                Some("pause_turn") => vec![Step::Note("O Claude fez uma pausa. Peça para continuar.".into())],
                _ => vec![],
            },
            "message_stop" => vec![Step::End],
            "error" => vec![failed(v)],
            _ => vec![],
        },
        Pid::Openai => match kind {
            "response.output_text.delta" | "response.refusal.delta" => vec![Step::Text(text(v, "delta"))],
            "response.completed" => vec![Step::End],
            "response.incomplete" => vec![Step::Note(CUT.into()), Step::End],
            "response.failed" => vec![failed(&v["response"])],
            "error" => vec![failed(v)],
            _ => vec![],
        },
        Pid::Copilot => vec![],
        Pid::Gemini | Pid::Grok => {
            if v.get("error").is_some_and(|e| !e.is_null()) || v.get(0).is_some() {
                return vec![failed(v)];
            }
            let c = &v["choices"][0];
            let mut out = vec![Step::Text(text(&c["delta"], "content"))];
            match c["finish_reason"].as_str() {
                Some("length") => out.extend([Step::Note(CUT.into()), Step::End]),
                Some("content_filter") => {
                    out.extend([Step::Note("O filtro de conteúdo da IA encerrou a resposta.".into()), Step::End]);
                }
                Some(_) => out.push(Step::End),
                None => out.push(Step::Nothing),
            }
            out
        }
    }
}

/// Manda a conversa e entrega o texto aos pedaços. Devolve o que sobrou: observação e ações pedidas.
pub fn stream(net: &Net, q: &Request, cancel: &AtomicBool, on_text: &mut dyn FnMut(&str)) -> Result<Reply, ApiError> {
    if q.pid == Pid::Copilot {
        return copilot::ask(net, q, cancel, on_text).map(|r| r.0);
    }
    stream_inner(net, q, cancel, on_text).map_err(|e| hide(e, q.key))
}

fn stream_inner(net: &Net, q: &Request, cancel: &AtomicBool, on_text: &mut dyn FnMut(&str)) -> Result<Reply, ApiError> {
    let bearer = format!("Bearer {}", q.key);
    let r = match q.pid {
        Pid::Claude => {
            let mut r = net
                .agent
                .post(format!("{}/v1/messages", net.claude))
                .header("x-api-key", q.key)
                .header("anthropic-version", CLAUDE_VERSION);
            if has_fallback(&q.model.id) {
                r = r.header("anthropic-beta", "server-side-fallback-2026-07-01");
            }
            r.send_json(claude_body(q))
        }
        Pid::Openai => {
            net.agent.post(format!("{}/v1/responses", net.openai)).header("authorization", bearer).send_json(openai_body(q))
        }
        Pid::Gemini => net
            .agent
            .post(format!("{}/chat/completions", net.gemini))
            .header("authorization", bearer)
            .send_json(chat_body(q)),
        // Já saiu antes, pelo programa dele.
        Pid::Copilot => unreachable!(),
        Pid::Grok => net
            .agent
            .post(format!("{}/chat/completions", net.grok))
            .header("authorization", bearer)
            .send_json(chat_body(q)),
    };
    let r = check(r)?;
    let limit = limit(r.headers());
    let mut io = [0; 2];
    let mut reader = BufReader::new(r.into_body().into_reader());
    let (mut note, mut ended, mut wrote) = (String::new(), false, false);
    let mut line = Vec::new();
    let mut parts = Parts::default();
    loop {
        if cancel.load(Ordering::Relaxed) {
            return Err(ApiError::new(Kind::Stopped, ""));
        }
        line.clear();
        let n = reader
            .read_until(b'\n', &mut line)
            .map_err(|e| ApiError::new(Kind::Offline, format!("A conexão caiu: {e}")))?;
        if n == 0 {
            break;
        }
        let l = String::from_utf8_lossy(&line);
        let Some(data) = l.trim().strip_prefix("data:").map(str::trim) else { continue };
        if data == "[DONE]" {
            ended = true;
            break;
        }
        let Ok(v) = serde_json::from_str::<Value>(data) else { continue };
        parts.feed(q.pid, &v);
        count(q.pid, &v, &mut io);
        for s in step(q.pid, &v) {
            match s {
                Step::Text(t) if !t.is_empty() => {
                    wrote = true;
                    on_text(&t);
                }
                Step::Note(n) => note = n,
                Step::End => ended = true,
                Step::Fail(e) => return Err(e),
                _ => {}
            }
        }
    }
    if !ended {
        return Err(ApiError::new(Kind::Offline, "A conexão caiu no meio da resposta."));
    }
    let (calls, raw) = parts.close(q.pid);
    if !wrote && note.is_empty() && calls.is_empty() {
        return Err(ApiError::new(Kind::Other, "A resposta veio vazia."));
    }
    Ok(Reply { note, calls, raw, tokens: io[0] + io[1], limit })
}

fn ask_github(net: &Net, token: &str, path: &str) -> Result<Value, String> {
    let r = net.agent.get(format!("{}{path}", net.github_api)).header("authorization", format!("Bearer {token}")).call();
    let mut r = r.map_err(|e| format!("Sem conexão com o GitHub: {e}"))?;
    match r.status().as_u16() {
        200 => {}
        401 | 403 => return Err("O GitHub recusou esta chave. Crie outra e cole de novo.".into()),
        n => return Err(format!("O GitHub respondeu {n}. Tente de novo.")),
    }
    r.body_mut().read_json().map_err(|e| format!("Resposta inesperada do GitHub: {e}"))
}

#[derive(Clone, Debug, PartialEq)]
pub struct Repo {
    /// "dono/nome"
    pub name: String,
    pub private: bool,
}

/// Os repositórios que a chave alcança, o mexido por último primeiro.
pub fn repos(net: &Net, token: &str) -> Result<Vec<Repo>, String> {
    let mut all = Vec::new();
    for page in 1..=10 {
        let v = ask_github(net, token, &format!("/user/repos?per_page=100&sort=pushed&page={page}"))?;
        let list = v.as_array().ok_or("Resposta inesperada do GitHub.")?;
        all.extend(list.iter().map(|r| Repo { name: text(r, "full_name"), private: r["private"].as_bool() == Some(true) }));
        if list.len() < 100 {
            break;
        }
    }
    Ok(all)
}

/// Confere a chave do GitHub e descobre de quem ela é.
pub fn github(net: &Net, token: &str) -> Result<GitHub, String> {
    let v = ask_github(net, token, "/user")?;
    Ok(GitHub { token: token.into(), login: text(&v, "login"), id: v["id"].as_u64().unwrap_or(0) })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn limites_de_cada_api() {
        assert_eq!(moment("2026-12-31T21:14:05Z"), Some(1_798_751_645));
        assert_eq!(moment("1h2m3.5s").unwrap() - now(), 3724);
        assert_eq!(moment("120ms").unwrap() - now(), 1);
        assert_eq!(moment("amanhã"), None);
        let mut h = ureq::http::HeaderMap::new();
        assert_eq!(limit(&h), None);
        for (k, v) in [("limit-requests", "100"), ("remaining-requests", "90"), ("limit-tokens", "1000"), ("remaining-tokens", "250"), ("reset-tokens", "6m0s")] {
            h.insert(ureq::http::HeaderName::try_from(format!("x-ratelimit-{k}")).unwrap(), v.parse().unwrap());
        }
        let l = limit(&h).unwrap();
        assert!(l.used == 0.75 && l.reset >= now() + 359);
    }
}
