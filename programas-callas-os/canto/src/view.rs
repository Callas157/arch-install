//! O desenho da janela. Cada tela só lê o estado e devolve ações.

use crate::{
    app::{Act, App, Dialog, Kind, NEW, Tab, View, Voice, project_key},
    copilot,
    engine::{self, Answer},
    providers::{ModelInfo, Pid},
    store::{self, Access, Attachment, Call, Message, Role, Round},
    theme::*,
    tools, update, voice,
};
use eframe::egui::{self, *};
use std::{collections::BTreeSet, sync::atomic::Ordering, time::Duration};

const COLUMN: f32 = 740.0;
/// Canto da janela, altura da faixa de cima e largura dos três botões dela.
const ROUND: u8 = 14;
const BAR: f32 = 42.0;
const BUTTONS: f32 = 112.0;

/// Conteúdo centralizado, com largura de leitura.
fn column<R>(ui: &mut Ui, max: f32, add: impl FnOnce(&mut Ui) -> R) -> R {
    let w = (ui.available_width() - 40.0).min(max).max(120.0);
    let side = ((ui.available_width() - w) / 2.0).max(0.0);
    ui.horizontal_top(|ui| {
        ui.spacing_mut().item_spacing.x = 0.0;
        ui.add_space(side);
        ui.vertical(|ui| {
            ui.set_width(w);
            ui.spacing_mut().item_spacing.x = 8.0;
            add(ui)
        })
        .inner
    })
    .inner
}

fn toggle(ui: &mut Ui, on: &mut bool, name: &str) -> Response {
    let c = pal(ui);
    let (rect, mut r) = ui.allocate_exact_size(vec2(38.0, 22.0), Sense::click());
    if r.clicked() {
        *on = !*on;
        r.mark_changed();
    }
    let v = *on;
    r.widget_info(|| WidgetInfo::selected(egui::Role::CheckBox, true, v, name));
    let t = ui.ctx().animate_bool(r.id, v);
    ui.painter().rect_filled(rect, 11.0, if v { c.accent } else { c.line });
    let x = egui::lerp(rect.left() + 11.0..=rect.right() - 11.0, t);
    ui.painter().circle_filled(pos2(x, rect.center().y), 8.0, Color32::WHITE);
    r.on_hover_text(name)
}

fn wait(d: Duration) -> String {
    let s = d.as_secs() + 1;
    match s {
        0..60 => format!("{s} s"),
        60..3600 => format!("{} min", s.div_ceil(60)),
        _ => format!("{} h", s.div_ceil(3600)),
    }
}

/// Tempo de trabalho, como numa conversa: "1 min 12 s".
fn lasted(s: u64) -> String {
    match s {
        0..60 => format!("{s} s"),
        60..3600 => format!("{} min {} s", s / 60, s % 60),
        _ => format!("{} h {} min", s / 3600, s % 3600 / 60),
    }
}

/// Quando algo volta: só a hora se for hoje, senão também o dia.
fn when(time: u64) -> String {
    let ([_, m, d, h, min, week], [_, m0, d0, ..]) = (store::local(time), store::local(store::now()));
    if (m, d) == (m0, d0) {
        return format!("às {h:02}:{min:02}");
    }
    let name = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"][week as usize];
    format!("{name}, {d}/{m}, às {h:02}:{min:02}")
}

fn amount(n: u64) -> String {
    match n {
        0..1_000 => n.to_string(),
        1_000..1_000_000 => format!("{} mil", n / 1_000),
        _ => format!("{:.1} mi", n as f64 / 1e6).replace('.', ","),
    }
}

/// O desenho do aplicativo girando enquanto a IA trabalha.
fn working(ui: &Ui, at: Pos2) {
    let t = ui.input(|i| i.time) as f32;
    let breath = 0.5 + 0.5 * (t * 3.0).sin();
    for n in 0..4 {
        let way = Vec2::angled(t * 1.4 + n as f32 * std::f32::consts::FRAC_PI_2);
        ui.painter().circle_filled(at + way * (4.0 + 1.3 * breath), 2.9 - 0.5 * breath, pal(ui).accent);
    }
    ui.ctx().request_repaint_after(Duration::from_millis(33));
}

/// Anel que enche conforme o limite é gasto.
fn ring(ui: &Ui, at: Pos2, radius: f32, used: f32, color: Color32) {
    ui.painter().circle_stroke(at, radius, Stroke::new(2.5, pal(ui).line));
    let n = (used.clamp(0.0, 1.0) * 48.0).ceil() as usize;
    if n > 0 {
        let line = (0..=n).map(|i| at + radius * Vec2::angled(used * std::f32::consts::TAU * i as f32 / n as f32 - std::f32::consts::FRAC_PI_2));
        ui.painter().add(Shape::line(line.collect(), Stroke::new(2.5, color)));
    }
}

fn title(ui: &mut Ui, text: &str) {
    ui.label(RichText::new(text).font(serif(28.0)));
}

fn muted(ui: &mut Ui, text: impl Into<String>) {
    let c = pal(ui);
    let label = Label::new(RichText::new(text).font(sans(13.0)).color(c.faint)).wrap();
    // Nos menus tudo ocupa a largura toda, e isso esticaria os espaços do texto.
    if ui.layout().horizontal_justify() {
        ui.with_layout(Layout::top_down(Align::LEFT), |ui| ui.add(label));
    } else {
        ui.add(label);
    }
}

/// Botão direito num campo de texto.
fn paste_menu(r: &Response) {
    Popup::context_menu(r).show(|ui| {
        ui.set_width(150.0);
        if row(ui, Some(Icon::Copy), "Colar", false, None).clicked() {
            paste_into(r);
            ui.close();
        }
    });
}

fn paste_into(r: &Response) {
    r.request_focus();
    r.ctx.send_viewport_cmd(ViewportCommand::RequestPaste);
}

/// Sem a moldura do sistema, as bordas que redimensionam são nossas.
fn resize_edges(ui: &mut Ui, whole: Rect) {
    use ResizeDirection as D;
    let (e, k) = (5.0, 16.0);
    let (a, b) = (whole.min, whole.max);
    let r = |x0, y0, x1, y1| Rect::from_min_max(pos2(x0, y0), pos2(x1, y1));
    // Os cantos por último, para ganhar das bordas.
    let all = [
        (D::North, r(a.x, a.y, b.x, a.y + e), CursorIcon::ResizeNorth),
        (D::South, r(a.x, b.y - e, b.x, b.y), CursorIcon::ResizeSouth),
        (D::West, r(a.x, a.y, a.x + e, b.y), CursorIcon::ResizeWest),
        (D::East, r(b.x - e, a.y, b.x, b.y), CursorIcon::ResizeEast),
        (D::NorthWest, r(a.x, a.y, a.x + k / 2.0, a.y + k / 2.0), CursorIcon::ResizeNorthWest),
        (D::NorthEast, r(b.x - k / 2.0, a.y, b.x, a.y + k / 2.0), CursorIcon::ResizeNorthEast),
        (D::SouthWest, r(a.x, b.y - k, a.x + k, b.y), CursorIcon::ResizeSouthWest),
        (D::SouthEast, r(b.x - k, b.y - k, b.x, b.y), CursorIcon::ResizeSouthEast),
    ];
    for (n, (dir, rect, cursor)) in all.into_iter().enumerate() {
        let r = ui.interact(rect, ui.scope_id().with(("borda", n)), Sense::drag()).on_hover_cursor(cursor);
        if r.drag_started_by(PointerButton::Primary) {
            ui.ctx().send_viewport_cmd(ViewportCommand::BeginResize(dir));
        }
    }
}

/// Desenhos que a pessoa pode dar a um projeto. O nome é o que fica gravado.
const PROJECT_ICONS: [(&str, Icon); 10] = [
    ("", Icon::Folder),
    ("linux", Icon::Tux),
    ("windows", Icon::Window),
    ("codigo", Icon::Code),
    ("terminal", Icon::Term),
    ("jogo", Icon::Game),
    ("conversa", Icon::Chat),
    ("livros", Icon::Library),
    ("ajustes", Icon::Gear),
    ("estrela", Icon::Star),
];

fn project_icon(name: &str) -> Icon {
    PROJECT_ICONS.iter().find(|i| i.0 == name).map_or(Icon::Folder, |i| i.1)
}

/// "nome" quando é da própria conta; "dono/nome" quando não é.
fn short_repo<'a>(repo: &'a str, login: &str) -> &'a str {
    repo.split_once('/').filter(|(owner, _)| owner.eq_ignore_ascii_case(login)).map_or(repo, |r| r.1)
}

fn access_text(a: Access) -> (&'static str, &'static str) {
    match a {
        Access::Full => ("Acesso total", "Faz sem perguntar: arquivos, programas, configurações e repositórios. Só a senha de administrador continua sendo pedida."),
        Access::Ask => ("Perguntar antes", "Mostra cada ação e espera você deixar."),
        Access::Off => ("Só conversar", "Não mexe em nada no computador."),
    }
}

/// Tudo o que a pessoa precisa ver antes de deixar.
fn details(call: &Call) -> String {
    let get = |k: &str| call.args[k].as_str().unwrap_or("");
    let folder = if get("pasta").is_empty() { String::new() } else { format!("\n\nPasta: {}", get("pasta")) };
    let more = match call.name.as_str() {
        "escrever_arquivo" => format!("\n\n{}", get("conteudo")),
        "editar_arquivo" => format!("\n\nSai:\n{}\n\nEntra:\n{}", get("antigo"), get("novo")),
        _ => folder,
    };
    tools::describe(call) + &more
}

fn action(ui: &mut Ui, call: &Call, live: bool) {
    let c = pal(ui);
    let id = ui.scope_id().with(&call.id);
    let mut open = ui.data(|d| d.get_temp::<bool>(id)).unwrap_or(false);
    let (rect, r) = ui.allocate_exact_size(vec2(ui.available_width(), 30.0), Sense::click());
    let line = &tools::headline(call);
    r.widget_info(|| WidgetInfo::labeled(egui::Role::Button, true, format!("Ação: {line}")));
    if r.hovered() || r.has_focus() || open {
        ui.painter().rect_filled(rect, 8.0, c.raised);
    }
    let at = rect.left_center() + vec2(15.0, 0.0);
    match call.ok {
        None if live => {
            Spinner::new().size(14.0).color(c.accent).paint_at(ui, Rect::from_center_size(at, Vec2::splat(14.0)));
        }
        None => icon(ui.painter(), at, 16.0, Icon::Term, c.faint),
        Some(true) => icon(ui.painter(), at, 16.0, Icon::Check, c.faint),
        Some(false) => icon(ui.painter(), at, 16.0, Icon::Close, c.danger),
    }
    clipped(ui, rect.left_center() + vec2(32.0, 0.0), rect.width() - 60.0, line, sans(13.5), c.soft);
    icon(ui.painter(), rect.right_center() - vec2(15.0, 0.0), 15.0, if open { Icon::Fold } else { Icon::Down }, c.faint);
    if r.on_hover_cursor(CursorIcon::PointingHand).clicked() {
        open = !open;
        ui.data_mut(|d| d.insert_temp(id, open));
    }
    if open {
        Frame::new().fill(c.raised).corner_radius(8.0).inner_margin(12.0).show(ui, |ui| {
            ui.set_width(ui.available_width());
            ScrollArea::vertical().id_salt("saida").max_height(280.0).show(ui, |ui| {
                let t = format!("{}\n\n{}", details(call), call.output);
                ui.add(Label::new(RichText::new(t.trim()).font(mono(12.5)).color(c.soft)).wrap().selectable(true));
            });
        });
    }
}

/// A voz em barras que andam da direita para a esquerda, a mais nova junto dos botões.
fn wave(ui: &mut Ui, r: &voice::Recording) {
    const STEP: f32 = 5.0;
    let c = pal(ui);
    let (rect, _) = ui.allocate_exact_size(vec2(ui.available_width(), 32.0), Sense::hover());
    let bars = (rect.width() / STEP) as usize;
    let heard = r.wave(bars);
    for n in 0..bars {
        let v = heard.get(n).copied().unwrap_or(0.0);
        let at = pos2(rect.right() - STEP * (n as f32 + 0.5), rect.center().y);
        let ink = if n < heard.len() { c.accent } else { c.line };
        ui.painter().rect_filled(Rect::from_center_size(at, vec2(3.0, 3.0 + 25.0 * v)), 1.5, ink);
    }
}

/// Linha da lateral com os três pontos. Ponto cheio: há algo não lido; girando: uma IA trabalha ali.
fn entry(ui: &mut Ui, i: Option<Icon>, title: &str, on: bool, busy: bool, unread: bool) -> Option<(Response, Response)> {
    let c = pal(ui);
    let (rect, r) = ui.allocate_exact_size(vec2(ui.available_width(), 32.0), Sense::click());
    if !ui.is_rect_visible(rect) {
        return None;
    }
    r.widget_info(|| WidgetInfo::labeled(egui::Role::Button, true, title));
    let end = Rect::from_center_size(rect.right_center() - vec2(17.0, 0.0), Vec2::splat(26.0));
    let dots = ui.interact(end, r.id.with("mais"), Sense::click());
    dots.widget_info(|| WidgetInfo::labeled(egui::Role::Button, true, format!("Opções de {title}")));
    let open = Popup::is_id_open(ui.ctx(), Popup::default_response_id(&dots));
    let hot = r.hovered() || dots.hovered() || r.has_focus() || dots.has_focus() || open;
    if on || hot {
        ui.painter().rect_filled(rect, 8.0, if on { c.hover } else { c.hover.gamma_multiply(0.75) });
    }
    let left = if i.is_some() { 36.0 } else { 10.0 };
    if let Some(i) = i {
        icon(ui.painter(), rect.left_center() + vec2(18.0, 0.0), 17.0, i, if on { c.text } else { c.soft });
    }
    let space = if hot || busy || unread { 38.0 } else { 8.0 };
    let (font, ink) = (if unread { medium(14.0) } else { sans(14.0) }, if on || unread { c.text } else { c.soft });
    clipped(ui, rect.left_center() + vec2(left, 0.0), rect.width() - left - space, title, font, ink);
    if hot {
        icon(ui.painter(), end.center(), 17.0, Icon::Dots, if dots.hovered() { c.text } else { c.faint });
    } else if busy {
        Spinner::new().size(13.0).color(c.accent).paint_at(ui, Rect::from_center_size(end.center(), Vec2::splat(13.0)));
    } else if unread {
        ui.painter().circle_filled(end.center(), 4.0, c.accent);
    }
    Some((r, dots))
}

/// Nome e explicação à esquerda, botões à direita.
fn plugin_row(ui: &mut Ui, name: &str, about: &str, buttons: impl FnOnce(&mut Ui)) {
    let c = pal(ui);
    Frame::new().fill(c.raised).stroke(Stroke::new(1.0, c.line)).corner_radius(12.0).inner_margin(Margin::symmetric(16, 10)).show(ui, |ui| {
        ui.set_width(ui.available_width());
        ui.horizontal(|ui| {
            ui.set_min_height(40.0);
            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                buttons(ui);
                ui.with_layout(Layout::top_down(Align::Min), |ui| {
                    ui.spacing_mut().item_spacing.y = 2.0;
                    ui.label(RichText::new(name).font(medium(14.5)));
                    ui.add(Label::new(RichText::new(about).font(sans(13.0)).color(c.soft)).wrap());
                });
            });
        });
    });
    ui.add_space(4.0);
}

impl App {
    pub fn ui(&mut self, ui: &mut Ui) {
        let ctx = ui.ctx().clone();
        self.poll(&ctx);
        let mut acts: Vec<Act> = Vec::new();
        self.shortcuts(&ctx, &mut acts);
        if ctx.input(|i| i.viewport().close_requested()) && !self.leaving && !self.runs.is_empty() {
            ctx.send_viewport_cmd(ViewportCommand::CancelClose);
            self.dialog = Some(Dialog::Leave(false));
        }
        let c = pal(ui);
        let whole = ui.max_rect();
        let full = ctx.input(|i| i.viewport().maximized == Some(true) || i.viewport().fullscreen == Some(true));
        let round = if full { 0 } else { ROUND };
        self.drag_bar(ui, whole, full);
        if self.st.settings.sidebar {
            Panel::left("lateral")
                .resizable(false)
                .exact_size(if ui.available_width() < 760.0 { 230.0 } else { 284.0 })
                .show_separator_line(false)
                .frame(Frame::new().fill(c.side).corner_radius(CornerRadius { nw: round, sw: round, ne: 0, se: 0 }).inner_margin(Margin { left: 10, right: 10, top: 10, bottom: 8 }))
                .show(ui, |ui| self.sidebar(ui, &mut acts));
        }
        let left = if self.st.settings.sidebar { 0 } else { round };
        let corners = CornerRadius { nw: left, sw: left, ne: round, se: round };
        CentralPanel::default().frame(Frame::new().fill(c.bg).corner_radius(corners)).show(ui, |ui| {
            if !matches!(self.view, View::Chat(_)) {
                Panel::top("faixa").show_separator_line(false).resizable(false).exact_size(BAR).frame(Frame::new().inner_margin(6.0)).show(
                    ui,
                    |ui| self.show_sidebar_button(ui),
                );
            }
            match self.view.clone() {
                View::New => self.home(ui, &mut acts),
                View::Chat(id) if self.st.chat(&id).is_some() => self.chat(ui, &id, &mut acts),
                View::Projects => self.projects(ui, &mut acts),
                View::Project(id) if self.st.project(&id).is_some() => self.project(ui, &id, &mut acts),
                View::Library => self.library(ui, &mut acts),
                View::Plugins => self.plugins(ui, &mut acts),
                View::Settings => self.settings(ui, &mut acts),
                _ => self.view = View::New,
            }
        });
        self.window_buttons(ui, whole, full);
        if !full {
            ui.painter().rect_stroke(whole, round, Stroke::new(1.0, c.line.gamma_multiply(0.8)), StrokeKind::Inside);
            resize_edges(ui, whole);
        }
        if self.dialog.is_some() {
            // O escurecido acompanha os cantos; o da biblioteca é quadrado.
            ui.painter().rect_filled(whole, round, Color32::from_black_alpha(110));
        }
        self.dialogs(&ctx);
        self.toasts(&ctx);
        self.corner(&ctx, &mut acts);
        for a in acts {
            self.act(&ctx, a);
        }
    }

    fn show_sidebar_button(&mut self, ui: &mut Ui) {
        if !self.st.settings.sidebar && icon_button(ui, Icon::Side, "Mostrar barra lateral").clicked() {
            self.st.settings.sidebar = true;
            self.st.save_settings();
        }
    }

    /// A faixa de cima arrasta a janela; dois cliques maximizam.
    fn drag_bar(&self, ui: &mut Ui, whole: Rect, full: bool) {
        let bar = Rect::from_min_size(whole.min, vec2(whole.width(), BAR));
        let r = ui.interact(bar, ui.scope_id().with("arrastar"), Sense::click_and_drag());
        if r.double_clicked() {
            ui.ctx().send_viewport_cmd(ViewportCommand::Maximized(!full));
        } else if r.drag_started_by(PointerButton::Primary) {
            ui.ctx().send_viewport_cmd(ViewportCommand::StartDrag);
        }
    }

    fn window_buttons(&self, ui: &mut Ui, whole: Rect, full: bool) {
        let c = pal(ui);
        let size = if full { Icon::Restore } else { Icon::Max };
        let all = [
            (Icon::Min, "Minimizar", ViewportCommand::Minimized(true)),
            (size, if full { "Restaurar" } else { "Maximizar" }, ViewportCommand::Maximized(!full)),
            (Icon::Close, "Fechar", ViewportCommand::Close),
        ];
        for (n, (i, name, cmd)) in all.into_iter().enumerate() {
            let at = whole.right_top() + vec2(-24.0 - 34.0 * (2 - n) as f32, BAR / 2.0);
            let rect = Rect::from_center_size(at, Vec2::splat(30.0));
            let r = ui.interact(rect, ui.scope_id().with(("moldura", n)), Sense::click());
            r.widget_info(|| WidgetInfo::labeled(egui::Role::Button, true, name));
            let hot = r.hovered() || r.has_focus();
            if hot {
                let fill = if i == Icon::Close { Color32::from_rgb(0xb5, 0x33, 0x33) } else { c.hover };
                ui.painter().circle_filled(at, 14.0, fill);
            }
            let ink = if hot && i == Icon::Close { Color32::WHITE } else if hot { c.text } else { c.faint };
            icon(ui.painter(), at, 16.0, i, ink);
            if r.clicked() {
                ui.ctx().send_viewport_cmd(cmd);
            }
        }
    }

    pub(crate) fn composer_key(&self) -> Option<String> {
        match &self.view {
            View::New => Some(NEW.into()),
            View::Chat(id) => Some(id.clone()),
            View::Project(id) => {
                let here = self.project_chat.as_ref().filter(|c| self.st.chat(c).is_some_and(|x| x.project.as_deref() == Some(id.as_str())));
                Some(here.cloned().unwrap_or_else(|| project_key(id)))
            }
            _ => None,
        }
    }

    fn shortcuts(&mut self, ctx: &Context, acts: &mut Vec<Act>) {
        let hit = |k| ctx.input_mut(|i| i.consume_key(Modifiers::COMMAND, k));
        if hit(Key::N) {
            acts.push(Act::Go(View::New));
        }
        if hit(Key::Comma) {
            acts.push(Act::Go(View::Settings));
        }
        if hit(Key::B) {
            self.st.settings.sidebar ^= true;
            self.st.save_settings();
        }
        if hit(Key::K) {
            self.st.settings.sidebar = true;
            ctx.memory_mut(|m| m.request_focus(Id::unique("busca")));
        }
        if let Some(key) = self.composer_key() {
            if hit(Key::D) {
                acts.push(Act::Mic(key.clone()));
            }
            if matches!(self.voice, Some((_, Voice::Recording(_)))) {
                if ctx.input_mut(|i| i.consume_key(Modifiers::NONE, Key::Escape)) {
                    acts.push(Act::MicCancel);
                }
                // Um botão em foco ou outro campo fica com o Enter dele.
                let free = ctx.memory(|m| m.focused().is_none_or(|f| f == Id::unique(("mensagem", key.as_str()))));
                if free && !self.runs.contains_key(&key) && self.current(&key).is_some() && ctx.input_mut(|i| i.consume_key(Modifiers::NONE, Key::Enter)) {
                    acts.push(Act::MicSend);
                }
            }
        }
        let pasted = ctx.input(|i| {
            i.events.iter().find_map(|e| if let egui::Event::PasteImage(p) = e { Some(p.clone()) } else { None })
        });
        if let (Some(img), Some(key)) = (pasted, self.composer_key()) {
            self.add_picture(ctx, key, img);
        }
        let dropped: Vec<_> = ctx.input(|i| i.raw.dropped_files.iter().map(|f| f.path().to_path_buf()).filter(|p| p.is_absolute()).collect());
        if let (false, Some(key)) = (dropped.is_empty(), self.composer_key()) {
            self.add_paths(ctx, key, dropped);
        }
    }

    // ───────────────────────────── barra lateral

    fn sidebar(&mut self, ui: &mut Ui, acts: &mut Vec<Act>) {
        let c = pal(ui);
        ui.spacing_mut().item_spacing.y = 2.0;
        Panel::bottom("lateral-fim").show_separator_line(false).frame(Frame::new().inner_margin(Margin { top: 6, ..Margin::ZERO })).show(
            ui,
            |ui| {
                if let Some(v) = &self.ready
                    && row(ui, Some(Icon::Retry), &format!("Reiniciar na versão {v}"), false, Some(c.accent)).clicked()
                {
                    acts.push(Act::Restart);
                }
                let name = self.st.settings.name.trim();
                let label = if name.is_empty() { "Ajustes".to_string() } else { format!("{name} · Ajustes") };
                if row(ui, Some(Icon::Gear), &label, self.view == View::Settings, None).clicked() {
                    acts.push(Act::Go(View::Settings));
                }
            },
        );
        ui.horizontal(|ui| {
            ui.add_space(8.0);
            ui.add(Label::new(RichText::new("Central IA").font(serif_bold(20.0))).selectable(false));
            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                if icon_button(ui, Icon::Side, "Esconder barra lateral").clicked() {
                    self.st.settings.sidebar = false;
                    self.st.save_settings();
                }
            });
        });
        ui.add_space(8.0);
        if row(ui, Some(Icon::Plus), "Nova conversa", self.view == View::New, Some(c.accent)).clicked() {
            acts.push(Act::Go(View::New));
        }
        let on = matches!(self.view, View::Projects | View::Project(_));
        if row(ui, Some(Icon::Folder), "Projetos", on, None).clicked() {
            acts.push(Act::Go(View::Projects));
        }
        if row(ui, Some(Icon::Library), "Biblioteca", self.view == View::Library, None).clicked() {
            acts.push(Act::Go(View::Library));
        }
        if row(ui, Some(Icon::Puzzle), "Plugins", self.view == View::Plugins, None).clicked() {
            acts.push(Act::Go(View::Plugins));
        }
        ui.add_space(8.0);
        ui.add(
            TextEdit::singleline(&mut self.search)
                .id(Id::unique("busca"))
                .hint_text("Buscar conversas")
                .margin(Margin::symmetric(10, 7))
                .desired_width(f32::INFINITY),
        );
        ui.add_space(8.0);
        let q = self.search.trim().to_lowercase();
        if q != self.hits.0 {
            let found = self.st.chats.iter().filter(|c| {
                c.title.to_lowercase().contains(&q) || c.messages.iter().any(|m| m.text.to_lowercase().contains(&q))
            });
            self.hits = (q.clone(), found.map(|c| c.id.clone()).collect());
        }
        ScrollArea::vertical().auto_shrink([false, false]).show(ui, |ui| {
            // Conversa de projeto fica no projeto. Recentes é só conversa solta, senão a mesma
            // conversa acende a bolinha nos dois lugares.
            let list: Vec<(String, String, bool)> = self
                .st
                .chats
                .iter()
                .filter(|c| q.is_empty() || self.hits.1.contains(&c.id))
                .filter(|c| !q.is_empty() || c.project.is_none())
                .map(|c| (c.id.clone(), c.title.clone(), c.pinned))
                .collect();
            let projects: Vec<_> = self.st.projects.iter().filter(|p| p.name.to_lowercase().contains(&q)).map(|p| (p.id.clone(), p.pinned)).collect();
            let some = |want: bool| projects.iter().any(|p| p.1 == want);
            if q.is_empty() || some(true) || list.iter().any(|c| c.2) {
                self.section(ui, "Fixados");
                self.project_rows(ui, projects.iter().filter(|p| p.1), acts);
                for (id, title, _) in list.iter().filter(|c| c.2) {
                    self.chat_row(ui, id, title, acts);
                }
                if !some(true) && !list.iter().any(|c| c.2) {
                    muted(ui, "   Nada fixado ainda.");
                }
            }
            if q.is_empty() || some(false) {
                self.section(ui, "Seus projetos");
                self.project_rows(ui, projects.iter().filter(|p| !p.1), acts);
                if q.is_empty() && row(ui, Some(Icon::Plus), "Criar um projeto", false, Some(c.faint)).clicked() {
                    acts.push(Act::Open(Dialog::Project(Default::default())));
                }
            }
            if list.iter().any(|c| !c.2) {
                self.section(ui, "Recentes");
                for (id, title, _) in list.iter().filter(|c| !c.2) {
                    self.chat_row(ui, id, title, acts);
                }
            }
            let only_in_projects = q.is_empty() && list.is_empty() && self.st.chats.iter().any(|c| c.project.is_some());
            if list.is_empty() && !only_in_projects {
                ui.add_space(6.0);
                muted(ui, if q.is_empty() { "   Suas conversas aparecem aqui." } else { "   Nada encontrado." });
            }
        });
    }

    fn project_rows<'a>(&self, ui: &mut Ui, list: impl Iterator<Item = &'a (String, bool)>, acts: &mut Vec<Act>) {
        for (id, _) in list {
            let Some(p) = self.st.project(id) else { continue };
            let mine = || self.st.chats.iter().filter(|c| c.project.as_ref() == Some(id));
            let busy = mine().any(|c| self.runs.contains_key(&c.id));
            let unread = p.unread || mine().any(|c| c.unread);
            let Some((r, dots)) = entry(ui, Some(project_icon(&p.icon)), &p.name, self.view == View::Project(id.clone()), busy, unread) else { continue };
            if r.clicked() {
                acts.push(Act::Go(View::Project(id.clone())));
            }
            Popup::menu(&dots).show(|ui| self.project_menu(ui, id, acts));
            Popup::context_menu(&r).show(|ui| self.project_menu(ui, id, acts));
        }
    }

    fn project_menu(&self, ui: &mut Ui, id: &str, acts: &mut Vec<Act>) {
        let Some(p) = self.st.project(id) else { return };
        let c = pal(ui);
        ui.set_width(230.0);
        ui.spacing_mut().item_spacing.y = 2.0;
        let mut pick = |ui: &mut Ui, i, label: &str, color, act: Act| {
            if row(ui, Some(i), label, false, color).clicked() {
                acts.push(act);
                ui.close();
            }
        };
        pick(ui, project_icon(&p.icon), "Abrir", None, Act::Go(View::Project(id.into())));
        pick(ui, Icon::Pin, if p.pinned { "Desafixar" } else { "Fixar" }, None, Act::PinProject(id.into()));
        let unread = p.unread || self.st.chats.iter().any(|x| x.unread && x.project.as_deref() == Some(id));
        pick(ui, Icon::Eye, if unread { "Marcar como lido" } else { "Marcar como não lido" }, None, Act::UnreadProject(id.into(), !unread));
        pick(ui, Icon::Pencil, "Mudar nome", None, Act::Open(Dialog::RenameProject(id.into(), p.name.clone())));
        let group: Vec<_> = self.st.projects.iter().filter(|x| x.pinned == p.pinned).map(|x| &x.id).collect();
        if group.first().is_some_and(|x| *x != id) {
            pick(ui, Icon::Up, "Mover para cima", None, Act::Shift(id.into(), true));
        }
        if group.last().is_some_and(|x| *x != id) {
            pick(ui, Icon::Down, "Mover para baixo", None, Act::Shift(id.into(), false));
        }
        ui.separator();
        pick(ui, Icon::Gear, "Configurações do projeto", None, Act::Open(Dialog::Project(Box::new(p.clone()))));
        pick(ui, Icon::Trash, "Excluir", Some(c.danger), Act::Open(Dialog::DeleteProject(id.into())));
    }

    fn section(&self, ui: &mut Ui, name: &str) {
        let c = pal(ui);
        ui.add_space(8.0);
        ui.horizontal(|ui| {
            ui.add_space(8.0);
            ui.label(RichText::new(name).font(medium(12.0)).color(c.faint));
        });
    }

    fn chat_row(&mut self, ui: &mut Ui, id: &str, title: &str, acts: &mut Vec<Act>) {
        let unread = self.st.chat(id).is_some_and(|c| c.unread);
        let Some((r, dots)) = entry(ui, None, title, self.view == View::Chat(id.into()), self.runs.contains_key(id), unread) else { return };
        if r.clicked() {
            acts.push(Act::Go(View::Chat(id.into())));
        }
        Popup::menu(&dots).show(|ui| self.chat_menu(ui, id, acts));
        Popup::context_menu(&r).show(|ui| self.chat_menu(ui, id, acts));
    }

    fn chat_menu(&self, ui: &mut Ui, id: &str, acts: &mut Vec<Act>) {
        let Some(chat) = self.st.chat(id) else { return };
        let c = pal(ui);
        ui.set_width(210.0);
        ui.spacing_mut().item_spacing.y = 2.0;
        let mut pick = |ui: &mut Ui, i, label: &str, color, act: Act| {
            if row(ui, Some(i), label, false, color).clicked() {
                acts.push(act);
                ui.close();
            }
        };
        pick(ui, Icon::Chat, "Abrir", None, Act::Go(View::Chat(id.into())));
        pick(ui, Icon::Pin, if chat.pinned { "Desafixar" } else { "Fixar" }, None, Act::Pin(id.into()));
        pick(ui, Icon::Eye, if chat.unread { "Marcar como lida" } else { "Marcar como não lida" }, None, Act::Unread(id.into(), !chat.unread));
        pick(ui, Icon::Pencil, "Renomear", None, Act::Open(Dialog::Rename(id.into(), chat.title.clone())));
        if chat.project.is_some() {
            pick(ui, Icon::Folder, "Tirar do projeto", None, Act::Move(id.into(), None));
        }
        let others: Vec<_> = self.st.projects.iter().filter(|p| chat.project.as_ref() != Some(&p.id)).collect();
        if !others.is_empty() {
            ui.separator();
            muted(ui, "  Mover para o projeto");
            ScrollArea::vertical().max_height(170.0).show(ui, |ui| {
                for p in others {
                    pick(ui, Icon::Folder, &p.name, None, Act::Move(id.into(), Some(p.id.clone())));
                }
            });
            ui.separator();
        }
        pick(ui, Icon::Trash, "Excluir", Some(c.danger), Act::Open(Dialog::DeleteChat(id.into())));
    }

    // ───────────────────────────── caixa de mensagem

    pub(crate) fn current(&self, key: &str) -> Option<(Pid, ModelInfo)> {
        let usable = engine::usable(&self.st.settings, &self.st.keys);
        if let Some((p, model)) = self.drafts.get(key).and_then(|d| d.fix.as_ref()?.1.clone()).filter(|f| usable.contains(&f.0)) {
            let chat = store::Chat { provider: Some(p), model, ..Default::default() };
            return Some((p, engine::model_for(p, &chat, &self.st.settings, &self.st.models)));
        }
        let owned;
        let chat = if let Some(c) = self.st.chat(key) {
            c
        } else {
            // "p:id" não é conversa: o botão tem de mostrar a IA do projeto, não a última usada.
            owned = self.blank(key);
            &owned
        };
        let p = chat.provider.or(self.st.settings.last).filter(|p| usable.contains(p)).or_else(|| usable.first().copied())?;
        Some((p, engine::model_for(p, chat, &self.st.settings, &self.st.models)))
    }

    /// Reconhece o texto copiado do Histórico da Central e já deixa escolhida a mesma IA.
    fn notice_fix(&mut self, key: &str) {
        let Some(d) = self.drafts.get_mut(key) else { return };
        let author = engine::update_author(&d.text);
        if d.fix.as_ref().map(|f| f.0.as_str()) != author {
            d.fix = author.map(|a| (a.to_string(), engine::same_ai(a, &self.st.settings, &self.st.keys, &self.st.models)));
        }
    }

    /// Quem fez a atualização colada, quem vai corrigir e a troca em um clique.
    fn fix_line(&self, ui: &mut Ui, key: &str, acts: &mut Vec<Act>) {
        let Some((author, _)) = self.drafts.get(key).and_then(|d| d.fix.as_ref()) else { return };
        let Some((p, model)) = self.current(key) else { return };
        let same = engine::same_ai(author, &self.st.settings, &self.st.keys, &self.st.models);
        let is_same = same.as_ref().is_some_and(|s| *s == (p, model.id.clone()));
        let other = engine::usable(&self.st.settings, &self.st.keys).into_iter().find(|o| *o != p);
        let (text, button, to) = if is_same {
            let to = other.map(|o| (o, engine::model_for(o, &store::Chat::default(), &self.st.settings, &self.st.models).id));
            (format!("Atualização feita por {author}. A mesma IA vai corrigir."), "Passar para outra IA", to)
        } else {
            (format!("Atualização feita por {author}. Quem vai corrigir é {}.", engine::signature(p, &model)), "Usar a mesma IA", same)
        };
        ui.horizontal_wrapped(|ui| {
            muted(ui, text);
            if let Some(to) = to
                && ui.add(Button::new(RichText::new(button).font(medium(13.0)).color(pal(ui).accent)).frame(false)).clicked()
            {
                acts.push(Act::Fix(key.into(), to));
            }
        });
        ui.add_space(4.0);
    }

    fn composer(&mut self, ui: &mut Ui, key: &str, hint: &str, acts: &mut Vec<Act>) {
        let c = pal(ui);
        let running = self.runs.contains_key(key);
        self.notice_fix(key);
        let current = self.current(key);
        let frame = Frame::new()
            .fill(c.raised)
            .stroke(Stroke::new(1.0, c.line))
            .corner_radius(18.0)
            .inner_margin(Margin { left: 14, right: 10, top: 12, bottom: 9 })
            .shadow(Shadow { offset: [0, 3], blur: 14, spread: 0, color: Color32::from_black_alpha(if c.dark { 40 } else { 14 }) });
        frame.show(ui, |ui| {
            ui.set_width(ui.available_width());
            let files = self.drafts.get(key).map(|d| d.files.clone()).unwrap_or_default();
            if !files.is_empty() {
                let gone = self.chips(ui, &files, true);
                if let (Some(n), Some(d)) = (gone, self.drafts.get_mut(key)) {
                    d.files.remove(n);
                }
                ui.add_space(4.0);
            }
            self.fix_line(ui, key, acts);
            // Durante o ditado quem escreve é a voz.
            let speaking = self.voice.as_ref().is_some_and(|v| v.0 == key && !matches!(v.1, Voice::Loading(..)));
            let draft = self.drafts.entry(key.into()).or_default();
            let edit = ScrollArea::vertical()
                .id_salt(("texto", key))
                .max_height(220.0)
                .stick_to_bottom(speaking)
                .show(ui, |ui| {
                    ui.add(
                        TextEdit::multiline(&mut draft.text)
                            .id(Id::unique(("mensagem", key)))
                            .frame(Frame::NONE)
                            .hint_text(hint)
                            .font(sans(15.5))
                            .desired_rows(2)
                            .desired_width(f32::INFINITY)
                            .interactive(!speaking)
                            .return_key(KeyboardShortcut::new(Modifiers::SHIFT, Key::Enter)),
                    )
                })
                .inner;
            if self.focus && self.dialog.is_none() && self.edit.is_none() {
                edit.request_focus();
                self.focus = false;
                // Sem cursor guardado, ele iria para o começo: depois de um ditado, continua-se do fim.
                let end = text::CCursor::new(draft.text.chars().count());
                let mut state = TextEdit::load_state(ui.ctx(), edit.id).unwrap_or_default();
                state.cursor.set_char_range(Some(text::CCursorRange::one(end)));
                state.store(ui.ctx(), edit.id);
            }
            paste_menu(&edit);
            let ready = !draft.text.trim().is_empty() || !draft.files.is_empty();
            let enter = edit.has_focus() && ui.input(|i| i.key_pressed(Key::Enter) && i.modifiers.is_none());
            ui.add_space(4.0);
            if self.voice.as_ref().is_some_and(|v| v.0 == key) {
                self.voice_strip(ui, key, acts);
                return;
            }
            ui.horizontal(|ui| {
                ui.spacing_mut().item_spacing.x = 4.0;
                if icon_button(ui, Icon::Clip, "Anexar imagem, texto ou código").clicked() {
                    acts.push(Act::Attach(key.into()));
                }
                self.access_menu(ui);
                let project = self.st.chat(key).map_or_else(|| key.strip_prefix("p:").map(str::to_string), |c| c.project.clone());
                if let Some((id, repo)) = project.and_then(|p| self.st.project(&p)).map(|p| (p.id.clone(), p.repo.clone())) {
                    let room = ui.available_width() - 310.0;
                    if let Some(new) = self.repo_menu(ui, &repo, room, acts) {
                        acts.push(Act::SetRepo(id, new));
                    }
                }
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    if running {
                        if round_button(ui, Icon::Stop, "Parar resposta", true).clicked() {
                            acts.push(Act::Stop(key.into()));
                        }
                    } else if round_button(ui, Icon::Send, "Enviar mensagem", ready && current.is_some()).clicked()
                        || enter && ready && current.is_some()
                    {
                        acts.push(Act::Send(key.into()));
                    }
                    if icon_button(ui, Icon::Mic, "Falar em vez de digitar (Ctrl+D)").clicked() {
                        acts.push(Act::Mic(key.into()));
                    }
                    if let Some((p, _)) = &current {
                        self.limit_menu(ui, *p);
                    }
                    self.model_menu(ui, key, current.as_ref(), acts);
                });
            });
        });
    }

    /// O microfone aberto, o texto sendo reconhecido ou o primeiro download.
    fn voice_strip(&self, ui: &mut Ui, key: &str, acts: &mut Vec<Act>) {
        let c = pal(ui);
        let Some((_, v)) = &self.voice else { return };
        ui.ctx().request_repaint_after(Duration::from_millis(33));
        ui.horizontal(|ui| {
            let label = match v {
                Voice::Recording(d) => {
                    let Some(r) = d.recording() else { return };
                    let s = r.seconds();
                    ui.label(RichText::new(format!("{}:{:02}", s / 60, s % 60)).font(mono(13.0)).color(c.soft));
                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                        let size = vec2(68.0, 34.0);
                        // Com uma resposta em andamento não dá para enviar; o texto fica no campo.
                        let can = !self.runs.contains_key(key) && self.current(key).is_some();
                        let send = Button::new(RichText::new("Enviar").color(Color32::WHITE).font(medium(14.0))).fill(c.accent).stroke(Stroke::NONE);
                        if ui.add_enabled(can, send.min_size(size)).on_hover_text("Parar e enviar o que você falou (Enter)").clicked() {
                            acts.push(Act::MicSend);
                        }
                        if ui.add(Button::new("Parar").min_size(size)).on_hover_text("Parar e deixar o texto no campo (Ctrl+D)").clicked() {
                            acts.push(Act::Mic(key.into()));
                        }
                        if icon_button(ui, Icon::Close, "Cancelar ditado").clicked() {
                            acts.push(Act::MicCancel);
                        }
                        wave(ui, r);
                    });
                    return;
                }
                Voice::Thinking(_, false) => "Terminando de escrever…".into(),
                Voice::Thinking(_, true) => "Terminando de escrever para enviar…".into(),
                Voice::Loading(percent, _) => format!("Baixando o reconhecimento de voz… {}%", percent.load(Ordering::Relaxed)),
            };
            ui.add(Spinner::new().size(18.0).color(c.accent));
            ui.label(RichText::new(label).font(sans(14.0)).color(c.soft));
            if matches!(v, Voice::Loading(..)) {
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    if icon_button(ui, Icon::Close, "Cancelar ditado").clicked() {
                        acts.push(Act::MicCancel);
                    }
                });
            }
        });
    }

    fn access_menu(&mut self, ui: &mut Ui) {
        let c = pal(ui);
        let now = self.st.settings.access;
        let name = access_text(now).0;
        let wide = ui.available_width() > 560.0;
        let g = ui.painter().layout_no_wrap(if wide { name.into() } else { String::new() }, sans(13.0), c.soft);
        let (rect, r) = ui.allocate_exact_size(vec2(g.size().x + if wide { 34.0 } else { 30.0 }, 32.0), Sense::click());
        r.widget_info(|| WidgetInfo::labeled(egui::Role::Button, true, format!("Acesso ao computador: {name}")));
        if r.hovered() || r.has_focus() {
            ui.painter().rect_filled(rect, 8.0, c.hover);
        }
        let ink = if now == Access::Full { c.accent } else { c.faint };
        icon(ui.painter(), rect.left_center() + vec2(15.0, 0.0), 17.0, Icon::Term, ink);
        ui.painter().galley(pos2(rect.left() + 28.0, rect.center().y - g.size().y / 2.0), g, c.soft);
        let r = r.on_hover_text("O que as IAs podem fazer no computador");
        Popup::menu(&r).show(|ui| {
            ui.set_width(310.0);
            self.access_choices(ui);
        });
    }

    fn access_choices(&mut self, ui: &mut Ui) {
        if !self.runs.is_empty() {
            muted(ui, "A resposta em andamento segue como começou. Para interromper, use o botão de parar.");
        }
        let now = self.st.settings.access;
        for a in [Access::Full, Access::Ask, Access::Off] {
            let (name, about) = access_text(a);
            if row(ui, (a == now).then_some(Icon::Check), name, a == now, None).clicked() {
                self.st.settings.access = a;
                self.st.save_settings();
            }
            ui.horizontal(|ui| {
                ui.add_space(10.0);
                ui.vertical(|ui| muted(ui, about));
            });
            ui.add_space(4.0);
        }
    }

    /// Uma linha só para todo o trabalho; quem quiser ver os passos abre.
    fn work(&mut self, ui: &mut Ui, rounds: &[Round], text: &str, live: bool) {
        let c = pal(ui);
        let id = ui.scope_id().with("trabalho");
        let mut open = ui.data(|d| d.get_temp::<bool>(id)).unwrap_or(false);
        let g = ui.painter().layout_no_wrap(text.into(), sans(14.0), c.soft);
        let left = if live { 26.0 } else { 0.0 };
        let (rect, r) = ui.allocate_exact_size(vec2(left + g.size().x + 28.0, 28.0), if rounds.is_empty() { Sense::hover() } else { Sense::click() });
        r.widget_info(|| WidgetInfo::labeled(egui::Role::Button, true, text));
        if live {
            working(ui, rect.left_center() + vec2(10.0, 0.0));
        }
        let ink = if r.hovered() && !rounds.is_empty() || r.has_focus() { c.text } else { c.soft };
        ui.painter().galley_with_override_text_color(pos2(rect.left() + left, rect.center().y - g.size().y / 2.0), g, ink);
        if !rounds.is_empty() {
            icon(ui.painter(), rect.right_center() - vec2(12.0, 0.0), 14.0, if open { Icon::Fold } else { Icon::Down }, c.faint);
            if r.on_hover_cursor(CursorIcon::PointingHand).clicked() {
                open = !open;
                ui.data_mut(|d| d.insert_temp(id, open));
            }
        }
        if open {
            for (n, r) in rounds.iter().enumerate() {
                ui.push_id(("rodada", n), |ui| self.round(ui, r, live));
            }
        } else if live && let Some(call) = rounds.last().and_then(|r| r.calls.iter().find(|c| c.ok.is_none()).or(r.calls.last())) {
            let (rect, _) = ui.allocate_exact_size(vec2(ui.available_width(), 20.0), Sense::hover());
            clipped(ui, rect.left_center() + vec2(left, 0.0), rect.width() - left, &tools::headline(call), sans(13.0), c.faint);
        }
    }

    /// O que a IA fez no computador: uma linha por ação, com a saída ao abrir.
    fn round(&mut self, ui: &mut Ui, r: &Round, live: bool) {
        if !r.text.trim().is_empty() {
            ui.scope(|ui| self.md.show(ui, &r.text));
        }
        for (n, call) in r.calls.iter().enumerate() {
            ui.push_id(("acao", n), |ui| action(ui, call, live));
        }
        ui.add_space(6.0);
    }

    fn permission(&self, ui: &mut Ui, id: &str, call: &Call, acts: &mut Vec<Act>) {
        let c = pal(ui);
        Frame::new().fill(c.raised).stroke(Stroke::new(1.0, c.accent)).corner_radius(12.0).inner_margin(14.0).show(ui, |ui| {
            ui.set_width(ui.available_width());
            let t = if tools::is_admin(call) { "Posso fazer isto como administrador?" } else { "Posso fazer isto no seu computador?" };
            ui.label(RichText::new(t).font(medium(14.5)));
            ui.label(RichText::new(tools::headline(call)).font(sans(14.0)));
            ScrollArea::vertical().max_height(180.0).show(ui, |ui| {
                ui.add(Label::new(RichText::new(details(call)).font(mono(12.5)).color(c.soft)).wrap());
            });
            ui.horizontal(|ui| {
                if primary(ui, "Permitir").clicked() {
                    acts.push(Act::Answer(id.into(), Answer::Yes));
                }
                if ui.button("Permitir sempre").on_hover_text("Liga o acesso total: as IAs não perguntam mais").clicked() {
                    acts.push(Act::Answer(id.into(), Answer::Always));
                }
                if ui.button("Não permitir").clicked() {
                    acts.push(Act::Answer(id.into(), Answer::No));
                }
            });
        });
        ui.add_space(8.0);
    }

    /// O anel do limite: quanto a chave já gastou e quando volta.
    /// Botão com o repositório do projeto e a lista dos que existem na conta. Devolve a escolha nova.
    fn repo_menu(&mut self, ui: &mut Ui, now: &str, room: f32, acts: &mut Vec<Act>) -> Option<String> {
        let c = pal(ui);
        let login = self.st.github.as_ref().map_or(String::new(), |g| g.login.clone());
        let label = if now.is_empty() { "Escolher repositório" } else { short_repo(now, &login) };
        let wide = room > 60.0;
        let text = WidgetText::from(RichText::new(if wide { label } else { "" }).color(c.soft));
        let g = text.into_galley(ui, Some(TextWrapMode::Truncate), room.max(0.0), sans(13.0));
        let (rect, r) = ui.allocate_exact_size(vec2(g.size().x + if wide { 36.0 } else { 30.0 }, 32.0), Sense::click());
        r.widget_info(|| WidgetInfo::labeled(egui::Role::Button, true, format!("Repositório: {label}")));
        if r.hovered() || r.has_focus() {
            ui.painter().rect_filled(rect, 8.0, c.hover);
        }
        icon(ui.painter(), rect.left_center() + vec2(15.0, 0.0), 17.0, Icon::Branch, if now.is_empty() { c.faint } else { c.accent });
        ui.painter().galley(pos2(rect.left() + 28.0, rect.center().y - g.size().y / 2.0), g, c.soft);
        let r = r.on_hover_text(if now.is_empty() { "Repositório em que as IAs trabalham neste projeto".into() } else { format!("Este projeto trabalha só em {now}") });
        let mut chosen = None;
        Popup::menu(&r).close_behavior(PopupCloseBehavior::CloseOnClickOutside).show(|ui| {
            ui.set_width(310.0);
            ui.spacing_mut().item_spacing.y = 2.0;
            ui.label(RichText::new("Repositório deste projeto").font(medium(14.5)));
            muted(ui, "As IAs trabalham e enviam o código só para ele.");
            ui.add_space(6.0);
            if login.is_empty() {
                muted(ui, "O GitHub ainda não está conectado.");
                if row(ui, Some(Icon::Gear), "Conectar o GitHub", false, None).clicked() {
                    self.tab = Tab::Computer;
                    acts.push(Act::Go(View::Settings));
                    ui.close();
                }
                return;
            }
            match &self.repos {
                None => {
                    if !self.listing {
                        acts.push(Act::Repos);
                    }
                    ui.horizontal(|ui| {
                        ui.add(Spinner::new().size(16.0).color(c.accent));
                        ui.label(RichText::new("Buscando os seus repositórios…").font(sans(13.0)).color(c.soft));
                    });
                    return;
                }
                Some(Err(e)) => {
                    muted(ui, e);
                }
                Some(Ok(list)) => {
                    if list.len() > 8 {
                        ui.add(TextEdit::singleline(&mut self.repo_search).hint_text("Buscar repositório").margin(Margin::symmetric(10, 6)).desired_width(f32::INFINITY));
                        ui.add_space(4.0);
                    }
                    let q = if list.len() > 8 { self.repo_search.trim().to_lowercase() } else { String::new() };
                    if list.is_empty() {
                        muted(ui, "Esta conta não tem repositórios.");
                    }
                    ScrollArea::vertical().max_height(230.0).show(ui, |ui| {
                        for r in list.iter().filter(|r| r.name.to_lowercase().contains(&q)) {
                            let on = r.name == now;
                            let name = short_repo(&r.name, &login);
                            let line = if r.private { format!("{name} · privado") } else { name.into() };
                            if row(ui, Some(if on { Icon::Check } else { Icon::Branch }), &line, on, None).clicked() {
                                chosen = Some(r.name.clone());
                                ui.close();
                            }
                        }
                    });
                }
            }
            ui.separator();
            if !now.is_empty() && row(ui, Some(Icon::Close), "Sem repositório", false, None).clicked() {
                chosen = Some(String::new());
                ui.close();
            }
            if row(ui, Some(Icon::Retry), "Atualizar a lista", false, None).clicked() {
                acts.push(Act::Repos);
            }
        });
        chosen.filter(|n| n != now)
    }

    fn limit_menu(&self, ui: &mut Ui, p: Pid) {
        let c = pal(ui);
        let now = store::now();
        let blocked = self.cool.get(p);
        let limit = self.limits.get(&p).copied();
        // Passou da hora em que zera: o limite está inteiro de novo.
        let used = if blocked.is_some() { 1.0 } else { limit.filter(|l| l.reset > now).map_or(0.0, |l| l.used) };
        let color = if used >= 0.9 { c.danger } else { c.accent };
        let (rect, r) = ui.allocate_exact_size(Vec2::splat(30.0), Sense::click());
        r.widget_info(|| WidgetInfo::labeled(egui::Role::Button, true, "Limite de uso"));
        if r.hovered() || r.has_focus() {
            ui.painter().rect_filled(rect, 8.0, c.hover);
        }
        ring(ui, rect.center(), 7.5, used, color);
        let r = r.on_hover_text("Limite de uso");
        Popup::menu(&r).show(|ui| {
            ui.set_width(300.0);
            ui.label(RichText::new(format!("Limite de uso do {}", p.short())).font(medium(14.5)));
            ui.add_space(4.0);
            let line = |ui: &mut Ui, name: &str, value: &str| {
                ui.horizontal(|ui| {
                    ui.label(RichText::new(name).font(sans(13.5)));
                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| ui.label(RichText::new(value).font(sans(13.5)).color(c.soft)));
                });
            };
            line(ui, if p == Pid::Copilot { "Cota do mês" } else { "Limite da chave agora" }, &if limit.is_some() || blocked.is_some() { format!("{:.0}% usado", used * 100.0) } else { "sem informação".into() });
            let (bar, _) = ui.allocate_exact_size(vec2(ui.available_width(), 6.0), Sense::hover());
            ui.painter().rect_filled(bar, 3.0, c.line);
            ui.painter().rect_filled(bar.with_max_x(bar.left() + bar.width() * used), 3.0, color);
            muted(ui, match (blocked, limit) {
                (Some((d, kind)), _) => format!("{} {}. Tenta de novo {}, em {}.", p.short(), kind.reason(), when(now + d.as_secs()), wait(d)),
                (_, Some(l)) if l.reset > now => format!("Zera {}.", when(l.reset)),
                (_, Some(_)) => "Já zerou.".into(),
                _ if p == Pid::Gemini => "O Gemini não informa o limite pela chave de API.".into(),
                _ => "Aparece depois da próxima resposta.".into(),
            });
            ui.add_space(8.0);
            let ((today, week), day) = (self.st.spent(p), 86_400);
            let [.., h, min, w] = store::local(now);
            let midnight = now - now % 60 + day - (h * 3600 + min * 60) as u64;
            line(ui, "Hoje", &format!("{} tokens", amount(today)));
            muted(ui, "Zera à meia-noite.");
            ui.add_space(4.0);
            line(ui, "Esta semana", &format!("{} tokens", amount(week)));
            muted(ui, format!("Zera {}.", when(midnight + day * (6 - w) as u64)));
            ui.add_space(4.0);
            let all = Pid::ALL.iter().map(|p| self.st.spent(*p).1).sum();
            line(ui, "Todas as IAs na semana", &format!("{} tokens", amount(all)));
            ui.separator();
            muted(ui, if p == Pid::Copilot {
                "O Copilot tem uma cota por mês, que depende do seu plano. Hoje e semana são a conta deste aplicativo."
            } else {
                "Chave de API não tem limite semanal como os planos: o que vale é o seu crédito. Hoje e semana são a conta deste aplicativo."
            });
            if ui.button(if p == Pid::Copilot { "Ver minha cota no site" } else { "Ver crédito no site" }).clicked() {
                ui.ctx().open_url(OpenUrl::new_tab(p.billing_url()));
            }
        });
    }

    /// O modelo que entra quando a pessoa escolhe a IA pelo nome.
    fn start_model(&self, p: Pid) -> String {
        let list = self.st.models.get(&p).map(Vec::as_slice).unwrap_or(&[]);
        let saved = self.st.settings.models.get(&p).map(String::as_str);
        saved
            .filter(|id| list.iter().any(|m| m.id == *id))
            .or_else(|| list.iter().find(|m| m.id == p.default_model()).map(|m| m.id.as_str()))
            .or_else(|| list.first().map(|m| m.id.as_str()))
            .unwrap_or(p.default_model())
            .to_string()
    }

    fn model_menu(&mut self, ui: &mut Ui, key: &str, current: Option<&(Pid, ModelInfo)>, acts: &mut Vec<Act>) {
        let c = pal(ui);
        let Some((pid, model)) = current else {
            let t = RichText::new("Conectar uma IA").color(c.accent).font(medium(13.5));
            if ui.add(Button::new(t).frame(false)).clicked() {
                self.tab = Tab::Ai;
                acts.push(Act::Go(View::Settings));
            }
            return;
        };
        let cooling = self.cool.get(*pid).is_some();
        let ink = if cooling { c.danger } else { c.soft };
        let room = (ui.available_width() - 48.0).max(0.0);
        let g = WidgetText::from(RichText::new(&model.name).color(ink)).into_galley(ui, Some(TextWrapMode::Truncate), room, sans(13.5));
        let (rect, r) = ui.allocate_exact_size(vec2(g.size().x + 48.0, 32.0), Sense::click());
        r.widget_info(|| WidgetInfo::labeled(egui::Role::Button, true, format!("Escolher IA: {}", model.name)));
        if r.hovered() || r.has_focus() {
            ui.painter().rect_filled(rect, 8.0, c.hover);
        }
        ui.painter().circle_filled(rect.left_center() + vec2(12.0, 0.0), 4.0, brand(*pid));
        let y = rect.center().y - g.size().y / 2.0;
        ui.painter().galley(pos2(rect.left() + 22.0, y), g, ink);
        icon(ui.painter(), rect.right_center() - vec2(13.0, 0.0), 16.0, Icon::Down, c.faint);
        let r = if cooling { r.on_hover_text("Este modelo está no limite. Escolha outro para começar a conversa.") } else { r };
        Popup::menu(&r).close_behavior(PopupCloseBehavior::CloseOnClickOutside).show(|ui| {
            ui.set_width(290.0);
            ui.spacing_mut().item_spacing.y = 2.0;
            if cooling {
                ui.label(RichText::new("Este modelo está no limite. Escolha outro para começar.").font(sans(13.0)).color(c.danger));
                ui.add_space(6.0);
            }
            let usable = engine::usable(&self.st.settings, &self.st.keys);
            ui.label(RichText::new("Quem começa").font(medium(13.5)));
            muted(ui, "A conversa nova começa com ela. Só troca se ela chegar no limite.");
            for p in &usable {
                let id = if current.is_some_and(|(x, _)| x == p) { model.id.clone() } else { self.start_model(*p) };
                let on = current.is_some_and(|(x, _)| x == p);
                let color = if self.cool.get(*p).is_some() { Some(c.danger) } else { None };
                if row(ui, on.then_some(Icon::Check), &format!("Começar com {}", p.short()), on, color).clicked() {
                    acts.push(Act::Pick(key.into(), *p, id));
                    ui.close();
                }
            }
            ui.separator();
            ui.label(RichText::new("Outro modelo").font(medium(13.0)).color(c.faint));
            ScrollArea::vertical().max_height(280.0).show(ui, |ui| {
                for p in engine::usable(&self.st.settings, &self.st.keys) {
                    ui.horizontal(|ui| {
                        ui.add_space(8.0);
                        dot(ui, brand(p));
                        ui.label(RichText::new(p.name()).font(medium(13.0)).color(c.faint));
                        if let Some((d, k)) = self.cool.get(p) {
                            ui.label(RichText::new(format!("{}, {}", k.reason(), wait(d))).font(sans(12.0)).color(c.danger));
                        }
                    });
                    let list = self.st.models.get(&p).cloned().unwrap_or_default();
                    for m in list {
                        let on = p == *pid && m.id == model.id;
                        if row(ui, on.then_some(Icon::Check), &m.name, on, None).clicked() {
                            acts.push(Act::Pick(key.into(), p, m.id));
                            ui.close();
                        }
                    }
                    ui.add_space(6.0);
                }
            });
            ui.separator();
            ui.horizontal(|ui| {
                ui.add_space(8.0);
                ui.label("Trocar de IA sozinho no limite");
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    if toggle(ui, &mut self.st.settings.auto_switch, "Troca automática").changed() {
                        self.st.save_settings();
                    }
                });
            });
        });
    }

    /// Anexos em miniatura. Devolve o índice do que foi retirado.
    fn chips(&mut self, ui: &mut Ui, files: &[Attachment], removable: bool) -> Option<usize> {
        let c = pal(ui);
        let mut gone = None;
        ui.horizontal_wrapped(|ui| {
            for (n, f) in files.iter().enumerate() {
                let picture = if f.is_image() { self.texture(ui.ctx(), f) } else { None };
                Frame::new().fill(c.bg).stroke(Stroke::new(1.0, c.line)).corner_radius(10.0).inner_margin(Margin::symmetric(8, 6)).show(
                    ui,
                    |ui| {
                        ui.horizontal(|ui| {
                            if let Some(t) = picture {
                                let h = if removable { 42.0 } else { 120.0 };
                                ui.add(Image::new(&t).max_height(h).corner_radius(6.0));
                            } else {
                                let (r, _) = ui.allocate_exact_size(vec2(18.0, 22.0), Sense::hover());
                                icon(ui.painter(), r.center(), 17.0, Icon::File, c.faint);
                            }
                            if removable || !f.is_image() {
                                let short: String = f.name.chars().take(26).collect();
                                ui.label(RichText::new(short).font(sans(13.0))).on_hover_text(&f.name);
                            }
                            if removable && icon_button(ui, Icon::Close, &format!("Tirar {}", f.name)).clicked() {
                                gone = Some(n);
                            }
                        });
                    },
                );
            }
        });
        gone
    }

    // ───────────────────────────── telas

    fn home(&mut self, ui: &mut Ui, acts: &mut Vec<Act>) {
        ui.add_space((ui.available_height() * 0.27).max(30.0));
        column(ui, 680.0, |ui| {
            let name = self.st.settings.name.trim();
            let hello = if name.is_empty() { "Como posso ajudar?".to_string() } else { format!("Como posso ajudar, {name}?") };
            ui.vertical_centered(|ui| ui.label(RichText::new(hello).font(serif(34.0))));
            ui.add_space(22.0);
            self.composer(ui, NEW, "Escreva sua mensagem…", acts);
            ui.add_space(14.0);
            if engine::usable(&self.st.settings, &self.st.keys).is_empty() {
                ui.vertical_centered(|ui| {
                    muted(ui, "Para começar, conecte pelo menos uma IA.");
                    ui.add_space(4.0);
                    if primary(ui, "Conectar as IAs").clicked() {
                        self.tab = Tab::Ai;
                        acts.push(Act::Go(View::Settings));
                    }
                });
            }
        });
    }

    fn chat(&mut self, ui: &mut Ui, id: &str, acts: &mut Vec<Act>) {
        let c = pal(ui);
        let chat = self.st.chat(id).unwrap();
        let (name, project) = (chat.title.clone(), chat.project.clone());
        let project = project.and_then(|p| self.st.project(&p).map(|p| (p.id.clone(), p.name.clone())));
        let pad = Margin { left: 14, right: BUTTONS as i8, top: 6, bottom: 6 };
        Panel::top("titulo").show_separator_line(false).resizable(false).exact_size(BAR).frame(Frame::new().inner_margin(pad)).show(ui, |ui| {
            ui.horizontal(|ui| {
                self.show_sidebar_button(ui);
                if let Some((pid, p)) = project {
                    let t = RichText::new(format!("{p}  /")).color(c.faint);
                    if ui.add(Button::new(t).frame(false)).clicked() {
                        acts.push(Act::Go(View::Project(pid)));
                    }
                }
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    let r = icon_button(ui, Icon::Dots, "Opções da conversa");
                    Popup::menu(&r).show(|ui| self.chat_menu(ui, id, acts));
                    ui.with_layout(Layout::left_to_right(Align::Center), |ui| {
                        ui.add(Label::new(RichText::new(&name).font(medium(14.5))).selectable(false).truncate());
                    });
                });
            });
        });
        Panel::bottom("escrever")
            .show_separator_line(false)
            .resizable(false)
            .frame(Frame::new().inner_margin(Margin { bottom: 6, top: 4, ..Margin::ZERO }))
            .show(ui, |ui| {
                column(ui, COLUMN, |ui| {
                    self.composer(ui, id, "Responder…", acts);
                    ui.vertical_centered(|ui| {
                        ui.label(RichText::new("As IAs podem errar. Confira o que for importante.").font(sans(11.5)).color(c.faint));
                    });
                });
            });
        self.transcript(ui, id, acts);
    }

    /// As mensagens da conversa, para a tela cheia e para a tela do projeto.
    fn transcript(&mut self, ui: &mut Ui, id: &str, acts: &mut Vec<Act>) {
        let c = pal(ui);
        ScrollArea::vertical().id_salt(("conversa", id)).auto_shrink([false, false]).stick_to_bottom(true).show(ui, |ui| {
            column(ui, COLUMN, |ui| {
                ui.add_space(8.0);
                let run_keep = self.runs.get(id).map(|r| r.keep);
                let messages = std::mem::take(&mut self.st.chat_mut(id).unwrap().messages);
                let shown = &messages[..run_keep.unwrap_or(messages.len()).min(messages.len())];
                let w = ui.available_width();
                for (n, m) in shown.iter().enumerate() {
                    // O que está fora da tela só ocupa o lugar, sem ser desenhado.
                    let k = (id.to_string(), m.id);
                    if let Some((hw, h)) = self.heights.get(&k).filter(|_| self.edit.is_none()) {
                        let rect = Rect::from_min_size(ui.cursor().min, vec2(w, *h));
                        if *hw == w && !ui.is_rect_visible(rect.expand(300.0)) {
                            ui.allocate_exact_size(vec2(w, *h), Sense::hover());
                            continue;
                        }
                    }
                    let last = n + 1 == messages.len() && run_keep.is_none();
                    let r = ui.push_id(m.id, |ui| {
                        ui.vertical(|ui| {
                            ui.set_width(w);
                            self.message(ui, id, m, last, acts);
                        })
                    });
                    self.heights.insert(k, (w, r.response.rect.height()));
                }
                if let Some(chat) = self.st.chat_mut(id) {
                    chat.messages = messages;
                }
                self.live(ui, id, acts);
                if let Some(e) = self.errors.get(id) {
                    let e = e.clone();
                    Frame::new().stroke(Stroke::new(1.0, c.danger.gamma_multiply(0.6))).corner_radius(12.0).inner_margin(14.0).show(ui, |ui| {
                        ui.set_width(ui.available_width());
                        ui.label(RichText::new("Nenhuma IA conseguiu responder").font(medium(14.5)).color(c.danger));
                        ui.add(Label::new(RichText::new(e).font(sans(13.0)).color(c.soft)).wrap());
                        ui.horizontal(|ui| {
                            if ui.button("Tentar de novo").clicked() {
                                acts.push(Act::Retry(id.into()));
                            }
                            if ui.button("Abrir Ajustes").clicked() {
                                self.tab = Tab::Ai;
                                acts.push(Act::Go(View::Settings));
                            }
                        });
                    });
                }
                ui.add_space(16.0);
            });
        });
    }

    fn message(&mut self, ui: &mut Ui, chat: &str, m: &Message, last: bool, acts: &mut Vec<Act>) {
        let c = pal(ui);
        if m.role == Role::Assistant {
            self.notice(ui, &m.notice);
            if !m.rounds.is_empty() {
                // Conversas de antes não guardavam o tempo.
                let t = if m.seconds > 0 { format!("Trabalhou por {}", lasted(m.seconds)) } else { "O que foi feito".into() };
                self.work(ui, &m.rounds, &t, false);
                ui.add_space(4.0);
            }
            ui.scope(|ui| self.md.show(ui, &m.text));
            if !m.note.is_empty() {
                muted(ui, &m.note);
            }
            ui.horizontal(|ui| {
                ui.spacing_mut().item_spacing.x = 2.0;
                if icon_button(ui, Icon::Copy, "Copiar resposta").clicked() {
                    ui.ctx().copy_text(m.text.clone());
                }
                if last && icon_button(ui, Icon::Retry, "Gerar outra resposta").clicked() {
                    acts.push(Act::Regenerate(chat.into()));
                }
                ui.add_space(6.0);
                if let Some(p) = m.provider {
                    dot(ui, brand(p));
                    ui.label(RichText::new(&m.model).font(sans(12.0)).color(c.faint));
                }
            });
            ui.add_space(14.0);
            return;
        }
        if let Some((_, _, text)) = self.edit.as_mut().filter(|e| e.0 == chat && e.1 == m.id) {
            let mut cancel = false;
            card(ui).show(ui, |ui| {
                let r = ui.add(area(text, 3).id(Id::unique("editar")).font(sans(15.5)));
                if self.focus {
                    r.request_focus();
                    self.focus = false;
                }
                muted(ui, "As mensagens depois desta serão apagadas e a resposta será refeita.");
                ui.horizontal(|ui| {
                    if primary(ui, "Salvar e reenviar").clicked() && !(text.trim().is_empty() && m.attachments.is_empty()) {
                        acts.push(Act::SaveEdit);
                    }
                    cancel = ui.button("Cancelar").clicked();
                });
            });
            if cancel {
                self.edit = None;
            }
            ui.add_space(14.0);
            return;
        }
        if !m.attachments.is_empty() {
            self.chips(ui, &m.attachments, false);
        }
        if !m.text.is_empty() {
            let max = ui.available_width() * 0.82 - 32.0;
            let g = ui.painter().layout(m.text.clone(), sans(15.5), c.text, max);
            ui.horizontal(|ui| {
                ui.add_space((ui.available_width() - g.size().x - 34.0).max(0.0));
                Frame::new().fill(c.bubble).corner_radius(14.0).inner_margin(Margin::symmetric(16, 11)).show(ui, |ui| {
                    ui.set_max_width(max + 2.0);
                    ui.add(Label::new(g).selectable(true));
                });
            });
        }
        ui.with_layout(Layout::right_to_left(Align::Min), |ui| {
            ui.set_max_height(30.0);
            ui.spacing_mut().item_spacing.x = 2.0;
            if icon_button(ui, Icon::Pencil, "Editar mensagem").clicked() {
                acts.push(Act::StartEdit(chat.into(), m.id));
            }
            if icon_button(ui, Icon::Copy, "Copiar mensagem").clicked() {
                ui.ctx().copy_text(m.text.clone());
            }
        });
        ui.add_space(6.0);
    }

    fn notice(&self, ui: &mut Ui, text: &str) {
        if text.is_empty() {
            return;
        }
        let c = pal(ui);
        Frame::new().fill(c.raised).corner_radius(10.0).inner_margin(Margin::symmetric(12, 7)).show(ui, |ui| {
            ui.horizontal(|ui| {
                let (r, _) = ui.allocate_exact_size(vec2(18.0, 18.0), Sense::hover());
                icon(ui.painter(), r.center(), 16.0, Icon::Swap, c.accent);
                ui.add(Label::new(RichText::new(text).font(sans(13.0)).color(c.soft)).wrap());
            });
        });
        ui.add_space(6.0);
    }

    /// A resposta que ainda está chegando.
    fn live(&mut self, ui: &mut Ui, id: &str, acts: &mut Vec<Act>) {
        let Some(run) = self.runs.get(id) else { return };
        let who = run.pid.map_or("A IA", Pid::short);
        let (rounds, asked) = (run.rounds.clone(), run.ask.as_ref().map(|a| a.0));
        self.notice(ui, &run.notice);
        let Some(run) = self.runs.get(id) else { return };
        let doing = match (asked.is_some(), run.summarizing) {
            _ if !run.fetching.is_empty() => "está baixando o repositório",
            (true, _) => "está esperando você",
            (_, true) => "está resumindo o começo da conversa",
            _ => "está trabalhando",
        };
        let text = format!("{who} {doing}… {}", lasted(run.start.elapsed().as_secs()));
        self.work(ui, &rounds, &text, true);
        ui.add_space(4.0);
        if let Some(call) = asked.and_then(|n| rounds.last()?.calls.get(n)) {
            return self.permission(ui, id, call, acts);
        }
        let text = self.runs.get(id).map(|r| r.text.clone()).unwrap_or_default();
        ui.scope(|ui| self.md.show(ui, &text));
        ui.add_space(14.0);
    }

    fn projects(&mut self, ui: &mut Ui, acts: &mut Vec<Act>) {
        let c = pal(ui);
        ScrollArea::vertical().auto_shrink([false, false]).show(ui, |ui| {
            ui.add_space(8.0);
            column(ui, 880.0, |ui| {
                ui.horizontal(|ui| {
                    title(ui, "Projetos");
                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                        if primary(ui, "Novo projeto").clicked() {
                            acts.push(Act::Open(Dialog::Project(Default::default())));
                        }
                    });
                });
                muted(ui, "Um projeto junta conversas, instruções e arquivos. Todas as IAs recebem o mesmo contexto.");
                ui.add_space(14.0);
                let mut list: Vec<_> = self.st.projects.iter().collect();
                list.sort_by_key(|p| !p.pinned);
                let cols = if ui.available_width() > 620.0 { 2 } else { 1 };
                let w = (ui.available_width() - 14.0 * (cols as f32 - 1.0)) / cols as f32;
                for line in list.chunks(cols) {
                    ui.horizontal(|ui| {
                        ui.spacing_mut().item_spacing.x = 14.0;
                        for p in line {
                            let (rect, r) = ui.allocate_exact_size(vec2(w, 112.0), Sense::click());
                            r.widget_info(|| WidgetInfo::labeled(egui::Role::Button, true, &p.name));
                            let fill = if r.hovered() || r.has_focus() { c.hover } else { c.raised };
                            ui.painter().rect(rect, 14.0, fill, Stroke::new(1.0, c.line), StrokeKind::Inside);
                            let at = rect.min + vec2(18.0, 26.0);
                            icon(ui.painter(), at + vec2(8.0, 0.0), 18.0, project_icon(&p.icon), c.faint);
                            clipped(ui, at + vec2(26.0, 0.0), w - 86.0, &p.name, medium(16.0), c.text);
                            clipped(ui, at + vec2(0.0, 27.0), w - 36.0, &p.description, sans(13.5), c.soft);
                            let n = self.st.chats.iter().filter(|x| x.project.as_ref() == Some(&p.id)).count();
                            let t = if n == 1 { "1 conversa".into() } else { format!("{n} conversas") };
                            let login = self.st.github.as_ref().map_or("", |g| &g.login);
                            let t = if p.repo.is_empty() { t } else { format!("{t} · {}", short_repo(&p.repo, login)) };
                            clipped(ui, at + vec2(0.0, 60.0), w - 36.0, &t, sans(12.5), c.faint);
                            if p.pinned {
                                icon(ui.painter(), rect.right_top() + vec2(-24.0, 25.0), 16.0, Icon::Pin, c.accent);
                            }
                            let r = r.on_hover_cursor(CursorIcon::PointingHand);
                            if r.clicked() {
                                acts.push(Act::Go(View::Project(p.id.clone())));
                            }
                            Popup::context_menu(&r).show(|ui| self.project_menu(ui, &p.id, acts));
                        }
                    });
                    ui.add_space(8.0);
                }
                if list.is_empty() {
                    card(ui).show(ui, |ui| {
                        ui.set_width(ui.available_width());
                        ui.vertical_centered(|ui| {
                            ui.add_space(16.0);
                            ui.label(RichText::new("Nenhum projeto ainda").font(medium(15.0)));
                            muted(ui, "Crie um para guardar as instruções e os arquivos de um trabalho.");
                            ui.add_space(16.0);
                        });
                    });
                }
                ui.add_space(24.0);
            });
        });
    }

    /// Tudo o que passou pelas conversas: o que a pessoa mandou e o que as IAs criaram.
    fn library(&mut self, ui: &mut Ui, acts: &mut Vec<Act>) {
        ScrollArea::vertical().auto_shrink([false, false]).show(ui, |ui| {
            ui.add_space(8.0);
            column(ui, 880.0, |ui| {
                title(ui, "Biblioteca");
                muted(ui, "As imagens e os arquivos das suas conversas, e o que as IAs criaram no computador.");
                ui.add_space(8.0);
                ui.horizontal(|ui| {
                    for (k, t) in [(Kind::All, "Tudo"), (Kind::Images, "Imagens"), (Kind::Files, "Arquivos"), (Kind::Made, "Criados pelas IAs")] {
                        if ui.selectable_label(self.kind == k, t).clicked() {
                            self.kind = k;
                        }
                    }
                });
                ui.add_space(10.0);
                let chats = std::mem::take(&mut self.st.chats);
                let (mut none, mut made) = (true, std::collections::HashSet::new());
                for chat in &chats {
                    for m in chat.messages.iter().rev() {
                        if matches!(self.kind, Kind::All | Kind::Made) {
                            let calls = m.rounds.iter().rev().flat_map(|r| r.calls.iter().rev());
                            for call in calls.filter(|c| c.name == "escrever_arquivo" && c.ok == Some(true)) {
                                // A resposta da ferramenta traz o caminho completo.
                                let Some((path, _)) = call.output.rsplit_once(" gravado, ") else { continue };
                                if made.insert(path.to_string()) {
                                    none = false;
                                    self.library_row(ui, path.rsplit('/').next().unwrap_or(path), None, Some(path), &chat.id, &chat.title, acts);
                                }
                            }
                        }
                        for a in &m.attachments {
                            if self.kind == Kind::All || self.kind == if a.is_image() { Kind::Images } else { Kind::Files } {
                                none = false;
                                self.library_row(ui, &a.name, Some(a), None, &chat.id, &chat.title, acts);
                            }
                        }
                    }
                }
                self.st.chats = chats;
                if none {
                    muted(ui, "Nada aqui ainda. O que você anexar ou pedir para uma IA criar aparece nesta lista.");
                }
                ui.add_space(24.0);
            });
        });
    }

    #[allow(clippy::too_many_arguments)]
    fn library_row(&mut self, ui: &mut Ui, name: &str, a: Option<&Attachment>, path: Option<&str>, chat: &str, title: &str, acts: &mut Vec<Act>) {
        let c = pal(ui);
        let (rect, r) = ui.allocate_exact_size(vec2(ui.available_width(), 58.0), Sense::click());
        if !ui.is_rect_visible(rect) {
            return;
        }
        r.widget_info(|| WidgetInfo::labeled(egui::Role::Button, true, format!("{name}, da conversa {title}")));
        if r.hovered() || r.has_focus() {
            ui.painter().rect_filled(rect, 10.0, c.raised);
        }
        let thumb = Rect::from_center_size(rect.left_center() + vec2(32.0, 0.0), Vec2::splat(44.0));
        match a.filter(|a| a.is_image()).and_then(|a| self.texture(ui.ctx(), a)) {
            Some(t) => Image::new(&t).corner_radius(6.0).paint_at(ui, Rect::from_center_size(thumb.center(), t.resolution_vec2() * (44.0 / t.resolution_vec2().max_elem()))),
            None => {
                ui.painter().rect_filled(thumb, 8.0, c.code);
                icon(ui.painter(), thumb.center(), 20.0, Icon::File, c.soft);
            }
        }
        let at = rect.left_center() + vec2(66.0, 0.0);
        let w = rect.width() - 66.0 - if path.is_some() { 110.0 } else { 14.0 };
        clipped(ui, at - vec2(0.0, 10.0), w, name, medium(14.5), c.text);
        clipped(ui, at + vec2(0.0, 11.0), w, &format!("Conversa: {title}"), sans(12.5), c.faint);
        if let Some(path) = path {
            let b = Rect::from_center_size(rect.right_center() - vec2(50.0, 0.0), vec2(80.0, 30.0));
            let there = std::path::Path::new(path).is_file();
            let label = if there { "Abrir" } else { "Apagado" };
            if ui.put(b, Button::new(label).sense(if there { Sense::click() } else { Sense::hover() })).on_hover_text(path).clicked() {
                acts.push(Act::OpenFile(path.into()));
            }
        }
        if r.on_hover_cursor(CursorIcon::PointingHand).clicked() {
            acts.push(Act::Go(View::Chat(chat.into())));
        }
    }

    fn plugins(&mut self, ui: &mut Ui, acts: &mut Vec<Act>) {
        let c = pal(ui);
        ScrollArea::vertical().auto_shrink([false, false]).show(ui, |ui| {
            ui.add_space(8.0);
            column(ui, 880.0, |ui| {
                title(ui, "Plugins");
                muted(ui, "Escolha a IA e instale. Cada plugin ensina uma coisa nova só para ela e funciona com a chave de API que você já colocou.");
                ui.add_space(8.0);
                ui.horizontal_wrapped(|ui| {
                    for p in Pid::ALL {
                        if ui.selectable_label(self.plugin_pid == p, p.name()).clicked() {
                            self.plugin_pid = p;
                        }
                    }
                });
                ui.add_space(10.0);
                let pid = self.plugin_pid;
                if !self.st.keys.contains_key(&pid) {
                    card(ui).show(ui, |ui| {
                        ui.set_width(ui.available_width());
                        ui.label(format!("O {} ainda não tem chave. Dá para instalar, mas os plugins só funcionam depois de conectar.", pid.short()));
                        if ui.button("Colocar a chave").clicked() {
                            self.tab = Tab::Ai;
                            acts.push(Act::Go(View::Settings));
                        }
                    });
                    ui.add_space(8.0);
                }
                let mine: Vec<_> = self.st.plugins.iter().filter(|p| p.pid == pid).cloned().collect();
                if !mine.is_empty() {
                    ui.label(RichText::new("Instalados").font(medium(15.0)));
                    for p in &mine {
                        let n = p.skills.len();
                        let about = format!("{} · {n} {}", p.source.about.trim_end_matches('.'), if n == 1 { "habilidade" } else { "habilidades" });
                        plugin_row(ui, &p.source.name, &about, |ui| {
                            let mut on = p.on;
                            if toggle(ui, &mut on, &format!("Usar {}", p.source.name)).changed() {
                                acts.push(Act::TogglePlugin(p.id.clone()));
                            }
                            if icon_button(ui, Icon::Trash, &format!("Remover {}", p.source.name)).clicked() {
                                acts.push(Act::RemovePlugin(p.id.clone()));
                            }
                        });
                    }
                    ui.add_space(14.0);
                }
                ui.label(RichText::new(format!("Para o {}", pid.short())).font(medium(15.0)));
                let all = self.catalog.iter().filter(|(p, s)| *p == pid && !mine.iter().any(|m| m.source.name == s.name && m.source.repo == s.repo));
                for (_, s) in all {
                    plugin_row(ui, &s.name, &s.about, |ui| {
                        if self.installing.contains(&format!("{pid:?}/{}", s.name)) {
                            ui.add(Spinner::new().size(18.0).color(c.accent));
                            muted(ui, "Instalando…");
                        } else {
                            let b = ui.button("Instalar");
                            named(&b, &format!("Instalar {}", s.name));
                            if b.on_hover_text(format!("github.com/{}", s.repo)).clicked() {
                                acts.push(Act::Install(pid, s.clone()));
                            }
                        }
                    });
                }
                ui.add_space(14.0);
                ui.label(RichText::new("De um link do GitHub").font(medium(15.0)));
                muted(ui, format!("Um repositório público com habilidades (SKILL.md). Entra só no {}. Instale apenas de quem você confia: a IA segue o que o plugin diz.", pid.short()));
                ui.horizontal(|ui| {
                    let busy = self.installing.contains(&self.plugin_link);
                    let r = ui.add(TextEdit::singleline(&mut self.plugin_link).hint_text("https://github.com/dono/repositorio").margin(Margin::symmetric(10, 7)).desired_width(ui.available_width() - 120.0));
                    paste_menu(&r);
                    if busy {
                        ui.add(Spinner::new().size(18.0).color(c.accent));
                    } else if ui.button("Instalar link").clicked() {
                        acts.push(Act::InstallLink(pid));
                    }
                });
                ui.add_space(30.0);
            });
        });
    }

    fn project(&mut self, ui: &mut Ui, id: &str, acts: &mut Vec<Act>) {
        let c = pal(ui);
        let open = self.project_chat.clone().filter(|cid| self.st.chat(cid).is_some_and(|x| x.project.as_deref() == Some(id)));
        // Larga: a conversa fica no meio e Threads/Contexto na direita, como no Claude.
        if ui.available_width() > 780.0 {
            let (rect, _) = ui.allocate_exact_size(vec2(ui.available_width(), ui.available_height()), Sense::hover());
            let rail = Rect::from_min_max(pos2(rect.right() - 308.0, rect.top()), rect.max);
            let main = Rect::from_min_max(rect.min, pos2(rail.left(), rect.bottom()));
            ui.painter().rect_filled(rail, 0.0, c.side);
            ui.painter().line_segment([rail.left_top(), rail.left_bottom()], Stroke::new(1.0, c.line));
            ui.scope_builder(egui::UiBuilder::new().max_rect(main), |ui| {
                if let Some(cid) = &open {
                    self.project_thread(ui, cid, acts);
                } else {
                    self.project_home(ui, id, acts);
                }
            });
            ui.scope_builder(egui::UiBuilder::new().max_rect(rail.shrink2(vec2(14.0, 12.0))), |ui| self.project_rail(ui, id, acts));
        } else if let Some(cid) = open {
            self.project_thread(ui, &cid, acts);
        } else {
            ui.add_space(4.0);
            self.rail_tabs(ui);
            ui.add_space(8.0);
            if self.rail == 1 {
                ScrollArea::vertical().auto_shrink([false, false]).show(ui, |ui| self.project_context(ui, id, acts));
            } else {
                self.project_home(ui, id, acts);
            }
        }
    }

    /// Começo do projeto: nome, campo para a conversa nova e o histórico logo abaixo.
    fn project_home(&mut self, ui: &mut Ui, id: &str, acts: &mut Vec<Act>) {
        let c = pal(ui);
        let p = self.st.project(id).unwrap().clone();
        ui.add_space(4.0);
        column(ui, 760.0, |ui| {
            let back = RichText::new("Todos os projetos").color(c.faint).font(sans(13.0));
            if ui.add(Button::new(back).frame(false)).clicked() {
                acts.push(Act::Go(View::Projects));
            }
            ui.horizontal(|ui| {
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    self.project_buttons(ui, id, &p, acts);
                    ui.with_layout(Layout::left_to_right(Align::Center), |ui| {
                        ui.add(Label::new(RichText::new(&p.name).font(serif(28.0))).truncate());
                    });
                });
            });
            if !p.description.is_empty() {
                muted(ui, &p.description);
            }
            ui.add_space(12.0);
            self.composer(ui, &project_key(id), "Nova conversa neste projeto…", acts);
            ui.add_space(18.0);
            ui.label(RichText::new("Histórico").font(medium(13.5)).color(c.faint));
            ui.add_space(4.0);
            let height = ui.available_height().max(80.0);
            ScrollArea::vertical().id_salt(("inicio", id)).max_height(height).auto_shrink([false, false]).show(ui, |ui| {
                self.project_history(ui, id, acts);
            });
        });
    }

    /// A conversa aberta continua nesta tela, em vez de ir para outra.
    fn project_thread(&mut self, ui: &mut Ui, id: &str, acts: &mut Vec<Act>) {
        let c = pal(ui);
        let name = self.st.chat(id).map(|c| c.title.clone()).unwrap_or_default();
        let project = self.st.chat(id).and_then(|c| c.project.clone()).and_then(|p| self.st.project(&p).cloned());
        Panel::top("fio-titulo").show_separator_line(false).resizable(false).exact_size(40.0).frame(Frame::new().inner_margin(Margin::symmetric(8, 4))).show(ui, |ui| {
            ui.horizontal(|ui| {
                let back = RichText::new("Nova conversa").color(c.faint).font(sans(13.0));
                if ui.add(Button::new(back).frame(false)).clicked() {
                    acts.push(Act::NewThread);
                }
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    if let Some(p) = &project {
                        self.project_buttons(ui, &p.id, p, acts);
                    }
                    let r = icon_button(ui, Icon::Dots, "Opções da conversa");
                    Popup::menu(&r).show(|ui| self.chat_menu(ui, id, acts));
                    ui.with_layout(Layout::left_to_right(Align::Center), |ui| {
                        ui.add(Label::new(RichText::new(&name).font(medium(14.5))).selectable(false).truncate());
                    });
                });
            });
        });
        Panel::bottom("fio-escrever").show_separator_line(false).resizable(false).frame(Frame::new().inner_margin(Margin { left: 8, right: 8, top: 2, bottom: 4 })).show(ui, |ui| {
            self.composer(ui, id, "Responder…", acts);
        });
        self.transcript(ui, id, acts);
    }

    fn project_buttons(&mut self, ui: &mut Ui, id: &str, p: &crate::store::Project, acts: &mut Vec<Act>) {
        let c = pal(ui);
        if icon_button(ui, Icon::Trash, "Excluir projeto").clicked() {
            acts.push(Act::Open(Dialog::DeleteProject(id.into())));
        }
        if icon_button(ui, Icon::Gear, "Configurar este projeto").clicked() {
            acts.push(Act::Open(Dialog::Project(Box::new(p.clone()))));
        }
        let pin = icon_button(ui, Icon::Pin, if p.pinned { "Desafixar projeto" } else { "Fixar projeto" });
        if p.pinned {
            icon(ui.painter(), pin.rect.center(), 17.0, Icon::Pin, c.accent);
        }
        if pin.clicked() {
            acts.push(Act::PinProject(id.into()));
        }
    }

    /// Aba da direita: Threads (as conversas) ou Contexto (repositório, pasta, instruções).
    fn project_rail(&mut self, ui: &mut Ui, id: &str, acts: &mut Vec<Act>) {
        self.rail_tabs(ui);
        ui.add_space(10.0);
        if self.rail == 1 {
            ScrollArea::vertical().id_salt("contexto-projeto").auto_shrink([false, false]).show(ui, |ui| self.project_context(ui, id, acts));
        } else {
            if row(ui, Some(Icon::Plus), "Nova conversa", self.project_chat.is_none(), None).clicked() {
                acts.push(Act::NewThread);
            }
            if self.st.chats.iter().any(|c| c.project.as_deref() == Some(id)) {
                ui.add_space(4.0);
                ScrollArea::vertical().id_salt("threads-projeto").auto_shrink([false, false]).show(ui, |ui| self.project_history(ui, id, acts));
            }
        }
    }

    fn rail_tabs(&mut self, ui: &mut Ui) {
        let c = pal(ui);
        ui.horizontal(|ui| {
            ui.spacing_mut().item_spacing.x = 16.0;
            for (n, name) in [(0, "Threads"), (1, "Contexto")] {
                let on = self.rail == n;
                let text = RichText::new(name).font(if on { medium(14.0) } else { sans(14.0) }).color(if on { c.text } else { c.faint });
                let r = ui.add(Button::new(text).frame(false));
                r.widget_info(|| WidgetInfo::selected(egui::Role::Button, true, on, name));
                if on {
                    let y = r.rect.bottom() + 3.0;
                    ui.painter().line_segment([pos2(r.rect.left(), y), pos2(r.rect.right(), y)], Stroke::new(2.0, c.accent));
                }
                if r.clicked() {
                    self.rail = n;
                }
            }
        });
    }

    fn project_history(&mut self, ui: &mut Ui, id: &str, acts: &mut Vec<Act>) {
        let list: Vec<_> = self.st.chats.iter().filter(|c| c.project.as_deref() == Some(id)).map(|c| (c.id.clone(), c.title.clone(), c.unread)).collect();
        if list.is_empty() {
            muted(ui, "As conversas deste projeto aparecem aqui.");
            return;
        }
        for (cid, title, unread) in list {
            let on = self.project_chat.as_deref() == Some(cid.as_str());
            let Some((r, dots)) = entry(ui, None, &title, on, self.runs.contains_key(&cid), unread) else { continue };
            if r.clicked() {
                acts.push(Act::OpenThread(cid.clone()));
            }
            Popup::menu(&dots).show(|ui| self.chat_menu(ui, &cid, acts));
            Popup::context_menu(&r).show(|ui| self.chat_menu(ui, &cid, acts));
        }
    }

    fn project_context(&mut self, ui: &mut Ui, id: &str, acts: &mut Vec<Act>) {
        let c = pal(ui);
        let repo = self.st.project(id).map(|p| p.repo.clone()).unwrap_or_default();
        card(ui).show(ui, |ui| {
            ui.set_width(ui.available_width());
            ui.label(RichText::new("Repositório do GitHub").font(medium(14.5)));
            muted(ui, if repo.is_empty() { "Escolha um, e as conversas daqui trabalham só nele." } else { "Toda conversa deste projeto trabalha e envia só para ele." });
            let room = ui.available_width() - 40.0;
            if let Some(new) = self.repo_menu(ui, &repo, room, acts) {
                acts.push(Act::SetRepo(id.into(), new));
            }
        });
        ui.add_space(8.0);
        card(ui).show(ui, |ui| {
            ui.set_width(ui.available_width());
            let folder = self.st.project(id).map(|p| p.folder.clone()).unwrap_or_default();
            ui.label(RichText::new("Pasta de trabalho").font(medium(14.5)));
            if !repo.is_empty() && !tools::is_repo(&folder, &repo) {
                muted(ui, if folder.is_empty() { "O aplicativo baixa o repositório sozinho. Se você já tem a pasta dele, escolha aqui." } else { "Esta pasta não é do repositório escolhido, então as IAs usam uma cópia própria dele." });
            } else if folder.is_empty() {
                muted(ui, "Escolha a pasta em que as IAs trabalham neste projeto.");
            } else {
                ui.add(Label::new(RichText::new(&folder).font(mono(12.5)).color(c.soft)).truncate()).on_hover_text(&folder);
                if !std::path::Path::new(&folder).is_dir() {
                    ui.label(RichText::new("Esta pasta não existe mais.").font(sans(13.0)).color(c.danger));
                }
            }
            ui.horizontal(|ui| {
                if ui.button("Escolher pasta").clicked() {
                    acts.push(Act::PickFolder(id.into()));
                }
                if !folder.is_empty() && ui.button("Tirar").clicked() {
                    if let Some(p) = self.st.project_mut(id) {
                        p.folder.clear();
                    }
                    self.st.save_projects();
                }
            });
        });
        ui.add_space(8.0);
        card(ui).show(ui, |ui| {
            ui.set_width(ui.available_width());
            ui.label(RichText::new("Instruções").font(medium(14.5)));
            muted(ui, "Valem para toda conversa do projeto, em qualquer IA.");
            let mut save = false;
            if let Some(p) = self.st.project_mut(id) {
                let r = ui.add(area(&mut p.instructions, 6).hint_text("Ex.: responda curto e use Rust."));
                save = r.lost_focus();
            }
            if save {
                self.st.save_projects();
            }
        });
        ui.add_space(8.0);
        card(ui).show(ui, |ui| {
            ui.set_width(ui.available_width());
            ui.horizontal(|ui| {
                ui.label(RichText::new("Arquivos").font(medium(14.5)));
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    if icon_button(ui, Icon::Plus, "Adicionar arquivos ao projeto").clicked() {
                        acts.push(Act::Attach(format!("arquivos:{id}")));
                    }
                });
            });
            let names: Vec<String> =
                self.st.project(id).map(|p| p.files.iter().map(|f| f.name.clone()).collect()).unwrap_or_default();
            if names.is_empty() {
                muted(ui, "Textos e código que as IAs devem conhecer.");
            }
            let mut gone = None;
            for (n, f) in names.iter().enumerate() {
                ui.horizontal(|ui| {
                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                        if icon_button(ui, Icon::Close, &format!("Tirar {f}")).clicked() {
                            gone = Some(n);
                        }
                        ui.with_layout(Layout::left_to_right(Align::Center), |ui| {
                            ui.add(Label::new(RichText::new(f).font(sans(13.5)).color(c.soft)).truncate());
                        });
                    });
                });
            }
            if let (Some(n), Some(p)) = (gone, self.st.project_mut(id)) {
                p.files.remove(n);
                self.st.save_projects();
            }
        });
    }

    // ───────────────────────────── ajustes

    fn settings(&mut self, ui: &mut Ui, acts: &mut Vec<Act>) {
        ScrollArea::vertical().auto_shrink([false, false]).show(ui, |ui| {
            ui.add_space(8.0);
            column(ui, 720.0, |ui| {
                title(ui, "Ajustes");
                ui.add_space(8.0);
                ui.horizontal(|ui| {
                    for (v, t) in [(Tab::General, "Geral"), (Tab::Ai, "IAs e chaves"), (Tab::Computer, "Computador"), (Tab::News, "Novidades")] {
                        if ui.selectable_label(self.tab == v, t).clicked() {
                            self.tab = v;
                        }
                    }
                });
                ui.add_space(12.0);
                match self.tab {
                    Tab::General => self.settings_general(ui, acts),
                    Tab::Ai => self.settings_keys(ui, acts),
                    Tab::Computer => self.settings_computer(ui, acts),
                    Tab::News => self.settings_news(ui, acts),
                }
                ui.add_space(30.0);
            });
        });
    }

    fn settings_general(&mut self, ui: &mut Ui, acts: &mut Vec<Act>) {
        let mut save = false;
        let s = &mut self.st.settings;
        ui.label(RichText::new("Como as IAs devem chamar você").font(medium(14.5)));
        save |= ui.add(field(&mut s.name).hint_text("Seu nome")).lost_focus();
        ui.add_space(12.0);
        ui.label(RichText::new("Preferências").font(medium(14.5)));
        muted(ui, "Vão junto em toda conversa, para todas as IAs.");
        save |= ui.add(area(&mut s.preferences, 5).hint_text("Ex.: seja direto e explique sem jargão.")).lost_focus();
        ui.add_space(12.0);
        ui.label(RichText::new("Tema").font(medium(14.5)));
        ui.horizontal(|ui| {
            for (v, t) in [(true, "Escuro"), (false, "Claro")] {
                if ui.selectable_label(s.dark == v, t).clicked() && s.dark != v {
                    s.dark = v;
                    save = true;
                    apply(ui.ctx(), v);
                }
            }
        });
        ui.add_space(16.0);
        muted(ui, "Atalhos: Ctrl+N nova conversa · Ctrl+K buscar · Ctrl+D falar · Ctrl+B barra lateral · Ctrl+, ajustes · Shift+Enter nova linha");
        ui.add_space(6.0);
        muted(ui, format!("Central IA {}. As conversas ficam só neste computador.", env!("CARGO_PKG_VERSION")));
        ui.add_space(6.0);
        ui.horizontal(|ui| {
            if let Some(v) = &self.ready {
                if primary(ui, &format!("Reiniciar na versão {v}")).clicked() {
                    acts.push(Act::Restart);
                }
            } else if self.updating {
                ui.add(Spinner::new().size(16.0));
                ui.label("Procurando e instalando…");
            } else if ui.button("Atualizar a Central IA").clicked() {
                acts.push(Act::Update);
            }
        });
        if save {
            self.st.save_settings();
        }
    }

    fn settings_computer(&mut self, ui: &mut Ui, acts: &mut Vec<Act>) {
        let c = pal(ui);
        card(ui).show(ui, |ui| {
            ui.set_width(ui.available_width());
            ui.label(RichText::new("O que as IAs podem fazer no computador").font(medium(14.5)));
            muted(ui, "Vale para qualquer IA que estiver respondendo.");
            ui.add_space(4.0);
            self.access_choices(ui);
        });
        ui.add_space(6.0);
        card(ui).show(ui, |ui| {
            ui.set_width(ui.available_width());
            ui.label(RichText::new("GitHub").font(medium(14.5)));
            if let Some(g) = self.st.github.clone() {
                ui.horizontal(|ui| {
                    ui.label(RichText::new(format!("Conectado como {}", g.login)).color(c.soft));
                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                        if ui.button("Desconectar").clicked() {
                            self.st.github = None;
                            self.repos = None;
                            self.st.save_github();
                        }
                    });
                });
                muted(ui, "As IAs baixam, alteram e enviam os seus repositórios. Em cada projeto você escolhe um repositório, e as conversas dele trabalham só ali.");
                return;
            }
            muted(ui, "Com a sua chave, as IAs baixam, alteram e enviam os seus repositórios.");
            let checking = self.github_state == Some(Ok(()));
            ui.horizontal(|ui| {
                let w = ui.available_width() - 194.0;
                let r = ui.add_enabled(
                    !checking,
                    TextEdit::singleline(&mut self.github_input).password(true).hint_text("Chave do GitHub").margin(Margin::symmetric(12, 8)).desired_width(w),
                );
                let enter = r.lost_focus() && ui.input(|i| i.key_pressed(Key::Enter));
                paste_menu(&r);
                if ui.add_enabled(!checking, Button::new("Colar")).clicked() {
                    paste_into(&r);
                }
                if checking {
                    ui.add(Spinner::new().size(18.0).color(c.accent));
                } else if primary(ui, "Conectar").clicked() || enter {
                    acts.push(Act::SaveGitHub);
                }
            });
            if ui.link(RichText::new("Criar uma chave no site").font(sans(13.0))).clicked() {
                ui.ctx().open_url(OpenUrl::new_tab("https://github.com/settings/tokens/new?scopes=repo,workflow&description=Central%20IA"));
            }
            if let Some(Err(e)) = &self.github_state {
                ui.add(Label::new(RichText::new(e).font(sans(13.0)).color(c.danger)).wrap());
            }
        });
        ui.add_space(6.0);
        card(ui).show(ui, |ui| {
            ui.set_width(ui.available_width());
            ui.label(RichText::new("Ditado").font(medium(14.5)));
            muted(ui, "O microfone vira texto neste computador, com qualquer IA. O áudio não sai daqui nem é guardado.");
            ui.horizontal(|ui| {
                for (v, t) in [(false, "Rápido"), (true, "Mais preciso")] {
                    if ui.selectable_label(self.st.settings.voice_precise == v, format!("{t} ({} MB)", voice::model(v).megabytes)).clicked() {
                        self.st.settings.voice_precise = v;
                        self.st.save_settings();
                    }
                }
            });
        });
    }

    fn settings_keys(&mut self, ui: &mut Ui, acts: &mut Vec<Act>) {
        let c = pal(ui);
        card(ui).show(ui, |ui| {
            ui.set_width(ui.available_width());
            ui.horizontal(|ui| {
                ui.label(RichText::new("Troca automática").font(medium(14.5)));
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    if toggle(ui, &mut self.st.settings.auto_switch, "Troca automática").changed() {
                        self.st.save_settings();
                    }
                });
            });
            muted(ui, "Quando uma IA chega no limite, fica sem crédito ou sai do ar, a próxima da lista continua a mesma conversa.");
        });
        ui.add_space(6.0);
        muted(ui, "A ordem abaixo é a ordem da troca. A chave de API é criada no site de cada IA, e o uso dela costuma ser cobrado à parte da assinatura. O Copilot entra com a sua conta do GitHub.");
        ui.add_space(6.0);
        let order = self.st.settings.order.clone();
        for (n, p) in order.iter().copied().enumerate() {
            ui.push_id(p, |ui| {
                card(ui).show(ui, |ui| {
                    ui.set_width(ui.available_width());
                    self.provider(ui, p, n, order.len(), acts);
                });
            });
            ui.add_space(4.0);
        }
        ui.horizontal_wrapped(|ui| {
            ui.label(RichText::new("As chaves ficam num arquivo que só o seu usuário lê e vão direto para cada IA.").font(sans(13.0)).color(c.faint));
        });
    }

    fn provider(&mut self, ui: &mut Ui, p: Pid, n: usize, total: usize, acts: &mut Vec<Act>) {
        let c = pal(ui);
        let has = self.st.keys.contains_key(&p);
        let checking = self.checking.contains(&p);
        let mut swap = None;
        if self.reveal == Some(p) {
            ui.scroll_to_cursor(Some(Align::TOP));
            self.reveal = None;
        }
        ui.horizontal(|ui| {
            dot(ui, brand(p));
            ui.label(RichText::new(p.name()).font(medium(15.5)));
            let (text, color) = match self.cool.get(p) {
                Some((d, k)) if has => (format!("{}. Tenta de novo em {}", k.reason(), wait(d)), c.danger),
                _ if has => ("conectada".to_string(), c.faint),
                _ if p == Pid::Copilot => ("sem conta".to_string(), c.faint),
                _ => ("sem chave".to_string(), c.faint),
            };
            ui.label(RichText::new(text).font(sans(13.0)).color(color));
            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                if has {
                    let mut on = !self.st.settings.disabled.contains(&p);
                    if toggle(ui, &mut on, &format!("Usar {}", p.short())).changed() {
                        if on {
                            self.st.settings.disabled.remove(&p);
                        } else {
                            self.st.settings.disabled.insert(p);
                        }
                        self.st.save_settings();
                    }
                }
                if n + 1 < total && icon_button(ui, Icon::Down, &format!("Descer {}", p.short())).clicked() {
                    swap = Some((n, n + 1));
                }
                if n > 0 && icon_button(ui, Icon::Up, &format!("Subir {}", p.short())).clicked() {
                    swap = Some((n - 1, n));
                }
            });
        });
        if let Some((a, b)) = swap {
            self.st.settings.order.swap(a, b);
            self.st.save_settings();
        }
        if has {
            let list = self.st.models.get(&p).cloned().unwrap_or_default();
            let now = engine::model_for(p, &Default::default(), &self.st.settings, &self.st.models);
            ui.horizontal(|ui| {
                ui.label(RichText::new("Modelo").color(c.soft));
                ComboBox::from_id_salt("modelo").selected_text(&now.name).width(240.0).show_ui(ui, |ui| {
                    for m in list {
                        if ui.selectable_label(m.id == now.id, &m.name).clicked() {
                            self.st.settings.models.insert(p, m.id);
                            self.st.save_settings();
                        }
                    }
                });
                if checking {
                    ui.add(Spinner::new().size(16.0).color(c.accent));
                } else if icon_button(ui, Icon::Retry, "Atualizar modelos").clicked() {
                    acts.push(Act::Refresh(p));
                }
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    if icon_button(ui, Icon::Trash, &if p == Pid::Copilot { "Sair do Copilot".into() } else { format!("Remover chave de {}", p.short()) }).clicked() {
                        acts.push(Act::Open(Dialog::RemoveKey(p)));
                    }
                });
            });
        }
        if p == Pid::Copilot {
            self.copilot(ui, has, acts);
        } else if has {
            let shown = self.shown.contains(&p);
            let key = self.st.keys[&p].clone();
            ui.horizontal(|ui| {
                ui.label(RichText::new("Chave").color(c.soft));
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    if ui.button("Trocar").clicked() && !self.changing.remove(&p) {
                        self.changing.insert(p);
                    }
                    if icon_button(ui, Icon::Copy, &format!("Copiar chave de {}", p.short())).clicked() {
                        ui.ctx().copy_text(key.clone());
                        self.toast = Some((format!("Chave de {} copiada.", p.short()), std::time::Instant::now()));
                    }
                    let (i, t) = if shown { (Icon::EyeOff, "Esconder") } else { (Icon::Eye, "Ver") };
                    if icon_button(ui, i, &format!("{t} chave de {}", p.short())).clicked() && !self.shown.remove(&p) {
                        self.shown.insert(p);
                    }
                    ui.with_layout(Layout::left_to_right(Align::Center), |ui| {
                        // Escondida, só o final aparece, para saber qual é.
                        let end: String = key.chars().skip(key.chars().count().saturating_sub(4)).collect();
                        let t = if shown { key.clone() } else { format!("••••••••••••{end}") };
                        ui.add(Label::new(RichText::new(t).font(mono(13.0))).selectable(shown).truncate());
                    });
                });
            });
        }
        if p != Pid::Copilot && (!has || self.changing.contains(&p)) {
            ui.horizontal(|ui| {
                let key = self.key_inputs.entry(p).or_default();
                let w = ui.available_width() - 170.0;
                let r = ui.add_enabled(
                    !checking,
                    TextEdit::singleline(key)
                        .password(true)
                        .hint_text(format!("{} de {}", if has { "Nova chave" } else { "Chave de API" }, p.short()))
                        .margin(Margin::symmetric(12, 8))
                        .desired_width(w - 24.0),
                );
                let enter = r.lost_focus() && ui.input(|i| i.key_pressed(Key::Enter));
                paste_menu(&r);
                if ui.add_enabled(!checking, Button::new("Colar")).clicked() {
                    paste_into(&r);
                }
                if checking {
                    ui.add(Spinner::new().size(18.0).color(c.accent));
                } else if primary(ui, "Salvar").clicked() || enter {
                    acts.push(Act::SaveKey(p));
                }
            });
            if ui.link(RichText::new("Criar uma chave no site").font(sans(13.0))).clicked() {
                ui.ctx().open_url(OpenUrl::new_tab(p.key_url()));
            }
        }
        if let Some(Err(e)) = self.key_state.get(&p) {
            ui.add(Label::new(RichText::new(e).font(sans(13.0)).color(c.danger)).wrap());
        }
    }

    /// O Copilot não tem chave: a conta entra pelo navegador.
    fn copilot(&mut self, ui: &mut Ui, has: bool, acts: &mut Vec<Act>) {
        let c = pal(ui);
        if let Some((percent, _)) = &self.entering {
            let n = percent.load(Ordering::Relaxed);
            ui.ctx().request_repaint_after(Duration::from_millis(200));
            ui.horizontal(|ui| {
                ui.add(Spinner::new().size(18.0).color(c.accent));
                let text = if n == copilot::BROWSER { "Confirme no navegador que abriu…".into() } else { format!("Baixando o Copilot… {n}%") };
                ui.label(RichText::new(text).color(c.soft));
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    if ui.button("Cancelar").clicked() {
                        acts.push(Act::CancelEnter);
                    }
                });
            });
        } else if has {
            ui.horizontal(|ui| {
                ui.label(RichText::new("Conta").color(c.soft));
                ui.add(Label::new(RichText::new(&self.st.keys[&Pid::Copilot]).font(sans(14.0))).truncate());
            });
        } else {
            ui.horizontal(|ui| {
                if primary(ui, "Entrar com o GitHub").clicked() {
                    acts.push(Act::Enter);
                }
            });
            muted(ui, format!("O navegador abre, você confirma e pronto. Na primeira vez, baixa o programa oficial do Copilot ({} MB).", copilot::MEGABYTES));
        }
        if matches!(self.key_state.get(&Pid::Copilot), Some(Err(_))) && ui.link(RichText::new("Ver o Copilot da minha conta no GitHub").font(sans(13.0))).clicked() {
            ui.ctx().open_url(OpenUrl::new_tab(Pid::Copilot.key_url()));
        }
    }

    // ───────────────────────────── por cima de tudo

    fn dialogs(&mut self, ctx: &Context) {
        let Some(mut d) = self.dialog.take() else { return };
        let mut done = false;
        let (mut yes, mut hide) = (false, false);
        let mut acts = Vec::new();
        let focus = std::mem::take(&mut self.focus);
        let m = Modal::new(Id::unique("dialogo")).backdrop_color(Color32::TRANSPARENT).show(ctx, |ui| {
            ui.set_width(400.0);
            ui.spacing_mut().item_spacing.y = 10.0;
            let head = |ui: &mut Ui, t: &str| {
                ui.label(RichText::new(t).font(serif(21.0)));
            };
            let mut ok = ("Salvar", false, true);
            match &mut d {
                Dialog::Rename(_, t) => {
                    head(ui, "Renomear conversa");
                    let r = ui.add(field(t).hint_text("Título"));
                    if focus {
                        r.request_focus();
                    }
                    yes = r.lost_focus() && ui.input(|i| i.key_pressed(Key::Enter));
                    ok.2 = !t.trim().is_empty();
                }
                Dialog::DeleteChat(id) => {
                    head(ui, "Excluir conversa?");
                    let t = self.st.chat(id).map_or("", |c| &c.title);
                    muted(ui, format!("“{t}” será apagada deste computador. Não dá para desfazer."));
                    ok = ("Excluir", true, true);
                }
                Dialog::DeleteProject(id) => {
                    head(ui, "Excluir projeto?");
                    let t = self.st.project(id).map_or("", |p| &p.name);
                    muted(ui, format!("As instruções e os arquivos de “{t}” serão apagados. As conversas continuam no histórico."));
                    ok = ("Excluir", true, true);
                }
                Dialog::RenameProject(_, t) => {
                    head(ui, "Mudar nome do projeto");
                    let r = ui.add(field(t).hint_text("Nome do projeto"));
                    if focus {
                        r.request_focus();
                    }
                    yes = r.lost_focus() && ui.input(|i| i.key_pressed(Key::Enter));
                    ok.2 = !t.trim().is_empty();
                }
                Dialog::Project(p) => {
                    let new = p.id.is_empty();
                    head(ui, if new { "Novo projeto" } else { "Configurações do projeto" });
                    let r = ui.add(field(&mut p.name).hint_text("Nome do projeto"));
                    if focus {
                        r.request_focus();
                    }
                    yes = r.lost_focus() && ui.input(|i| i.key_pressed(Key::Enter));
                    ui.add(area(&mut p.description, 2).hint_text("Descrição (opcional)"));
                    let part = |ui: &mut Ui, t: &str| ui.label(RichText::new(t).font(medium(13.5)));
                    part(ui, "Ícone");
                    ui.horizontal(|ui| {
                        ui.spacing_mut().item_spacing.x = 4.0;
                        for (name, i) in PROJECT_ICONS {
                            let (rect, r) = ui.allocate_exact_size(Vec2::splat(34.0), Sense::click());
                            let on = p.icon == name;
                            r.widget_info(|| WidgetInfo::selected(egui::Role::Button, true, on, format!("Ícone {}", if name.is_empty() { "pasta" } else { name })));
                            if on || r.hovered() || r.has_focus() {
                                ui.painter().rect_filled(rect, 8.0, pal(ui).hover);
                            }
                            icon(ui.painter(), rect.center(), 19.0, i, if on { pal(ui).accent } else { pal(ui).soft });
                            if r.clicked() {
                                p.icon = name.into();
                            }
                        }
                    });
                    part(ui, "Repositório do GitHub");
                    let room = ui.available_width() - 40.0;
                    if let Some(repo) = self.repo_menu(ui, &p.repo, room, &mut acts) {
                        p.repo = repo;
                    }
                    part(ui, "IA das conversas novas");
                    let usable = engine::usable(&self.st.settings, &self.st.keys);
                    let named = match p.provider {
                        Some(x) => {
                            let chat = crate::store::Chat { provider: p.provider, model: p.model.clone(), ..Default::default() };
                            engine::model_for(x, &chat, &self.st.settings, &self.st.models).name
                        }
                        None => "A última que eu usei".into(),
                    };
                    ComboBox::from_id_salt("ia-do-projeto").selected_text(named).width(ui.available_width()).show_ui(ui, |ui| {
                        if ui.selectable_label(p.provider.is_none(), "A última que eu usei").clicked() {
                            (p.provider, p.model) = (None, String::new());
                        }
                        for x in usable {
                            for m in self.st.models.get(&x).map(Vec::as_slice).unwrap_or_default() {
                                if ui.selectable_label(p.provider == Some(x) && p.model == m.id, format!("{} · {}", x.short(), m.name)).clicked() {
                                    (p.provider, p.model) = (Some(x), m.id.clone());
                                }
                            }
                        }
                    });
                    ok = (if new { "Criar projeto" } else { "Salvar" }, false, !p.name.trim().is_empty());
                }
                Dialog::RemoveKey(Pid::Copilot) => {
                    head(ui, "Sair do Copilot?");
                    muted(ui, "A Central IA esquece a sua conta e apaga o programa do Copilot. Para voltar, é só entrar de novo.");
                    ok = ("Sair", true, true);
                }
                Dialog::RemoveKey(p) => {
                    head(ui, "Remover chave?");
                    muted(ui, format!("A Central IA esquece a chave de {}. Ela continua valendo no site da IA.", p.name()));
                    ok = ("Remover", true, true);
                }
                Dialog::Leave(again) => {
                    head(ui, "Há uma operação em andamento");
                    let who: BTreeSet<&str> = self.runs.values().map(|r| r.pid.map_or("Uma IA", |p| p.short())).collect();
                    let many = if who.len() > 1 { "estão trabalhando" } else { "está trabalhando" };
                    let what = if *again { "reiniciar" } else { "fechar" };
                    muted(ui, format!(
                        "{} {many}. Se você {what} agora, o trabalho pausa, e o comando que estiver rodando para. Ele continua sozinho quando a Central IA abrir de novo.",
                        who.into_iter().collect::<Vec<_>>().join(" e ")
                    ));
                    if !*again && ui.button("Minimizar e deixar trabalhando").clicked() {
                        ui.ctx().send_viewport_cmd(ViewportCommand::Minimized(true));
                        hide = true;
                    }
                    ok = (if *again { "Reiniciar mesmo assim" } else { "Fechar mesmo assim" }, true, true);
                }
                Dialog::GetVoice(_) => {
                    head(ui, "Ativar o ditado?");
                    let mb = voice::model(self.st.settings.voice_precise).megabytes;
                    muted(ui, format!("Na primeira vez, a Central IA baixa o reconhecimento de voz ({mb} MB). Depois ele funciona sem internet, e o seu áudio não sai do computador."));
                    ok = ("Baixar e falar", false, true);
                }
            }
            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                ui.set_max_height(36.0);
                ui.add_enabled_ui(ok.2, |ui| {
                    yes |= if ok.1 { danger(ui, ok.0) } else { primary(ui, ok.0) }.clicked();
                });
                done = ui.button("Cancelar").clicked() || hide;
            });
            yes &= ok.2;
        });
        if yes {
            match d {
                Dialog::Rename(id, t) => {
                    if let Some(c) = self.st.chat_mut(&id) {
                        c.title = t.trim().into();
                    }
                    self.st.save_chat(&id);
                }
                Dialog::DeleteChat(id) => self.delete_chat(&id),
                Dialog::DeleteProject(id) => {
                    self.st.delete_project(&id);
                    self.view = View::Projects;
                }
                Dialog::RenameProject(id, t) => {
                    if let Some(p) = self.st.project_mut(&id) {
                        p.name = t.trim().into();
                    }
                    self.st.save_projects();
                }
                Dialog::Project(p) => self.save_project(*p),
                Dialog::RemoveKey(p) => {
                    self.st.keys.remove(&p);
                    self.st.save_keys();
                    if p == Pid::Copilot {
                        copilot::forget(&self.net.copilot);
                    }
                    self.st.models.remove(&p);
                    self.st.save_models();
                    self.key_state.remove(&p);
                    self.cool.clear(p);
                }
                Dialog::GetVoice(key) => self.act(ctx, Act::GetVoice(key)),
                Dialog::Leave(again) => {
                    self.leaving = true;
                    if again {
                        self.act(ctx, Act::Restart);
                    } else {
                        ctx.send_viewport_cmd(ViewportCommand::Close);
                    }
                }
            }
        } else if !done && !m.should_close() && !acts.iter().any(|a| matches!(a, Act::Go(_))) {
            self.dialog = Some(d);
        }
        for a in acts {
            self.act(ctx, a);
        }
    }

    /// O aviso de versão nova, no canto, até a pessoa atualizar ou esconder.
    fn corner(&mut self, ctx: &Context, acts: &mut Vec<Act>) {
        let Some(v) = self.ready.clone().or(self.published.clone()).filter(|v| *v != self.hidden) else { return };
        if self.dialog.is_some() {
            return;
        }
        Area::new(Id::unique("versao-nova")).order(Order::Foreground).anchor(Align2::RIGHT_TOP, [-16.0, BAR + 8.0]).show(ctx, |ui| {
            Frame::popup(ui.style()).inner_margin(Margin::symmetric(14, 12)).show(ui, |ui| {
                ui.set_width(268.0);
                ui.horizontal(|ui| {
                    ui.label(RichText::new(format!("Versão {v} da Central IA")).font(medium(14.5)));
                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                        if icon_button(ui, Icon::Close, "Esconder aviso").clicked() {
                            self.hidden = v.clone();
                        }
                    });
                });
                if self.ready.is_some() {
                    muted(ui, if self.runs.is_empty() { "Já está instalada. Reinicie para usar." } else { "Já está instalada. Você pode reiniciar quando a IA terminar." });
                    ui.add_space(4.0);
                    if primary(ui, "Reiniciar agora").clicked() {
                        acts.push(Act::Restart);
                    }
                } else if self.updating {
                    ui.horizontal(|ui| {
                        ui.add(Spinner::new().size(16.0));
                        ui.label("Instalando…");
                    });
                } else {
                    muted(ui, "Saiu uma versão nova.");
                    ui.add_space(4.0);
                    if primary(ui, "Atualizar agora").clicked() {
                        acts.push(Act::Update);
                    }
                }
            });
        });
    }

    fn settings_news(&mut self, ui: &mut Ui, acts: &mut Vec<Act>) {
        let c = pal(ui);
        if self.came_from.is_some() {
            ui.label(RichText::new(format!("A Central IA foi atualizada para a versão {}", env!("CARGO_PKG_VERSION"))).font(medium(15.5)).color(c.accent));
            ui.add_space(6.0);
        }
        for n in update::news() {
            card(ui).show(ui, |ui| {
                ui.set_width(ui.available_width());
                ui.label(RichText::new(format!("Versão {}", n.versao)).font(medium(15.5)));
                muted(ui, format!("Feita por {}", n.por));
                for i in &n.itens {
                    ui.add_space(6.0);
                    ui.horizontal(|ui| {
                        let w = ui.available_width() - 84.0;
                        ui.vertical(|ui| {
                            ui.set_width(w);
                            ui.label(RichText::new(&i.titulo).font(medium(14.0)));
                            ui.add(Label::new(RichText::new(&i.texto).font(sans(13.5)).color(c.soft)).wrap());
                        });
                        if let Some(place) = i.abrir {
                            let b = ui.button("Abrir");
                            b.widget_info(|| WidgetInfo::labeled(egui::Role::Button, true, format!("Abrir {}", i.titulo)));
                            if b.clicked() {
                                acts.push(Act::Show(place));
                            }
                        }
                    });
                }
            });
            ui.add_space(6.0);
        }
    }

    fn toasts(&mut self, ctx: &Context) {
        let Some((t, at)) = &self.toast else { return };
        let life = Duration::from_secs(6);
        if at.elapsed() > life {
            self.toast = None;
            return;
        }
        ctx.request_repaint_after(life - at.elapsed() + Duration::from_millis(20));
        Area::new(Id::unique("aviso")).order(Order::Tooltip).anchor(Align2::CENTER_TOP, [0.0, 16.0]).show(ctx, |ui| {
            Frame::popup(ui.style()).inner_margin(Margin::symmetric(16, 11)).show(ui, |ui| {
                ui.set_max_width(460.0);
                ui.add(Label::new(t).wrap());
            });
        });
    }
}
