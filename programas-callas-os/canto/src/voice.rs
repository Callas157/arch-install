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
        atomic::{AtomicBool, AtomicU8, AtomicU32, Ordering},
    },
    time::Duration,
};
use whisper_rs::{FullParams, SamplingStrategy, WhisperContext, WhisperContextParameters, WhisperState};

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
        let url = format!("{base}/{}", self.file);
        let done = fetch(&url, &part, self.megabytes, self.sha256, percent, cancel).and_then(|()| fs::rename(&part, &path).map_err(|e| e.to_string()));
        if done.is_err() {
            let _ = fs::remove_file(&part);
        }
        done
    }
}

/// Baixa um arquivo grande contando o andamento. Só serve se chegar idêntico ao conferido.
pub fn fetch(url: &str, part: &Path, megabytes: u32, sha256: &str, percent: &AtomicU32, cancel: &AtomicBool) -> Result<(), String> {
    let agent: ureq::Agent = ureq::Agent::config_builder()
        .user_agent("canto")
        .timeout_connect(Some(Duration::from_secs(20)))
        .timeout_per_read(Some(Duration::from_secs(60)))
        .build()
        .into();
    let r = agent.get(url).call().map_err(|e| format!("Não consegui baixar: {e}"))?;
    let mut body = r.into_body().into_with_config().limit(u64::from(megabytes + 10) * 1_000_000).reader();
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
        file.write_all(&piece[..n]).map_err(|e| format!("Não consegui guardar o arquivo: {e}"))?;
        got += n as u64;
        percent.store((got / (u64::from(megabytes) * 10_000)).min(100) as u32, Ordering::Relaxed);
    }
    let hex: String = hash.finalize().iter().map(|b| format!("{b:02x}")).collect();
    if hex == sha256 { Ok(()) } else { Err("O arquivo chegou com defeito. Tente de novo.".into()) }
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
pub struct Ear(Mutex<Option<(PathBuf, WhisperState)>>);

/// Abaixo disto é silêncio, e no silêncio o Whisper inventa frases.
const QUIET: f32 = 0.004;

fn heard(samples: &[f32]) -> bool {
    samples.len() >= RATE / 3 && samples.chunks(RATE / 5).any(|c| loudness(c) > QUIET)
}

/// Onde a fala já pode ser fechada: numa pausa, ou no ponto mais quieto quando ela não vem.
fn pause(samples: &[f32]) -> Option<usize> {
    const FRAME: usize = RATE / 10;
    let loud: Vec<f32> = samples.chunks_exact(FRAME).map(loudness).collect();
    if loud.len() < 20 {
        return None;
    }
    if !heard(samples) {
        return Some(samples.len() - RATE / 2);
    }
    // Um microfone com chiado nunca chega ao silêncio: a pausa se mede contra a própria voz.
    let quiet = (loud.iter().fold(0.0f32, |a, b| a.max(*b)) * 0.1).max(QUIET);
    let mut run = 0;
    for (n, l) in loud.iter().enumerate() {
        run = if *l < quiet { run + 1 } else { 0 };
        if run == 5 && n >= 20 && heard(&samples[..(n - 5) * FRAME]) {
            return Some((n - 2) * FRAME);
        }
    }
    let last = loud.len() / 2;
    (loud.len() > 120).then(|| last + loud[last..].iter().enumerate().min_by(|a, b| a.1.total_cmp(b.1)).map_or(0, |m| m.0)).map(|n| n * FRAME)
}

fn join(text: &mut String, more: &str) {
    if !text.is_empty() && !more.is_empty() {
        text.push(' ');
    }
    text.push_str(more);
}

fn words(text: &str) -> Vec<&str> {
    text.split_whitespace().collect()
}

/// A leitura nova só acrescenta palavras no fim da anterior.
fn extends(previous: &str, next: &str) -> bool {
    let (a, b) = (words(previous), words(next));
    !a.is_empty() && b.len() >= a.len() && a.iter().zip(&b).all(|(x, y)| x.eq_ignore_ascii_case(y))
}

/// O que mostrar enquanto a pessoa fala. A primeira leitura entra na hora: escondê-la
/// deixava o campo mudo, porque a seguinte quase nunca repete a frase igual.
/// Só a palavra do fim espera repetir. Se o começo mudar, a correção entra.
fn live(previous: &str, next: &str) -> String {
    if next.is_empty() {
        previous.to_string()
    } else if previous.is_empty() || !extends(previous, next) {
        next.to_string()
    } else {
        previous.to_string()
    }
}

impl Ear {
    /// O texto de um pedaço de fala. `before` é o que já foi dito, para a frase continuar.
    /// Com `state`, desiste assim que o ditado deixar de estar em andamento.
    fn listen(&self, model: &Path, samples: &[f32], before: &str, state: Option<&AtomicU8>) -> Result<String, String> {
        if !can_run() {
            return Err("Este processador é antigo demais para o ditado (falta AVX2).".into());
        }
        let fail = |e: whisper_rs::WhisperError| format!("Não consegui entender o áudio: {e}");
        let mut kept = self.0.lock().unwrap();
        if kept.as_ref().is_none_or(|k| k.0 != model) {
            whisper_rs::install_logging_hooks();
            *kept = None;
            let context = WhisperContext::new_with_params(model, WhisperContextParameters::default()).map_err(fail)?;
            *kept = Some((model.into(), context.create_state().map_err(fail)?));
        }
        let whisper = &mut kept.as_mut().unwrap().1;
        let mut p = FullParams::new(SamplingStrategy::Greedy { best_of: 1 });
        // Metade das linhas do processador costuma ser o número de núcleos, onde ele rende mais.
        let n = std::thread::available_parallelism().map_or(4, |n| n.get());
        p.set_n_threads((n / 2).clamp(n.min(4), 12) as i32);
        // Descobrir o idioma sozinho dobra a espera: vale o do sistema.
        let lang = std::env::var("LC_ALL").or_else(|_| std::env::var("LANG")).unwrap_or_default();
        let lang = lang.get(..2).filter(|l| whisper_rs::get_lang_id(l).is_some()).unwrap_or("pt");
        p.set_language(Some(lang));
        // Nomes que ele não acerta sozinho e que aqui aparecem o tempo todo.
        let tail: String = before.chars().skip(before.chars().count().saturating_sub(200)).collect();
        p.set_initial_prompt(&format!("GitHub, Linux, Callas OS, Central IA, Claude, ChatGPT, Gemini, Grok, Copilot, Steam. {tail}"));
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
        if let Some(s) = state {
            unsafe extern "C" fn over(s: *mut std::ffi::c_void) -> bool {
                unsafe { &*(s as *const AtomicU8) }.load(Ordering::Relaxed) != GOING
            }
            // `state` vive mais que a chamada logo abaixo, a única que usa o endereço.
            unsafe {
                p.set_abort_callback(Some(over));
                p.set_abort_callback_user_data(std::ptr::from_ref(s) as *mut _);
            }
        }
        whisper.full(p, &audio).map_err(fail)?;
        let text: String = whisper.as_iter().map(|s| s.to_str_lossy().map(|t| t.into_owned()).unwrap_or_default()).collect();
        Ok(text.trim().replace("Git Hub", "GitHub").replace("GIT Hub", "GitHub"))
    }

    /// Escreve enquanto a pessoa fala. O que vem antes de uma pausa fica fechado; o resto é
    /// refeito a cada instante, com mais contexto. Parar só espera o último pedaço.
    fn follow(&self, model: &Path, samples: &Mutex<Vec<f32>>, state: &AtomicU8, show: &dyn Fn(String)) -> Result<String, String> {
        let (mut fixed, mut from, mut seen, mut open_guess) = (String::new(), 0, 0, String::new());
        loop {
            let now = state.load(Ordering::Relaxed);
            if now == GONE {
                return Ok(String::new());
            }
            let audio = samples.lock().unwrap()[from..].to_vec();
            if now == GOING && audio.len() < seen + RATE / 2 {
                std::thread::sleep(Duration::from_millis(40));
                continue;
            }
            seen = audio.len();
            let cut = if now == GOING { pause(&audio) } else { Some(audio.len()) };
            let piece = &audio[..cut.unwrap_or(audio.len())];
            let text = if heard(piece) { self.listen(model, piece, &fixed, (now == GOING).then_some(state)) } else { Ok(String::new()) };
            if now == GOING && state.load(Ordering::Relaxed) != GOING {
                continue;
            }
            let text = match text {
                Ok(t) => t,
                // Parar no meio de uma leitura não pode jogar fora o que já estava na tela.
                Err(_) if now == ENDED && !open_guess.trim().is_empty() => open_guess.clone(),
                Err(e) => return Err(e),
            };
            if cut.is_some() {
                let kept = open_guess.clone();
                let mut all = fixed.clone();
                join(&mut all, &text);
                if all.trim().is_empty() && !kept.trim().is_empty() {
                    all = kept;
                }
                show(all.clone());
                (fixed, from, seen, open_guess) = (all, from + cut.unwrap(), 0, String::new());
            } else {
                let stable = live(&open_guess, &text);
                if !text.is_empty() {
                    open_guess = text;
                }
                let mut all = fixed.clone();
                join(&mut all, &stable);
                show(all);
            }
            if now == ENDED {
                return if fixed.is_empty() { Err("Não ouvi nada. Confira o microfone e tente de novo.".into()) } else { Ok(fixed) };
            }
        }
    }
}

const GOING: u8 = 0;
const ENDED: u8 = 1;
const GONE: u8 = 2;

/// Um ditado: o microfone aberto e o texto que já saiu dele.
pub struct Dictation {
    recording: Option<Recording>,
    state: Arc<AtomicU8>,
    text: Arc<Mutex<String>>,
}

impl Dictation {
    /// `changed` avisa a cada texto novo; `done` recebe o resultado depois de `stop`, ou o erro na hora.
    pub fn start(
        options: &[Vec<String>],
        ear: Arc<Ear>,
        model: PathBuf,
        changed: impl Fn() + Send + 'static,
        done: impl FnOnce(Result<String, String>) + Send + 'static,
    ) -> Result<Self, String> {
        let recording = Recording::start(options)?;
        let (state, text): (Arc<AtomicU8>, Arc<Mutex<String>>) = Default::default();
        let (samples, flag, out) = (recording.samples.clone(), state.clone(), text.clone());
        std::thread::spawn(move || {
            let r = ear.follow(&model, &samples, &flag, &|t| {
                *out.lock().unwrap() = t;
                changed();
            });
            if flag.load(Ordering::Relaxed) != GONE {
                done(r);
            }
        });
        Ok(Self { recording: Some(recording), state, text })
    }

    pub fn recording(&self) -> Option<&Recording> {
        self.recording.as_ref()
    }

    pub fn text(&self) -> String {
        self.text.lock().unwrap().clone()
    }

    /// Fecha o microfone e termina de escrever.
    pub fn stop(&mut self) {
        self.recording = None;
        self.state.store(ENDED, Ordering::Relaxed);
    }
}

impl Drop for Dictation {
    fn drop(&mut self) {
        self.state.store(GONE, Ordering::Relaxed);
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

#[cfg(test)]
mod tests {
    use super::live;

    #[test]
    fn a_fala_aparece_e_a_palavra_do_fim_espera() {
        assert_eq!(live("", "o gato"), "o gato");
        assert_eq!(live("o gato", "o gato sentou"), "o gato");
        assert_eq!(live("o gato sentou", "o gato sentou no"), "o gato sentou");
        assert_eq!(live("o rato", "o gato sentou"), "o gato sentou");
        assert_eq!(live("GitHub", "github linux"), "GitHub");
        assert_eq!(live("o gato", ""), "o gato");
    }
}
