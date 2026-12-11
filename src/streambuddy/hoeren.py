"""Spracherkennung mit Whisper large-v3-turbo. Es gibt genau ein Modell im Prozess, das Co-Host und
Cutter gemeinsam nutzen. Zwei Kopien hätten zusammen mit Gemma den Grafikspeicher gesprengt.
"""
from __future__ import annotations

import re
import subprocess
import threading
from pathlib import Path
from typing import Iterator

import numpy as np

from . import config, sperre

SR = 16000
_asr = None
_lock = threading.Lock()


def _modell():
    global _asr
    if _asr is None:
        import torch
        from transformers import pipeline

        _asr = pipeline("automatic-speech-recognition", model=config.WHISPER, dtype=torch.float16, device="cuda:0")
    return _asr


def _sprache() -> str:
    return config.einstellungen()["allgemein"]["sprache"]


def schleife(txt: str) -> bool:
    """Whisper-Schleifen wie "Ja. Ja. Ja. Ja." erkennen."""
    w = re.findall(r"\w+", txt.lower())
    return len(w) >= 6 and len(set(w)) <= max(2, len(w) // 4)


def _sauber(seg: list[dict]) -> list[dict]:
    raus, letzte = [], None
    for s in seg:
        t = s["text"].strip().lower()
        if not t or t == letzte or schleife(t) or re.fullmatch(r"(untertitel.*|vielen dank\.?|\.+|thank you\.?)", t):
            continue
        raus.append(s)
        letzte = t
    return raus


def transkribieren(pcm: np.ndarray, woerter: bool = False, batch: int = 8) -> list[dict]:
    """Liefert Abschnitte (oder mit woerter=True einzelne Wörter) mit start, ende, text in Sekunden."""
    with _lock, sperre.KARTE:
        out = _modell()({"raw": pcm, "sampling_rate": SR}, return_timestamps="word" if woerter else True,
                        chunk_length_s=30, batch_size=batch,
                        generate_kwargs={"language": _sprache(), "task": "transcribe"})
    seg = []
    for ch in out["chunks"]:
        a, e = ch["timestamp"]
        if a is None:
            continue
        seg.append({"start": float(a), "ende": float(e if e is not None else a + 1.0), "text": ch["text"].strip()})
    return seg if woerter else _sauber(seg)


def audio_laden(pfad: Path | str, start: float = 0.0, dauer: float | None = None) -> np.ndarray:
    """Tonspur als 16 kHz mono float32 (über ffmpeg, damit auch MKV aus OBS geht)."""
    cmd = ["ffmpeg", "-v", "error", "-nostdin"]
    if start:
        cmd += ["-ss", f"{start:.3f}"]
    cmd += ["-i", str(pfad)]
    if dauer:
        cmd += ["-t", f"{dauer:.3f}"]
    cmd += ["-vn", "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"]
    r = subprocess.run(cmd, capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode != 0:
        raise RuntimeError(f"Ton nicht lesbar: {r.stderr.decode(errors='replace')[-300:]}")
    return np.frombuffer(r.stdout, dtype=np.float32).copy()


def mikrofone() -> list[str]:
    """Audio-Eingänge (DirectShow), wie OBS und ffmpeg sie sehen."""
    r = subprocess.run(["ffmpeg", "-hide_banner", "-list_devices", "true", "-f", "dshow", "-i", "dummy"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return re.findall(r'"([^"]+)" \(audio\)', r.stderr)


def mithoeren(geraet: str, block: int = 15, stop: threading.Event | None = None) -> Iterator[tuple[float, np.ndarray]]:
    """Liest das Mikrofon in Blöcken von `block` Sekunden. Liefert (Sekunden seit Start, Audio)."""
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-nostdin", "-f", "dshow", "-i", f"audio={geraet}", "-ac", "1",
                          "-ar", str(SR), "-f", "f32le", "-"], stdout=subprocess.PIPE,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    n, t = block * SR * 4, 0.0
    try:
        while not (stop and stop.is_set()):
            roh = p.stdout.read(n)
            if len(roh) < n:
                break
            yield t, np.frombuffer(roh, dtype=np.float32).copy()
            t += block
    finally:
        p.kill()


def aus_datei(pfad: Path | str, block: int = 15, tempo: float = 1.0,
              stop: threading.Event | None = None) -> Iterator[tuple[float, np.ndarray]]:
    """Wie mithoeren, aber aus einer Aufnahme (zum Testen ohne Stream). tempo 4 = viermal so schnell."""
    import time

    pcm = audio_laden(pfad)
    t0 = time.time()
    for i in range(0, len(pcm) - block * SR, block * SR):
        if stop and stop.is_set():
            break
        t = i / SR
        warten = (t + block) / tempo - (time.time() - t0)
        if warten > 0:
            time.sleep(warten)
        yield t, pcm[i:i + block * SR]


def wachhalten(stop: threading.Event, takt: float = 2.0) -> None:
    """Hält die Grafikkarte während des Streams wach.

    Nach rund 10 bis 20 Sekunden ohne Arbeit geht die Karte in einen Stromsparzustand. Die nächste Anfrage an
    Gemma brauchte dann im Test 4 bis 5 statt gut 1 Sekunde. Eine winzige Rechnung alle 2 Sekunden verhindert das.
    """
    import torch

    x = torch.ones(256, 256, device="cuda:0", dtype=torch.float16)
    while not stop.wait(takt):
        try:
            (x @ x).sum().item()
        except Exception:
            return

