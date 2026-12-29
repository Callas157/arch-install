"""Troca a voz do microfone ao vivo pela de uma amostra. Roda no ambiente do imitador, na placa de vídeo.

O modelo é o Seed-VC (https://github.com/Plachtaa/seed-vc, GPL-3.0), baixado do projeto original e não distribuído aqui.
O laço ao vivo segue o real-time-gui.py dele; por isso este arquivo também é GPL-3.0.
Uso: trocador.py PASTA --baixar | PASTA AMOSTRA ORIGEM DESTINO
"""

import json
import os
import sys
import time
import types
from pathlib import Path

os.environ.setdefault('TQDM_DISABLE', '1')  # uma barra de progresso por bloco encheria o registro
FILES = {
    'dit': ('Plachta/Seed-VC', 'DiT_uvit_tat_xlsr_ema.pth', '257283f9f41585055e8f858fba4fd044e5caed6e'),
    'campplus': ('funasr/campplus', 'campplus_cn_common.bin', '4fabf087b172c8d3c2e461a824025321bfab0240'),
    'hift': ('FunAudioLLM/CosyVoice-300M', 'hift.pt', '24c40509c3c5ea6fe06b5f8790ff99e3714a6bee'),
}
WORDS = ('facebook/wav2vec2-xls-r-300m', '1a640f32ac3e39899438a2931f9924c02f080a54')
BLOCK, FADE, LEFT, RIGHT, USEFUL = .18, .04, 2.5, .02, .5  # segundos; valores que o projeto mediu em uma RTX 3060
STEPS = (10, 8, 6, 4)


def say(**data):
    OUT.write(json.dumps(data, ensure_ascii=False) + '\n')
    OUT.flush()


def files():
    from huggingface_hub import hf_hub_download, snapshot_download
    found = {name: hf_hub_download(repo, file, revision=revision) for name, (repo, file, revision) in FILES.items()}
    found['xlsr'] = snapshot_download(WORDS[0], revision=WORDS[1], allow_patterns=['*.json', 'pytorch_model.bin', '*.safetensors'])
    return found


class Changer:
    def __init__(self, code, sample):
        import numpy as np
        import torch
        import yaml
        # O projeto importa esta biblioteca, mas o modelo ao vivo não a usa.
        for name in ('dac', 'dac.nn', 'dac.nn.quantize'):
            sys.modules.setdefault(name, types.ModuleType(name))
        sys.modules['dac.nn.quantize'].VectorQuantize = None
        sys.path.append(str(code))
        import librosa
        from modules.audio import mel_spectrogram
        from modules.campplus.DTDNN import CAMPPlus
        from modules.commons import build_model, load_checkpoint, recursive_munch
        from modules.hifigan.f0_predictor import ConvRNNF0Predictor
        from modules.hifigan.generator import HiFTGenerator
        from transformers import Wav2Vec2Model
        self.np, self.torch, found = np, torch, files()
        self.device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
        config = yaml.safe_load((code / 'configs/presets/config_dit_mel_seed_uvit_xlsr_tiny.yml').read_text())
        params = recursive_munch(config['model_params'])
        params.dit_type = 'DiT'
        model = load_checkpoint(build_model(params, stage='DiT'), None, found['dit'], load_only_params=True, ignore_modules=[],
                                is_distributed=False)[0]
        for part in model.values():
            part.eval().to(self.device)
        model.cfm.estimator.setup_caches(max_batch_size=1, max_seq_length=2048)
        self.model = model
        self.style = CAMPPlus(feat_dim=80, embedding_size=192)
        self.style.load_state_dict(torch.load(found['campplus'], map_location='cpu', weights_only=True))
        hift = yaml.safe_load((code / 'configs/hifigan.yml').read_text())
        self.vocoder = HiFTGenerator(**hift['hift'], f0_predictor=ConvRNNF0Predictor(**hift['f0_predictor']))
        self.vocoder.load_state_dict(torch.load(found['hift'], map_location='cpu', weights_only=True))
        self.words = Wav2Vec2Model.from_pretrained(found['xlsr'])
        self.words.encoder.layers = self.words.encoder.layers[:params.speech_tokenizer.output_layer]
        self.kind = torch.float16 if self.device.type == 'cuda' else torch.float32
        for part in (self.style, self.vocoder, self.words):
            part.eval().to(self.device)
        self.words.to(self.kind)
        spect = config['preprocess_params']['spect_params']
        self.rate, self.hop = config['preprocess_params']['sr'], spect['hop_length']
        self.mel = lambda wave: mel_spectrogram(wave, n_fft=spect['n_fft'], win_size=spect['win_length'], hop_size=self.hop,
                                                num_mels=spect['n_mels'], sampling_rate=self.rate, fmin=spect['fmin'],
                                                fmax=None if spect['fmax'] == 'None' else 8000, center=False)
        self.resample = lambda wave: librosa.resample(wave, orig_sr=self.rate, target_sr=16000)
        voice, _ = librosa.load(sample, sr=self.rate)
        self.learn(voice[:self.rate * 10])
        unit = self.unit = self.rate // 50
        frames = lambda seconds: round(seconds * 50) * unit  # noqa: E731
        self.block, self.fade, self.left, self.right = frames(BLOCK), frames(FADE), frames(LEFT), frames(RIGHT)
        self.heard = np.zeros(self.left + self.fade + unit + self.block + self.right, np.float32)
        self.heard_16k = np.zeros(320 * (len(self.heard) // unit), np.float32)
        self.tail = torch.zeros(self.fade, device=self.device)
        self.rise = torch.sin(.5 * np.pi * torch.linspace(0, 1, self.fade, device=self.device)) ** 2
        self.noise, self.hold, self.step, self.slow = .003, 0, 0, 0

    def content(self, wave):
        wave = (wave - wave.mean()) / (wave.var() + 1e-7).sqrt()
        return self.words(wave[None].to(self.kind)).last_hidden_state.float()

    def learn(self, voice):
        """O que o modelo precisa saber da voz escolhida: feito uma vez só."""
        import torchaudio
        torch = self.torch
        with torch.inference_mode():
            wave = torch.from_numpy(voice).to(self.device)
            short = torch.from_numpy(self.resample(voice)).to(self.device)
            features = torchaudio.compliance.kaldi.fbank(short[None], num_mel_bins=80, dither=0, sample_frequency=16000)
            self.voice = self.style((features - features.mean(dim=0, keepdim=True))[None])
            wave, short = wave[:self.rate * 3], short[:48000]  # ao vivo, um trecho curto basta e responde mais rápido
            self.prompt = self.mel(wave[None])
            self.start = self.model.length_regulator(self.content(short), ylens=torch.LongTensor([self.prompt.size(2)]).to(self.device),
                                                     n_quantizers=3, f0=None)[0]

    def convert(self, steps):
        torch, skip = self.torch, int((LEFT - USEFUL) * 50)
        unit = self.unit
        length, tail = (self.block + self.fade + unit) // unit, self.right // unit
        content = self.content(torch.from_numpy(self.heard_16k).to(self.device))[:, skip:]
        size = int((self.left // unit + length + tail - skip) / 50 * self.rate // self.hop)
        content = self.model.length_regulator(content, ylens=torch.LongTensor([size]).to(self.device), n_quantizers=3, f0=None)[0]
        content = torch.cat([self.start, content], dim=1)
        mel = self.model.cfm.inference(content, torch.LongTensor([content.size(1)]).to(self.device), self.prompt, self.voice, None,
                                       n_timesteps=steps, inference_cfg_rate=.7)[:, :, self.prompt.size(-1):]
        wave = self.vocoder(mel.float()).squeeze()
        return wave[-(length + tail) * unit:-tail * unit]

    def __call__(self, block):
        np, torch = self.np, self.torch
        size = len(block)
        self.heard = np.concatenate([self.heard[size:], block])
        fresh = self.resample(self.heard[-size - 2 * self.unit:])[320:]
        kept = 320 * (size // self.unit)
        self.heard_16k = np.concatenate([self.heard_16k[kept:], np.zeros(kept, np.float32)])
        self.heard_16k[-len(fresh):] = fresh
        level = float(np.sqrt(np.mean(block ** 2)))
        speaking = level > max(self.noise * 2.5, .004)
        if not speaking:
            self.noise = self.noise * .95 + level * .05
        self.hold = 4 if speaking else max(0, self.hold - 1)
        if not self.hold:  # em silêncio a placa de vídeo descansa, e o ruído da sala não vira voz
            out = np.zeros(size, np.float32)
            out[:self.fade] = (self.tail * (1 - self.rise)).cpu().numpy()
            self.tail = torch.zeros_like(self.tail)
            return out
        begin = time.perf_counter()
        with torch.inference_mode():
            wave = self.convert(STEPS[self.step]).clone()
            near = wave[None, None, :self.fade + self.unit]  # emenda onde as duas pontas mais se parecem
            match = torch.nn.functional.conv1d(near, self.tail[None, None])[0, 0]
            power = torch.sqrt(torch.nn.functional.conv1d(near ** 2, torch.ones(1, 1, self.fade, device=self.device))[0, 0] + 1e-8)
            wave = wave[int(torch.argmax(match / power)):]
            wave[:self.fade] = wave[:self.fade] * self.rise + self.tail * (1 - self.rise)
            self.tail = wave[size:size + self.fade].clone()
            out = wave[:size].cpu().numpy()
        spent = time.perf_counter() - begin
        self.slow = self.slow + 1 if spent > BLOCK * .85 else 0
        if self.slow >= 3 and self.step < len(STEPS) - 1:  # um jogo pesado aberto: menos capricho, sem picotar
            self.step, self.slow = self.step + 1, 0
            say(passos=STEPS[self.step], ms=round(spent * 1000))
        self.spent = spent
        return out


def main():
    global OUT
    OUT = os.fdopen(os.dup(1), 'w', encoding='utf-8', buffering=1)
    os.dup2(2, 1)
    code = Path(sys.argv[1])
    if '--baixar' in sys.argv:
        files()
        return say(pronto=True)
    import fluxo
    sample, source, sink = sys.argv[2:5]
    changer = Changer(code, sample)
    if changer.device.type == 'cpu' and not os.environ.get('ULTRON_TROCADOR_CPU'):
        return say(erro='Para trocar a voz ao vivo eu preciso da placa de vídeo NVIDIA, e ela não está disponível.')
    test = changer.np.random.default_rng(0).normal(0, .05, changer.block).astype('float32')
    for _ in range(6):  # os primeiros são sempre mais lentos
        changer(test)
    changer.heard[:], changer.heard_16k[:], changer.tail, changer.hold = 0, 0, changer.tail * 0, 0
    changer.step, changer.slow, changer.noise = 0, 0, .003
    fluxo.run(changer, changer.block, changer.rate, source, sink, lambda: say(pronto=True, ms=round(changer.spent * 1000)))


if __name__ == '__main__':
    main()
