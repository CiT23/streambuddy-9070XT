"""Pfade und Einstellungen.

Alles Nutzerbezogene (Modelle, Stream-Sitzungen, Shorts, Einstellungen) liegt unter einem Datenordner,
standardmäßig ``<repo>/data``. Mit der Umgebungsvariable STREAMBUDDY_DATA lässt er sich verlegen.
"""
from __future__ import annotations

import json
import os
import sys
import threading
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DATA = Path(os.environ.get("STREAMBUDDY_DATA", REPO / "data")).resolve()
os.environ.setdefault("HF_HOME", str(DATA / "cache" / "huggingface"))

MODELS = DATA / "models"
LLAMA = DATA / "llama"            # llama.cpp (llama-server.exe und DLLs)
STIMMEN = MODELS / "stimmen"      # Piper-Stimmen
SITZUNGEN = DATA / "sitzungen"    # je Stream ein Ordner: Transkript, Chat, Antworten, Shorts
JOBS = DATA / "jobs"
PYTHON = Path(sys.executable)

# Gemma 3 (QAT, 4 Bit) versteht Text und Bilder. Lizenz: Gemma Terms of Use
# Größe -> (Repo, Modelldatei, Bilddatei im Repo, Bilddatei lokal). Welche läuft, steht in allgemein.modell.
GEMMA_MODELLE = {
    g: (f"ggml-org/gemma-3-{g}-it-qat-GGUF", f"gemma-3-{g}-it-qat-Q4_0.gguf",
        f"mmproj-model-f16-{g.upper()}.gguf", f"mmproj-gemma-3-{g}-f16.gguf")
    for g in ("27b", "12b", "4b")
}
WHISPER = "openai/whisper-large-v3-turbo"   # MIT, landet im HF-Cache

STANDARD_PERSONA = (
    "Du bist {name}, der KI-Co-Host im Twitch-Stream von {streamer}. Du läufst komplett lokal auf dem PC des "
    "Streamers. Du bist locker, freundlich und ein bisschen frech, wie ein Kumpel am Stream-Tisch."
)

STANDARD = {
    "allgemein": {
        "streamer": "dem Streamer",
        "sprache": "de",                 # Sprache von Whisper und den Antworten: de, en
        "modell": "27b",                 # Gemma-Größe: 27b (ab 24 GB), 12b (16 GB), 4b (wenn ein Spiel mitläuft)
        "kontext": 65536,                # Token für Gemma (27b mit 64k = ca. 21 GB Grafikspeicher)
        "aufnahme_ordner": "",           # OBS-Aufnahmeordner, daraus nimmt der Cutter nach dem Stream die Aufnahme
    },
    "cohost": {
        "an": True,
        "name": "Chibi",
        "persona": STANDARD_PERSONA,
        "stimme": "de_DE-thorsten-high",
        "tempo": 1.0,                    # 0.7 = schneller, 1.3 = langsamer
        "ausloeser": ["!frage", "!ki"],  # dazu immer @Name
        "laenge": "kurz",                # kurz (1-2 Sätze), mittel (2-3 Sätze)
        "abklingzeit": 20,               # Sekunden pro Zuschauer zwischen zwei Fragen
        "twitch_kanal": "",
        "mikrofon": "",                  # dshow-Audiogerät mit der Stimme des Streamers
        "tabus": "Beleidigungen, Politik, Religion, Sexuelles",
        "overlay_sekunden": 4,
    },
    "cutter": {
        "anzahl": 5,
        "min_sek": 20,
        "max_sek": 60,
        "layout": "stapel",
        "hook": True,
        "captions": True,
        "tabus": "Schimpfwörter, Anzügliches, Beleidigungen, Politik, Religion, Alkohol",
        "wunsch": "",                    # eigene Hinweise an die KI, z. B. "lieber Clutches als Talk"
        "bildcheck": True,
        "marker_ordner": "",             # Ordner mit den CSVs des OBS-Skripts „Local Stream Marker“
        "stil": {
            "schrift": "Arial Black",
            "groesse": 92,
            "farbe": "#FFFFFF",
            "akzent": "#FFA500",
            "rand": 7,
            "y": 0.70,                   # Höhe der Captions (Anteil vom Bild)
            "woerter": 3,                # Wörter pro Einblendung
            "hook_y": 0.12,
        },
    },
    # Layout-Vorlagen: Ebenen mit Ausschnitt aus der Aufnahme (quelle) und Platz im Hochformat (ziel),
    # alles als Anteile x, y, Breite, Höhe (0 bis 1)
    "layouts": {
        "stapel": {
            "name": "Facecam oben, Spiel unten",
            "ebenen": [
                {"name": "Facecam", "quelle": [0.74, 0.66, 0.25, 0.32], "ziel": [0.0, 0.0, 1.0, 0.36]},
                {"name": "Spiel", "quelle": [0.2, 0.0, 0.6, 1.0], "ziel": [0.0, 0.36, 1.0, 0.64]},
            ],
        },
        "mitte": {
            "name": "Nur Spiel, Mitte",
            "ebenen": [{"name": "Spiel", "quelle": [0.341, 0.0, 0.316, 1.0], "ziel": [0.0, 0.0, 1.0, 1.0]}],
        },
        "ganz": {
            "name": "Ganzes Bild mit Unschärfe",
            "ebenen": [{"name": "Bild", "quelle": [0.0, 0.0, 1.0, 1.0], "ziel": [0.0, 0.34, 1.0, 0.316]}],
        },
    },
}

_lock = threading.Lock()


def _merge(basis: dict, neu: dict) -> dict:
    out = dict(basis)
    for k, v in neu.items():
        out[k] = _merge(basis[k], v) if isinstance(v, dict) and isinstance(basis.get(k), dict) and k != "layouts" else v
    return out


def einstellungen() -> dict:
    p = DATA / "einstellungen.json"
    with _lock:
        if p.exists():
            gespeichert = json.loads(p.read_text(encoding="utf-8"))
            e = _merge(STANDARD, gespeichert)
            e["layouts"] = {**STANDARD["layouts"], **gespeichert.get("layouts", {})}
            return e
        return json.loads(json.dumps(STANDARD))


def speichern(e: dict) -> dict:
    e = _merge(STANDARD, e)
    DATA.mkdir(parents=True, exist_ok=True)
    with _lock:
        (DATA / "einstellungen.json").write_text(json.dumps(e, ensure_ascii=False, indent=2), encoding="utf-8")
    return e


def gemma_dateien(modell: str | None = None) -> tuple[Path, Path]:
    """Modell- und Bilddatei der eingestellten (oder angegebenen) Gemma-Größe."""
    _, datei, _, mmproj = GEMMA_MODELLE[modell or einstellungen()["allgemein"]["modell"]]
    return MODELS / datei, MODELS / mmproj


def passend(gb: float) -> tuple[str, int]:
    """Gemma-Größe und Kontext, die zum Grafikspeicher passen (0 = unbekannt)."""
    if gb == 0 or gb >= 30:
        return "27b", 65536
    if gb >= 22:
        return "27b", 16384
    if gb >= 15:
        return "12b", 16384
    return "4b", 16384


def ensure_dirs() -> None:
    for d in (MODELS, LLAMA, STIMMEN, SITZUNGEN, JOBS):
        d.mkdir(parents=True, exist_ok=True)
