//! Usa a janela como uma pessoa: clica, digita e confere o que aparece.
//! As fotos vão para target/fotos.
mod comum;
use canto::{app::{App, Bg, Tab, View, Voice}, providers::{Net, Pid}, store::{Access, Store}};
use eframe::egui::{self, Key, Modifiers, accesskit::Role};
use egui_kittest::{Harness, kittest::Queryable};
use std::{path::PathBuf, time::Duration};

type H = Harness<'static, App>;

fn open(name: &str, net: Net, prepare: impl FnOnce(&mut Store)) -> (H, PathBuf) {
    let dir = std::env::temp_dir().join(format!("canto-janela-{}-{name}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    let mut st = Store::open(dir.clone()).unwrap();
    prepare(&mut st);
    let mut h: H = Harness::builder().with_size([1180.0, 780.0]).with_max_steps(40).with_context_setup(|ctx| {
        canto::theme::setup(ctx);
        canto::theme::apply(ctx, true);
    }).build_ui_state(
        move |ui, app: &mut App| app.ui(ui),
        App::new(&egui::Context::default(), st, net),
    );
    h.ctx.set_missing_glyph_policy(egui::MissingGlyphPolicy::Tofu);
    h.run_steps(3);
    (h, dir)
}

fn settle(h: &mut H) {
    for _ in 0..300 {
        h.step();
        if h.state().runs.values().all(|r| r.ask.is_some()) && h.state().checking.is_empty() {
            break;
        }
        std::thread::sleep(Duration::from_millis(10));
    }
    h.run_steps(4);
}

fn photo(h: &mut H, name: &str) {
    std::fs::create_dir_all("target/fotos").unwrap();
    h.render().unwrap().save(format!("target/fotos/{name}.png")).unwrap();
}

fn click(h: &mut H, label: &str) {
    h.get_by_label(label).click();
    h.run_steps(4);
}

fn write(h: &mut H, text: &str) {
    h.event(egui::Event::Text(text.into()));
    h.run_steps(2);
}

const KEYS: [(Pid, &str); 4] = [(Pid::Claude, "limite"), (Pid::Openai, "boa"), (Pid::Gemini, "boa"), (Pid::Grok, "boa")];

fn keys(st: &mut Store, net: &Net) {
    for (p, k) in KEYS {
        st.keys.insert(p, k.into());
        st.models.insert(p, canto::providers::list_models(net, p, "boa").unwrap());
    }
    st.settings.name = "Teste".into();
}

#[test]
fn primeira_vez_coloca_chave_e_conversa() {
    let (net, _) = comum::start();
    let (mut h, dir) = open("primeira", net, |_| {});
    photo(&mut h, "1-inicio-sem-chave");
    click(&mut h, "Conectar as IAs");
    for (n, key) in [(0, "errada"), (0, "boa")] {
        let f = h.get_all_by_role(Role::PasswordInput).nth(n).expect("campo de chave");
        f.click();
        h.run_steps(3);
        h.key_press_modifiers(Modifiers::COMMAND, Key::A);
        h.run_steps(2);
        // Como quem copia do site: colado com Ctrl+V, com espaço e quebra de linha.
        h.event(egui::Event::Paste(format!(" {key}\n")));
        h.run_steps(2);
        h.get_all_by_label("Salvar").next().unwrap().click();
        h.run_steps(2);
        settle(&mut h);
        if key == "errada" {
            assert!(h.state().st.keys.is_empty() && h.state().key_state[&Pid::Claude].is_err());
            photo(&mut h, "2-chave-recusada");
        }
    }
    assert_eq!(h.state().st.keys[&Pid::Claude], "boa");
    // Ver, copiar e trocar a chave guardada.
    click(&mut h, "Ver chave de Claude");
    assert!(h.query_by_label("boa").is_some());
    h.get_by_label("Copiar chave de Claude").click();
    let mut copied = false;
    for _ in 0..3 {
        h.step();
        copied |= h.output().platform_output.commands.iter().any(|c| matches!(c, egui::OutputCommand::CopyText(t) if t == "boa"));
    }
    assert!(copied);
    click(&mut h, "Trocar");
    photo(&mut h, "15-chave-visivel");
    click(&mut h, "Trocar");
    photo(&mut h, "3-chaves");
    click(&mut h, "Nova conversa");
    write(&mut h, "Olá, tudo bem? Ação e coração");
    h.key_press(Key::Enter);
    h.run_steps(2);
    settle(&mut h);
    let c = &h.state().st.chats[0];
    assert_eq!(c.messages.len(), 2);
    assert_eq!(c.title, "Olá, tudo bem? Ação e coração");
    assert_eq!(c.messages[1].provider, Some(Pid::Claude));
    std::fs::remove_dir_all(dir).unwrap();
}

#[test]
fn limite_troca_de_ia_e_a_conversa_segue() {
    let (net, log) = comum::start();
    let n2 = net.clone();
    let (mut h, dir) = open("troca", net, |s| keys(s, &n2));
    photo(&mut h, "4-inicio");
    write(&mut h, "Faça uma função em Rust que soma dois números");
    h.key_press(Key::Enter);
    h.run_steps(2);
    settle(&mut h);
    let m = &h.state().st.chats[0].messages[1];
    assert_eq!(m.provider, Some(Pid::Openai));
    assert!(m.notice.contains("Claude atingiu o limite de uso"));
    write(&mut h, "agora explique");
    h.key_press(Key::Enter);
    h.run_steps(2);
    settle(&mut h);
    assert_eq!(h.state().st.chats[0].messages.len(), 4);
    assert!(log.lock().unwrap().last().unwrap().1.contains("soma dois números"));
    // Resposta rica, para ver código, tabela e lista.
    let id = h.state().st.chats[0].id.clone();
    h.state_mut().st.chat_mut(&id).unwrap().messages[3].text = "## Como funciona\n\nA função `soma` recebe **dois números** e devolve o total → [documentação](https://doc.rust-lang.org) ✅\n\n```rust\n/// Soma dois números.\nfn soma(a: i32, b: i32) -> i32 {\n    let total = a + b; // sem ponto e vírgula no fim\n    total\n}\n```\n\n1. Declare os tipos\n2. Some\n   - aceita negativos\n\n| Tipo | Faixa |\n|---|---|\n| `i8` | -128 a 127 |\n| `i32` | dois bilhões |\n\n> Em *debug*, estouro causa pânico.".into();
    h.run_steps(4);
    photo(&mut h, "5-conversa");
    h.get_by_label_contains("Escolher IA").click();
    h.run_steps(4);
    photo(&mut h, "6-escolher-ia");
    h.key_press(Key::Escape);
    h.run_steps(3);
    // Refazer troca a resposta, não acumula.
    h.get_all_by_label("Gerar outra resposta").last().unwrap().click();
    h.run_steps(2);
    settle(&mut h);
    assert_eq!(h.state().st.chats[0].messages.len(), 4);
    // Editar a primeira apaga o que vem depois.
    h.get_all_by_label("Editar mensagem").next().unwrap().click();
    h.run_steps(4);
    h.key_press_modifiers(Modifiers::COMMAND, Key::A);
    h.run_steps(2);
    write(&mut h, "outra pergunta");
    click(&mut h, "Salvar e reenviar");
    settle(&mut h);
    let c = &h.state().st.chats[0];
    assert_eq!((c.messages.len(), c.messages[0].text.as_str()), (2, "outra pergunta"));
    // Fixar, renomear e excluir pelo menu da lateral.
    let title = c.title.clone();
    let menu = format!("Opções de {title}");
    click(&mut h, &menu);
    photo(&mut h, "7-menu");
    click(&mut h, "Fixar");
    assert!(h.state().st.chats[0].pinned);
    click(&mut h, &menu);
    click(&mut h, "Renomear");
    h.key_press_modifiers(Modifiers::COMMAND, Key::A);
    h.run_steps(2);
    write(&mut h, "Soma em Rust");
    photo(&mut h, "8-renomear");
    click(&mut h, "Salvar");
    assert_eq!(h.state().st.chats[0].title, "Soma em Rust");
    click(&mut h, "Opções de Soma em Rust");
    click(&mut h, "Excluir");
    assert_eq!(h.state().st.chats.len(), 1, "tem de confirmar antes");
    click(&mut h, "Excluir");
    assert!(h.state().st.chats.is_empty() && Store::open(dir.clone()).unwrap().chats.is_empty());
    std::fs::remove_dir_all(dir).unwrap();
}

#[test]
fn colar_imagem_e_botao_colar() {
    let (net, _) = comum::start();
    let (mut h, dir) = open("colar", net, |_| {});
    h.event(egui::Event::PasteImage(std::sync::Arc::new(egui::ColorImage::filled([30, 20], egui::Color32::RED))));
    for _ in 0..100 {
        h.step();
        std::thread::sleep(Duration::from_millis(5));
    }
    let files = &h.state().drafts["novo"].files;
    assert_eq!((files.len(), files[0].mime.as_str()), (1, "image/png"));
    h.state_mut().view = View::Settings;
    h.state_mut().tab = Tab::Ai;
    h.run_steps(4);
    h.get_all_by_label("Colar").next().unwrap().click();
    h.step();
    let asked = h.output().viewport_output.values().any(|v| v.commands.contains(&egui::ViewportCommand::RequestPaste));
    h.run_steps(2);
    h.event(egui::Event::Paste("sk-123".into()));
    h.run_steps(2);
    assert_eq!(h.state().key_inputs[&Pid::Claude], "sk-123", "o campo tem de estar pronto para receber; pedido: {asked}");
    std::fs::remove_dir_all(dir).unwrap();
}

#[test]
fn projeto_com_instrucoes_e_tema_claro() {
    let (net, log) = comum::start();
    let n2 = net.clone();
    let (mut h, dir) = open("projeto", net, |s| keys(s, &n2));
    click(&mut h, "Projetos");
    click(&mut h, "Novo projeto");
    write(&mut h, "Callas OS");
    click(&mut h, "Criar projeto");
    let View::Project(id) = h.state().view.clone() else { panic!("devia abrir o projeto") };
    {
        let p = h.state_mut().st.project_mut(&id).unwrap();
        p.instructions = "Responda curto, INSTRUCAO-X.".into();
        p.description = "Sistema para jogos".into();
        p.files.push(canto::store::Attachment { name: "notas.md".into(), mime: String::new(), data: "ARQUIVO-Y".into() });
    }
    write(&mut h, "Oi");
    h.key_press(Key::Enter);
    h.run_steps(2);
    settle(&mut h);
    let sent = log.lock().unwrap().last().unwrap().1.clone();
    assert!(sent.contains("INSTRUCAO-X") && sent.contains("ARQUIVO-Y"));
    assert_eq!(h.state().st.chats[0].project.as_ref(), Some(&id));
    h.state_mut().view = View::Project(id.clone());
    h.run_steps(4);
    photo(&mut h, "9-projeto");
    click(&mut h, "Projetos");
    photo(&mut h, "10-projetos");
    h.state_mut().view = View::Settings;
    h.state_mut().tab = Tab::General;
    h.run_steps(4);
    click(&mut h, "Claro");
    photo(&mut h, "11-ajustes-claro");
    h.state_mut().tab = Tab::Ai;
    h.run_steps(4);
    photo(&mut h, "12-ias-claro");
    let c = h.state().st.chats[0].id.clone();
    h.state_mut().view = View::Chat(c);
    h.set_size(egui::vec2(560.0, 620.0));
    h.run_steps(5);
    photo(&mut h, "13-estreita-clara");
    std::fs::remove_dir_all(dir).unwrap();
}

#[test]
fn todas_no_limite_mostra_o_motivo_e_parar_guarda_o_pedaco() {
    let (net, _) = comum::start();
    let n2 = net.clone();
    let (mut h, dir) = open("todas", net, |s| {
        keys(s, &n2);
        for k in s.keys.values_mut() {
            *k = "limite".into();
        }
    });
    write(&mut h, "oi");
    h.key_press(Key::Enter);
    h.run_steps(2);
    settle(&mut h);
    let id = h.state().st.chats[0].id.clone();
    let e = &h.state().errors[&id];
    assert!(KEYS.iter().all(|k| e.contains(k.0.name())));
    photo(&mut h, "14-todas-no-limite");
    for k in h.state_mut().st.keys.values_mut() {
        *k = "boa".into();
    }
    click(&mut h, "Tentar de novo");
    settle(&mut h);
    assert_eq!(h.state().st.chats[0].messages.len(), 2);
    std::fs::remove_dir_all(dir).unwrap();
}

#[test]
fn pede_permissao_mostra_o_que_fez_e_guarda() {
    let (net, _) = comum::start();
    let n2 = net.clone();
    let (mut h, dir) = open("permissao", net, |s| {
        keys(s, &n2);
        s.keys.insert(Pid::Claude, "age".into());
    });
    write(&mut h, "Veja o sistema");
    h.key_press(Key::Enter);
    h.run_steps(2);
    settle(&mut h);
    assert!(h.query_by_label_contains("Claude está esperando você… ").is_some());
    photo(&mut h, "16-permissao");
    h.get_by_label("Permitir sempre").click();
    h.run_steps(1);
    for run in h.state_mut().runs.values_mut() {
        run.ask = None;
        run.start -= Duration::from_secs(72);
    }
    h.step();
    assert!(h.query_by_label_contains("Claude está trabalhando… 1 min 12 s").is_some());
    photo(&mut h, "16b-trabalhando");
    settle(&mut h);
    assert_eq!(h.state().st.settings.access, Access::Full);
    let saved = Store::open(dir.clone()).unwrap();
    let m = saved.chats[0].messages[1].clone();
    assert_eq!((m.rounds[0].calls[0].output.as_str(), m.rounds[0].text.as_str()), ("MARCA-42", "Vou olhar."));
    h.get_by_label_contains("Trabalhou por").click();
    h.run_steps(4);
    h.get_by_label_contains("Ação: ").click();
    h.run_steps(4);
    photo(&mut h, "17-acao-aberta");
    // Com acesso total não pergunta mais.
    h.state_mut().focus = true;
    h.run_steps(2);
    write(&mut h, "De novo");
    h.key_press(Key::Enter);
    h.run_steps(2);
    settle(&mut h);
    assert_eq!(h.state().st.chats[0].messages.len(), 4);
    h.get_by_label_contains("Acesso ao computador").click();
    h.run_steps(4);
    photo(&mut h, "18-acesso");
    std::fs::remove_dir_all(dir).unwrap();
}

#[test]
fn barra_lateral_biblioteca_plugins_e_limite() {
    let (net, _) = comum::start();
    let known = net.clone();
    let (mut h, dir) = open("lateral", net, |st| {
        keys(st, &known);
        st.keys.insert(Pid::Claude, "boa".into());
    });
    photo(&mut h, "30-lateral-vazia");
    write(&mut h, "Oi");
    h.key_press(Key::Enter);
    h.run_steps(2);
    settle(&mut h);
    let app = h.state_mut();
    assert_eq!(app.st.spent(Pid::Claude).0, 1234);
    assert!((app.limits[&Pid::Claude].used - 0.6).abs() < 0.01);
    let made = dir.join("relatorio.md");
    std::fs::write(&made, "x").unwrap();
    let call = canto::store::Call { name: "escrever_arquivo".into(), output: format!("{} gravado, 1 linhas.", made.display()), ok: Some(true), args: serde_json::json!({"resumo":"Escrevendo o relatório"}), ..Default::default() };
    let png = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFBQIAX8jx0gAAAABJRU5ErkJggg==";
    let c = &mut app.st.chats[0];
    c.pinned = true;
    c.messages[1].rounds.push(canto::store::Round { text: String::new(), calls: vec![call] });
    c.messages[1].seconds = 72;
    c.messages[0].attachments.push(canto::store::Attachment { name: "foto.png".into(), mime: "image/png".into(), data: png.into() });
    for (n, pinned) in [("Callas OS", true), ("Site novo", false)] {
        app.st.projects.push(canto::store::Project { id: n.into(), name: n.into(), pinned, ..Default::default() });
    }
    h.run_steps(4);
    assert!(h.query_by_label("Trabalhou por 1 min 12 s").is_some());
    click(&mut h, "Limite de uso");
    photo(&mut h, "31-limite");
    h.key_press(Key::Escape);
    h.run_steps(2);
    click(&mut h, "Biblioteca");
    photo(&mut h, "32-biblioteca");
    assert!(h.query_by_label_contains("relatorio.md").is_some() && h.query_by_label_contains("foto.png").is_some());
    click(&mut h, "Imagens");
    assert!(h.query_by_label_contains("relatorio.md").is_none());
    click(&mut h, "Plugins");
    click(&mut h, "Grok");
    click(&mut h, "Instalar Superpowers");
    for _ in 0..200 {
        h.step();
        if h.state().installing.is_empty() { break; }
        std::thread::sleep(Duration::from_millis(5));
    }
    // O pacote falso não tem nada fora das pastas: entra por completo.
    h.run_steps(3);
    assert!(h.state().st.plugins.len() == 1 && h.state().st.plugins[0].pid == Pid::Grok);
    photo(&mut h, "33-plugins");
    click(&mut h, "Usar Superpowers");
    assert!(!Store::open(dir.clone()).unwrap().plugins[0].on);
    click(&mut h, "Remover Superpowers");
    assert!(h.state().st.plugins.is_empty());
    std::fs::remove_dir_all(dir).unwrap();
}

#[test]
fn ditado_para_no_campo_ou_vai_direto() {
    let (net, _) = comum::start();
    let known = net.clone();
    let (mut h, dir) = open("ditado-envia", net, |st| keys(st, &known));
    let model = canto::voice::model(false).path(&dir);
    std::fs::create_dir_all(model.parent().unwrap()).unwrap();
    std::fs::write(&model, "").unwrap();
    // Os dois jeitos de enviar: o botão e o Enter. Sem nada ouvido, nada é enviado.
    for button in [true, false] {
        h.state_mut().recorders = vec![vec!["sh".into(), "-c".into(), "head -c 64000 /dev/zero; sleep 9".into()]];
        h.key_press_modifiers(Modifiers::COMMAND, Key::D);
        h.run_steps(3);
        std::thread::sleep(Duration::from_millis(100));
        h.run_steps(2);
        photo(&mut h, "20b-ouvindo-com-ia");
        if button { click(&mut h, "Enviar") } else { h.key_press(Key::Enter) }
        for _ in 0..200 {
            h.step();
            if h.state().voice.is_none() { break; }
            std::thread::sleep(Duration::from_millis(5));
        }
        h.run_steps(2);
        assert!(h.state().voice.is_none() && h.query_by_label_contains("Não ouvi nada").is_some());
        assert!(h.state().st.chats.is_empty());
    }
    let ctx = h.ctx.clone();
    h.state_mut().heard(&ctx, "novo", "primeira parte", false);
    h.run_steps(2);
    assert!(h.state().st.chats.is_empty() && h.state().drafts["novo"].text == "primeira parte");
    h.state_mut().before = "primeira parte".into();
    h.state_mut().heard(&ctx, "novo", "e o resto", true);
    h.run_steps(2);
    settle(&mut h);
    assert_eq!(h.state().st.chats[0].messages[0].text, "primeira parte e o resto");
    assert!(h.state().drafts["novo"].text.is_empty() && h.state().st.chats[0].messages.len() == 2);
    std::fs::remove_dir_all(dir).unwrap();
}

#[test]
fn dita_conecta_github_e_mostra_ajustes_do_computador() {
    let (net, _) = comum::start();
    let (mut h, dir) = open("ditado", net, |_| {});
    click(&mut h, "Falar em vez de digitar (Ctrl+D)");
    photo(&mut h, "19-ativar-ditado");
    click(&mut h, "Baixar e falar");
    for _ in 0..200 {
        h.step();
        if h.state().voice.is_none() { break; }
        std::thread::sleep(Duration::from_millis(5));
    }
    assert!(h.state().voice.is_none(), "download com defeito não pode começar a gravar");
    // Com o modelo no lugar: grava, mostra e avisa quando não ouve nada.
    let model = canto::voice::model(false).path(&dir);
    std::fs::create_dir_all(model.parent().unwrap()).unwrap();
    std::fs::write(&model, "").unwrap();
    h.state_mut().recorders = vec![vec!["sh".into(), "-c".into(), "head -c 64000 /dev/zero; sleep 9".into()]];
    h.key_press_modifiers(Modifiers::COMMAND, Key::D);
    h.run_steps(3);
    std::thread::sleep(Duration::from_millis(200));
    h.run_steps(2);
    photo(&mut h, "20-ouvindo");
    assert!(h.query_by_label("Parar").is_some());
    // Sem IA com chave não há para quem enviar.
    h.key_press(Key::Enter);
    h.run_steps(2);
    assert!(matches!(h.state().voice, Some((_, Voice::Recording(_)))));
    h.key_press(Key::Escape);
    h.run_steps(2);
    assert!(h.state().voice.is_none());
    h.state_mut().recorders = vec![vec!["sh".into(), "-c".into(), "head -c 64000 /dev/zero; sleep 9".into()]];
    h.key_press_modifiers(Modifiers::COMMAND, Key::D);
    h.run_steps(3);
    std::thread::sleep(Duration::from_millis(200));
    click(&mut h, "Parar");
    std::thread::sleep(Duration::from_millis(200));
    h.run_steps(3);
    photo(&mut h, "21-nao-ouvi");
    assert!(h.state().voice.is_none() && h.query_by_label_contains("Não ouvi nada").is_some());

    // Depois do ditado, continua-se a escrever do fim.
    h.state_mut().drafts.entry("novo".into()).or_default().text = "ditado".into();
    h.state_mut().focus = true;
    h.run_steps(3);
    write(&mut h, " e mais");
    assert_eq!(h.state().drafts["novo"].text, "ditado e mais");

    h.state_mut().view = View::Settings;
    h.state_mut().tab = Tab::Computer;
    h.state_mut().github_input = " ghp_boa ".into();
    h.run_steps(4);
    photo(&mut h, "22-computador");
    click(&mut h, "Conectar");
    for _ in 0..100 {
        h.step();
        if h.state().st.github.is_some() { break; }
        std::thread::sleep(Duration::from_millis(5));
    }
    assert_eq!(Store::open(dir.clone()).unwrap().github.unwrap().login, "fulano");
    h.state_mut().ready = Some("9.9.9".into());
    h.run_steps(4);
    photo(&mut h, "23-github-e-reiniciar");
    std::fs::remove_dir_all(dir).unwrap();
}

#[test]
fn projeto_escolhe_repositorio_e_tem_menu_e_configuracoes() {
    let (net, log) = comum::start();
    let n2 = net.clone();
    let (mut h, dir) = open("repositorio", net, |s| {
        keys(s, &n2);
        s.github = Some(canto::store::GitHub { token: "ghp_boa".into(), login: "fulano".into(), id: 77 });
    });
    let listed = |h: &mut H| {
        for _ in 0..200 {
            h.step();
            if matches!(h.state().repos, Some(Ok(_))) { break; }
            std::thread::sleep(Duration::from_millis(10));
        }
        h.run_steps(4);
    };
    // Projeto novo, já com ícone e repositório.
    click(&mut h, "Criar um projeto");
    write(&mut h, "Callas Linux");
    click(&mut h, "Ícone linux");
    click(&mut h, "Repositório: Escolher repositório");
    listed(&mut h);
    photo(&mut h, "40-escolher-repositorio");
    click(&mut h, "sistema-linux");
    assert!(h.query_by_label("Repositório: sistema-linux").is_some());
    photo(&mut h, "41-projeto-novo");
    click(&mut h, "Criar projeto");
    let View::Project(id) = h.state().view.clone() else { panic!("devia abrir o projeto") };
    let p = h.state().st.project(&id).unwrap().clone();
    assert_eq!((p.repo.as_str(), p.icon.as_str()), ("fulano/sistema-linux", "linux"));
    photo(&mut h, "42-projeto-com-repositorio");

    // Troca pelo campo de mensagem, e a conversa nova já vai com ele.
    h.get_all_by_label("Repositório: sistema-linux").next().unwrap().click();
    h.run_steps(4);
    click(&mut h, "programa-windows · privado");
    assert_eq!(h.state().st.project(&id).unwrap().repo, "fulano/programa-windows");
    h.state_mut().focus = true;
    h.run_steps(2);
    write(&mut h, "Oi");
    h.key_press(Key::Enter);
    h.step();
    h.state_mut().view = View::New;
    settle(&mut h);
    assert!(log.lock().unwrap().last().unwrap().1.contains("SÓ com o repositório fulano/programa-windows"));
    // Terminou fora da tela: fica como não lida até abrir.
    let chat = h.state().st.chats[0].id.clone();
    assert!(h.state().st.chats[0].unread);

    // Menu do botão direito.
    click(&mut h, "Criar um projeto");
    write(&mut h, "Callas Windows");
    click(&mut h, "Criar projeto");
    let names = |h: &H| h.state().st.projects.iter().map(|p| p.name.clone()).collect::<Vec<_>>();
    assert_eq!(names(&h), ["Callas Windows", "Callas Linux"]);
    h.get_by_label("Callas Linux").click_secondary();
    h.run_steps(4);
    photo(&mut h, "43-menu-do-projeto");
    click(&mut h, "Mover para cima");
    assert_eq!(names(&h), ["Callas Linux", "Callas Windows"]);
    click(&mut h, "Opções de Callas Linux");
    click(&mut h, "Marcar como lido");
    assert!(!h.state().st.chats[0].unread);
    click(&mut h, "Opções de Callas Linux");
    click(&mut h, "Marcar como não lido");
    assert!(h.state().st.project(&id).unwrap().unread);
    click(&mut h, "Callas Linux");
    assert!(!h.state().st.project(&id).unwrap().unread, "abrir é ler");
    click(&mut h, "Opções de Callas Linux");
    click(&mut h, "Mudar nome");
    h.state_mut().dialog = Some(canto::app::Dialog::RenameProject(id.clone(), "Linux novo".into()));
    click(&mut h, "Salvar");
    click(&mut h, "Opções de Linux novo");
    click(&mut h, "Configurações do projeto");
    photo(&mut h, "44-configuracoes-do-projeto");
    click(&mut h, "Cancelar");

    // A conversa do projeto também mostra o repositório, e cabe na janela estreita.
    h.state_mut().view = View::Chat(chat);
    h.run_steps(4);
    assert!(h.query_by_label("Repositório: programa-windows").is_some());
    photo(&mut h, "45-conversa-do-projeto");
    h.set_size(egui::vec2(560.0, 620.0));
    h.run_steps(5);
    photo(&mut h, "46-estreita");
    let saved = Store::open(dir.clone()).unwrap();
    assert_eq!((saved.projects[0].name.as_str(), saved.projects[0].repo.as_str()), ("Linux novo", "fulano/programa-windows"));
    std::fs::remove_dir_all(dir).unwrap();
}

#[test]
fn projeto_troca_o_modelo_para_comecar() {
    let (net, _) = comum::start();
    let n2 = net.clone();
    let (mut h, dir) = open("modelo", net, |s| {
        keys(s, &n2);
        s.settings.last = Some(Pid::Claude);
        s.settings.models.insert(Pid::Claude, "claude-opus-5-6".into());
        s.projects.push(canto::store::Project {
            id: "p1".into(),
            name: "CallasOs".into(),
            provider: Some(Pid::Openai),
            model: "gpt-6.2-sol".into(),
            ..Default::default()
        });
        s.chats.push(canto::store::Chat { id: "dentro".into(), title: "Conversa do projeto".into(), project: Some("p1".into()), ..Default::default() });
        s.chats.push(canto::store::Chat { id: "fora".into(), title: "Conversa solta".into(), ..Default::default() });
    });
    h.run_steps(4);
    assert!(h.query_by_label("Conversa solta").is_some(), "a conversa solta sumiu dos recentes");
    assert!(h.query_by_label("Conversa do projeto").is_none(), "a conversa do projeto vazou para os recentes");
    h.state_mut().view = View::Project("p1".into());
    h.run_steps(4);
    assert!(h.query_by_label("Escolher IA: gpt-6.2-sol").is_some(), "devia mostrar o modelo salvo do projeto");
    assert!(h.query_by_label("Threads").is_some(), "a aba Threads devia estar na direita");
    photo(&mut h, "47-threads");
    click(&mut h, "Contexto");
    photo(&mut h, "49-contexto");
    click(&mut h, "Threads");
    click(&mut h, "Escolher IA: gpt-6.2-sol");
    h.run_steps(2);
    click(&mut h, "Começar com Grok");
    h.run_steps(3);
    assert!(h.query_by_label("Escolher IA: grok-4.7").is_some(), "a escolha não ficou no botão");
    let p = h.state().st.project("p1").unwrap();
    assert_eq!((p.provider, p.model.as_str()), (Some(Pid::Grok), "grok-4.7"));
    // A conversa nova nasce no modelo escolhido, não no Opus do limite, e fica nesta tela.
    h.state_mut().focus = true;
    h.run_steps(2);
    write(&mut h, "Oi");
    h.key_press(Key::Enter);
    h.step();
    let chat = &h.state().st.chats[0];
    assert_eq!((chat.provider, chat.model.as_str()), (Some(Pid::Grok), "grok-4.7"));
    assert!(matches!(h.state().view, View::Project(_)), "a conversa saiu da tela do projeto");
    assert_eq!(h.state().project_chat.as_deref(), Some(chat.id.as_str()));
    h.run_steps(6);
    photo(&mut h, "48-conversa-na-tela");
    std::fs::remove_dir_all(dir).unwrap();
}

#[test]
fn copilot_entra_com_a_conta_e_sai() {
    let (mut net, _) = comum::start();
    net.copilot = comum::copilot("demora");
    let folder = net.copilot.clone();
    let (mut h, dir) = open("copilot", net, |_| {});
    h.state_mut().view = View::Settings;
    h.state_mut().tab = Tab::Ai;
    h.run_steps(3);
    h.get_by_label("Entrar com o GitHub").scroll_to_me();
    h.run_steps(8);
    photo(&mut h, "50-copilot-sem-conta");
    // Desistir no meio não deixa erro na tela.
    click(&mut h, "Entrar com o GitHub");
    std::thread::sleep(Duration::from_millis(600));
    h.run_steps(3);
    assert!(h.query_by_label("Confirme no navegador que abriu…").is_some());
    photo(&mut h, "51-copilot-confirmando");
    click(&mut h, "Cancelar");
    settle(&mut h);
    assert!(h.state().key_state.is_empty() && h.query_by_label("Entrar com o GitHub").is_some());
    std::fs::write(folder.join("como"), "recusa").unwrap();
    click(&mut h, "Entrar com o GitHub");
    settle(&mut h);
    assert!(h.state().key_state[&Pid::Copilot].as_ref().unwrap_err().contains("access denied"));
    photo(&mut h, "52-copilot-recusado");

    std::fs::write(folder.join("como"), "boa").unwrap();
    click(&mut h, "Entrar com o GitHub");
    settle(&mut h);
    assert_eq!(h.state().st.keys[&Pid::Copilot], "fulano");
    photo(&mut h, "53-copilot-conectado");
    click(&mut h, "Nova conversa");
    write(&mut h, "Oi");
    h.key_press(Key::Enter);
    h.run_steps(2);
    settle(&mut h);
    let m = &h.state().st.chats[0].messages[1];
    assert!(m.provider == Some(Pid::Copilot) && m.text.ends_with("**pronto**.") && m.model == "Copilot automático");
    click(&mut h, "Limite de uso");
    assert!(h.query_by_label("60% usado").is_some() && h.query_by_label("Cota do mês").is_some());
    photo(&mut h, "54-copilot-cota");

    h.key_press(Key::Escape);
    h.state_mut().view = View::Settings;
    h.run_steps(3);
    h.get_by_label("Sair do Copilot").scroll_to_me();
    h.run_steps(8);
    click(&mut h, "Sair do Copilot");
    photo(&mut h, "55-copilot-sair");
    click(&mut h, "Sair");
    assert!(h.state().st.keys.is_empty() && !folder.exists());
    std::fs::remove_dir_all(dir).unwrap();
}

#[test]
fn atualizacao_colada_escolhe_quem_corrige() {
    let (net, _) = comum::start();
    let (mut h, _) = open("correcao", net.clone(), |st| {
        keys(st, &net);
        st.settings.last = Some(Pid::Gemini);
    });
    write(&mut h, "[Atualização da Central Callas OS 4.3.36]\nFeita por: Grok 4.7\n\nPara a IA que receber este texto: esta atualização precisa de correção.\n\nAtualizar a Central\nNão concluído");
    h.run_steps(3);
    h.get_by_label_contains("A mesma IA vai corrigir");
    h.get_by_label("Escolher IA: grok-4.7");
    photo(&mut h, "correcao-mesma-ia");
    click(&mut h, "Passar para outra IA");
    h.get_by_label_contains("Quem vai corrigir é");
    assert!(h.query_by_label("Escolher IA: grok-4.7").is_none());
    photo(&mut h, "correcao-outra-ia");
    click(&mut h, "Usar a mesma IA");
    click(&mut h, "Enviar mensagem");
    settle(&mut h);
    let st = &h.state().st;
    let chat = st.chats.last().unwrap();
    assert_eq!((chat.provider, chat.model.as_str()), (Some(Pid::Grok), "grok-4.7"));
    assert_eq!(chat.messages[1].provider, Some(Pid::Grok));
    assert_eq!(st.settings.last, Some(Pid::Gemini), "a escolha vale só para este pedido");
}

#[test]
fn fecha_no_meio_pergunta_e_retoma_ao_abrir() {
    let (net, _) = comum::start();
    let n2 = net.clone();
    let (mut h, dir) = open("retoma", net.clone(), |s| {
        keys(s, &n2);
        s.keys.insert(Pid::Claude, "age".into());
        s.settings.last = Some(Pid::Claude);
        s.save_keys();
    });
    write(&mut h, "Veja o sistema");
    h.key_press(Key::Enter);
    h.run_steps(2);
    settle(&mut h); // espera a pessoa deixar a ação
    let id = h.state().st.chats[0].id.clone();
    assert!(h.state().runs.contains_key(&id));
    // A versão nova chega no meio do trabalho: avisa, e reiniciar pergunta antes.
    h.state().bg.0.send(Bg::Ready("9.0.0".into())).unwrap();
    h.run_steps(3);
    photo(&mut h, "aviso-no-canto");
    h.state().bg.0.send(Bg::Focus).unwrap();
    h.run_steps(3);
    assert!(!h.state().leaving, "chamar pelo ícone não interrompe a IA");
    click(&mut h, "Reiniciar agora");
    h.get_by_label("Há uma operação em andamento");
    photo(&mut h, "operacao-em-andamento");
    click(&mut h, "Cancelar");
    assert!(h.state().runs.contains_key(&id) && !h.state().leaving);
    h.input_mut().viewports.get_mut(&egui::ViewportId::ROOT).unwrap().events.push(egui::ViewportEvent::Close);
    h.run_steps(2);
    click(&mut h, "Fechar mesmo assim");
    assert!(h.state().leaving);
    h.state_mut().close();
    drop(h);

    // Aberto de novo, continua sozinho com o que já tinha feito.
    let st = Store::open(dir.clone()).unwrap();
    assert_eq!(st.chat(&id).unwrap().working.as_ref().unwrap().done.as_ref().unwrap().rounds.len(), 1);
    let app = App::new(&egui::Context::default(), st, net.clone());
    assert!(app.runs.contains_key(&id));
    let m = &app.st.chat(&id).unwrap().messages;
    assert_eq!(m.iter().map(|m| m.text.as_str()).collect::<Vec<_>>()[2], "Continue de onde parou.");
    assert!(m[1].rounds[0].calls[0].output.contains("confira antes de repetir") && m[1].note.contains("fechou"));
    drop(app); // um fechamento brusco, sem close(): o disco ainda sabe que havia trabalho
    let mut st = Store::open(dir.clone()).unwrap();
    st.chat_mut(&id).unwrap().working.as_mut().unwrap().tries = 3;
    let app = App::new(&egui::Context::default(), st, net);
    assert!(app.runs.is_empty(), "não insiste para sempre");
    std::fs::remove_dir_all(dir).unwrap();
}

#[test]
fn depois_de_atualizar_mostra_as_novidades_com_atalho() {
    let (net, _) = comum::start();
    let n2 = net.clone();
    let (mut h, dir) = open("novidades", net, |s| {
        keys(s, &n2);
        s.settings.seen.clear();
    });
    assert_eq!(canto::update::news()[0].versao, env!("CARGO_PKG_VERSION"), "falta a versão nova em novidades.json");
    h.get_by_label_contains("A Central IA foi atualizada para a versão");
    photo(&mut h, "novidades");
    h.get_by_label("Abrir GitHub Copilot").scroll_to_me();
    h.run_steps(20);
    click(&mut h, "Abrir GitHub Copilot");
    h.run_steps(20);
    h.get_by_label("Entrar com o GitHub");
    photo(&mut h, "novidades-copilot");
    assert_eq!(h.state().st.settings.seen, env!("CARGO_PKG_VERSION"));
    // Sem nada em andamento, chamar pelo ícone já abre a versão nova.
    h.state().bg.0.send(Bg::Ready("9.0.0".into())).unwrap();
    h.state().bg.0.send(Bg::Focus).unwrap();
    h.run_steps(3);
    assert!(h.state().leaving);
    canto::update::RESTART.store(false, std::sync::atomic::Ordering::Relaxed);
    std::fs::remove_dir_all(dir).unwrap();
}
