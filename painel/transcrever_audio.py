"""Processa um áudio local em um processo isolado do painel."""
import sys

import av
import numpy as np
from faster_whisper import WhisperModel


TAXA = 16000
MAX_AMOSTRAS = 15 * 60 * TAXA


class AudioLongo(Exception):
    pass


def amostras_audio(caminho):
    resampler = av.AudioResampler(format="s16", layout="mono", rate=TAXA)
    partes, total = [], 0
    with av.open(caminho, mode="r") as audio:
        if audio.duration and audio.duration > 15 * 60 * av.time_base:
            raise AudioLongo
        for frame in audio.decode(audio=0):
            for convertido in resampler.resample(frame):
                total += convertido.samples
                if total > MAX_AMOSTRAS:
                    raise AudioLongo
                partes.append(convertido.to_ndarray().reshape(-1))
        for convertido in resampler.resample(None):
            if total + convertido.samples > MAX_AMOSTRAS:
                raise AudioLongo
            partes.append(convertido.to_ndarray().reshape(-1))
    if not partes:
        return np.empty(0, dtype=np.float32)
    return np.concatenate(partes).astype(np.float32) / 32768


def main(caminho, modelo):
    try:
        audio = amostras_audio(caminho)
    except AudioLongo:
        return 2
    if not audio.size:
        return 0
    motor = WhisperModel(modelo, device="cpu", compute_type="int8", cpu_threads=1, local_files_only=True)
    segmentos, _ = motor.transcribe(audio, language="pt", vad_filter=True, beam_size=3,
                                    condition_on_previous_text=False)
    print(" ".join(s.text.strip() for s in segmentos))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(*sys.argv[1:]))
