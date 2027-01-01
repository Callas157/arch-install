//! Servidor falso: imita o formato e os erros das APIs. A chave usada
//! diz o que ele deve responder. Só existe nos testes.
#![allow(dead_code)]
use canto::providers::Net;
use std::{
    io::{BufRead, BufReader, Read, Write},
    net::{TcpListener, TcpStream},
    path::{Path, PathBuf},
    sync::{Arc, Mutex, atomic::{AtomicU32, Ordering}},
};

pub type Log = Arc<Mutex<Vec<(String, String)>>>;

pub fn start() -> (Net, Log) {
    let l = TcpListener::bind("127.0.0.1:0").unwrap();
    let base = format!("http://{}", l.local_addr().unwrap());
    let log: Log = Default::default();
    let log2 = log.clone();
    std::thread::spawn(move || {
        for s in l.incoming().flatten() {
            let log = log2.clone();
            std::thread::spawn(move || serve(s, log));
        }
    });
    let net = Net {
        claude: format!("{base}/claude"),
        openai: format!("{base}/openai"),
        gemini: format!("{base}/gemini"),
        grok: format!("{base}/grok"),
        github_api: format!("{base}/github"),
        github_raw: format!("{base}/raw"),
        github_files: format!("{base}/raw"),
        github_git: "file:///nao-existe".into(),
        voice: format!("{base}/voz"),
        copilot: copilot("boa"),
        copilot_files: format!("{base}/raw"),
        ..Net::default()
    };
    (net, log)
}

fn serve(mut s: TcpStream, log: Log) {
    let mut r = BufReader::new(s.try_clone().unwrap());
    let mut first = String::new();
    if r.read_line(&mut first).is_err() || first.is_empty() {
        return;
    }
    let path = first.split(' ').nth(1).unwrap().to_string();
    let (mut key, mut len) = (String::new(), 0);
    loop {
        let mut h = String::new();
        r.read_line(&mut h).unwrap();
        let h = h.trim();
        if h.is_empty() {
            break;
        }
        let (k, v) = h.split_once(':').unwrap();
        match k.to_lowercase().as_str() {
            "x-api-key" => key = v.trim().into(),
            "authorization" => key = v.trim().trim_start_matches("Bearer ").into(),
            "content-length" => len = v.trim().parse().unwrap(),
            _ => {}
        }
    }
    let mut body = vec![0; len];
    r.read_exact(&mut body).unwrap();
    let body = String::from_utf8(body).unwrap();
    let who = path.split('/').nth(1).unwrap().to_string();
    log.lock().unwrap().push((who.clone(), body.clone()));

    if who == "raw" && path.ends_with(".tar.gz") {
        let b = std::fs::read(std::env::temp_dir().join(format!("canto-pacote-{}.tar.gz", std::process::id()))).unwrap();
        let _ = write!(s, "HTTP/1.1 200 X\r\ncontent-length: {}\r\nconnection: close\r\n\r\n", b.len());
        let _ = s.write_all(&b);
        return;
    }
    if path.contains("/tar.gz/") {
        let b = plugin();
        let _ = write!(s, "HTTP/1.1 200 X\r\ncontent-length: {}\r\nconnection: close\r\n\r\n", b.len());
        let _ = s.write_all(&b);
        return;
    }
    let list = path.contains("/models");
    let (status, extra, reply) = match (key.as_str(), who.as_str()) {
        ("limite", "gemini") => (429, "", r#"[{"error":{"code":429,"message":"You exceeded your current quota, please check billing. GenerateRequestsPerMinutePerProject. Please retry in 12.3s.","status":"RESOURCE_EXHAUSTED"}}]"#.to_string()),
        ("limite", "grok") => (429, "", r#"{"code":"rate","error":"Too many requests"}"#.into()),
        ("limite", "openai") => (429, "", r#"{"error":{"message":"Rate limit reached","type":"tokens","code":"rate_limit_exceeded"}}"#.into()),
        ("limite", _) => (429, "retry-after: 7\r\n", r#"{"type":"error","error":{"type":"rate_limit_error","message":"This request would exceed your rate limit"}}"#.into()),
        ("credito", "openai") => (429, "", r#"{"error":{"message":"You exceeded your current quota, please check your plan and billing details.","type":"insufficient_quota","code":"insufficient_quota"}}"#.into()),
        ("credito", _) => (400, "", r#"{"type":"error","error":{"type":"invalid_request_error","message":"Your credit balance is too low to access the Anthropic API."}}"#.into()),
        ("errada", "gemini") => (400, "", r#"[{"error":{"code":400,"message":"Please pass a valid API key.","status":"INVALID_ARGUMENT"}}]"#.into()),
        ("errada", "grok") => (400, "", r#"{"code":"invalid","error":"Incorrect API key provided: errada"}"#.into()),
        ("errada", _) => (401, "", r#"{"type":"error","error":{"type":"authentication_error","message":"invalid x-api-key"}}"#.into()),
        ("fora", _) => (529, "", r#"{"type":"error","error":{"type":"overloaded_error","message":"Overloaded"}}"#.into()),
        ("pequena", _) if body.len() > 20_000 => (400, "", r#"{"error":{"message":"This model's maximum context length is 10 tokens","code":"context_length_exceeded"}}"#.into()),
        ("ghp_boa", "github") if path.contains("/user/repos") => (200, "", r#"[{"full_name":"fulano/sistema-linux","private":false},{"full_name":"fulano/programa-windows","private":true},{"full_name":"amigo/site","private":false}]"#.into()),
        ("ghp_boa", "github") => (200, "", r#"{"login":"fulano","id":77}"#.into()),
        (_, "github") if path.ends_with("/commits/main") => (200, "", format!(r#"{{"sha":"{}"}}"#, "a".repeat(40))),
        (_, "github") => (401, "", "{}".into()),
        (_, "raw") => (200, "", "[package]\nversion = \"99.0.0\"\n".into()),
        (_, "voz") => (200, "", "arquivo com defeito".into()),
        _ if list => (200, "", models(&who)),
        // Pede uma ação; quando o resultado chega, responde (ou sai do ar, para outra continuar).
        ("age" | "agecai", _) if !body.contains("MARCA-42") => (200, "", act(&who)),
        ("agecai", _) => (529, "", r#"{"error":{"message":"Overloaded"}}"#.into()),
        ("cai", _) => (200, "", sse(&who, &["Comecei a respond"], false)),
        _ if body.contains("Resuma a conversa") => (200, "", sse(&who, &["RESUMO-", "CURTO"], true)),
        _ => (200, "x-ratelimit-limit-tokens: 1000\r\nx-ratelimit-remaining-tokens: 400\r\nx-ratelimit-reset-tokens: 6m0s\r\nanthropic-ratelimit-tokens-limit: 1000\r\nanthropic-ratelimit-tokens-remaining: 400\r\nanthropic-ratelimit-tokens-reset: 2099-01-01T00:00:00Z\r\n", sse(&who, &[&format!("Oi, aqui é {who}. "), "Tudo certo, **pronto**."], true)),
    };
    let kind = if list || status != 200 { "application/json" } else { "text/event-stream" };
    let _ = write!(s, "HTTP/1.1 {status} X\r\ncontent-type: {kind}\r\ncontent-length: {}\r\n{extra}connection: close\r\n\r\n{reply}", reply.len());
    if key == "lenta" && !list {
        let _ = s.flush();
    }
}

/// Uma pasta com o programa do Copilot de mentira. `how` diz como ele se comporta.
pub fn copilot(how: &str) -> PathBuf {
    copilot_program(how, "copilot.py")
}

pub fn copilot_program(how: &str, script: &str) -> PathBuf {
    static N: AtomicU32 = AtomicU32::new(0);
    let dir = std::env::temp_dir().join(format!("canto-copilot-{}-{}", std::process::id(), N.fetch_add(1, Ordering::Relaxed)));
    std::fs::create_dir_all(&dir).unwrap();
    std::fs::write(dir.join("como"), how).unwrap();
    let to = dir.join("copilot-1.0.129");
    // Copiado por outro processo: gravar e abrir daqui pode dar "arquivo em uso" com os testes em paralelo.
    let from = Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/comum").join(script);
    assert!(std::process::Command::new("install").args(["-m", "755"]).args([&from, &to]).status().unwrap().success());
    dir
}

/// Um repositório com uma habilidade, um comando e outra pasta que não foi pedida.
fn plugin() -> Vec<u8> {
    let dir = std::env::temp_dir().join(format!("canto-plugin-{}-{:?}", std::process::id(), std::thread::current().id()));
    let skill = dir.join("repo-1/pasta/skills/desenhar");
    std::fs::create_dir_all(skill.join("extra")).unwrap();
    std::fs::create_dir_all(dir.join("repo-1/pasta/commands")).unwrap();
    std::fs::create_dir_all(dir.join("repo-1/fora")).unwrap();
    std::fs::write(skill.join("SKILL.md"), "---\nname: desenhar\ndescription: Faz desenhos.\n---\nPASSO-UNICO").unwrap();
    std::fs::write(skill.join("extra/dica.md"), "DICA-1").unwrap();
    std::fs::write(dir.join("repo-1/pasta/commands/revisar.md"), "---\ndescription: Revisa.\n---\nx").unwrap();
    std::fs::write(dir.join("repo-1/fora/SKILL.md"), "---\nname: fora\n---\n").unwrap();
    let out = std::process::Command::new("tar").arg("-C").arg(&dir).args(["-czf", "-", "repo-1"]).output().unwrap();
    std::fs::remove_dir_all(dir).unwrap();
    out.stdout
}

fn models(who: &str) -> String {
    match who {
        "claude" => r#"{"data":[{"id":"claude-sonnet-5-6","display_name":"Claude Sonnet 5.6","max_input_tokens":1000000,"max_tokens":128000},{"id":"claude-opus-5-6","display_name":"Claude Opus 5.6","max_input_tokens":1000000,"max_tokens":128000}]}"#,
        "openai" => r#"{"data":[{"id":"gpt-6.2-sol","created":9},{"id":"gpt-6.2-sol-2026-10-01","created":8},{"id":"gpt-image-2","created":10},{"id":"text-embedding-3","created":1},{"id":"gpt-6.2-codex","created":11}]}"#,
        "gemini" => r#"{"data":[{"id":"models/gemini-3.8-flash"},{"id":"models/gemini-3.8-pro"},{"id":"models/gemini-3-flash-image"},{"id":"models/veo-4"}]}"#,
        _ => r#"{"data":[{"id":"grok-4.7","created":5},{"id":"grok-imagine-image","created":6}]}"#,
    }
    .into()
}

fn sse(who: &str, parts: &[&str], end: bool) -> String {
    let mut o = String::new();
    for p in parts {
        let p = serde_json::to_string(p).unwrap();
        o += &match who {
            "claude" => format!("event: content_block_delta\ndata: {{\"type\":\"content_block_delta\",\"index\":0,\"delta\":{{\"type\":\"text_delta\",\"text\":{p}}}}}\n\n"),
            "openai" => format!("data: {{\"type\":\"response.output_text.delta\",\"delta\":{p}}}\n\n"),
            _ => format!("data: {{\"choices\":[{{\"delta\":{{\"content\":{p}}},\"finish_reason\":null}}]}}\n\n"),
        };
    }
    if end {
        o += match who {
            "claude" => "data: {\"type\":\"message_start\",\"message\":{\"usage\":{\"input_tokens\":1000,\"cache_read_input_tokens\":200,\"output_tokens\":1}}}\n\ndata: {\"type\":\"message_delta\",\"delta\":{\"stop_reason\":\"end_turn\"},\"usage\":{\"output_tokens\":34}}\n\ndata: {\"type\":\"message_stop\"}\n\n",
            "openai" => "data: {\"type\":\"response.completed\",\"response\":{\"usage\":{\"total_tokens\":1234}}}\n\n",
            _ => "data: {\"choices\":[{\"delta\":{},\"finish_reason\":\"stop\"}]}\n\ndata: {\"choices\":[],\"usage\":{\"total_tokens\":1234}}\n\ndata: [DONE]\n\n",
        };
    }
    o
}

/// O pedido de uma ação como cada API manda, com o raciocínio assinado e os campos em pedaços.
fn act(who: &str) -> String {
    let (a, b) = (r#""{\"comando\":\"echo MARCA""#, r#""-$((40+2))\",\"resumo\":\"Olhando o sistema\"}""#);
    match who {
        "claude" => format!(r#"data: {{"type":"content_block_start","index":0,"content_block":{{"type":"thinking","thinking":"","signature":""}}}}

data: {{"type":"content_block_delta","index":0,"delta":{{"type":"signature_delta","signature":"ASSINADO"}}}}

data: {{"type":"content_block_start","index":1,"content_block":{{"type":"text","text":""}}}}

data: {{"type":"content_block_delta","index":1,"delta":{{"type":"text_delta","text":"Vou olhar."}}}}

data: {{"type":"content_block_start","index":2,"content_block":{{"type":"tool_use","id":"id1","name":"executar","input":{{}}}}}}

data: {{"type":"content_block_delta","index":2,"delta":{{"type":"input_json_delta","partial_json":{a}}}}}

data: {{"type":"content_block_delta","index":2,"delta":{{"type":"input_json_delta","partial_json":{b}}}}}

data: {{"type":"message_delta","delta":{{"stop_reason":"tool_use"}}}}

data: {{"type":"message_stop"}}

"#),
        "openai" => format!(r#"data: {{"type":"response.output_item.done","output_index":0,"item":{{"type":"reasoning","id":"rs","summary":[],"encrypted_content":"ASSINADO"}}}}

data: {{"type":"response.output_item.done","output_index":1,"item":{{"type":"function_call","id":"fc","call_id":"id1","name":"executar","arguments":{}}}}}

data: {{"type":"response.completed","response":{{}}}}

"#, format!("{a}{b}").replace("\"\"-", "-")),
        "gemini" => format!(r#"data: {{"choices":[{{"delta":{{"tool_calls":[{{"index":0,"id":"id1","type":"function","function":{{"name":"executar","arguments":{}}},"extra_content":{{"google":{{"thought_signature":"ASSINADO"}}}}}}]}},"finish_reason":"stop"}}]}}

data: [DONE]

"#, format!("{a}{b}").replace("\"\"-", "-")),
        _ => format!(r#"data: {{"choices":[{{"delta":{{"tool_calls":[{{"index":0,"id":"id1","type":"function","function":{{"name":"executar","arguments":{a}}}}}]}},"finish_reason":null}}]}}

data: {{"choices":[{{"delta":{{"tool_calls":[{{"index":0,"function":{{"arguments":{b}}}}}]}},"finish_reason":"tool_calls"}}]}}

data: [DONE]

"#),
    }
}
