"""Synthesized Iron Man mechanical servo + Arc Reactor audio & JARVIS voice (100% offline)."""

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


def _synth_suit_up_wav() -> bytes:
    """Synthesize metallic servo clank + rising Arc Reactor hum + HUD boot chime."""
    sr = 22050
    dur = 1.45
    t = np.linspace(0.0, dur, int(sr * dur), endpoint=False)

    # 1. Mechanical servo sweep + metallic clank at 0.35s
    servo_freq = 120.0 + 420.0 * np.exp(-((t - 0.18) / 0.16) ** 2)
    servo = 0.25 * np.sin(2.0 * np.pi * np.cumsum(servo_freq) / sr) * np.exp(-t * 2.5)

    clank_env = np.exp(-np.maximum(0.0, t - 0.32) * 28.0) * (t >= 0.32)
    rng = np.random.default_rng(42)
    clank_noise = rng.normal(0.0, 1.0, len(t))
    clank = clank_env * (
        0.35 * np.sin(2.0 * np.pi * 190.0 * t)
        + 0.25 * np.sin(2.0 * np.pi * 540.0 * t)
        + 0.20 * clank_noise
    )

    # 2. Rising Arc Reactor harmonic whine (0.35s -> 1.3s)
    arc_env = np.clip((t - 0.30) / 0.35, 0.0, 1.0) * np.exp(-np.maximum(0.0, t - 1.05) * 4.5)
    arc_f = 95.0 + 380.0 * np.clip((t - 0.30) / 0.95, 0.0, 1.0) ** 1.4
    phase = 2.0 * np.pi * np.cumsum(arc_f) / sr
    arc = arc_env * (0.28 * np.sin(phase) + 0.14 * np.sin(2.0 * phase) + 0.07 * np.sin(3.0 * phase))

    # 3. Crisp JARVIS holographic boot chime at 0.95s
    chime_env = np.exp(-np.maximum(0.0, t - 0.95) * 7.5) * (t >= 0.95)
    chime = chime_env * (
        0.22 * np.sin(2.0 * np.pi * 880.0 * t)
        + 0.18 * np.sin(2.0 * np.pi * 1318.5 * t)
        + 0.12 * np.sin(2.0 * np.pi * 1760.0 * t)
    )

    return _build_wav_bytes(servo + clank + arc + chime, sr)


def _synth_power_down_wav() -> bytes:
    """Synthesize descending Arc Reactor power-down + visor retract."""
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
    """Offline Windows SAPI speech synthesis (runs silently in background)."""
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
