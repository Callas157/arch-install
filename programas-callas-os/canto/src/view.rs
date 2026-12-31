//! O desenho da janela. Cada tela só lê o estado e devolve ações.

use crate::{
    app::{Act, App, Dialog, NEW, View, project_key},
    engine,
    providers::{ModelInfo, Pid},
    store::{Attachment, Message, Role},
    theme::*,
};
use eframe::egui::{self, *};
use std::time::Duration;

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

fn title(ui: &mut Ui, text: &str) {
    ui.label(RichText::new(text).font(serif(28.0)));
}

fn muted(ui: &mut Ui, text: impl Into<String>) {
    let c = pal(ui);
    ui.add(Label::new(RichText::new(text).font(sans(13.0)).color(c.faint)).wrap());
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

impl App {
    pub fn ui(&mut self, ui: &mut Ui) {
        let ctx = ui.ctx().clone();
        self.poll(&ctx);
        let mut acts: Vec<Act> = Vec::new();
        self.shortcuts(&ctx, &mut acts);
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

    fn composer_key(&self) -> Option<String> {
        match &self.view {
            View::New => Some(NEW.into()),
            View::Chat(id) => Some(id.clone()),
            View::Project(id) => Some(project_key(id)),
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
                let name = self.st.settings.name.trim();
                let label = if name.is_empty() { "Ajustes".to_string() } else { format!("{name} · Ajustes") };
                if row(ui, Some(Icon::Gear), &label, self.view == View::Settings, None).clicked() {
                    acts.push(Act::Go(View::Settings));
                }
            },
        );
        ui.horizontal(|ui| {
            ui.add_space(8.0);
            ui.add(Label::new(RichText::new("Canto").font(serif_bold(20.0))).selectable(false));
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
            let list: Vec<(String, String, bool)> = self
                .st
                .chats
                .iter()
                .filter(|c| q.is_empty() || self.hits.1.contains(&c.id))
                .map(|c| (c.id.clone(), c.title.clone(), c.pinned))
                .collect();
            if q.is_empty() {
                let pinned: Vec<_> =
                    self.st.projects.iter().filter(|p| p.pinned).map(|p| (p.id.clone(), p.name.clone())).collect();
                if !pinned.is_empty() {
                    self.section(ui, "Projetos fixados");
                    for (id, name) in pinned {
                        let on = self.view == View::Project(id.clone());
                        if row(ui, Some(Icon::Folder), &name, on, None).clicked() {
                            acts.push(Act::Go(View::Project(id)));
                        }
                    }
                }
            }
            for (want, name) in [(true, "Fixadas"), (false, "Recentes")] {
                if list.iter().any(|c| c.2 == want) {
                    self.section(ui, name);
                    for (id, title, _) in list.iter().filter(|c| c.2 == want) {
                        self.chat_row(ui, id, title, acts);
                    }
                }
            }
            if list.is_empty() {
                ui.add_space(6.0);
                muted(ui, if q.is_empty() { "   Suas conversas aparecem aqui." } else { "   Nada encontrado." });
            }
        });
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
        let c = pal(ui);
        let (rect, r) = ui.allocate_exact_size(vec2(ui.available_width(), 32.0), Sense::click());
        if !ui.is_rect_visible(rect) {
            return;
        }
        r.widget_info(|| WidgetInfo::labeled(egui::Role::Button, true, title));
        let dots_rect = Rect::from_center_size(rect.right_center() - vec2(17.0, 0.0), Vec2::splat(26.0));
        let dots = ui.interact(dots_rect, r.id.with("mais"), Sense::click());
        dots.widget_info(|| WidgetInfo::labeled(egui::Role::Button, true, format!("Opções de {title}")));
        let open = Popup::is_id_open(ui.ctx(), Popup::default_response_id(&dots));
        let hot = r.hovered() || dots.hovered() || r.has_focus() || dots.has_focus() || open;
        let on = self.view == View::Chat(id.into());
        if on || hot {
            ui.painter().rect_filled(rect, 8.0, if on { c.hover } else { c.hover.gamma_multiply(0.75) });
        }
        let busy = self.runs.contains_key(id);
        let space = if hot || busy { 48.0 } else { 18.0 };
        let ink = if on { c.text } else { c.soft };
        clipped(ui, rect.left_center() + vec2(10.0, 0.0), rect.width() - space, title, sans(14.0), ink);
        if hot {
            icon(ui.painter(), dots_rect.center(), 17.0, Icon::Dots, if dots.hovered() { c.text } else { c.faint });
        } else if busy {
            ui.painter().circle_filled(dots_rect.center(), 4.0, c.accent);
        }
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
        pick(ui, Icon::Pin, if chat.pinned { "Desafixar" } else { "Fixar" }, None, Act::Pin(id.into()));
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

    fn current(&self, key: &str) -> Option<(Pid, ModelInfo)> {
        let usable = engine::usable(&self.st.settings, &self.st.keys);
        let empty = Default::default();
        let chat = self.st.chat(key).unwrap_or(&empty);
        let p = chat
            .provider
            .or(self.st.settings.last)
            .filter(|p| usable.contains(p))
            .or_else(|| usable.first().copied())?;
        Some((p, engine::model_for(p, chat, &self.st.settings, &self.st.models)))
    }

    fn composer(&mut self, ui: &mut Ui, key: &str, hint: &str, acts: &mut Vec<Act>) {
        let c = pal(ui);
        let running = self.runs.contains_key(key);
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
            let draft = self.drafts.entry(key.into()).or_default();
            let edit = ScrollArea::vertical()
                .id_salt(("texto", key))
                .max_height(220.0)
                .show(ui, |ui| {
                    ui.add(
                        TextEdit::multiline(&mut draft.text)
                            .id(Id::unique(("mensagem", key)))
                            .frame(Frame::NONE)
                            .hint_text(hint)
                            .font(sans(15.5))
                            .desired_rows(2)
                            .desired_width(f32::INFINITY)
                            .return_key(KeyboardShortcut::new(Modifiers::SHIFT, Key::Enter)),
                    )
                })
                .inner;
            if self.focus && self.dialog.is_none() && self.edit.is_none() {
                edit.request_focus();
                self.focus = false;
            }
            paste_menu(&edit);
            let ready = !draft.text.trim().is_empty() || !draft.files.is_empty();
            let enter = edit.has_focus() && ui.input(|i| i.key_pressed(Key::Enter) && i.modifiers.is_none());
            ui.add_space(4.0);
            ui.horizontal(|ui| {
                if icon_button(ui, Icon::Clip, "Anexar imagem, texto ou código").clicked() {
                    acts.push(Act::Attach(key.into()));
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
                    ui.add_space(4.0);
                    self.model_menu(ui, current.as_ref(), acts);
                });
            });
        });
    }

    fn model_menu(&mut self, ui: &mut Ui, current: Option<&(Pid, ModelInfo)>, acts: &mut Vec<Act>) {
        let c = pal(ui);
        let Some((pid, model)) = current else {
            let t = RichText::new("Conectar uma IA").color(c.accent).font(medium(13.5));
            if ui.add(Button::new(t).frame(false)).clicked() {
                self.settings_ai = true;
                acts.push(Act::Go(View::Settings));
            }
            return;
        };
        let g = ui.painter().layout_no_wrap(model.name.clone(), sans(13.5), c.soft);
        let (rect, r) = ui.allocate_exact_size(vec2(g.size().x + 48.0, 32.0), Sense::click());
        r.widget_info(|| WidgetInfo::labeled(egui::Role::Button, true, format!("Escolher IA: {}", model.name)));
        if r.hovered() || r.has_focus() {
            ui.painter().rect_filled(rect, 8.0, c.hover);
        }
        ui.painter().circle_filled(rect.left_center() + vec2(12.0, 0.0), 4.0, brand(*pid));
        let y = rect.center().y - g.size().y / 2.0;
        ui.painter().galley(pos2(rect.left() + 22.0, y), g, c.soft);
        icon(ui.painter(), rect.right_center() - vec2(13.0, 0.0), 16.0, Icon::Down, c.faint);
        Popup::menu(&r).close_behavior(PopupCloseBehavior::CloseOnClickOutside).show(|ui| {
            ui.set_width(290.0);
            ui.spacing_mut().item_spacing.y = 2.0;
            ScrollArea::vertical().max_height(360.0).show(ui, |ui| {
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
                            acts.push(Act::Pick(p, m.id));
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
                    muted(ui, "Para começar, conecte pelo menos uma IA com a sua chave de API.");
                    ui.add_space(4.0);
                    if primary(ui, "Colocar chaves de API").clicked() {
                        self.settings_ai = true;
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
                self.live(ui, id);
                if let Some(e) = self.errors.get(id) {
                    let e = e.clone();
                    Frame::new().stroke(Stroke::new(1.0, c.danger.gamma_multiply(0.6))).corner_radius(12.0).inner_margin(14.0).show(ui, |ui| {
                        ui.set_width(ui.available_width());
                        ui.label(RichText::new("Nenhuma IA conseguiu responder").font(medium(14.5)).color(c.danger));
                        ui.add(Label::new(RichText::new(e).font(sans(13.0)).color(c.soft)).wrap());
                        ui.horizontal(|ui| {
                            if ui.button("Tentar de novo").clicked() {
                                acts.push(Act::Regenerate(id.into()));
                            }
                            if ui.button("Abrir Ajustes").clicked() {
                                self.settings_ai = true;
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
    fn live(&mut self, ui: &mut Ui, id: &str) {
        let c = pal(ui);
        let Some(run) = self.runs.get(id) else { return };
        let who = run.pid.map_or("A IA", Pid::short);
        self.notice(ui, &run.notice);
        if run.text.is_empty() {
            let t = if run.summarizing {
                format!("{who} está resumindo o começo da conversa para ela caber…")
            } else {
                format!("{who} está pensando…")
            };
            ui.horizontal(|ui| {
                ui.add(Spinner::new().size(16.0).color(c.accent));
                ui.label(RichText::new(t).font(sans(14.0)).color(c.faint));
            });
        } else {
            let text = run.text.clone();
            ui.scope(|ui| self.md.show(ui, &text));
        }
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
                            acts.push(Act::Open(Dialog::Project(None, String::new(), String::new())));
                        }
                    });
                });
                muted(ui, "Um projeto junta conversas, instruções e arquivos. Todas as IAs recebem o mesmo contexto.");
                ui.add_space(14.0);
                let mut list: Vec<_> = self.st.projects.iter().collect();
                list.sort_by_key(|p| (!p.pinned, std::cmp::Reverse(p.updated)));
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
                            clipped(ui, at, w - 60.0, &p.name, medium(16.0), c.text);
                            clipped(ui, at + vec2(0.0, 27.0), w - 36.0, &p.description, sans(13.5), c.soft);
                            let n = self.st.chats.iter().filter(|x| x.project.as_ref() == Some(&p.id)).count();
                            let t = if n == 1 { "1 conversa".into() } else { format!("{n} conversas") };
                            clipped(ui, at + vec2(0.0, 60.0), w - 36.0, &t, sans(12.5), c.faint);
                            if p.pinned {
                                icon(ui.painter(), rect.right_top() + vec2(-24.0, 25.0), 16.0, Icon::Pin, c.accent);
                            }
                            if r.on_hover_cursor(CursorIcon::PointingHand).clicked() {
                                acts.push(Act::Go(View::Project(p.id.clone())));
                            }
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

    fn project(&mut self, ui: &mut Ui, id: &str, acts: &mut Vec<Act>) {
        let c = pal(ui);
        ScrollArea::vertical().auto_shrink([false, false]).show(ui, |ui| {
            ui.add_space(2.0);
            column(ui, 980.0, |ui| {
                let p = self.st.project(id).unwrap().clone();
                let back = RichText::new("Todos os projetos").color(c.faint).font(sans(13.0));
                if ui.add(Button::new(back).frame(false)).clicked() {
                    acts.push(Act::Go(View::Projects));
                }
                ui.horizontal(|ui| {
                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                        if icon_button(ui, Icon::Trash, "Excluir projeto").clicked() {
                            acts.push(Act::Open(Dialog::DeleteProject(id.into())));
                        }
                        if icon_button(ui, Icon::Pencil, "Editar projeto").clicked() {
                            let d = Dialog::Project(Some(id.into()), p.name.clone(), p.description.clone());
                            acts.push(Act::Open(d));
                        }
                        let pin = icon_button(ui, Icon::Pin, if p.pinned { "Desafixar projeto" } else { "Fixar projeto" });
                        if p.pinned {
                            icon(ui.painter(), pin.rect.center(), 17.0, Icon::Pin, c.accent);
                        }
                        if pin.clicked() {
                            acts.push(Act::PinProject(id.into()));
                        }
                        ui.with_layout(Layout::left_to_right(Align::Center), |ui| {
                            ui.add(Label::new(RichText::new(&p.name).font(serif(28.0))).truncate());
                        });
                    });
                });
                if !p.description.is_empty() {
                    muted(ui, &p.description);
                }
                ui.add_space(14.0);
                let full = ui.available_width();
                if full > 760.0 {
                    ui.horizontal_top(|ui| {
                        ui.spacing_mut().item_spacing.x = 24.0;
                        ui.vertical(|ui| {
                            ui.set_width(full - 324.0);
                            self.project_chats(ui, id, acts);
                        });
                        ui.vertical(|ui| {
                            ui.set_width(300.0);
                            self.project_context(ui, id, acts);
                        });
                    });
                } else {
                    self.project_chats(ui, id, acts);
                    ui.add_space(16.0);
                    self.project_context(ui, id, acts);
                }
                ui.add_space(24.0);
            });
        });
    }

    fn project_chats(&mut self, ui: &mut Ui, id: &str, acts: &mut Vec<Act>) {
        self.composer(ui, &project_key(id), "Nova conversa neste projeto…", acts);
        ui.add_space(12.0);
        let list: Vec<_> = self
            .st
            .chats
            .iter()
            .filter(|c| c.project.as_deref() == Some(id))
            .map(|c| (c.id.clone(), c.title.clone()))
            .collect();
        if list.is_empty() {
            muted(ui, "As conversas deste projeto aparecem aqui.");
        }
        for (id, t) in list {
            ui.push_id(("no-projeto", &id), |ui| self.chat_row(ui, &id, &t, acts));
        }
    }

    fn project_context(&mut self, ui: &mut Ui, id: &str, acts: &mut Vec<Act>) {
        let c = pal(ui);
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
                    for (v, t) in [(false, "Geral"), (true, "IAs e chaves")] {
                        if ui.selectable_label(self.settings_ai == v, t).clicked() {
                            self.settings_ai = v;
                        }
                    }
                });
                ui.add_space(12.0);
                if self.settings_ai { self.settings_keys(ui, acts) } else { self.settings_general(ui) }
                ui.add_space(30.0);
            });
        });
    }

    fn settings_general(&mut self, ui: &mut Ui) {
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
        muted(ui, "Atalhos: Ctrl+N nova conversa · Ctrl+K buscar · Ctrl+B barra lateral · Ctrl+, ajustes · Shift+Enter nova linha");
        ui.add_space(6.0);
        muted(ui, format!("Canto {}. As conversas ficam só neste computador.", env!("CARGO_PKG_VERSION")));
        if save {
            self.st.save_settings();
        }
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
        muted(ui, "A ordem abaixo é a ordem da troca. A chave de API é criada no site de cada IA, e o uso dela costuma ser cobrado à parte da assinatura.");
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
        ui.horizontal(|ui| {
            dot(ui, brand(p));
            ui.label(RichText::new(p.name()).font(medium(15.5)));
            let (text, color) = match self.cool.get(p) {
                Some((d, k)) if has => (format!("{}. Tenta de novo em {}", k.reason(), wait(d)), c.danger),
                _ if has => ("conectada".to_string(), c.faint),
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
                    if icon_button(ui, Icon::Trash, &format!("Remover chave de {}", p.short())).clicked() {
                        acts.push(Act::Open(Dialog::RemoveKey(p)));
                    }
                });
            });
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
        if !has || self.changing.contains(&p) {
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

    // ───────────────────────────── por cima de tudo

    fn dialogs(&mut self, ctx: &Context) {
        let Some(mut d) = self.dialog.take() else { return };
        let mut done = false;
        let mut yes = false;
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
                Dialog::Project(id, name, desc) => {
                    head(ui, if id.is_some() { "Editar projeto" } else { "Novo projeto" });
                    let r = ui.add(field(name).hint_text("Nome do projeto"));
                    if focus {
                        r.request_focus();
                    }
                    yes = r.lost_focus() && ui.input(|i| i.key_pressed(Key::Enter));
                    ui.add(area(desc, 3).hint_text("Descrição (opcional)"));
                    ok = (if id.is_some() { "Salvar" } else { "Criar projeto" }, false, !name.trim().is_empty());
                }
                Dialog::RemoveKey(p) => {
                    head(ui, "Remover chave?");
                    muted(ui, format!("O Canto esquece a chave de {}. Ela continua valendo no site da IA.", p.name()));
                    ok = ("Remover", true, true);
                }
            }
            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                ui.set_max_height(36.0);
                ui.add_enabled_ui(ok.2, |ui| {
                    yes |= if ok.1 { danger(ui, ok.0) } else { primary(ui, ok.0) }.clicked();
                });
                done = ui.button("Cancelar").clicked();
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
                Dialog::Project(id, name, desc) => self.save_project(id, name.trim().into(), desc.trim().into()),
                Dialog::RemoveKey(p) => {
                    self.st.keys.remove(&p);
                    self.st.save_keys();
                    self.st.models.remove(&p);
                    self.st.save_models();
                    self.key_state.remove(&p);
                    self.cool.clear(p);
                }
            }
        } else if !done && !m.should_close() {
            self.dialog = Some(d);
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
