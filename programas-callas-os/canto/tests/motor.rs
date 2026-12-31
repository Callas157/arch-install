mod comum;
use canto::{
    engine::{self, Cooldowns, Event, Job},
    providers::{self, Kind, Net, Pid},
    store::{Chat, Message, Role, Settings, Store},
};
use std::{cell::RefCell, sync::atomic::AtomicBool};

fn msg(id: u64, role: Role, text: &str) -> Message {
    Message { id, role, text: text.into(), attachments: vec![], provider: None, model: String::new(), notice: String::new(), note: String::new() }
}

fn job(keys: &[(Pid, &str)], messages: Vec<Message>) -> Job {
    Job {
        settings: Settings::default(),
        keys: keys.iter().map(|(p, k)| (*p, k.to_string())).collect(),
        models: Default::default(),
        chat: Chat { id: "c".into(), provider: Some(keys[0].0), messages, ..Default::default() },
        project: None,
    }
}

struct Out { text: String, who: Vec<Pid>, notice: String, summary: Option<(String, u64)>, failed: Vec<(Pid, Kind)>, done: bool }

fn run(j: &Job, net: &Net, cool: &Cooldowns) -> Out {
    let ev = RefCell::new(Vec::new());
    engine::run(j, net, cool, &AtomicBool::new(false), &|e| ev.borrow_mut().push(e));
    let mut o = Out { text: String::new(), who: vec![], notice: String::new(), summary: None, failed: vec![], done: false };
    for e in ev.into_inner() {
        match e {
            Event::Start { pid, notice, .. } => { o.text.clear(); o.who.push(pid); o.notice = notice; }
            Event::Text(t) => o.text += &t,
            Event::Summary { text, upto } => o.summary = Some((text, upto)),
            Event::Done { .. } => o.done = true,
            Event::Failed(f) => o.failed = f.into_iter().map(|(p, e)| (p, e.kind)).collect(),
            Event::Summarizing => {}
        }
    }
    o
}

#[test]
fn cada_ia_responde() {
    let (net, _) = comum::start();
    for p in Pid::ALL {
        let o = run(&job(&[(p, "boa")], vec![msg(1, Role::User, "oi")]), &net, &Cooldowns::default());
        assert!(o.done, "{p:?}");
        assert!(o.text.ends_with("Tudo certo, **pronto**."), "{p:?}: {}", o.text);
    }
}

#[test]
fn cada_erro_e_reconhecido_e_a_proxima_assume_com_a_conversa_inteira() {
    let (net, log) = comum::start();
    for p in Pid::ALL {
        for (key, kind) in [("limite", Kind::Limit), ("credito", Kind::Credit), ("errada", Kind::Auth), ("fora", Kind::Offline), ("cai", Kind::Offline)] {
            let next = if p == Pid::Grok { Pid::Claude } else { Pid::Grok };
            let m = vec![msg(1, Role::User, "o código é 7391"), msg(2, Role::Assistant, "anotado"), msg(3, Role::User, "qual era?")];
            log.lock().unwrap().clear();
            let cool = Cooldowns::default();
            let j = job(&[(p, key), (next, "boa")], m);
            let o = run(&j, &net, &cool);
            assert_eq!(o.who, [p, next], "{p:?} {key}");
            assert_eq!(cool.get(p).map(|c| c.1), Some(kind), "{p:?} {key}");
            assert!(o.done && o.notice.contains(kind.reason()), "{}", o.notice);
            assert!(!o.text.contains("Comecei"), "o pedaço da que caiu tem de sumir");
            let last = log.lock().unwrap().last().unwrap().1.clone();
            assert!(last.contains("7391") && last.contains("anotado"));
            // De castigo, ela nem é tentada na próxima.
            assert_eq!(run(&j, &net, &cool).who, [next]);
        }
    }
}

#[test]
fn espera_que_a_api_pediu() {
    let (net, _) = comum::start();
    for (p, max) in [(Pid::Claude, 7), (Pid::Gemini, 13)] {
        let cool = Cooldowns::default();
        run(&job(&[(p, "limite")], vec![msg(1, Role::User, "oi")]), &net, &cool);
        let s = cool.get(p).unwrap().0.as_secs();
        assert!(s < max && s + 2 >= max, "{p:?} {s}");
    }
}

#[test]
fn todas_falham_e_o_motivo_de_cada_uma_aparece() {
    let (net, _) = comum::start();
    let keys: Vec<_> = Pid::ALL.iter().map(|p| (*p, "limite")).collect();
    let o = run(&job(&keys, vec![msg(1, Role::User, "oi")]), &net, &Cooldowns::default());
    assert_eq!(o.failed.len(), 4);
    assert!(!o.done);
}

#[test]
fn troca_desligada_fica_so_na_escolhida() {
    let (net, _) = comum::start();
    let mut j = job(&[(Pid::Claude, "limite"), (Pid::Grok, "boa")], vec![msg(1, Role::User, "oi")]);
    j.settings.auto_switch = false;
    let o = run(&j, &net, &Cooldowns::default());
    assert_eq!(o.failed, [(Pid::Claude, Kind::Limit)]);
}

#[test]
fn conversa_grande_e_resumida_quando_o_modelo_nao_aguenta() {
    let (net, log) = comum::start();
    let mut m = Vec::new();
    for i in 0..40 {
        m.push(msg(i * 2 + 1, Role::User, &format!("pergunta {i} {}", "é ".repeat(7000))));
        m.push(msg(i * 2 + 2, Role::Assistant, "resposta"));
    }
    m.push(msg(81, Role::User, "ULTIMA"));
    let o = run(&job(&[(Pid::Claude, "boa")], m), &net, &Cooldowns::default());
    let (s, upto) = o.summary.expect("tinha de resumir");
    assert!(o.done && s == "RESUMO-CURTO" && upto > 1 && upto < 81 && upto % 2 == 0);
    let last = log.lock().unwrap().last().unwrap().1.clone();
    assert!(last.contains("RESUMO-CURTO") && last.contains("ULTIMA"));
}

#[test]
fn modelos_listados_sem_os_que_nao_conversam_e_chave_errada_recusada() {
    let (net, _) = comum::start();
    let ids = |p| providers::list_models(&net, p, "boa").unwrap().into_iter().map(|m| m.id).collect::<Vec<_>>();
    assert_eq!(ids(Pid::Claude), ["claude-opus-5-6", "claude-sonnet-5-6"]);
    assert_eq!(ids(Pid::Openai), ["gpt-6.2-sol", "gpt-6.2-codex"]);
    assert_eq!(ids(Pid::Gemini), ["gemini-3.8-flash", "gemini-3.8-pro"]);
    assert_eq!(ids(Pid::Grok), ["grok-4.7"]);
    for p in Pid::ALL {
        let e = providers::list_models(&net, p, "errada").unwrap_err();
        assert_eq!(e.kind, Kind::Auth, "{p:?}");
        assert!(!e.message.contains("errada"), "a chave não pode aparecer no erro");
    }
}

#[test]
fn guarda_privado_e_nao_perde_nada() {
    use std::os::unix::fs::PermissionsExt;
    let dir = std::env::temp_dir().join(format!("canto-teste-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    let mut s = Store::open(dir.clone()).unwrap();
    s.keys.insert(Pid::Claude, "segredo".into());
    s.save_keys();
    s.projects.push(canto::store::Project { id: "p".into(), name: "P".into(), ..Default::default() });
    s.save_projects();
    let mut c = Chat { id: "a".into(), project: Some("p".into()), messages: vec![msg(1, Role::User, "x"), msg(2, Role::Assistant, "y"), msg(3, Role::User, "z")], summary: "r".into(), summary_upto: 2, ..Default::default() };
    s.chats.push(c.clone());
    s.touch_chat("a");
    let mode = |f: &str| std::fs::metadata(dir.join(f)).unwrap().permissions().mode() & 0o777;
    assert_eq!((mode("chaves.json"), mode("."), mode("conversas/a.json")), (0o600, 0o700, 0o600));
    let mut s = Store::open(dir.clone()).unwrap();
    assert_eq!((s.keys[&Pid::Claude].as_str(), s.chats[0].messages.len()), ("segredo", 3));
    s.delete_project("p");
    assert_eq!(Store::open(dir.clone()).unwrap().chats[0].project, None);
    s.delete_chat("a");
    std::fs::write(dir.join("ajustes.json"), "{quebrado").unwrap();
    let s = Store::open(dir.clone()).unwrap();
    assert!(s.chats.is_empty() && s.problem.is_some() && dir.join("ajustes.ilegivel").exists());
    std::fs::remove_dir_all(&dir).unwrap();
    c.truncate(2);
    assert_eq!(c.summary, "r");
    c.truncate(1);
    assert_eq!((c.summary.as_str(), c.summary_upto), ("", 0));
}
