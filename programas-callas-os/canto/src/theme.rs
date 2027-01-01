//! Cores, fontes, ícones desenhados e as peças pequenas da interface.

use crate::providers::Pid;
use eframe::egui::*;

#[derive(Clone, Copy)]
pub struct Pal {
    pub dark: bool,
    pub bg: Color32,
    pub side: Color32,
    pub raised: Color32,
    pub hover: Color32,
    pub line: Color32,
    pub code: Color32,
    pub text: Color32,
    pub soft: Color32,
    pub faint: Color32,
    pub accent: Color32,
    pub bubble: Color32,
    pub danger: Color32,
}

const fn hex(v: u32) -> Color32 {
    Color32::from_rgb((v >> 16) as u8, (v >> 8) as u8, v as u8)
}

pub const DARK: Pal = Pal {
    dark: true,
    bg: hex(0x262624),
    side: hex(0x1f1e1d),
    raised: hex(0x30302e),
    hover: hex(0x3a3936),
    line: hex(0x454440),
    code: hex(0x1b1a19),
    text: hex(0xf5f4ee),
    soft: hex(0xc2c0b6),
    faint: hex(0x9c9a92),
    accent: hex(0xd97757),
    bubble: hex(0x141413),
    danger: hex(0xfe8181),
};

pub const LIGHT: Pal = Pal {
    dark: false,
    bg: hex(0xfaf9f5),
    side: hex(0xf5f4ed),
    raised: hex(0xffffff),
    hover: hex(0xe9e6dc),
    line: hex(0xd8d5c9),
    code: hex(0xf1efe6),
    text: hex(0x141413),
    soft: hex(0x3d3d3a),
    faint: hex(0x6e6c65),
    accent: hex(0xc6613f),
    bubble: hex(0xf0eee6),
    danger: hex(0xb3261e),
};

pub fn pal(ui: &Ui) -> Pal {
    if ui.visuals().dark_mode { DARK } else { LIGHT }
}

pub fn brand(p: Pid) -> Color32 {
    match p {
        Pid::Claude => hex(0xd97757),
        Pid::Openai => hex(0x19a37f),
        Pid::Gemini => hex(0x5b8def),
        Pid::Grok => hex(0x9a9a9a),
        Pid::Copilot => hex(0x9b6cf0),
    }
}

fn family(name: &str) -> FontFamily {
    FontFamily::Name(name.into())
}
pub fn sans(size: f32) -> FontId {
    FontId::new(size, FontFamily::Proportional)
}
pub fn medium(size: f32) -> FontId {
    FontId::new(size, family("medium"))
}
pub fn serif(size: f32) -> FontId {
    FontId::new(size, family("serif"))
}
pub fn serif_bold(size: f32) -> FontId {
    FontId::new(size, family("serif-bold"))
}
pub fn serif_italic(size: f32) -> FontId {
    FontId::new(size, family("serif-italic"))
}
pub fn mono(size: f32) -> FontId {
    FontId::new(size, FontFamily::Monospace)
}

pub fn setup(ctx: &Context) {
    let mut f = FontDefinitions::default();
    // Emoji e outros alfabetos vêm das fontes do sistema, na hora em que aparecem.
    let all: [(&str, &[u8]); 6] = [
        ("sans", include_bytes!("../fontes/NotoSans-Regular.ttf")),
        ("medium", include_bytes!("../fontes/NotoSans-Medium.ttf")),
        ("serif", include_bytes!("../fontes/NotoSerif-Regular.ttf")),
        ("serif-bold", include_bytes!("../fontes/NotoSerif-Bold.ttf")),
        ("serif-italic", include_bytes!("../fontes/NotoSerif-Italic.ttf")),
        ("mono", include_bytes!("../fontes/NotoSansMono-Regular.ttf")),
    ];
    for (name, data) in all {
        f.font_data.insert(name.into(), std::sync::Arc::new(FontData::from_static(data)));
        let fam = match name {
            "sans" => FontFamily::Proportional,
            "mono" => FontFamily::Monospace,
            n => family(n),
        };
        let mut list = vec![name.to_string()];
        if name != "mono" {
            list.push("mono".into());
        }
        f.families.insert(fam, list);
    }
    ctx.set_fonts(f);
    ctx.options_mut(|o| o.zoom_with_keyboard = true);
}

pub fn apply(ctx: &Context, dark: bool) {
    let p = if dark { DARK } else { LIGHT };
    let theme = if dark { Theme::Dark } else { Theme::Light };
    ctx.set_theme(if dark { ThemePreference::Dark } else { ThemePreference::Light });
    let mut v = if dark { Visuals::dark() } else { Visuals::light() };
    v.panel_fill = p.bg;
    v.window_fill = p.raised;
    v.window_stroke = Stroke::new(1.0, p.line);
    v.window_corner_radius = CornerRadius::same(14);
    v.menu_corner_radius = CornerRadius::same(12);
    v.popup_shadow = Shadow { offset: [0, 6], blur: 20, spread: 0, color: Color32::from_black_alpha(if dark { 90 } else { 35 }) };
    v.window_shadow = v.popup_shadow;
    v.extreme_bg_color = if dark { p.code } else { p.raised };
    v.faint_bg_color = p.code;
    v.hyperlink_color = p.accent;
    v.selection.bg_fill = p.accent.gamma_multiply(if dark { 0.45 } else { 0.3 });
    v.selection.stroke = Stroke::new(1.0, p.text);
    v.override_text_color = Some(p.text);
    v.weak_text_color = Some(p.faint);
    v.text_cursor.stroke = Stroke::new(1.5, p.text);
    let w = &mut v.widgets;
    for (s, fill, line) in [
        (&mut w.noninteractive, p.bg, p.line),
        (&mut w.inactive, p.raised, p.line),
        (&mut w.hovered, p.hover, p.faint),
        (&mut w.active, p.hover, p.faint),
        (&mut w.open, p.hover, p.line),
    ] {
        s.bg_fill = fill;
        s.weak_bg_fill = fill;
        s.bg_stroke = Stroke::new(1.0, line);
        s.fg_stroke = Stroke::new(1.2, p.text);
        s.corner_radius = CornerRadius::same(8);
        s.expansion = 0.0;
    }
    ctx.set_visuals_of(theme, v);
    ctx.all_styles_mut(|s| {
        s.spacing.item_spacing = vec2(8.0, 6.0);
        s.spacing.button_padding = vec2(12.0, 7.0);
        s.spacing.menu_margin = Margin::same(6);
        s.spacing.interact_size.y = 30.0;
        s.spacing.scroll = style::ScrollStyle::thin();
        s.interaction.tooltip_delay = 0.4;
        s.animation_time = 0.1;
        s.text_styles.insert(TextStyle::Body, sans(14.5));
        s.text_styles.insert(TextStyle::Button, sans(14.0));
        s.text_styles.insert(TextStyle::Small, sans(12.0));
        s.text_styles.insert(TextStyle::Monospace, mono(13.0));
        s.text_styles.insert(TextStyle::Heading, serif(22.0));
    });
}

#[derive(Clone, Copy, PartialEq)]
pub enum Icon {
    Plus, Search, Folder, Dots, Pin, Trash, Pencil, Gear, Send, Stop, Clip, Copy, Retry, Side, Down, Fold, Up, Close, Check,
    Chat, File, Swap, Back, Min, Max, Restore, Eye, EyeOff,
    Mic,
    Term,
    Library,
    Puzzle,
    Branch,
    Window,
    Tux,
    Code,
    Game,
    Star,
}

/// Traços numa grade de 24, no estilo de linha fina.
fn strokes(i: Icon) -> &'static [&'static [(f32, f32)]] {
    match i {
        Icon::Plus => &[&[(12., 5.), (12., 19.)], &[(5., 12.), (19., 12.)]],
        Icon::Search => &[&[(16., 16.), (20.5, 20.5)]],
        Icon::Library => &[
            &[(4., 4.), (8., 4.), (8., 20.), (4., 20.), (4., 4.)], &[(8., 4.), (12., 4.), (12., 20.), (8., 20.)],
            &[(14.2, 5.), (17.8, 4.), (21.5, 19.), (17.8, 20.), (14.2, 5.)],
        ],
        Icon::Puzzle => &[&[
            (4., 8.), (9., 8.), (8.6, 5.5), (10., 3.8), (12., 3.5), (14., 3.8), (15.4, 5.5), (15., 8.), (20., 8.), (20., 12.5), (17.5, 12.2),
            (15.8, 13.5), (15.5, 15.), (15.8, 16.5), (17.5, 17.8), (20., 17.5), (20., 21.), (4., 21.), (4., 8.),
        ]],
        Icon::Folder => &[&[(3., 6.), (3., 19.), (21., 19.), (21., 8.), (12., 8.), (9.5, 5.), (4., 5.), (3., 6.)]],
        Icon::Pin => &[
            &[(12., 16.), (12., 21.)],
            &[(8., 3.5), (16., 3.5), (15., 5.), (15., 10.), (18.5, 14.), (18.5, 16.), (5.5, 16.), (5.5, 14.), (9., 10.), (9., 5.), (8., 3.5)],
        ],
        Icon::Trash => &[
            &[(4., 6.5), (20., 6.5)],
            &[(9., 6.), (9., 3.5), (15., 3.5), (15., 6.)],
            &[(6., 6.5), (7., 20.5), (17., 20.5), (18., 6.5)],
            &[(10., 11.), (10., 16.)],
            &[(14., 11.), (14., 16.)],
        ],
        Icon::Pencil => &[&[(4., 20.), (5., 15.5), (16.5, 4.), (20., 7.5), (8.5, 19.), (4., 20.)], &[(14., 6.5), (17.5, 10.)]],
        Icon::Send | Icon::Up => &[&[(12., 19.), (12., 5.)], &[(6., 11.), (12., 5.), (18., 11.)]],
        Icon::Clip => &[&[
            (20.5, 11.5), (12., 20.), (9., 21.), (6., 20.), (4., 18.), (3.5, 15.), (4.5, 12.5), (12.5, 4.5), (15., 3.5),
            (17.5, 4.5), (18.5, 7.), (17.5, 9.5), (10., 17.), (8.5, 17.), (7.5, 16.), (7.5, 14.5), (14.5, 7.5),
        ]],
        Icon::Copy => &[
            &[(9., 9.), (20., 9.), (20., 20.), (9., 20.), (9., 9.)],
            &[(5.5, 15.), (4., 15.), (4., 4.), (15., 4.), (15., 5.5)],
        ],
        Icon::Retry => &[
            &[(20., 4.), (20., 9.), (15., 9.)],
            &[(20., 9.), (18., 6.3), (15., 4.6), (12., 4.), (8., 5.), (5., 8.), (4., 12.), (5., 16.), (8., 19.), (12., 20.), (16., 19.), (19., 16.)],
        ],
        Icon::Side => &[&[(3., 5.), (21., 5.), (21., 19.), (3., 19.), (3., 5.)], &[(9., 5.), (9., 19.)]],
        Icon::Fold => &[&[(7., 14.), (12., 9.), (17., 14.)]],
        Icon::Down => &[&[(7., 10.), (12., 15.), (17., 10.)]],
        Icon::Close => &[&[(6., 6.), (18., 18.)], &[(18., 6.), (6., 18.)]],
        Icon::Check => &[&[(5., 12.5), (10., 17.5), (19., 7.)]],
        Icon::Chat => &[&[(4., 5.), (20., 5.), (20., 16.5), (11., 16.5), (7., 20.5), (7., 16.5), (4., 16.5), (4., 5.)]],
        Icon::File => &[&[(6., 3.), (14., 3.), (19., 8.), (19., 21.), (6., 21.), (6., 3.)], &[(14., 3.), (14., 8.), (19., 8.)]],
        Icon::Swap => &[
            &[(4., 8.), (20., 8.)], &[(16., 4.), (20., 8.), (16., 12.)],
            &[(20., 16.), (4., 16.)], &[(8., 12.), (4., 16.), (8., 20.)],
        ],
        Icon::Back => &[&[(19., 12.), (5., 12.)], &[(11., 6.), (5., 12.), (11., 18.)]],
        Icon::Eye => &[&[(2.5, 12.), (6., 7.8), (9.5, 6.), (14.5, 6.), (18., 7.8), (21.5, 12.), (18., 16.2), (14.5, 18.), (9.5, 18.), (6., 16.2), (2.5, 12.)]],
        Icon::EyeOff => &[
            &[(2.5, 12.), (6., 7.8), (9.5, 6.), (14.5, 6.), (18., 7.8), (21.5, 12.), (18., 16.2), (14.5, 18.), (9.5, 18.), (6., 16.2), (2.5, 12.)],
            &[(4., 20.), (20., 4.)],
        ],
        Icon::Min => &[&[(6., 12.), (18., 12.)]],
        Icon::Max => &[&[(6., 6.), (18., 6.), (18., 18.), (6., 18.), (6., 6.)]],
        Icon::Restore => &[
            &[(5.5, 9.), (15., 9.), (15., 18.5), (5.5, 18.5), (5.5, 9.)],
            &[(9., 9.), (9., 5.5), (18.5, 5.5), (18.5, 15.), (15., 15.)],
        ],
        Icon::Mic => &[
            &[(9., 6.), (9., 12.), (10., 14.), (12., 15.), (14., 14.), (15., 12.), (15., 6.), (14., 4.), (12., 3.), (10., 4.), (9., 6.)],
            &[(5.5, 11.5), (6.5, 15.), (9., 17.5), (12., 18.2), (15., 17.5), (17.5, 15.), (18.5, 11.5)],
            &[(12., 18.2), (12., 21.5)],
        ],
        Icon::Term => &[&[(3., 5.), (21., 5.), (21., 19.), (3., 19.), (3., 5.)], &[(7., 9.5), (10., 12.), (7., 14.5)], &[(12.5, 15.), (17., 15.)]],
        Icon::Branch => &[&[(6., 8.8), (6., 15.2)], &[(18., 8.8), (17.3, 11.), (15., 12.3), (9., 12.8), (6.6, 14.)]],
        Icon::Window => &[&[(4., 4.), (20., 4.), (20., 20.), (4., 20.), (4., 4.)], &[(12., 4.), (12., 20.)], &[(4., 12.), (20., 12.)]],
        Icon::Tux => &[
            &[(12., 2.8), (9.3, 4.), (8.6, 7.5), (6., 12.5), (5.6, 17.5), (8.5, 20.8), (15.5, 20.8), (18.4, 17.5), (18., 12.5), (15.4, 7.5), (14.7, 4.), (12., 2.8)],
            &[(10.2, 7.8), (12., 9.6), (13.8, 7.8)], &[(9., 18.), (8.8, 14.), (12., 11.8), (15.2, 14.), (15., 18.)],
        ],
        Icon::Code => &[&[(8., 7.), (3., 12.), (8., 17.)], &[(16., 7.), (21., 12.), (16., 17.)], &[(13.5, 5.), (10.5, 19.)]],
        Icon::Game => &[
            &[(7., 6.5), (17., 6.5), (20., 9.), (21.5, 16.5), (20., 18.5), (17.8, 18.), (15., 14.8), (9., 14.8), (6.2, 18.), (4., 18.5), (2.5, 16.5), (4., 9.), (7., 6.5)],
            &[(8., 9.), (8., 12.)], &[(6.5, 10.5), (9.5, 10.5)], &[(15., 10.5), (17., 10.5)],
        ],
        Icon::Star => &[&[(12., 3.5), (14.6, 9.), (20.5, 9.7), (16.1, 13.8), (17.3, 19.8), (12., 16.8), (6.7, 19.8), (7.9, 13.8), (3.5, 9.7), (9.4, 9.), (12., 3.5)]],
        Icon::Gear | Icon::Dots | Icon::Stop => &[],
    }
}

pub fn icon(p: &Painter, center: Pos2, size: f32, i: Icon, color: Color32) {
    let k = size / 24.0;
    let at = |x: f32, y: f32| center + vec2(x - 12.0, y - 12.0) * k;
    let s = Stroke::new((1.7 * k).max(1.2), color);
    for l in strokes(i) {
        p.add(Shape::line(l.iter().map(|(x, y)| at(*x, *y)).collect(), s));
    }
    match i {
        Icon::Branch => {
            for (x, y) in [(6.0, 6.0), (6.0, 18.0), (18.0, 6.0)] {
                p.circle_stroke(at(x, y), 2.7 * k, s);
            }
        }
        Icon::Search => {
            p.circle_stroke(at(10.5, 10.5), 6.5 * k, s);
        }
        Icon::Eye | Icon::EyeOff => {
            p.circle_stroke(center, 3.0 * k, s);
        }
        Icon::Dots => {
            for x in [5.5, 12.0, 18.5] {
                p.circle_filled(at(x, 12.0), 1.6 * k, color);
            }
        }
        Icon::Stop => {
            p.rect_filled(Rect::from_center_size(center, Vec2::splat(11.0 * k)), 2.0, color);
        }
        Icon::Gear => {
            p.circle_stroke(center, 3.2 * k, s);
            p.circle_stroke(center, 6.8 * k, s);
            for n in 0..8 {
                let d = Vec2::angled(n as f32 * std::f32::consts::TAU / 8.0);
                p.line_segment([center + d * 6.8 * k, center + d * 9.8 * k], Stroke::new(2.6 * k, color));
            }
        }
        _ => {}
    }
}

pub fn named(r: &Response, name: &str) {
    let on = r.enabled();
    r.widget_info(|| WidgetInfo::labeled(Role::Button, on, name));
}

/// Botão só de ícone, com o nome na dica e no leitor de tela.
pub fn icon_button(ui: &mut Ui, i: Icon, name: &str) -> Response {
    let c = pal(ui);
    let (rect, r) = ui.allocate_exact_size(Vec2::splat(30.0), Sense::click());
    named(&r, name);
    let hot = r.hovered() || r.has_focus();
    if hot {
        ui.painter().rect_filled(rect, 8.0, c.hover);
    }
    icon(ui.painter(), rect.center(), 17.0, i, if hot { c.text } else { c.faint });
    r.on_hover_text(name).on_hover_cursor(CursorIcon::PointingHand)
}

/// Botão redondo cheio (enviar, parar).
pub fn round_button(ui: &mut Ui, i: Icon, name: &str, on: bool) -> Response {
    let c = pal(ui);
    let (rect, r) = ui.allocate_exact_size(Vec2::splat(34.0), if on { Sense::click() } else { Sense::hover() });
    r.widget_info(|| WidgetInfo::labeled(Role::Button, on, name));
    let fill = if !on { c.accent.gamma_multiply(0.4) } else if r.hovered() { c.accent.gamma_multiply(0.85) } else { c.accent };
    ui.painter().rect_filled(rect, 10.0, fill);
    icon(ui.painter(), rect.center(), 18.0, i, Color32::WHITE.gamma_multiply(if on { 1.0 } else { 0.7 }));
    r.on_hover_text(name)
}

/// Linha inteira clicável: menus e navegação lateral.
pub fn row(ui: &mut Ui, i: Option<Icon>, label: &str, selected: bool, color: Option<Color32>) -> Response {
    let c = pal(ui);
    let (rect, r) = ui.allocate_exact_size(vec2(ui.available_width(), 32.0), Sense::click());
    named(&r, label);
    if selected || r.hovered() || r.has_focus() {
        ui.painter().rect_filled(rect, 8.0, if selected { c.hover } else { c.hover.gamma_multiply(0.75) });
    }
    let ink = color.unwrap_or(if selected { c.text } else { c.soft });
    let mut x = rect.left() + 10.0;
    if let Some(i) = i {
        icon(ui.painter(), pos2(x + 8.0, rect.center().y), 17.0, i, ink);
        x += 27.0;
    }
    clipped(ui, pos2(x, rect.center().y), rect.right() - 8.0 - x, label, sans(14.0), ink);
    r.on_hover_cursor(CursorIcon::PointingHand)
}

/// Uma linha de texto que termina em reticências se não couber.
pub fn clipped(ui: &Ui, left: Pos2, width: f32, text: &str, font: FontId, color: Color32) {
    let mut job = text::LayoutJob::simple_singleline(text.replace('\n', " "), font, color);
    job.wrap = text::TextWrapping::truncate_at_width(width.max(0.0));
    let g = ui.painter().layout_job(job);
    ui.painter().galley(left - vec2(0.0, g.size().y / 2.0), g, color);
}

pub fn primary(ui: &mut Ui, label: &str) -> Response {
    let c = pal(ui);
    let t = RichText::new(label).color(c.bg).font(medium(14.0));
    ui.add(Button::new(t).fill(c.text).stroke(Stroke::NONE))
}

pub fn danger(ui: &mut Ui, label: &str) -> Response {
    let t = RichText::new(label).color(Color32::WHITE).font(medium(14.0));
    ui.add(Button::new(t).fill(hex(0xb53333)).stroke(Stroke::NONE))
}

pub fn dot(ui: &mut Ui, color: Color32) {
    let (r, _) = ui.allocate_exact_size(vec2(10.0, 18.0), Sense::hover());
    ui.painter().circle_filled(r.center(), 4.0, color);
}

pub fn field(value: &mut String) -> TextEdit<'_> {
    TextEdit::singleline(value).margin(Margin::symmetric(12, 9)).desired_width(f32::INFINITY)
}

pub fn area(value: &mut String, rows: usize) -> TextEdit<'_> {
    TextEdit::multiline(value).margin(Margin::symmetric(12, 9)).desired_width(f32::INFINITY).desired_rows(rows)
}

pub fn card(ui: &Ui) -> Frame {
    let c = pal(ui);
    Frame::new().fill(c.raised).stroke(Stroke::new(1.0, c.line)).corner_radius(14.0).inner_margin(16.0)
}
