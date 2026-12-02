# /// script
# requires-python = ">=3.10"
# dependencies = ["silero-vad==5.1.2", "numpy"]
# ///
"""Writes the Silero VAD parity fixture: a 2 s synthetic 16 kHz mono PCM16 WAV and the upstream speech probabilities for it.

Usage: uv run phone/scripts/vad_parity_fixture.py OUT_DIR

The probabilities come from the upstream `silero-vad` 5.1.2 package with its bundled `silero_vad.onnx` (sha256 pinned in
`phone/wakeword/models.lock.json`, the file the Gradle task fetches). One value per 512-sample chunk, from a reset state.
The WAV is synthetic (a vowel-like harmonic burst between two silences, plus fixed noise), so nothing of it is a recording.
"""
import json
import sys
import wave
from pathlib import Path

import numpy as np
import torch
from silero_vad import load_silero_vad

SAMPLE_RATE = 16000
SECONDS = 2
CHUNK = 512
SEED = 7


def synthesize() -> np.ndarray:
    rng = np.random.default_rng(SEED)
    t = np.arange(SAMPLE_RATE) / SAMPLE_RATE
    voiced = np.zeros_like(t)
    for h in range(1, 30):
        formant = 1.0 / (1.0 + ((h * 120.0 - 700.0) / 300.0) ** 2)
        voiced += formant * np.sin(2 * np.pi * 120.0 * h * t)
    envelope = np.clip(np.sin(np.pi * np.arange(SAMPLE_RATE) / SAMPLE_RATE * 2.0), 0.0, 1.0) ** 2
    burst = voiced * envelope * 0.1
    signal = np.zeros(SECONDS * SAMPLE_RATE)
    signal[int(0.5 * SAMPLE_RATE): int(0.5 * SAMPLE_RATE) + burst.size] = burst
    signal += rng.normal(0.0, 0.002, signal.size)
    return np.clip(signal * 32767, -32768, 32767).astype(np.int16)


def upstream_probabilities(samples: np.ndarray) -> list:
    model = load_silero_vad(onnx=True)
    model.reset_states()
    probabilities = []
    for start in range(0, samples.size - CHUNK + 1, CHUNK):
        chunk = torch.from_numpy(samples[start:start + CHUNK].astype(np.float32) / 32768.0)
        probabilities.append(float(model(chunk, SAMPLE_RATE).reshape(-1)[0]))
    return probabilities


def main() -> None:
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    samples = synthesize()
    with wave.open(str(out / "speech_like.wav"), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(SAMPLE_RATE)
        f.writeframes(samples.tobytes())
    result = {
        "upstream": "silero-vad 5.1.2, silero_vad.onnx sha256 2623a2953f6ff3d2c1e61740c6cdb7168133479b267dfef114a4a3cc5bdd788f",
        "sample_rate": SAMPLE_RATE,
        "chunk": CHUNK,
        "clip": "speech_like.wav",
        "probabilities": upstream_probabilities(samples),
    }
    (out / "expected_probabilities.json").write_text(json.dumps(result, indent=1) + "\n")


if __name__ == "__main__":
    main()
