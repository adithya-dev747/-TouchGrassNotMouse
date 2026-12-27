"""Synchronized 7-stage mechanical servo clicks + heavy faceplate lock + Arc Reactor eye ignition audio."""

from __future__ import annotations

import io
import subprocess
import threading
import wave
import winsound

import numpy as np


def _build_wav_bytes(samples: np.ndarray, sample_rate: int = 22050) -> bytes:
    clipped = np.clip(samples, -1.0, 1.0)
    pcm = (clipped * 32767.0).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())
    return buf.getvalue()


def _add_mechanical_lock(sig: np.ndarray, sr: int, lock_t: float, heavy: bool = False, rng=None) -> None:
    """Inject a crisp servo whirr approaching lock_t followed by a sharp metallic snap-click."""
    n = len(sig)
    t = np.arange(n) / float(sr)
    # Short servo approach whirr (0.28s before lock)
    w_mask = (t >= lock_t - 0.28) & (t < lock_t)
    if np.any(w_mask):
        tw = t[w_mask] - (lock_t - 0.28)
        freq = 160.0 + 380.0 * (tw / 0.28)
        env = np.sin(np.pi * (tw / 0.28)) * (0.22 if heavy else 0.14)
        sig[w_mask] += env * np.sin(2.0 * np.pi * np.cumsum(freq) / sr)

    # Metallic click / clank at lock_t
    c_mask = (t >= lock_t) & (t < lock_t + (0.25 if heavy else 0.12))
    if np.any(c_mask):
        tc = t[c_mask] - lock_t
        decay = np.exp(-tc * (16.0 if heavy else 38.0))
        noise = rng.normal(0.0, 1.0, len(tc)) if rng is not None else 0.0
        amp = 0.42 if heavy else 0.24
        sig[c_mask] += amp * decay * (
            0.45 * np.sin(2.0 * np.pi * (145.0 if heavy else 260.0) * tc)
            + 0.35 * np.sin(2.0 * np.pi * (480.0 if heavy else 820.0) * tc)
            + 0.25 * noise
        )


def _synth_suit_up_wav() -> bytes:
    """4.9s audio perfectly timed to Stages 1-7 of the mechanical helmet assembly."""
    sr = 22050
    dur = 5.10
    sig = np.zeros(int(sr * dur), dtype=np.float64)
    rng = np.random.default_rng(7)

    # Timed mechanical clicks matching Stages 1..5 lock timestamps
    for lock_t in (0.55, 0.65, 1.20, 1.30, 1.72, 2.02, 2.65, 3.05, 3.18, 3.30):
        _add_mechanical_lock(sig, sr, lock_t, heavy=False, rng=rng)

    # Stage 6: Heavy metallic faceplate slam-lock at 4.22s
    _add_mechanical_lock(sig, sr, 4.22, heavy=True, rng=rng)

    # Stage 7: Intense Arc Reactor LED eye ignition power-up at 4.50s -> 5.05s
    t = np.arange(len(sig)) / float(sr)
    e_mask = t >= 4.50
    te = t[e_mask] - 4.50
    env = np.clip(te / 0.12, 0.0, 1.0) * np.exp(-np.maximum(0.0, te - 0.28) * 5.0)
    f = 130.0 + 620.0 * np.clip(te / 0.40, 0.0, 1.0) ** 1.2
    phase = 2.0 * np.pi * np.cumsum(f) / sr
    sig[e_mask] += env * (
        0.34 * np.sin(phase)
        + 0.18 * np.sin(2.0 * phase)
        + 0.14 * np.sin(2.0 * np.pi * 1318.5 * te)
    )

    return _build_wav_bytes(sig, sr)


def _synth_power_down_wav() -> bytes:
    sr = 22050
    dur = 0.85
    t = np.linspace(0.0, dur, int(sr * dur), endpoint=False)
    env = np.exp(-t * 3.0)
    freq = 440.0 * np.exp(-t * 2.4) + 55.0
    phase = 2.0 * np.pi * np.cumsum(freq) / sr
    sig = env * (0.35 * np.sin(phase) + 0.15 * np.sin(2.0 * phase))
    return _build_wav_bytes(sig, sr)


_SUIT_UP_WAV = _synth_suit_up_wav()
_POWER_DOWN_WAV = _synth_power_down_wav()


def _speak_jarvis(text: str) -> None:
    try:
        ps = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "$s.Rate = 1; $s.Volume = 85; "
            f"$s.Speak('{text}')"
        )
        subprocess.Popen(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception:
        pass


def play_suit_up_fx(with_voice: bool = True) -> None:
    def _run() -> None:
        try:
            winsound.PlaySound(_SUIT_UP_WAV, winsound.SND_MEMORY)
        except Exception:
            pass
        if with_voice:
            _speak_jarvis("Mark 85 online. All systems operational, sir.")

    threading.Thread(target=_run, daemon=True).start()


def play_power_down_fx() -> None:
    def _run() -> None:
        try:
            winsound.PlaySound(_POWER_DOWN_WAV, winsound.SND_MEMORY)
        except Exception:
            pass

    threading.Thread(target=_run, daemon=True).start()
