mod comum;
use canto::{
    copilot,
    engine::{self, Answer, Cooldowns, Event, Job},
    plugins,
    providers::{self, Kind, ModelInfo, Net, Pid},
    store::{Access, Call, Chat, GitHub, Message, Project, Role, Round, Settings, Store},
    tools::{self, Desk},
    update, voice,
};
use std::{cell::RefCell, path::Path, sync::atomic::{AtomicBool, AtomicU32, Ordering}, time::{Duration, Instant}};

/// As que respondem pela internet com chave. O Copilot, pelo programa dele, tem os próprios testes.
const APIS: [Pid; 4] = [Pid::Claude, Pid::Openai, Pid::Gemini, Pid::Grok];

fn msg(id: u64, role: Role, text: &str) -> Message {
    Message { id, role, text: text.into(), attachments: vec![], provider: None, model: String::new(), notice: String::new(), note: String::new(), rounds: vec![], seconds: 0 }
}

fn job(keys: &[(Pid, &str)], messages: Vec<Message>) -> Job {
    Job {
        settings: Settings::default(),
        keys: keys.iter().map(|(p, k)| (*p, k.to_string())).collect(),
        models: Default::default(),
        chat: Chat { id: "c".into(), provider: Some(keys[0].0), messages, ..Default::default() },
        project: None,
        github: None,
        plugins: vec![],
        data: std::env::temp_dir(),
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
            Event::Failed(f) => o.failed = f.into_iter().inspect(|f| println!("{}", f.1.message)).map(|(p, e)| (p, e.kind)).collect(),
            Event::Round(r) => { o.text.clear(); o.rounds.push(r); }
            Event::Result { call, output, ok } => { let c = &mut o.rounds.last_mut().unwrap().calls[call]; (c.output, c.ok) = (output, Some(ok)); }
            Event::Ask { .. } | Event::Used { .. } | Event::Fetching(_) | Event::Summarizing => {}
        }
    }
    o
}

#[test]
fn cada_ia_responde() {
    let (net, _) = comum::start();
    for p in APIS {
        let o = run(&job(&[(p, "boa")], vec![msg(1, Role::User, "oi")]), &net, &Cooldowns::default());
        assert!(o.done, "{p:?}");
        assert!(o.text.ends_with("Tudo certo, **pronto**."), "{p:?}: {}", o.text);
    }
}

#[test]
fn atualizacao_copiada_da_central_volta_para_a_mesma_ia() {
    let report = |who: &str| format!("Abriu errado.\n[Atualização da Central Callas OS 4.3.36]\r\nFeita por: {who}\r\n\nPara a IA");
    assert_eq!(engine::update_author(&report("Grok 4.7")), Some("Grok 4.7"));
    assert_eq!(engine::update_author("Feita por: Grok 4.7"), None);
    let (net, _) = comum::start();
    let mut j = job(&[(Pid::Claude, "boa"), (Pid::Grok, "boa"), (Pid::Copilot, "x")], vec![msg(1, Role::User, "oi")]);
    for p in [Pid::Claude, Pid::Grok] {
        j.models.insert(p, providers::list_models(&net, p, "boa").unwrap());
    }
    j.models.insert(Pid::Copilot, vec![ModelInfo { name: "Claude Opus 5.6".into(), ..ModelInfo::guess(Pid::Copilot, "claude-opus-5.6") }]);
    let same = |who: &str, j: &Job| engine::same_ai(who, &j.settings, &j.keys, &j.models);
    for (p, models) in &j.models {
        for m in models {
            assert_eq!(same(&engine::signature(*p, m), &j), Some((*p, m.id.clone())), "a assinatura volta para quem assinou");
        }
    }
    assert_eq!(same("Claude Sonnet 5.6 e Grok 4.7", &j), Some((Pid::Grok, "grok-4.7".into())));
    assert_eq!(same("Gemini 3.8 Pro", &j), None);
    assert_eq!(same("não informado", &j), None);
    // Sem a chave do Claude, o mesmo modelo ainda existe pelo Copilot.
    j.keys.remove(&Pid::Claude);
    assert_eq!(same("Claude Opus 5.6", &j), Some((Pid::Copilot, "claude-opus-5.6".into())));
    let told = |repo: &str| tools::briefing(Path::new("/tmp"), true, None, repo, "Grok 4.7");
    assert!(told("").contains("Feita por: Grok 4.7") && told("Callas157/arch-install").contains("Feita por: Grok 4.7"));
    assert!(!told("fulano/outro").contains("Feita por"));
}

#[test]
fn cada_erro_e_reconhecido_e_a_proxima_assume_com_a_conversa_inteira() {
    let (net, log) = comum::start();
    for p in APIS {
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
    let keys: Vec<_> = APIS.iter().map(|p| (*p, "limite")).collect();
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
    for p in APIS {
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
    for p in APIS {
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
    for p in APIS {
        for next in APIS.into_iter().filter(|n| *n != p) {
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
    for p in APIS {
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
    let d = Desk { folder: dir.clone(), net: &net, github: Some(&hub), repo: "", secrets: vec!["ghp_segredo".into(), "sk-ant-1234".into()], cancel: &stop, plugins: vec![], data: &dir };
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

fn dictate(command: &str, model: &Path, seconds: f32) -> (Vec<String>, Result<String, String>, Duration) {
    let (tx, rx) = std::sync::mpsc::channel();
    let recorder = vec![vec!["nao-existe".into()], vec!["sh".into(), "-c".into(), command.into()]];
    let mut d = voice::Dictation::start(&recorder, Default::default(), model.into(), || {}, move |r| tx.send(r).unwrap()).unwrap();
    let (t0, mut seen) = (Instant::now(), vec![]);
    while t0.elapsed().as_secs_f32() < seconds {
        std::thread::sleep(Duration::from_millis(20));
        if seen.last() != Some(&d.text()) {
            seen.push(d.text());
        }
    }
    d.stop();
    let t0 = Instant::now();
    (seen, rx.recv_timeout(Duration::from_secs(60)).unwrap(), t0.elapsed())
}

#[test]
fn barras_seguem_o_som_e_silencio_nao_vira_texto() {
    let r = voice::Recording::start(&[vec!["sh".into(), "-c".into(), "head -c 40000 /dev/zero; head -c 60000 /dev/urandom; head -c 20000 /dev/zero; sleep 9".into()]]).unwrap();
    std::thread::sleep(Duration::from_millis(300));
    let wave = r.wave(1000);
    assert!(wave.len() > 60 && wave[0] < 0.1 && wave[wave.len() / 4] > 0.9, "{wave:?}");
    let (_, end, _) = dictate("head -c 128000 /dev/zero; sleep 9", Path::new("/nao-existe"), 0.4);
    assert!(end.unwrap_err().contains("Não ouvi"));
}

/// Com CANTO_VOZ (modelo) e CANTO_FALA (áudio cru), confere o ditado de verdade, na velocidade da fala.
#[test]
fn escreve_enquanto_a_pessoa_fala() {
    let (Ok(model), Ok(speech)) = (std::env::var("CANTO_VOZ"), std::env::var("CANTO_FALA")) else { return };
    let seconds = std::fs::metadata(&speech).unwrap().len() as f32 / 32_000.0;
    let paced = format!("exec 3<'{speech}'; for n in $(seq {}); do dd bs=3200 count=1 <&3 2>/dev/null; sleep 0.1; done; sleep 30", (seconds * 10.0) as u32 + 1);
    let (seen, end, wait) = dictate(&paced, Path::new(&model), seconds * 1.1);
    for t in &seen {
        eprintln!("… {t}");
    }
    let t = end.unwrap();
    eprintln!("depois de parar: {wait:?}\n{t}");
    assert!(seen.len() > 4, "o texto tem de aparecer durante a fala");
    assert!(t.contains("projeto") && t.contains("GitHub"), "{t}");
}

#[test]
fn plugin_vale_so_para_a_ia_dele() {
    let (net, log) = comum::start();
    let dir = temp("plugins");
    let source = plugins::from_link(&net, "https://github.com/dono/repo/tree/main/pasta").unwrap();
    assert_eq!((source.name.as_str(), source.commit.len()), ("pasta", 40));
    let p = plugins::install(&net, &dir, Pid::Grok, source).unwrap();
    assert_eq!(p.skills.iter().map(|s| s.name.as_str()).collect::<Vec<_>>(), ["desenhar", "revisar"]);
    let e = plugins::install(&net, &dir, Pid::Grok, plugins::Source { repo: "a/b".into(), folders: vec!["nada".into()], ..Default::default() });
    assert!(e.is_err() && std::fs::read_dir(dir.join("plugins")).unwrap().count() == 1, "o que não serve não fica");

    let read = |args| plugins::read(&[&p], &dir, &args);
    assert!(read(serde_json::json!({"habilidade":"desenhar"})).unwrap().contains("PASSO-UNICO"));
    assert!(read(serde_json::json!({"habilidade":"desenhar","arquivo":"extra/dica.md"})).unwrap().contains("DICA-1"));
    // Um atalho dentro do plugin não abre o resto do computador.
    std::os::unix::fs::symlink("/etc/passwd", plugins::folder(&dir, &p.id).join("pasta/skills/desenhar/extra/senhas")).unwrap();
    for bad in ["../../../../../../../etc/passwd", "/etc/passwd", "extra/senhas", "nada"] {
        assert!(read(serde_json::json!({"habilidade":"desenhar","arquivo":bad})).is_err(), "{bad}");
    }
    for pid in APIS {
        let mut j = job(&[(pid, "boa")], vec![msg(1, Role::User, "Oi")]);
        (j.plugins, j.data) = (vec![p.clone()], dir.clone());
        j.settings.access = Access::Off;
        log.lock().unwrap().clear();
        assert!(run(&j, &net, &Cooldowns::default()).done);
        let sent = log.lock().unwrap()[0].1.clone();
        let has = sent.contains("usar_habilidade") && sent.contains("Faz desenhos.");
        assert_eq!(has, pid == Pid::Grok, "{pid:?}");
    }
    let mut st = Store::open(dir.clone()).unwrap();
    st.plugins.push(p.clone());
    st.save_plugins();
    st.spend(Pid::Grok, 5);
    st.spend(Pid::Grok, 7);
    let mut st = Store::open(dir.clone()).unwrap();
    assert_eq!((st.plugins.len(), st.spent(Pid::Grok), st.spent(Pid::Claude)), (1, (12, 12), (0, 0)));
    st.remove_plugin(&p.id);
    assert!(st.plugins.is_empty() && !plugins::folder(&dir, &p.id).exists());
    std::fs::remove_dir_all(dir).unwrap();
}

#[test]
fn projeto_trabalha_so_no_repositorio_dele() {
    let (mut net, log) = comum::start();
    let list = providers::repos(&net, "ghp_boa").unwrap();
    assert_eq!(list.iter().map(|r| (r.name.as_str(), r.private)).collect::<Vec<_>>(), [("fulano/sistema-linux", false), ("fulano/programa-windows", true), ("amigo/site", false)]);
    assert!(providers::repos(&net, "ruim").is_err());

    // Um "GitHub" em disco. O apóstrofo confere que a pasta não vira comando.
    let dir = temp("repo d'agua");
    let remote = dir.join("remoto/fulano/sistema-linux.git");
    std::fs::create_dir_all(&remote).unwrap();
    let git = |args: &[&str], at: &Path| assert!(std::process::Command::new("git").args(args).current_dir(at).output().unwrap().status.success(), "{args:?}");
    git(&["init", "-q", "-b", "main"], &remote);
    std::fs::write(remote.join("LEIA"), "oi").unwrap();
    git(&["add", "."], &remote);
    git(&["-c", "user.name=a", "-c", "user.email=a@b", "commit", "-qm", "x"], &remote);
    // O endereço vai entre aspas simples, e o do GitHub nunca tem uma: aqui usa-se um atalho.
    let link = std::env::temp_dir().join(format!("canto-remoto-{}", std::process::id()));
    std::os::unix::fs::symlink(dir.join("remoto"), &link).unwrap();
    net.github_git = format!("file://{}", link.display());

    let mut j = job(&[(Pid::Claude, "boa")], vec![msg(1, Role::User, "Oi")]);
    j.data = dir.clone();
    j.github = Some(GitHub { token: "ghp_segredo".into(), login: "fulano".into(), id: 7 });
    j.project = Some(Project { repo: "fulano/sistema-linux".into(), ..Default::default() });
    assert!(run(&j, &net, &Cooldowns::default()).done);
    let folder = dir.join("repositorios/fulano/sistema-linux");
    assert!(folder.join("LEIA").is_file() && std::fs::read_dir(folder.parent().unwrap()).unwrap().count() == 1, "baixa sozinho e não deixa sobra");
    let sent = log.lock().unwrap().last().unwrap().1.clone();
    assert!(sent.contains("SÓ com o repositório fulano/sistema-linux") && sent.contains("repositorios/fulano/sistema-linux") && !sent.contains("ainda não existe"));

    // Sem conseguir baixar, a conversa segue e a IA sabe o que houve.
    j.project.as_mut().unwrap().repo = "fulano/programa-windows".into();
    assert!(run(&j, &net, &Cooldowns::default()).done);
    assert!(log.lock().unwrap().last().unwrap().1.contains("ainda não existe"));
    assert_eq!(std::fs::read_dir(folder.parent().unwrap()).unwrap().count(), 1);

    // A pasta da própria pessoa vale quando é mesmo desse repositório.
    let mine = dir.join("minha");
    std::fs::create_dir_all(&mine).unwrap();
    git(&["init", "-q"], &mine);
    git(&["remote", "add", "origin", "https://github.com/fulano/sistema-linux.git"], &mine);
    let mut p = Project { folder: mine.display().to_string(), repo: "fulano/sistema-linux".into(), ..Default::default() };
    assert_eq!(tools::project_folder(&dir, Some(&p)), mine);
    p.repo = "fulano/linux".into();
    assert_eq!(tools::project_folder(&dir, Some(&p)), dir.join("repositorios/fulano/linux"), "nome parecido é outro repositório");
    for bad in ["../x", "a/../b", "a/b/c", "a/b'; rm x", "-a/b", "a", ""] {
        assert!(!tools::valid_repo(bad), "{bad}");
    }

    // A chave não sai para nenhum outro repositório.
    let (hub, stop) = (j.github.clone().unwrap(), AtomicBool::new(false));
    let d = Desk { folder: dir.clone(), net: &net, github: Some(&hub), repo: "fulano/sistema-linux", secrets: vec!["ghp_segredo".into()], cancel: &stop, plugins: vec![], data: &dir };
    let key = |repo: &str| d.run(&Call { name: "executar".into(), args: serde_json::json!({"comando": format!("printf 'url=https://github.com/{repo}\\n\\n' | git credential fill")}), ..Default::default() }).0.contains("password=•••");
    assert!(key("fulano/sistema-linux.git") && key("fulano/sistema-linux"));
    assert!(!key("fulano/programa-windows.git") && !key("fulano/sistema-linux-2.git") && !key(""));
    std::fs::remove_file(link).unwrap();
    std::fs::remove_dir_all(dir).unwrap();
}

/// Um computador com o Copilot de mentira se comportando de um jeito, e o que ele recebeu.
fn with_copilot(net: &Net, how: &str) -> Net {
    Net { copilot: comum::copilot(how), ..net.clone() }
}

fn received(net: &Net, method: &str) -> Vec<serde_json::Value> {
    let all = std::fs::read_to_string(net.copilot.join("pedidos")).unwrap();
    all.lines().map(|l| serde_json::from_str::<serde_json::Value>(l).unwrap()).filter(|v| v["method"] == method).map(|v| v["params"].clone()).collect()
}

#[test]
fn copilot_entra_pelo_navegador_e_conversa() {
    let net = with_copilot(&comum::start().0, "boa");
    assert_eq!(copilot::list_models(&net).unwrap_err().kind, Kind::Auth);
    let (percent, cancel) = (AtomicU32::new(0), AtomicBool::new(false));
    let (who, models) = copilot::login(&net, &percent, &cancel).unwrap();
    assert_eq!((who.as_str(), percent.load(Ordering::Relaxed)), ("fulano", copilot::BROWSER));
    assert_eq!(models.iter().map(|m| (m.id.as_str(), m.context)).collect::<Vec<_>>(), [("auto", 128_000), ("claude-sonnet-5.6", 200_000)]);
    assert_eq!(copilot::secrets(&net.copilot), [format!("gho_{}", "S3nha".repeat(8))]);

    let used = RefCell::new(None);
    let mut j = job(&[(Pid::Copilot, "fulano")], vec![msg(1, Role::User, "o código é 7391"), msg(2, Role::Assistant, "anotado"), msg(3, Role::User, "qual era?")]);
    j.settings.preferences = "PREFIRO-CURTO".into();
    engine::run(&j, &net, &Cooldowns::default(), &cancel, &|e| {
        if let Event::Used { tokens, limit, .. } = e {
            used.replace(Some((tokens, limit.unwrap().used)));
        }
    });
    assert_eq!(used.into_inner(), Some((1234, 0.6)));
    let (c, s) = (&received(&net, "session.create")[0], &received(&net, "session.send")[0]);
    assert!(c["systemMessage"]["content"].as_str().unwrap().contains("PREFIRO-CURTO") && c["systemMessage"]["mode"] == "replace");
    assert!(c["tools"]["availableTools"] == serde_json::json!(["custom:*"]), "as ações próprias do Copilot não passam pela permissão daqui");
    let sent = s["prompt"].as_str().unwrap();
    assert!(sent.contains("7391") && sent.contains("anotado") && sent.ends_with("qual era?"));
    assert_eq!(std::fs::read_dir(net.copilot.join("conta/session-state")).unwrap().count(), 0, "a conversa não fica guardada com ele");
    copilot::forget(&net.copilot);
    assert!(!net.copilot.exists());
}

#[test]
fn copilot_recusado_cancelado_ou_com_download_ruim() {
    let (net, _) = comum::start();
    let go = |net: &Net, cancel: bool| copilot::login(net, &AtomicU32::new(0), &AtomicBool::new(cancel)).unwrap_err();
    let e = go(&with_copilot(&net, "recusa"), false);
    assert!(e.kind == Kind::Auth && e.message.contains("access denied"));
    assert_eq!(go(&with_copilot(&net, "demora"), true).kind, Kind::Stopped);
    // Sem o programa, ele é baixado; o que chega diferente do conferido não é usado.
    let empty = Net { copilot: temp("copilot-vazio"), ..net.clone() };
    let e = go(&empty, false);
    assert!(e.kind == Kind::Offline && e.message.contains("defeito"), "{}", e.message);
    assert_eq!(std::fs::read_dir(&empty.copilot).unwrap().count(), 0);
}

#[test]
fn copilot_age_uma_acao_de_cada_vez_na_mesma_conversa() {
    let net = with_copilot(&comum::start().0, "age");
    let o = run(&acting(&[(Pid::Copilot, "fulano")], Access::Full), &net, &Cooldowns::default());
    assert!(o.done && o.text.ends_with("**pronto**."), "{:?}", o.failed);
    assert_eq!(o.rounds[0].text, "Vou olhar.");
    assert_eq!(o.rounds.iter().flat_map(|r| &r.calls).map(|c| c.output.trim()).collect::<Vec<_>>(), ["um-42", "dois-42"]);
    assert_eq!(received(&net, "session.create").len(), 1, "não recomeça a conversa a cada ação");
    let results = received(&net, "session.tools.handlePendingToolCall");
    assert_eq!(results.iter().map(|r| r["result"]["textResultForLlm"].as_str().unwrap().trim()).collect::<Vec<_>>(), ["um-42", "dois-42"]);
}

#[test]
fn copilot_falha_e_outra_assume_e_ele_assume_de_outra() {
    let (net, log) = comum::start();
    for (how, kind) in [("limite", Kind::Limit), ("cota", Kind::Limit), ("errada", Kind::Auth), ("fora", Kind::Offline), ("cai", Kind::Offline), ("modelo", Kind::Model), ("pequena", Kind::Context)] {
        let net = with_copilot(&net, how);
        let o = run(&job(&[(Pid::Copilot, "fulano"), (Pid::Grok, "boa")], vec![msg(1, Role::User, "é 7391")]), &net, &Cooldowns::default());
        assert!(o.done && o.who == [Pid::Copilot, Pid::Grok] && o.notice.contains(kind.reason()), "{how}: {}", o.notice);
        assert!(log.lock().unwrap().last().unwrap().1.contains("7391"));
    }
    let o = run(&acting(&[(Pid::Claude, "agecai"), (Pid::Copilot, "fulano")], Access::Full), &net, &Cooldowns::default());
    assert!(o.done && o.who == [Pid::Claude, Pid::Copilot] && o.rounds.len() == 1);
    assert!(received(&net, "session.send")[0]["prompt"].as_str().unwrap().contains("MARCA-42"));
}

/// O programa oficial de verdade, com a IA de mentira no lugar da conta:
/// `CANTO_COPILOT=/caminho/copilot cargo test --test motor -- --ignored oficial`.
#[test]
#[ignore]
fn copilot_oficial_conversa_e_age() {
    for (key, rounds) in [("boa", 0), ("age", 1)] {
        let (net, log) = comum::start();
        // O servidor falso escolhe a resposta pela chave.
        let net = Net { copilot: comum::copilot_program(&format!("{} {key}", net.grok), "copilot-oficial.py"), ..net };
        let o = run(&acting(&[(Pid::Copilot, "fulano")], Access::Full), &net, &Cooldowns::default());
        assert!(o.done && o.text.ends_with("**pronto**."), "{key}: {:?}", o.failed);
        assert_eq!(o.rounds.len(), rounds);
        let sent = log.lock().unwrap().last().unwrap().1.clone();
        let v: serde_json::Value = serde_json::from_str(&sent).unwrap();
        let mut names: Vec<_> = v["tools"].as_array().unwrap().iter().map(|t| t["function"]["name"].as_str().unwrap().to_string()).collect();
        let mut ours: Vec<_> = tools::all().iter().map(|t| t.name.to_string()).collect();
        (names.sort(), ours.sort());
        assert_eq!(names, ours, "só as ações daqui");
        assert!(v["messages"][0]["content"].as_str().unwrap().starts_with("Você é um assistente dentro da Central IA"));
        assert!(rounds == 0 || sent.contains("MARCA-42"));
        copilot::forget(&net.copilot);
    }
}

/// Precisa de internet: `cargo test --test motor -- --ignored catalogo`.
/// `CANTO_ESPELHO` troca o endereço do codeload quando a rede passa por um proxy.
#[test]
#[ignore]
fn catalogo_inteiro_instala_de_verdade() {
    let dir = std::env::temp_dir().join(format!("canto-catalogo-{}", std::process::id()));
    let mut net = canto::providers::Net::default();
    if let Ok(mirror) = std::env::var("CANTO_ESPELHO") {
        net.github_files = mirror;
    }
    for (pid, source) in plugins::catalog() {
        let name = source.name.clone();
        let p = plugins::install(&net, &dir, pid, source).unwrap_or_else(|e| panic!("{name}: {e}"));
        println!("{pid:?} {name}: {}", p.skills.len());
        for s in &p.skills {
            plugins::read(&[&p], &dir, &serde_json::json!({"habilidade": s.name})).unwrap_or_else(|e| panic!("{name}/{}: {e}", s.name));
        }
    }
    std::fs::remove_dir_all(dir).unwrap();
}
