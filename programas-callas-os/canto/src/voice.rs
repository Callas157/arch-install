//! Ditado: grava o microfone e transforma em texto neste computador, com o
//! Whisper. Não depende da IA que está respondendo nem de internet.

use sha2::{Digest, Sha256};
use std::{
    fs,
    io::{Read, Write},
    path::{Path, PathBuf},
    process::{Child, Command, Stdio},
    sync::{
        Arc, Mutex,
        atomic::{AtomicBool, AtomicU32, Ordering},
    },
    time::Duration,
};
use whisper_rs::{FullParams, SamplingStrategy, WhisperContext, WhisperContextParameters};

const RATE: usize = 16_000;
/// Dez minutos: mais que isso é microfone esquecido ligado.
const LONGEST: usize = RATE * 600;

pub struct Model {
    file: &'static str,
    pub megabytes: u32,
    sha256: &'static str,
}

const FAST: Model = Model { file: "ggml-small-q5_1.bin", megabytes: 190, sha256: "ae85e4a935d7a567bd102fe55afc16bb595bdb618e11b2fc7591bc08120411bb" };
const PRECISE: Model = Model { file: "ggml-large-v3-turbo-q5_0.bin", megabytes: 574, sha256: "394221709cd5ad1f40c46e6031ca61bce88931e6e088c188294c6d5a55ffa7e2" };

pub fn model(precise: bool) -> &'static Model {
    if precise { &PRECISE } else { &FAST }
}

impl Model {
    pub fn path(&self, data: &Path) -> PathBuf {
        data.join("voz").join(self.file)
    }

    /// Baixa uma vez só e confere o arquivo antes de usar.
    pub fn download(&self, data: &Path, base: &str, percent: &AtomicU32, cancel: &AtomicBool) -> Result<(), String> {
        let path = self.path(data);
        fs::create_dir_all(path.parent().unwrap()).map_err(|e| e.to_string())?;
        let part = path.with_extension("parte");
        let done = self.fetch(&part, base, percent, cancel).and_then(|()| fs::rename(&part, &path).map_err(|e| e.to_string()));
        if done.is_err() {
            let _ = fs::remove_file(&part);
        }
        done
    }

    fn fetch(&self, part: &Path, base: &str, percent: &AtomicU32, cancel: &AtomicBool) -> Result<(), String> {
        let agent: ureq::Agent = ureq::Agent::config_builder()
            .user_agent("canto")
            .timeout_connect(Some(Duration::from_secs(20)))
            .timeout_per_read(Some(Duration::from_secs(60)))
            .build()
            .into();
        let url = format!("{base}/{}", self.file);
        let r = agent.get(url).call().map_err(|e| format!("Não consegui baixar o reconhecimento de voz: {e}"))?;
        let mut body = r.into_body().into_with_config().limit(u64::from(self.megabytes + 10) * 1_000_000).reader();
        let mut file = fs::File::create(part).map_err(|e| e.to_string())?;
        let (mut hash, mut got, mut piece) = (Sha256::new(), 0u64, vec![0; 1 << 16]);
        loop {
            if cancel.load(Ordering::Relaxed) {
                return Err("Download cancelado.".into());
            }
            let n = body.read(&mut piece).map_err(|e| format!("O download parou: {e}"))?;
            if n == 0 {
                break;
            }
            hash.update(&piece[..n]);
            file.write_all(&piece[..n]).map_err(|e| format!("Não consegui guardar o reconhecimento de voz: {e}"))?;
            got += n as u64;
            percent.store((got / (u64::from(self.megabytes) * 10_000)).min(100) as u32, Ordering::Relaxed);
        }
        let hex: String = hash.finalize().iter().map(|b| format!("{b:02x}")).collect();
        if hex == self.sha256 { Ok(()) } else { Err("O arquivo de voz chegou com defeito. Tente de novo.".into()) }
    }
}

/// Programas que gravam sem precisar de nada instalado a mais, em ordem.
pub fn recorders() -> Vec<Vec<String>> {
    [
        "parec --raw --format=s16le --rate=16000 --channels=1 --latency-msec=50 --client-name=Central-IA",
        "arecord -q -t raw -f S16_LE -r 16000 -c 1",
    ]
    .iter()
    .map(|l| l.split(' ').map(str::to_string).collect())
    .collect()
}

/// Uma gravação em andamento.
pub struct Recording {
    child: Child,
    samples: Arc<Mutex<Vec<f32>>>,
}

impl Recording {
    pub fn start(options: &[Vec<String>]) -> Result<Self, String> {
        for o in options {
            let Ok(mut child) = Command::new(&o[0]).args(&o[1..]).stdin(Stdio::null()).stdout(Stdio::piped()).stderr(Stdio::null()).spawn() else {
                continue;
            };
            let mut out = child.stdout.take().unwrap();
            let samples: Arc<Mutex<Vec<f32>>> = Default::default();
            let into = samples.clone();
            std::thread::spawn(move || {
                let (mut piece, mut odd) = ([0u8; 4096], Vec::new());
                while let Ok(n @ 1..) = out.read(&mut piece) {
                    odd.extend_from_slice(&piece[..n]);
                    let whole = odd.len() / 2 * 2;
                    let mut all = into.lock().unwrap();
                    all.extend(odd[..whole].chunks_exact(2).map(|b| f32::from(i16::from_le_bytes([b[0], b[1]])) / 32768.0));
                    odd.drain(..whole);
                    if all.len() > LONGEST {
                        break;
                    }
                }
            });
            return Ok(Self { child, samples });
        }
        Err("Não achei como gravar o microfone. Instale o pacote libpulse (parec) ou alsa-utils (arecord).".into())
    }

    pub fn seconds(&self) -> usize {
        self.samples.lock().unwrap().len() / RATE
    }

    /// O volume dos últimos `n` pedaços de 50 ms, de 0 a 1 e do mais novo para o mais antigo.
    pub fn wave(&self, n: usize) -> Vec<f32> {
        let all = self.samples.lock().unwrap();
        // Contados do começo, para cada barra só andar, sem mudar de altura. A raiz faz fala baixa aparecer.
        all.chunks_exact(RATE / 20).rev().take(n).map(|c| (loudness(c) * 6.0).sqrt().min(1.0)).collect()
    }

    pub fn finish(self) -> Vec<f32> {
        std::mem::take(&mut *self.samples.lock().unwrap())
    }
}

impl Drop for Recording {
    fn drop(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

fn loudness(s: &[f32]) -> f32 {
    if s.is_empty() { 0.0 } else { (s.iter().map(|x| x * x).sum::<f32>() / s.len() as f32).sqrt() }
}

/// O modelo fica na memória entre um ditado e outro.
#[derive(Default)]
pub struct Ear(Mutex<Option<(PathBuf, WhisperContext)>>);

impl Ear {
    pub fn listen(&self, model: &Path, samples: &[f32]) -> Result<String, String> {
        // O Whisper inventa frases quando só há silêncio.
        if samples.len() < RATE / 3 || !samples.chunks(RATE / 5).any(|c| loudness(c) > 0.004) {
            return Err("Não ouvi nada. Confira o microfone e tente de novo.".into());
        }
        if !can_run() {
            return Err("Este processador é antigo demais para o ditado (falta AVX2).".into());
        }
        let fail = |e: whisper_rs::WhisperError| format!("Não consegui entender o áudio: {e}");
        let mut kept = self.0.lock().unwrap();
        if kept.as_ref().is_none_or(|k| k.0 != model) {
            whisper_rs::install_logging_hooks();
            *kept = None;
            *kept = Some((model.into(), WhisperContext::new_with_params(model, WhisperContextParameters::default()).map_err(fail)?));
        }
        let mut state = kept.as_ref().unwrap().1.create_state().map_err(fail)?;
        let mut p = FullParams::new(SamplingStrategy::Greedy { best_of: 1 });
        // Metade das linhas do processador costuma ser o número de núcleos, onde ele rende mais.
        let n = std::thread::available_parallelism().map_or(4, |n| n.get());
        p.set_n_threads((n / 2).clamp(n.min(4), 12) as i32);
        // Descobrir o idioma sozinho dobra a espera: vale o do sistema.
        let lang = std::env::var("LC_ALL").or_else(|_| std::env::var("LANG")).unwrap_or_default();
        let lang = lang.get(..2).filter(|l| whisper_rs::get_lang_id(l).is_some()).unwrap_or("pt");
        p.set_language(Some(lang));
        // Nomes que ele não acerta sozinho e que aqui aparecem o tempo todo.
        p.set_initial_prompt("GitHub, Linux, Callas OS, Central IA, Claude, ChatGPT, Gemini, Grok, Steam.");
        p.set_suppress_nst(true);
        p.set_no_context(true);
        p.set_print_progress(false);
        p.set_print_realtime(false);
        p.set_print_special(false);
        p.set_print_timestamps(false);
        // Menos de um segundo ele recusa: completa com silêncio.
        let mut audio = samples.to_vec();
        audio.resize(audio.len().max(RATE * 11 / 10), 0.0);
        // Ele sempre olha 30 s, mesmo que a fala tenha 5: olhar só o que foi gravado, com folga.
        if audio.len() < RATE * 25 {
            p.set_audio_ctx((audio.len() / 320 + 256).min(1500) as i32);
        }
        state.full(p, &audio).map_err(fail)?;
        let text: String = state.as_iter().map(|s| s.to_str_lossy().map(|t| t.into_owned()).unwrap_or_default()).collect();
        let text = text.trim().replace("Git Hub", "GitHub").replace("GIT Hub", "GitHub");
        if text.is_empty() { Err("Não entendi nenhuma palavra. Tente de novo.".into()) } else { Ok(text.into()) }
    }
}

#[cfg(target_arch = "x86_64")]
fn can_run() -> bool {
    is_x86_feature_detected!("avx2") && is_x86_feature_detected!("fma") && is_x86_feature_detected!("f16c") && is_x86_feature_detected!("bmi2")
}
#[cfg(not(target_arch = "x86_64"))]
fn can_run() -> bool {
    true
}
