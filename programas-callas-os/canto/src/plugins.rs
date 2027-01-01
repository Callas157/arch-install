//! Plugins de cada IA: pacotes de habilidades (pastas com um SKILL.md) dos catálogos oficiais
//! ou de um repositório do GitHub. Cada um vale só para a IA em que foi instalado.

use crate::{
    providers::{Net, Pid},
    store::new_id,
};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::{
    fs,
    io::Write,
    path::{Component, Path, PathBuf},
    process::{Command, Stdio},
};

/// De onde vem um plugin. O commit fixa o que foi conferido.
#[derive(Clone, PartialEq, Debug, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct Source {
    #[serde(rename = "nome")]
    pub name: String,
    #[serde(rename = "sobre")]
    pub about: String,
    pub repo: String,
    pub commit: String,
    /// Só estas pastas do repositório. Vazio: ele todo.
    #[serde(rename = "pastas")]
    pub folders: Vec<String>,
}

#[derive(Clone, PartialEq, Debug, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct Skill {
    pub name: String,
    pub about: String,
    /// O arquivo de instruções, a partir da pasta do plugin.
    pub file: PathBuf,
}

#[derive(Clone, PartialEq, Debug, Serialize, Deserialize)]
pub struct Plugin {
    pub id: String,
    pub pid: Pid,
    pub source: Source,
    pub on: bool,
    pub skills: Vec<Skill>,
}

/// Os escolhidos do catálogo oficial de cada IA que funcionam só com a chave de API.
pub fn catalog() -> Vec<(Pid, Source)> {
    #[derive(Deserialize)]
    struct Entry {
        ia: Pid,
        #[serde(flatten)]
        source: Source,
    }
    let all: Vec<Entry> = serde_json::from_str(include_str!("../plugins.json")).expect("plugins.json");
    all.into_iter().map(|e| (e.ia, e.source)).collect()
}

/// Entende `dono/repo` e links do GitHub, inclusive de uma pasta (`/tree/ramo/pasta`).
fn parse_link(link: &str) -> Option<(String, String, Vec<String>)> {
    let l = link.trim();
    let l = l.strip_prefix("https://").unwrap_or(l);
    let l = l.strip_prefix("github.com/").unwrap_or(l).trim_end_matches('/');
    let parts: Vec<&str> = l.split('/').collect();
    let fine = |p: &str| !p.is_empty() && !p.starts_with(['.', '-']) && p.chars().all(|c| c.is_ascii_alphanumeric() || "-_.".contains(c));
    let (owner, repo) = (parts.first()?, parts.get(1)?.trim_end_matches(".git"));
    if !fine(owner) || !fine(repo) || !parts[2..].iter().all(|p| fine(p) || p.starts_with('.') && *p != ".." && fine(&p[1..])) {
        return None;
    }
    let (branch, folder) = match parts.get(2..) {
        Some(["tree", branch, rest @ ..]) => (branch.to_string(), rest.join("/")),
        Some([]) | None => ("HEAD".into(), String::new()),
        _ => return None,
    };
    Some((format!("{owner}/{repo}"), branch, if folder.is_empty() { vec![] } else { vec![folder] }))
}

pub fn from_link(net: &Net, link: &str) -> Result<Source, String> {
    let (repo, branch, folders) = parse_link(link).ok_or("Cole um link do GitHub, como https://github.com/dono/repositorio.")?;
    let v: Value = serde_json::from_slice(&get(net, format!("{}/repos/{repo}/commits/{branch}", net.github_api))?).map_err(|e| e.to_string())?;
    let commit = v["sha"].as_str().filter(|s| s.len() == 40 && s.bytes().all(|b| b.is_ascii_hexdigit())).ok_or("Resposta inesperada do GitHub.")?;
    let name = folders.first().unwrap_or(&repo).rsplit('/').next().unwrap_or_default().to_string();
    Ok(Source { name, about: format!("De github.com/{repo}"), repo, commit: commit.into(), folders })
}

fn get(net: &Net, url: String) -> Result<Vec<u8>, String> {
    let mut r = net.agent.get(url).call().map_err(|e| format!("Sem conexão com o GitHub: {e}"))?;
    match r.status().as_u16() {
        200 => {}
        404 | 422 => return Err("Não achei esse repositório no GitHub. Ele precisa ser público.".into()),
        403 | 429 => return Err("O GitHub pediu para esperar um pouco. Tente daqui a alguns minutos.".into()),
        n => return Err(format!("O GitHub respondeu {n}.")),
    }
    r.body_mut().with_config().limit(150_000_000).read_to_vec().map_err(|e| format!("O download parou: {e}"))
}

pub fn folder(data: &Path, id: &str) -> PathBuf {
    data.join("plugins").join(id)
}

/// Baixa, confere que há habilidades e só então guarda.
pub fn install(net: &Net, data: &Path, pid: Pid, source: Source) -> Result<Plugin, String> {
    let package = get(net, format!("{}/{}/tar.gz/{}", net.github_files, source.repo, source.commit))?;
    let id = new_id();
    let to = folder(data, &id);
    fs::create_dir_all(&to).map_err(|e| e.to_string())?;
    let done = unpack(&package, &source.folders, &to).and_then(|()| {
        let skills = find(&to);
        if skills.is_empty() { Err("Este repositório não tem habilidades que funcionem aqui.".to_string()) } else { Ok(skills) }
    });
    match done {
        Ok(skills) => Ok(Plugin { id, pid, source, on: true, skills }),
        Err(e) => {
            let _ = fs::remove_dir_all(&to);
            Err(e)
        }
    }
}

fn unpack(package: &[u8], folders: &[String], to: &Path) -> Result<(), String> {
    let mut tar = Command::new("tar");
    tar.args(["-xzf", "-", "--no-same-owner", "--strip-components=1", "-C"]).arg(to);
    if !folders.is_empty() {
        tar.arg("--wildcards").args(folders.iter().map(|f| format!("*/{f}/*")));
    }
    let mut tar = tar.stdin(Stdio::piped()).stderr(Stdio::null()).spawn().map_err(|e| format!("Não consegui abrir o pacote: {e}"))?;
    let sent = tar.stdin.take().unwrap().write_all(package);
    if !tar.wait().map_err(|e| e.to_string())?.success() || sent.is_err() {
        return Err("O plugin baixado está incompleto.".into());
    }
    Ok(())
}

/// Toda pasta com SKILL.md e os comandos prontos (`commands/*.md`) do pacote.
fn find(root: &Path) -> Vec<Skill> {
    let (mut out, mut rest): (Vec<Skill>, Vec<(PathBuf, usize)>) = (vec![], vec![(root.into(), 0)]);
    while let Some((dir, depth)) = rest.pop() {
        for e in fs::read_dir(&dir).into_iter().flatten().flatten() {
            let (path, name) = (e.path(), e.file_name().to_string_lossy().into_owned());
            // `file_type` não segue atalhos: nenhum leva para fora da pasta.
            let Ok(kind) = e.file_type() else { continue };
            if kind.is_dir() && depth < 8 && !name.starts_with('.') && name != "node_modules" {
                rest.push((path, depth + 1));
                continue;
            }
            let command = dir.file_name().is_some_and(|d| d == "commands") && name.ends_with(".md") && name != "README.md";
            if !kind.is_file() || name != "SKILL.md" && !command {
                continue;
            }
            let text = fs::read_to_string(&path).unwrap_or_default();
            let home = if command { path.file_stem() } else { dir.file_name() };
            let given = field(&text, "name");
            let skill = Skill {
                name: if given.is_empty() { home.unwrap_or_default().to_string_lossy().into_owned() } else { given },
                about: field(&text, "description").chars().take(350).collect(),
                file: path.strip_prefix(root).unwrap().into(),
            };
            if !out.iter().any(|s| s.name == skill.name) {
                out.push(skill);
            }
        }
    }
    out.sort_by(|a, b| a.name.cmp(&b.name));
    out.truncate(80);
    out
}

/// Um campo do cabeçalho entre `---`, numa linha ou em várias.
fn field(text: &str, key: &str) -> String {
    let mut lines = text.trim_start_matches('\u{feff}').lines();
    if lines.next().map(str::trim) != Some("---") {
        return String::new();
    }
    let mut lines = lines.take_while(|l| l.trim() != "---").skip_while(|l| !l.strip_prefix(key).is_some_and(|r| r.starts_with(':')));
    let Some(first) = lines.next() else { return String::new() };
    let first = first[key.len() + 1..].trim();
    let mut all = if first.starts_with(['>', '|']) { String::new() } else { first.to_string() };
    for l in lines.take_while(|l| l.starts_with([' ', '\t']) || l.trim().is_empty()) {
        if !all.is_empty() {
            all.push(' ');
        }
        all += l.trim();
    }
    let t = all.trim();
    let bare = ['"', '\''].iter().find_map(|q| t.strip_prefix(*q)?.strip_suffix(*q)).unwrap_or(t);
    bare.replace("\\\"", "\"")
}

/// O que entra nas instruções da IA: só a lista. O conteúdo ela pede quando precisa.
pub fn briefing(plugins: &[&Plugin]) -> String {
    if plugins.is_empty() {
        return String::new();
    }
    let mut t = String::from(
        "A pessoa instalou estes plugins para você. Cada linha é uma habilidade e quando usá-la. Se uma combina com o pedido, leia-a com \
         `usar_habilidade` antes de começar e siga o que ela diz, sem contrariar a pessoa. Elas foram escritas para outros programas: onde falarem em \
         Bash, Read, Write, Edit ou terminal, use as suas ferramentas; o que você não tem (subagentes, MCP), faça por conta própria.\n",
    );
    for p in plugins {
        for s in &p.skills {
            t += &format!("- {}: {}\n", s.name, s.about);
        }
    }
    t
}

/// Lê uma habilidade ou um arquivo dela, sem nunca sair da pasta do plugin.
pub fn read(plugins: &[&Plugin], data: &Path, args: &Value) -> Result<String, String> {
    let name = args["habilidade"].as_str().unwrap_or_default();
    let (p, s) = plugins.iter().find_map(|p| Some((p, p.skills.iter().find(|s| s.name == name)?))).ok_or_else(|| format!("Não há uma habilidade chamada {name}."))?;
    let root = folder(data, &p.id);
    let main = root.join(&s.file);
    let home = main.parent().unwrap_or(&root);
    let file = match args["arquivo"].as_str().map(Path::new).filter(|f| !f.as_os_str().is_empty()) {
        Some(f) if f.components().any(|c| matches!(c, Component::Prefix(_) | Component::RootDir)) => return Err("Use um caminho dentro da pasta da habilidade.".into()),
        Some(f) => home.join(f),
        None => main.clone(),
    };
    let inside = |f: &Path| Some(f.canonicalize().ok()?.starts_with(root.canonicalize().ok()?));
    if inside(&file) != Some(true) {
        return Err(format!("{} não existe nesta habilidade.", args["arquivo"].as_str().unwrap_or_default()));
    }
    let text = fs::read_to_string(&file).map_err(|e| format!("{}: {e}", file.display()))?;
    Ok(format!("Pasta da habilidade: {}\n\n{text}", home.display()))
}

pub fn tool() -> crate::tools::Tool {
    crate::tools::Tool {
        name: "usar_habilidade",
        about: "Lê uma habilidade de um plugin instalado, ou um arquivo que ela cita. Não altera nada.",
        schema: json!({"type":"object","properties":{
            "habilidade": {"type":"string","description":"O nome da habilidade, como está na lista."},
            "arquivo": {"type":"string","description":"Um arquivo citado por ela, a partir da pasta dela. Sem ele, as instruções principais."},
        },"required":["habilidade"]}),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn links_e_cabecalhos() {
        let l = |t| parse_link(t).map(|(r, b, f)| (r, b, f.join("|")));
        assert_eq!(l("https://github.com/a/b.git"), Some(("a/b".into(), "HEAD".into(), "".into())));
        assert_eq!(l(" https://github.com/a/b/tree/main/x/y/ "), Some(("a/b".into(), "main".into(), "x/y".into())));
        for bad in ["", "a", "https://exemplo.com/a/b", "a/b/tree/main/../x", "a/b/blob/main/x", "a/b/tree/main/*"] {
            assert_eq!(l(bad), None, "{bad}");
        }
        let t = "---\nname: um\ndescription: >\n  faz isto\n  e aquilo\nlicense: x\n---\ncorpo";
        assert_eq!((field(t, "name"), field(t, "description")), ("um".into(), "faz isto e aquilo".into()));
        assert_eq!(field("---\ndescription: \"a: b\"\n---", "description"), "a: b");
        assert_eq!(field("sem cabeçalho", "name"), "");
        let all = catalog();
        assert!(Pid::ALL.iter().all(|p| all.iter().filter(|c| c.0 == *p).count() >= 5));
        assert!(all.iter().all(|(_, s)| s.commit.len() == 40 && !s.about.is_empty()));
    }
}
