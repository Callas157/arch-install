mod comum;
use canto::{
    engine::{self, Answer, Cooldowns, Event, Job},
    providers::{self, Kind, Net, Pid},
    store::{Access, Call, Chat, GitHub, Message, Role, Round, Settings, Store},
    tools::{self, Desk},
    update, voice,
};
use std::{cell::RefCell, path::Path, sync::atomic::{AtomicBool, Ordering}, time::{Duration, Instant}};

fn msg(id: u64, role: Role, text: &str) -> Message {
    Message { id, role, text: text.into(), attachments: vec![], provider: None, model: String::new(), notice: String::new(), note: String::new(), rounds: vec![] }
}

fn job(keys: &[(Pid, &str)], messages: Vec<Message>) -> Job {
    Job {
        settings: Settings::default(),
        keys: keys.iter().map(|(p, k)| (*p, k.to_string())).collect(),
        models: Default::default(),
        chat: Chat { id: "c".into(), provider: Some(keys[0].0), messages, ..Default::default() },
        project: None,
        github: None,
    }
}

struct Out { text: String, who: Vec<Pid>, notice: String, summary: Option<(String, u64)>, failed: Vec<(Pid, Kind)>, done: bool, rounds: Vec<Round> }

fn run(j: &Job, net: &Net, cool: &Cooldowns) -> Out {
    let ev = RefCell::new(Vec::new());
    engine::run(j, net, cool, &AtomicBool::new(false), &|e| ev.borrow_mut().push(e));
    let mut o = Out { text: String::new(), who: vec![], notice: String::new(), summary: None, failed: vec![], done: false, rounds: vec![] };
    for e in ev.into_inner() {
        match e {
            Event::Start { pid, notice, .. } => { o.text.clear(); o.who.push(pid); o.notice = notice; }
            Event::Text(t) => o.text += &t,
            Event::Summary { text, upto } => o.summary = Some((text, upto)),
            Event::Done { .. } => o.done = true,
            Event::Failed(f) => o.failed = f.into_iter().map(|(p, e)| (p, e.kind)).collect(),
            Event::Round(r) => { o.text.clear(); o.rounds.push(r); }
            Event::Result { call, output, ok } => { let c = &mut o.rounds.last_mut().unwrap().calls[call]; (c.output, c.ok) = (output, Some(ok)); }
            Event::Ask { .. } | Event::Summarizing => {}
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

fn acting(keys: &[(Pid, &str)], access: Access) -> Job {
    let mut j = job(keys, vec![msg(1, Role::User, "olhe o sistema")]);
    j.settings.access = access;
    j
}

#[test]
fn qualquer_ia_age_no_computador_e_recebe_o_resultado() {
    let (net, log) = comum::start();
    for p in Pid::ALL {
        log.lock().unwrap().clear();
        let o = run(&acting(&[(p, "age")], Access::Full), &net, &Cooldowns::default());
        assert!(o.done && o.text.ends_with("**pronto**."), "{p:?}");
        let c = &o.rounds[0].calls[0];
        assert_eq!((o.rounds.len(), c.output.as_str(), c.ok), (1, "MARCA-42", Some(true)), "{p:?}");
        assert_eq!(o.rounds[0].text, if p == Pid::Claude { "Vou olhar." } else { "" });
        let sent = log.lock().unwrap().last().unwrap().1.clone();
        // O raciocínio assinado volta igual para quem o escreveu.
        assert_eq!(sent.contains("ASSINADO"), p != Pid::Grok, "{p:?} {sent}");
        assert!(sent.contains("id1") && sent.contains("atualizar_canto"));
    }
}

#[test]
fn se_uma_cai_no_meio_a_outra_continua_do_que_ja_foi_feito() {
    let (net, log) = comum::start();
    for p in Pid::ALL {
        for next in Pid::ALL.into_iter().filter(|n| *n != p) {
            let o = run(&acting(&[(p, "agecai"), (next, "boa")], Access::Full), &net, &Cooldowns::default());
            assert_eq!((o.who, o.done, o.rounds.len()), (vec![p, next], true, 1), "a ação não pode ser repetida");
            let sent = log.lock().unwrap().last().unwrap().1.clone();
            assert!(sent.contains("MARCA-42") && !sent.contains("ASSINADO"), "{p:?} → {next:?}: {sent}");
            assert_eq!(sent.contains("skip_thought_signature_validator"), next == Pid::Gemini);
        }
    }
}

#[test]
fn so_age_com_permissao() {
    let (net, log) = comum::start();
    let go = |access, answer| {
        let (asked, ok) = (RefCell::new(0), RefCell::new(None));
        engine::run(&acting(&[(Pid::Grok, "age")], access), &net, &Cooldowns::default(), &AtomicBool::new(false), &|e| match e {
            Event::Ask { reply, .. } => {
                *asked.borrow_mut() += 1;
                // Negada, a IA falsa pediria para sempre: a segunda vez passa.
                reply.send(if *asked.borrow() > 1 { Answer::Yes } else { answer }).unwrap();
            }
            Event::Result { ok: o, .. } => { ok.borrow_mut().get_or_insert(o); }
            _ => {}
        });
        (asked.into_inner(), ok.into_inner())
    };
    assert_eq!(go(Access::Ask, Answer::Yes), (1, Some(true)));
    assert_eq!(go(Access::Ask, Answer::No), (2, Some(false)));
    assert_eq!(go(Access::Full, Answer::No), (0, Some(true)));
    run(&acting(&[(Pid::Grok, "boa")], Access::Off), &net, &Cooldowns::default());
    let sent = log.lock().unwrap().last().unwrap().1.clone();
    assert!(!sent.contains("executar"), "sem acesso, a IA nem fica sabendo das ferramentas");
}

#[test]
fn acoes_antigas_seguem_na_conversa() {
    let (net, log) = comum::start();
    for p in Pid::ALL {
        let mut a = msg(2, Role::Assistant, "feito");
        a.rounds = vec![Round { text: String::new(), calls: vec![Call { id: "velho".into(), name: "executar".into(), args: serde_json::json!({"comando":"ls"}), output: "SAIDA-ANTIGA".into(), ok: Some(true) }] }];
        let j = job(&[(p, "boa")], vec![msg(1, Role::User, "liste"), a, msg(3, Role::User, "e agora?")]);
        assert!(run(&j, &net, &Cooldowns::default()).done);
        assert!(log.lock().unwrap().last().unwrap().1.contains("SAIDA-ANTIGA"));
    }
}

fn temp(name: &str) -> std::path::PathBuf {
    let d = std::env::temp_dir().join(format!("canto-{name}-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&d);
    std::fs::create_dir_all(&d).unwrap();
    d
}

#[test]
fn ferramentas() {
    let dir = temp("ferramentas");
    let (net, stop) = (Net::default(), AtomicBool::new(false));
    let hub = GitHub { token: "ghp_segredo".into(), login: "fulano".into(), id: 7 };
    let d = Desk { folder: dir.clone(), net: &net, github: Some(&hub), secrets: vec!["ghp_segredo".into(), "sk-ant-1234".into()], cancel: &stop };
    let call = |name: &str, args| d.run(&Call { name: name.into(), args, ..Default::default() });
    let sh = |c: &str, s: u64| call("executar", serde_json::json!({"comando":c,"segundos":s}));

    assert!(call("escrever_arquivo", serde_json::json!({"caminho":"a/b.txt","conteudo":"um\num\ndois"})).1);
    assert!(!call("editar_arquivo", serde_json::json!({"caminho":"a/b.txt","antigo":"um","novo":"x"})).1, "duas vezes: não adivinha");
    assert!(call("editar_arquivo", serde_json::json!({"caminho":"a/b.txt","antigo":"dois","novo":"três"})).1);
    assert_eq!(sh("cat a/b.txt; pwd", 5), (format!("um\num\ntrês{}", dir.display()), true));
    let (t, ok) = sh("echo antes; ls /nao-existe; exit 3", 5);
    assert!(!ok && t.contains("antes") && t.ends_with("[Terminou com o código 3.]"), "{t}");
    // Nenhuma chave escapa, e o git usa a do GitHub só lá.
    assert_eq!(sh("echo $GH_TOKEN sk-ant-1234", 5).0, "••• •••");
    assert!(sh("printf 'protocol=https\\nhost=github.com\\n\\n' | git credential fill", 5).0.contains("password=•••"));
    assert!(!sh("printf 'protocol=https\\nhost=exemplo.com\\n\\n' | git credential fill", 5).0.contains("password=•••"));
    // Sem terminal, nada fica esperando a pessoa digitar.
    assert_eq!(sh("read x; echo fim", 5).0, "fim");
    assert!(sh("test -t 0 || (exec </dev/tty) 2>/dev/null || echo sem", 5).0.contains("sem"));
    // Estoura o tempo e leva os filhos junto.
    let t0 = Instant::now();
    let (t, ok) = sh("(sleep 1.5; touch sobrou) & sleep 30", 1);
    assert!(!ok && t.contains("Passou de 1 s") && t0.elapsed() < Duration::from_secs(3));
    std::thread::sleep(Duration::from_millis(900));
    assert!(!dir.join("sobrou").exists());
    // Um programa deixado aberto não prende a resposta, e uma saída enorme não enche a memória.
    let t0 = Instant::now();
    assert!(sh("sleep 5 & echo ok", 10).1 && t0.elapsed() < Duration::from_secs(2));
    let big = sh("seq 1 2000000", 20).0;
    assert!(big.starts_with("1\n") && big.ends_with("2000000") && big.len() < 40_000);
    std::thread::scope(|s| {
        s.spawn(|| { std::thread::sleep(Duration::from_millis(200)); stop.store(true, Ordering::Relaxed) });
        let t0 = Instant::now();
        assert!(sh("sleep 20", 30).0.contains("Interrompido") && t0.elapsed() < Duration::from_secs(2));
    });
    assert_eq!(tools::shorten("áéí", 3), "áéí");
    std::fs::remove_dir_all(dir).unwrap();
}

#[test]
fn atualiza_so_com_programa_que_abre() {
    let dir = temp("atualiza");
    let new = Path::new(env!("CARGO_BIN_EXE_callas-canto"));
    let to = dir.join("callas-canto");
    assert!(update::install_file(&to, new).unwrap_err().contains("Central"));
    std::fs::create_dir(&to).unwrap();
    std::fs::write(to.join("callas-canto"), "velho").unwrap();
    std::fs::write(dir.join("script"), "#!/bin/sh\necho 9.9.9").unwrap();
    for bad in ["/bin/true", dir.join("script").to_str().unwrap(), "/nao-existe"] {
        update::install_file(&to, Path::new(bad)).unwrap_err();
        assert_eq!(std::fs::read(to.join("callas-canto")).unwrap(), b"velho", "{bad}");
        assert!(!to.join("callas-canto.novo").exists());
    }
    assert_eq!(update::install_file(&to, new).unwrap(), env!("CARGO_PKG_VERSION"));
    assert_eq!(std::fs::read(to.join("callas-canto.anterior")).unwrap(), b"velho");
    assert_eq!(std::fs::read_to_string(to.join("VERSION")).unwrap(), format!("{}\n", env!("CARGO_PKG_VERSION")));

    // A mesma coisa pela internet, com um pacote no formato do repositório.
    std::fs::write(to.join("callas-canto"), "velho").unwrap();
    std::fs::create_dir(dir.join("app")).unwrap();
    std::fs::copy(new, dir.join("app/callas-canto")).unwrap();
    let package = std::env::temp_dir().join(format!("canto-pacote-{}.tar.gz", std::process::id()));
    let made = std::process::Command::new("tar").args(["-I", "gzip -1", "-cf"]).arg(&package).arg("-C").arg(&dir).arg("app").status().unwrap();
    assert!(made.success());
    let (net, _) = comum::start();
    let done = update::install_published(&net, &to);
    std::fs::remove_file(&package).unwrap();
    assert_eq!(done.unwrap(), env!("CARGO_PKG_VERSION"));
    assert!(std::fs::read(to.join("callas-canto")).unwrap().starts_with(b"\x7fELF"));
    std::fs::remove_dir_all(dir).unwrap();
}

#[test]
fn github_e_download_da_voz_conferidos() {
    let (net, _) = comum::start();
    let g = providers::github(&net, "ghp_boa").unwrap();
    assert_eq!((g.login.as_str(), g.id), ("fulano", 77));
    assert!(providers::github(&net, "ruim").unwrap_err().contains("recusou"));
    let dir = temp("voz");
    let e = voice::model(false).download(&dir, &net.voice, &Default::default(), &AtomicBool::new(false)).unwrap_err();
    assert!(e.contains("defeito") && std::fs::read_dir(dir.join("voz")).unwrap().next().is_none());
    std::fs::remove_dir_all(dir).unwrap();
}

/// Com CANTO_VOZ (modelo) e CANTO_FALA (áudio cru), confere o reconhecimento de verdade.
#[test]
fn entende_portugues() {
    assert!(voice::Ear::default().listen(Path::new("/nao-existe"), &[0.0; 32_000]).unwrap_err().contains("Não ouvi"));
    let (Ok(model), Ok(speech)) = (std::env::var("CANTO_VOZ"), std::env::var("CANTO_FALA")) else { return };
    let r = voice::Recording::start(&[vec!["nao-existe".into()], vec!["cat".into(), speech]]).unwrap();
    std::thread::sleep(Duration::from_millis(500));
    let t0 = Instant::now();
    let t = voice::Ear::default().listen(Path::new(&model), &r.finish()).unwrap();
    eprintln!("{:?}: {t}", t0.elapsed());
    assert!(t.contains("projeto") && t.contains("GitHub"), "{t}");
}
