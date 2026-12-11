"""Stimmen für den Co-Host (Piper, läuft auf dem Prozessor in unter einer Sekunde pro Satz).

Die Stimmen kommen aus rhasspy/piper-voices (Hugging Face) und werden beim ersten Gebrauch geladen
(je 20 bis 110 MB). Lizenzen stehen in der jeweiligen MODEL_CARD; Thorsten ist CC0.
"""
from __future__ import annotations

import re
import threading
import wave
from pathlib import Path

from . import config

# id -> (Anzeige, Sprache)
KATALOG = {
    "de_DE-thorsten-high": ("Thorsten (männlich, beste Qualität)", "de"),
    "de_DE-thorsten-medium": ("Thorsten (männlich, schneller)", "de"),
    "de_DE-thorsten_emotional-medium": ("Thorsten emotional (8 Stimmungen)", "de"),
    "de_DE-kerstin-low": ("Kerstin (weiblich)", "de"),
    "de_DE-ramona-low": ("Ramona (weiblich)", "de"),
    "de_DE-eva_k-x_low": ("Eva (weiblich, einfach)", "de"),
    "de_DE-karlsson-low": ("Karlsson (männlich)", "de"),
    "de_DE-pavoque-low": ("Pavoque (männlich)", "de"),
    "en_US-lessac-high": ("Lessac (English, female)", "en"),
    "en_US-ryan-high": ("Ryan (English, male)", "en"),
    "en_GB-alba-medium": ("Alba (English UK, female)", "en"),
}
STIMMUNGEN = ["neutral", "amused", "angry", "disgusted", "drunk", "sleepy", "surprised", "whisper"]

_geladen: dict[str, object] = {}


def _piper():
    try:
        import piper_tts as p   # neuer Name ab piper-tts 1.9
    except ImportError:
        import piper as p
    return p


_lock = threading.Lock()


def _hf_pfad(sid: str) -> str:
    locale, name, qual = re.match(r"(\w\w_\w\w)-(.+)-(x_low|low|medium|high)$", sid).groups()
    return f"{locale[:2]}/{locale}/{name}/{qual}/{sid}.onnx"


def datei(sid: str) -> Path:
    return config.STIMMEN / f"{sid}.onnx"


def liste() -> list[dict]:
    return [{"id": k, "name": v[0], "sprache": v[1], "da": datei(k).exists(),
             "stimmungen": STIMMUNGEN if "emotional" in k else []} for k, v in KATALOG.items()]


def laden(sid: str) -> Path:
    if sid not in KATALOG:
        raise ValueError(f"unbekannte Stimme {sid}")
    ziel = datei(sid)
    if not ziel.exists():
        from huggingface_hub import hf_hub_download

        config.STIMMEN.mkdir(parents=True, exist_ok=True)
        # erst die Konfiguration, dann das Modell: ziel.exists() heißt so "beides da"
        for endung in (".onnx.json", ".onnx"):
            p = Path(hf_hub_download("rhasspy/piper-voices", _hf_pfad(sid) + endung[len(".onnx"):],
                                     local_dir=config.STIMMEN / ".hf"))
            p.replace(config.STIMMEN / f"{sid}{endung}")
    return ziel


def _stimme(sid: str):
    with _lock:
        if sid not in _geladen:
            _geladen[sid] = _piper().PiperVoice.load(str(laden(sid)))
        return _geladen[sid]


def sprechen(text: str, ziel: Path, sid: str, tempo: float = 1.0, stimmung: str = "") -> Path:
    SynthesisConfig = _piper().SynthesisConfig
    v = _stimme(sid)
    text = re.sub(r"[*_#`~<>]", "", text).strip()
    cfg = SynthesisConfig(length_scale=float(tempo))
    if stimmung and stimmung in STIMMUNGEN and getattr(v.config, "num_speakers", 1) > 1:
        cfg.speaker_id = v.config.speaker_id_map.get(stimmung, 0)
    ziel.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(ziel), "wb") as w:
        v.synthesize_wav(text, w, syn_config=cfg)
    return ziel


PROBE = {
    "de": "Hey Chat! Ich bin {name}, euer KI-Co-Host. Stellt mir eure Fragen mit Ausrufezeichen Frage.",
    "en": "Hey chat! I'm {name}, your AI co-host. Ask me anything with exclamation mark question.",
}


def probe(sid: str, name: str, tempo: float = 1.0) -> Path:
    ziel = config.DATA / "cache" / "probe" / f"{sid}_{tempo:.2f}.wav"
    text = PROBE.get(KATALOG[sid][1], PROBE["de"]).format(name=name)
    return sprechen(text, ziel, sid, tempo)
