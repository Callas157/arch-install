//! Markdown das respostas: vira blocos uma vez só e depois é desenhado.

use crate::theme::*;
use eframe::egui::{self, text::LayoutJob, text_selection::LabelSelectionState, *};
use pulldown_cmark::{CodeBlockKind, Event, HeadingLevel, Options, Parser, Tag, TagEnd};
use std::{
    collections::HashMap,
    hash::{DefaultHasher, Hash, Hasher},
    rc::Rc,
    sync::LazyLock,
};
use syntect::{easy::HighlightLines, highlighting::ThemeSet, parsing::SyntaxSet};

#[derive(Clone, Default, Debug, PartialEq)]
pub struct Span {
    pub text: String,
    pub bold: bool,
    pub italic: bool,
    pub strike: bool,
    pub code: bool,
    pub link: Option<String>,
}

#[derive(Debug)]
pub enum Kind {
    Para,
    Heading(u8),
    Code { lang: String, text: String },
    Table(Vec<Vec<Vec<Span>>>),
    Rule,
}

#[derive(Debug)]
pub struct Block {
    pub kind: Kind,
    pub spans: Vec<Span>,
    /// Nível de lista, com o marcador só na primeira linha do item.
    pub depth: usize,
    pub marker: String,
    pub quote: bool,
}

pub fn parse(src: &str) -> Vec<Block> {
    let opts = Options::ENABLE_TABLES | Options::ENABLE_STRIKETHROUGH | Options::ENABLE_TASKLISTS;
    let mut out: Vec<Block> = Vec::new();
    let mut spans: Vec<Span> = Vec::new();
    let mut style = Span::default();
    let mut lists: Vec<Option<u64>> = Vec::new();
    let (mut marker, mut quote, mut head) = (String::new(), 0usize, None);
    let mut code: Option<(String, String)> = None;
    let mut table: Vec<Vec<Vec<Span>>> = Vec::new();
    let mut in_table = false;

    macro_rules! flush {
        ($kind:expr) => {
            out.push(Block {
                kind: $kind,
                spans: std::mem::take(&mut spans),
                depth: lists.len(),
                marker: std::mem::take(&mut marker),
                quote: quote > 0,
            })
        };
    }
    macro_rules! pending {
        () => {
            if !spans.is_empty() && !in_table {
                flush!(Kind::Para)
            }
        };
    }
    for e in Parser::new_ext(src, opts) {
        match e {
            Event::Start(t) => match t {
                Tag::Heading { level, .. } => {
                    pending!();
                    head = Some(match level {
                        HeadingLevel::H1 => 1,
                        HeadingLevel::H2 => 2,
                        _ => 3,
                    });
                }
                Tag::Paragraph => pending!(),
                Tag::BlockQuote(_) => {
                    pending!();
                    quote += 1;
                }
                Tag::CodeBlock(k) => {
                    pending!();
                    let lang = match k {
                        CodeBlockKind::Fenced(l) => l.split([' ', ',']).next().unwrap_or("").to_string(),
                        CodeBlockKind::Indented => String::new(),
                    };
                    code = Some((lang, String::new()));
                }
                Tag::List(n) => {
                    pending!();
                    lists.push(n);
                }
                Tag::Item => {
                    pending!();
                    marker = match lists.last_mut() {
                        Some(Some(n)) => {
                            *n += 1;
                            format!("{}.", *n - 1)
                        }
                        _ => "•".into(),
                    };
                }
                Tag::Table(_) => {
                    pending!();
                    in_table = true;
                    table.clear();
                }
                Tag::TableHead | Tag::TableRow => table.push(Vec::new()),
                Tag::Strong => style.bold = true,
                Tag::Emphasis => style.italic = true,
                Tag::Strikethrough => style.strike = true,
                Tag::Link { dest_url, .. } | Tag::Image { dest_url, .. } => style.link = Some(dest_url.to_string()),
                _ => {}
            },
            Event::End(t) => match t {
                TagEnd::Heading(_) => flush!(Kind::Heading(head.take().unwrap_or(3))),
                TagEnd::Paragraph | TagEnd::Item => pending!(),
                TagEnd::BlockQuote(_) => {
                    pending!();
                    quote = quote.saturating_sub(1);
                }
                TagEnd::CodeBlock => {
                    if let Some((lang, text)) = code.take() {
                        flush!(Kind::Code { lang, text: text.trim_end_matches('\n').into() });
                    }
                }
                TagEnd::List(_) => {
                    pending!();
                    lists.pop();
                }
                TagEnd::TableCell => {
                    let cell = std::mem::take(&mut spans);
                    if let Some(r) = table.last_mut() {
                        r.push(cell);
                    }
                }
                TagEnd::Table => {
                    in_table = false;
                    let t = std::mem::take(&mut table);
                    flush!(Kind::Table(t));
                }
                TagEnd::Strong => style.bold = false,
                TagEnd::Emphasis => style.italic = false,
                TagEnd::Strikethrough => style.strike = false,
                TagEnd::Link | TagEnd::Image => style.link = None,
                _ => {}
            },
            Event::Text(t) => match &mut code {
                Some((_, c)) => c.push_str(&t),
                None => spans.push(Span { text: t.to_string(), ..style.clone() }),
            },
            Event::Code(t) => spans.push(Span { text: t.to_string(), code: true, ..style.clone() }),
            Event::Html(t) | Event::InlineHtml(t) => spans.push(Span { text: t.to_string(), ..style.clone() }),
            Event::SoftBreak => spans.push(Span { text: " ".into(), ..style.clone() }),
            Event::HardBreak => spans.push(Span { text: "\n".into(), ..style.clone() }),
            Event::Rule => {
                pending!();
                flush!(Kind::Rule);
            }
            Event::TaskListMarker(done) => marker = if done { "☑" } else { "☐" }.into(),
            _ => {}
        }
    }
    pending!();
    out
}

/// Guarda o que já foi interpretado e colorido, por conteúdo.
#[derive(Default)]
pub struct Cache {
    blocks: HashMap<u64, Rc<Vec<Block>>>,
    code: HashMap<u64, LayoutJob>,
}

fn key(v: impl Hash) -> u64 {
    let mut h = DefaultHasher::new();
    v.hash(&mut h);
    h.finish()
}

fn job(spans: &[Span], size: f32, bold: bool, c: Pal) -> LayoutJob {
    let mut j = LayoutJob::default();
    for s in spans {
        let font = if s.code {
            mono(size - 2.0)
        } else if bold || s.bold {
            serif_bold(size)
        } else if s.italic {
            serif_italic(size)
        } else {
            serif(size)
        };
        let color = if s.link.is_some() { c.accent } else { c.text };
        let mut f = TextFormat { font_id: font, color, line_height: Some(size * 1.6), valign: Align::Center, ..Default::default() };
        f.italics = s.italic && (bold || s.bold);
        if s.code {
            f.background = if c.dark { c.hover } else { c.hover.gamma_multiply(0.8) };
        }
        if s.strike {
            f.strikethrough = Stroke::new(1.0, color);
        }
        if s.link.is_some() {
            f.underline = Stroke::new(1.0, color.gamma_multiply(0.6));
        }
        j.append(&s.text, 0.0, f);
    }
    j
}

/// Texto selecionável com links clicáveis no meio.
fn rich(ui: &mut Ui, spans: &[Span], size: f32, bold: bool) {
    let c = pal(ui);
    let links = spans.iter().any(|s| s.link.is_some());
    let label = Label::new(job(spans, size, bold, c)).selectable(true).wrap();
    if !links {
        ui.add(label);
        return;
    }
    let (pos, galley, mut r) = label.sense(Sense::click()).layout_in_ui(ui);
    if let Some(p) = r.hover_pos() {
        let inside = galley.rows.iter().any(|row| row.rect().translate(pos.to_vec2()).contains(p));
        let mut at = usize::from(galley.cursor_from_pos(p - pos).index);
        let mut hit = None;
        for s in spans {
            let n = s.text.chars().count();
            if at < n {
                hit = s.link.as_deref();
                break;
            }
            at -= n;
        }
        // Só páginas da web: a resposta de uma IA não abre arquivo nem programa.
        if let Some(url) = hit.filter(|u| inside && (u.starts_with("https://") || u.starts_with("http://"))) {
            r = r.on_hover_text(url).on_hover_cursor(CursorIcon::PointingHand);
            if r.clicked() {
                ui.ctx().open_url(OpenUrl::new_tab(url));
            }
        }
    }
    LabelSelectionState::label_text_selection(ui, &r, pos, galley, c.text, Stroke::NONE);
}

fn highlight(lang: &str, text: &str, c: Pal) -> LayoutJob {
    static SYN: LazyLock<SyntaxSet> = LazyLock::new(SyntaxSet::load_defaults_newlines);
    static THEMES: LazyLock<ThemeSet> = LazyLock::new(ThemeSet::load_defaults);
    let font = mono(13.0);
    let line_height = Some(20.0);
    let mut j = LayoutJob::default();
    let alias = match lang.to_lowercase().as_str() {
        "typescript" | "ts" | "tsx" | "jsx" => "js".into(),
        "shell" | "zsh" | "fish" | "console" => "sh".into(),
        "toml" | "ini" | "conf" => "yaml".into(),
        l => l.to_string(),
    };
    let syntax = SYN.find_syntax_by_token(&alias);
    // Bloco enorme fica sem cor, para a janela não engasgar.
    if let Some(s) = syntax.filter(|_| text.len() < 60_000) {
        let theme = &THEMES.themes[if c.dark { "base16-eighties.dark" } else { "InspiredGitHub" }];
        let mut h = HighlightLines::new(s, theme);
        for line in syntect::util::LinesWithEndings::from(text) {
            for (st, t) in h.highlight_line(line, &SYN).unwrap_or_default() {
                let f = st.foreground;
                let color = Color32::from_rgb(f.r, f.g, f.b);
                j.append(t, 0.0, TextFormat { font_id: font.clone(), color, line_height, ..Default::default() });
            }
        }
    }
    if j.text.len() != text.len() {
        j = LayoutJob::default();
        j.append(text, 0.0, TextFormat { font_id: font, color: c.text, line_height, ..Default::default() });
    }
    j.wrap.max_width = f32::INFINITY;
    j
}

impl Cache {
    pub fn show(&mut self, ui: &mut Ui, src: &str) {
        if self.blocks.len() > 600 {
            self.blocks.clear();
        }
        if self.code.len() > 600 {
            self.code.clear();
        }
        let blocks = self.blocks.entry(key(src)).or_insert_with(|| Rc::new(parse(src))).clone();
        ui.spacing_mut().item_spacing.y = 10.0;
        for (n, b) in blocks.iter().enumerate() {
            ui.push_id(n, |ui| self.block(ui, b));
        }
    }

    fn block(&mut self, ui: &mut Ui, b: &Block) {
        let c = pal(ui);
        let indent = b.depth as f32 * 24.0 + if b.quote { 16.0 } else { 0.0 };
        let r = ui.horizontal_top(|ui| {
            ui.spacing_mut().item_spacing.x = 0.0;
            if indent > 0.0 {
                let (rect, _) = ui.allocate_exact_size(vec2(indent, 24.0), Sense::hover());
                let at = rect.right_top() + vec2(-8.0, 13.0);
                ui.painter().text(at, Align2::RIGHT_CENTER, &b.marker, sans(14.5), c.soft);
            }
            ui.vertical(|ui| self.content(ui, b, c));
        });
        if b.quote {
            let x = r.response.rect.left() + 3.0;
            ui.painter().vline(x, r.response.rect.y_range(), Stroke::new(3.0, c.line));
        }
    }

    fn content(&mut self, ui: &mut Ui, b: &Block, c: Pal) {
        match &b.kind {
            Kind::Para => rich(ui, &b.spans, 16.0, false),
            Kind::Heading(n) => {
                ui.add_space(4.0);
                rich(ui, &b.spans, [23.0, 20.0, 17.0][*n as usize - 1], true);
            }
            Kind::Rule => {
                ui.separator();
            }
            Kind::Code { lang, text } => self.code(ui, lang, text, c),
            Kind::Table(rows) => {
                let cols = rows.iter().map(Vec::len).max().unwrap_or(1).max(1);
                let w = ((ui.available_width() - 24.0) / cols as f32 - 16.0).max(90.0);
                ScrollArea::horizontal().auto_shrink([true, true]).show(ui, |ui| {
                    Frame::new().stroke(Stroke::new(1.0, c.line)).corner_radius(10.0).inner_margin(Margin::symmetric(12, 8)).show(
                        ui,
                        |ui| {
                            egui::Grid::new("tabela").spacing([16.0, 10.0]).max_col_width(w).show(ui, |ui| {
                                for (i, r) in rows.iter().enumerate() {
                                    for cell in r {
                                        rich(ui, cell, 14.5, i == 0);
                                    }
                                    ui.end_row();
                                }
                            });
                        },
                    );
                });
            }
        }
    }

    fn code(&mut self, ui: &mut Ui, lang: &str, text: &str, c: Pal) {
        let job = self.code.entry(key((lang, text, c.dark))).or_insert_with(|| highlight(lang, text, c)).clone();
        Frame::new().fill(c.code).stroke(Stroke::new(1.0, c.line.gamma_multiply(0.7))).corner_radius(10.0).inner_margin(Margin::symmetric(14, 8)).show(
            ui,
            |ui| {
                ui.set_width(ui.available_width());
                ui.spacing_mut().item_spacing.y = 4.0;
                ui.horizontal(|ui| {
                    ui.label(RichText::new(if lang.is_empty() { "código" } else { lang }).font(sans(12.0)).color(c.faint));
                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                        if icon_button(ui, Icon::Copy, "Copiar código").clicked() {
                            ui.ctx().copy_text(text.into());
                        }
                    });
                });
                ScrollArea::horizontal().auto_shrink([false, true]).show(ui, |ui| {
                    ui.add(Label::new(job).selectable(true).extend());
                    ui.add_space(6.0);
                });
            },
        );
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn blocos() {
        let b = parse("# T\n\nola **forte** `x` [l](https://a.b)\n\n1. um\n2. dois\n   - sub\n\n```rust\nfn a() {}\n```\n\n|a|b|\n|-|-|\n|1|2|\n\n> cita\n\n- [x] feito");
        assert!(matches!(b[0].kind, Kind::Heading(1)));
        assert!(b[1].spans.iter().any(|s| s.bold && s.text == "forte"));
        assert_eq!(b[1].spans.last().unwrap().link.as_deref(), Some("https://a.b"));
        assert_eq!((b[2].marker.as_str(), b[3].marker.as_str(), b[4].marker.as_str(), b[4].depth), ("1.", "2.", "•", 2));
        assert!(matches!(&b[5].kind, Kind::Code { lang, text } if lang == "rust" && text == "fn a() {}"));
        assert!(matches!(&b[6].kind, Kind::Table(r) if r.len() == 2 && r[1][1][0].text == "2"));
        assert!(b[7].quote);
        assert_eq!(b[8].marker, "☑");
    }
}
