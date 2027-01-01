use canto::{app::{App, Bg}, providers::Net, store::{self, Store}, update};
use eframe::egui;
use std::{
    fs::{self, File, TryLockError},
    io::{Read, Write},
    os::unix::net::{UnixListener, UnixStream},
    time::Duration,
};

/// A glibc 2.43 deu versão nova a esta função, e um programa compilado nela não
/// abriria em distribuições um pouco mais antigas. Com a nossa, tanto faz.
#[unsafe(no_mangle)]
pub extern "C" fn atan2f(y: f32, x: f32) -> f32 {
    f64::from(y).atan2(f64::from(x)) as f32
}

struct Janela(App);

impl eframe::App for Janela {
    fn ui(&mut self, ui: &mut egui::Ui, _: &mut eframe::Frame) {
        self.0.ui(ui);
    }
    fn clear_color(&self, _: &egui::Visuals) -> [f32; 4] {
        [0.0; 4] // O que sobra fora dos cantos arredondados é transparente.
    }
    fn on_exit(&mut self, _: Option<&eframe::glow::Context>) {
        self.0.close();
    }
}

fn fail(text: &str) -> ! {
    eprintln!("{text}");
    rfd::MessageDialog::new().set_level(rfd::MessageLevel::Error).set_title("Central IA").set_description(text).show();
    std::process::exit(1)
}

fn main() {
    let arg = std::env::args().nth(1).unwrap_or_default();
    if arg == "--version" {
        println!("{}", env!("CARGO_PKG_VERSION"));
        return;
    }
    let dir = store::data_dir();
    if arg == "--sair" {
        if let Ok(mut s) = UnixStream::connect(dir.join("chamar.sock")) {
            let _ = s.write_all(b"sair");
        }
        return;
    }
    let st = Store::open(dir.clone()).unwrap_or_else(|e| fail(&format!("Não consegui abrir {}: {e}", dir.display())));
    // Uma janela só: duas gravando nos mesmos arquivos apagariam uma à outra.
    let lock = File::create(dir.join("aberto")).unwrap_or_else(|e| fail(&format!("Não consegui abrir a Central IA: {e}")));
    let door = dir.join("chamar.sock");
    match lock.try_lock() {
        Ok(()) => {}
        Err(TryLockError::WouldBlock) => {
            let _ = UnixStream::connect(&door);
            return;
        }
        Err(TryLockError::Error(e)) => fail(&format!("Não consegui abrir a Central IA: {e}")),
    }
    let _ = fs::remove_file(&door);
    let listener = UnixListener::bind(&door).ok();

    let options = eframe::NativeOptions {
        viewport: egui::ViewportBuilder::default()
            .with_title("Central IA")
            .with_app_id("callas-canto")
            .with_decorations(false)
            .with_transparent(true)
            .with_inner_size([1180.0, 780.0])
            .with_min_inner_size([480.0, 420.0]),
        ..Default::default()
    };
    let done = eframe::run_native(
        "callas-canto",
        options,
        Box::new(move |cc| {
            let app = App::new(&cc.egui_ctx, st, Net::default());
            let (tx, ctx) = (app.bg.0.clone(), cc.egui_ctx.clone());
            std::thread::spawn(move || {
                update::watch(&Net::default(), &update::folder(), |m| {
                    let _ = tx.send(m);
                    ctx.request_repaint();
                });
            });
            if let Some(l) = listener {
                let (tx, ctx) = (app.bg.0.clone(), cc.egui_ctx.clone());
                std::thread::spawn(move || {
                    for mut s in l.incoming().flatten() {
                        let mut order = String::new();
                        let _ = s.set_read_timeout(Some(Duration::from_secs(1)));
                        let _ = s.read_to_string(&mut order);
                        let _ = tx.send(if order == "sair" { Bg::Quit } else { Bg::Focus });
                        ctx.request_repaint();
                    }
                });
            }
            Ok(Box::new(Janela(app)))
        }),
    );
    let _ = fs::remove_file(&door);
    drop(lock);
    if let Err(e) = done {
        fail(&format!("Não consegui abrir a janela: {e}"));
    }
    if update::RESTART.load(std::sync::atomic::Ordering::Relaxed) {
        update::restart();
    }
}
