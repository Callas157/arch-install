"""Voz imitada: roda no ambiente separado da clonagem e fala pela entrada e saída padrão.

Cada linha recebida é um JSON {"id", "texto", "amostra", "saida"}; cada linha devolvida
diz se o arquivo WAV ficou pronto. O modelo (Chatterbox, licença MIT) roda no próprio PC e
põe em todo áudio uma marca inaudível que diz que ele foi feito por IA. Não remover.
"""

import json
import os
import sys

REPO = "ResembleAI/chatterbox"
FILES = [
    "ve.pt",
    "t3_mtl23ls_v2.safetensors",
    "s3gen.pt",
    "grapheme_mtl_merged_expanded_v1.json",
    "conds.pt",
    "Cangjie5_TC.json",
]


def main() -> None:
    # As bibliotecas escrevem na saída padrão: só as respostas podem sair por ela.
    out = os.fdopen(os.dup(1), "w", encoding="utf-8", buffering=1)
    os.dup2(2, 1)

    def say(**data) -> None:
        out.write(json.dumps(data, ensure_ascii=False) + "\n")
        out.flush()

    from huggingface_hub import snapshot_download

    folder = snapshot_download(REPO, allow_patterns=FILES)
    if "--baixar" in sys.argv:
        say(pronto=True)
        return

    import soundfile
    import torch
    from chatterbox.mtl_tts import ChatterboxMultilingualTTS

    device = "cuda" if torch.cuda.is_available() else "cpu"
    try:
        model = ChatterboxMultilingualTTS.from_local(folder, device)
    except torch.cuda.OutOfMemoryError:  # um jogo aberto pode ocupar a placa toda
        torch.cuda.empty_cache()
        device = "cpu"
        model = ChatterboxMultilingualTTS.from_local(folder, device)
    say(pronto=True, placa=device)

    current = None
    for line in sys.stdin:
        job = json.loads(line)
        try:
            if job["amostra"] != current:
                model.prepare_conditionals(job["amostra"])
                current = job["amostra"]
            audio = model.generate(job["texto"][:400], language_id="pt")
            soundfile.write(job["saida"], audio.squeeze(0).numpy(), model.sr)
            say(id=job["id"], ok=True)
        except Exception as error:  # noqa: BLE001 -- a próxima frase ainda pode dar certo
            say(id=job["id"], ok=False, erro=str(error)[:200])


if __name__ == "__main__":
    main()
