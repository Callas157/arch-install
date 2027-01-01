//! Troca o próprio programa por uma versão mais nova.

use crate::providers::Net;
use serde::Deserialize;
use serde_json::Value;
use std::{
    ffi::OsStr,
    fs,
    io::{ErrorKind, Read, Write},
    os::unix::fs::PermissionsExt,
    path::{Path, PathBuf},
    process::{Command, Stdio},
    time::Duration,
};

pub const REPO: &str = "https://github.com/Callas157/arch-install";
const PLACE: &str = "Callas157/arch-install";
const FOLDER: &str = "programas-callas-os/canto";

/// Onde a Central instala a Central IA.
pub fn folder() -> PathBuf {
    crate::store::data_dir().with_file_name("callas-canto")
}

/// Aonde o atalho de uma novidade leva.
#[derive(Clone, Copy, PartialEq, Debug, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Place {
    Conversa,
    Copilot,
    Projetos,
    Biblioteca,
    Plugins,
    Computador,
}

#[derive(Deserialize)]
pub struct Item {
    pub titulo: String,
    pub texto: String,
    pub abrir: Option<Place>,
}

/// O que uma versão trouxe e qual IA a fez.
#[derive(Deserialize)]
pub struct News {
    pub versao: String,
    pub por: String,
    pub itens: Vec<Item>,
}

/// A Central também lê este arquivo, para contar o que mudou no Histórico.
pub fn news() -> Vec<News> {
    serde_json::from_str(include_str!("../novidades.json")).expect("novidades.json")
}

/// A versão instalada no disco, que pode já ser mais nova que esta janela.
fn on_disk(folder: &Path) -> Option<String> {
    fs::read_to_string(folder.join("VERSION")).ok().map(|v| v.trim().to_string()).filter(|v| newer(v))
}

/// Acompanha, enquanto a janela está aberta, a versão instalada pela Central e a publicada.
pub fn watch(net: &Net, folder: &Path, tell: impl Fn(crate::app::Bg)) {
    let (mut ready, mut out) = (None, String::new());
    for turn in 0u64.. {
        let now = on_disk(folder);
        if now.is_some() && now != ready {
            tell(crate::app::Bg::Ready(now.clone().unwrap_or_default()));
            ready = now;
        }
        // A cada dez minutos; a Central costuma instalar antes.
        if turn % 120 == 0 && ready.is_none() && let Ok((_, v)) = published(net) && newer(&v) && v != out {
            tell(crate::app::Bg::Published(v.clone()));
            out = v;
        }
        std::thread::sleep(Duration::from_secs(5));
    }
}

fn get(net: &Net, url: String) -> Result<Vec<u8>, String> {
    let mut r = net.agent.get(url).call().map_err(|e| format!("Sem conexão com o GitHub: {e}"))?;
    if !r.status().is_success() {
        return Err(format!("O GitHub respondeu {}.", r.status().as_u16()));
    }
    r.body_mut().with_config().limit(200_000_000).read_to_vec().map_err(|e| format!("O download parou: {e}"))
}

fn numbers(v: &str) -> Vec<u32> {
    v.trim().split('.').map(|n| n.parse().unwrap_or(0)).collect()
}

/// Commit e versão publicados. O commit fixa de onde tudo é baixado.
pub fn published(net: &Net) -> Result<(String, String), String> {
    let v: Value = serde_json::from_slice(&get(net, format!("{}/repos/{PLACE}/commits/main", net.github_api))?).map_err(|e| e.to_string())?;
    let commit = v["sha"].as_str().filter(|s| s.len() == 40 && s.bytes().all(|b| b.is_ascii_hexdigit())).ok_or("Resposta inesperada do GitHub.")?;
    let toml = String::from_utf8(get(net, format!("{}/{PLACE}/{commit}/{FOLDER}/Cargo.toml", net.github_raw))?).map_err(|e| e.to_string())?;
    let version = toml.lines().find_map(|l| l.strip_prefix("version = \"")).and_then(|l| l.split('"').next()).ok_or("Não achei a versão publicada.")?;
    Ok((commit.into(), version.into()))
}

pub fn newer(published: &str) -> bool {
    numbers(published) > numbers(env!("CARGO_PKG_VERSION"))
}

/// Baixa e instala a versão publicada, se for mais nova que esta.
pub fn install_published(net: &Net, to: &Path) -> Result<String, String> {
    let (commit, version) = published(net)?;
    if !newer(&version) {
        return Err(format!("A Central IA já está na versão mais nova ({}).", env!("CARGO_PKG_VERSION")));
    }
    let package = get(net, format!("{}/{PLACE}/{commit}/{FOLDER}/callas-canto.tar.gz", net.github_raw))?;
    let new = to.with_file_name(".callas-canto-baixado");
    let _ = fs::remove_dir_all(&new);
    fs::create_dir_all(&new).map_err(|e| e.to_string())?;
    let done = (|| {
        let mut tar = Command::new("tar").args(["-xzf", "-", "--no-same-owner", "-C"]).arg(&new).stdin(Stdio::piped()).spawn().map_err(|e| format!("Não consegui abrir o pacote: {e}"))?;
        let sent = tar.stdin.take().unwrap().write_all(&package);
        if !tar.wait().map_err(|e| e.to_string())?.success() || sent.is_err() {
            return Err("O pacote baixado está incompleto.".to_string());
        }
        install_file(to, &new.join("app/callas-canto"))
    })();
    let _ = fs::remove_dir_all(&new);
    done
}

/// Só troca depois que o programa novo prova que abre. O anterior fica ao lado.
pub fn install_file(to: &Path, program: &Path) -> Result<String, String> {
    if !to.join("callas-canto").is_file() {
        return Err("A Central IA não foi instalada pela Central neste computador. Instale por ela primeiro.".into());
    }
    let mut start = [0; 4];
    fs::File::open(program).and_then(|mut f| f.read_exact(&mut start)).map_err(|e| format!("{}: {e}", program.display()))?;
    if &start != b"\x7fELF" {
        return Err(format!("{} não é um programa compilado.", program.display()));
    }
    let fail = |e: std::io::Error| format!("Não consegui atualizar: {e}");
    let new = to.join("callas-canto.novo");
    fs::copy(program, &new).map_err(fail)?;
    fs::set_permissions(&new, fs::Permissions::from_mode(0o755)).map_err(fail)?;
    let mut tries = 0;
    let answer = loop {
        match Command::new(&new).arg("--version").stdin(Stdio::null()).output() {
            // Um comando aberto durante a cópia segura o arquivo por um instante.
            Err(e) if e.kind() == ErrorKind::ExecutableFileBusy && tries < 40 => {
                tries += 1;
                std::thread::sleep(Duration::from_millis(50));
            }
            other => break other,
        }
    };
    let answer = answer.map_err(|e| {
        let _ = fs::remove_file(&new);
        fail(e)
    })?;
    let version = String::from_utf8_lossy(&answer.stdout).trim().to_string();
    let good = answer.status.success() && !version.is_empty() && version.split('.').all(|n| n.parse::<u32>().is_ok());
    if !good {
        let _ = fs::remove_file(&new);
        return Err("O programa novo não abre neste computador. Nada foi trocado.".into());
    }
    fs::copy(to.join("callas-canto"), to.join("callas-canto.anterior")).map_err(fail)?;
    fs::rename(&new, to.join("callas-canto")).map_err(fail)?;
    fs::write(to.join("VERSION"), format!("{version}\n")).map_err(fail)?;
    Ok(version)
}

/// A janela fecha, grava tudo e só então o programa novo abre.
pub static RESTART: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);

/// Abre o programa instalado no lugar deste.
pub fn restart() {
    use std::os::unix::process::CommandExt;
    let _ = Command::new(folder().join("callas-canto")).args::<_, &OsStr>([]).exec();
}
