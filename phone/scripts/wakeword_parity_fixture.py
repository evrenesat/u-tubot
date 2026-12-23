# /// script
# requires-python = ">=3.10"
# dependencies = ["openwakeword==0.6.0", "onnxruntime==1.32.0", "numpy", "requests", "tqdm", "scikit-learn", "piper-tts"]
# ///
"""Writes the wake-word parity fixture: clips (16 kHz mono PCM16 WAV) and the upstream openWakeWord scores for them.

Usage: uv run phone/scripts/wakeword_parity_fixture.py MODELS_DIR VOICE_ONNX OUT_DIR

MODELS_DIR holds the pinned melspectrogram.onnx, embedding_model.onnx and hey_jarvis_v0.1.onnx (the Gradle task
`fetchWakewordModels` downloads them). VOICE_ONNX is a Piper voice (en_US-ljspeech-medium, public domain data).
Scores come from the upstream `openwakeword.Model.predict_clip` (padding 1 s, 1280-sample chunks), twice:
`scores` with upstream's own start state (an embedding buffer of seeded random noise) and `scores_zero_init` with the
embedding buffer set to zeros, the start state the Kotlin detector uses (it cannot reproduce numpy's random numbers).
Piper is a build-time tool only; nothing of it ships.
"""
import json
import shutil
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
import openwakeword
from openwakeword.model import Model

SAMPLE_RATE = 16000
SEED = 7
WINDOW = 16
EMBEDDING_SIZE = 96
NOISE_SECONDS = 2
NOISE_AMPLITUDE = 3000
CLIPS = {
    "hey_jarvis": ("Hey Jarvis.", 1.0),
    "hey_jarvis_slow": ("Hey Jarvis.", 1.35),
    "other_speech": ("What is the weather like in Amsterdam today.", 1.0),
    "lookalike": ("Hey Travis, can you pass the salt.", 1.0),
}


def synth(voice: Path, text: str, length_scale: float, out: Path) -> None:
    raw = out.with_suffix(".raw.wav")
    subprocess.run(
        ["python", "-m", "piper", "-m", str(voice), "-f", str(raw), "--length-scale", str(length_scale)],
        input=text.encode(), check=True,
    )
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw), "-ac", "1", "-ar", str(SAMPLE_RATE),
         "-sample_fmt", "s16", str(out)], check=True,
    )
    raw.unlink()


def read(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as f:
        assert f.getframerate() == SAMPLE_RATE and f.getnchannels() == 1 and f.getsampwidth() == 2
        return np.frombuffer(f.readframes(f.getnframes()), dtype=np.int16)


def run(model: Model, wav: Path) -> list:
    return [float(next(iter(p.values()))) for p in model.predict_clip(str(wav), padding=1)]


def main() -> None:
    models, voice, out = (Path(a) for a in sys.argv[1:4])
    out.mkdir(parents=True, exist_ok=True)
    resources = Path(openwakeword.__file__).parent / "resources" / "models"
    resources.mkdir(parents=True, exist_ok=True)
    for name in ("melspectrogram.onnx", "embedding_model.onnx", "hey_jarvis_v0.1.onnx"):
        shutil.copy(models / name, resources / name)
    for name, (text, scale) in CLIPS.items():
        synth(voice, text, scale, out / f"{name}.wav")
    rng = np.random.default_rng(SEED)
    noise = rng.integers(-NOISE_AMPLITUDE, NOISE_AMPLITUDE, SAMPLE_RATE * NOISE_SECONDS).astype(np.int16)
    with wave.open(str(out / "noise.wav"), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(SAMPLE_RATE)
        f.writeframes(noise.tobytes())

    expected = {"upstream": "openwakeword 0.6.0, onnxruntime 1.32.0", "padding_s": 1, "chunk": 1280, "clips": {}}
    for wav in sorted(out.glob("*.wav")):
        np.random.seed(SEED)
        model = Model(
            wakeword_models=[str(resources / "hey_jarvis_v0.1.onnx")],
            inference_framework="onnx",
        )
        scores = run(model, wav)
        np.random.seed(SEED)
        zero = Model(wakeword_models=[str(resources / "hey_jarvis_v0.1.onnx")], inference_framework="onnx")
        zero.preprocessor.feature_buffer = np.zeros((WINDOW, EMBEDDING_SIZE))
        zero_scores = run(zero, wav)
        expected["clips"][wav.name] = {
            "scores": scores, "scores_zero_init": zero_scores, "max": max(scores), "samples": int(read(wav).size),
        }
        print(wav.name, "chunks", len(scores), "max", round(max(scores), 4))
    (out / "expected_scores.json").write_text(json.dumps(expected, indent=1))


if __name__ == "__main__":
    main()
