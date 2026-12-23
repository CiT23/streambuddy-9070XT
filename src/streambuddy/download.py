"""Lädt Programme und Modelle (einmalig, 12 bis 20 GB).
Aufruf: python -m streambuddy.download rocm|cuda [Grafikspeicher in GB]

- llama.cpp (MIT) als fertiges Windows-Paket von GitHub, passend zur Grafikkarte
- Gemma 3 QAT 4 Bit von ggml-org (Gemma Terms of Use), versteht Text und Bilder. Die Größe richtet sich nach dem
  Grafikspeicher; unter 22 GB kommt 4B dazu, für Streams, bei denen das Spiel auf derselben Karte läuft
- Whisper large-v3-turbo von OpenAI (MIT) für die Spracherkennung
- eine deutsche Piper-Stimme (Thorsten, CC0), weitere lädt die Oberfläche bei Bedarf
"""
from __future__ import annotations

import json
import re
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path

from . import config, stimmen

LLAMA_TAG = "b13171"   # getestet mit der Radeon AI PRO R9700


def _laden(url: str, ziel: Path) -> None:
    print(f"  {url.rsplit('/', 1)[-1]}")
    req = urllib.request.Request(url, headers={"User-Agent": "streambuddy-installer"})
    with urllib.request.urlopen(req) as r, open(ziel, "wb") as f:
        shutil.copyfileobj(r, f, 1 << 20)


def llama(art: str) -> None:
    exe = list(config.LLAMA.rglob("llama-server.exe"))
    marker = config.LLAMA / "version.txt"
    if exe and marker.exists() and marker.read_text().strip() == f"{LLAMA_TAG}-{art}":
        print(f"- llama.cpp {LLAMA_TAG} ({art}) ist schon da")
        return
    print(f"- llama.cpp {LLAMA_TAG} für {art.upper()}")
    api = f"https://api.github.com/repos/ggml-org/llama.cpp/releases/tags/{LLAMA_TAG}"
    rel = json.load(urllib.request.urlopen(urllib.request.Request(api, headers={"User-Agent": "streambuddy-installer"})))
    namen = {a["name"]: a["browser_download_url"] for a in rel["assets"]}
    muster = [r"bin-win-rocm-[\d.]+-x64\.zip$"] if art == "rocm" else \
        [r"^llama-.*bin-win-cuda-12[\d.]*-x64\.zip$", r"^cudart-llama-bin-win-cuda-12[\d.]*-x64\.zip$"]
    shutil.rmtree(config.LLAMA, ignore_errors=True)
    config.LLAMA.mkdir(parents=True)
    for m in muster:
        treffer = sorted(n for n in namen if re.search(m, n))
        if not treffer:
            raise RuntimeError(f"Kein passendes llama.cpp-Paket ({m}) im Release {LLAMA_TAG}")
        z = config.LLAMA / treffer[-1]
        _laden(namen[treffer[-1]], z)
        with zipfile.ZipFile(z) as f:
            f.extractall(config.LLAMA)
        z.unlink()
    marker.write_text(f"{LLAMA_TAG}-{art}")


def gemma(modell: str) -> None:
    from huggingface_hub import hf_hub_download

    repo, datei_modell, datei_bild, _ = config.GEMMA_MODELLE[modell]
    for datei, ziel in zip((datei_modell, datei_bild), config.gemma_dateien(modell)):
        if ziel.exists():
            print(f"- {ziel.name} ist schon da")
            continue
        print(f"- {ziel.name} (von {repo})")
        p = Path(hf_hub_download(repo, datei, local_dir=config.MODELS / ".hf"))
        p.replace(ziel)
    shutil.rmtree(config.MODELS / ".hf", ignore_errors=True)


def whisper() -> None:
    from huggingface_hub import snapshot_download

    print(f"- {config.WHISPER}")
    snapshot_download(config.WHISPER, allow_patterns=["*.json", "*.safetensors", "*.txt"])


def main() -> int:
    art = sys.argv[1] if len(sys.argv) > 1 else "rocm"
    gb = float(sys.argv[2]) if len(sys.argv) > 2 else 0.0
    config.ensure_dirs()
    if not (config.DATA / "einstellungen.json").exists():   # eigene Einstellungen nie überschreiben
        modell, kontext = config.passend(gb)
        config.speichern({"allgemein": {"modell": modell, "kontext": kontext}})
    modelle = [config.einstellungen()["allgemein"]["modell"]]
    if 0 < gb < 22 and "4b" not in modelle:
        modelle.append("4b")
    frei = shutil.disk_usage(config.DATA).free / 2 ** 30
    print(f"Ziel: {config.DATA} ({frei:.0f} GB frei)")
    if frei < 25:
        print("Achtung: unter 25 GB frei. Programme und Modelle brauchen etwa 20 GB.")
    llama(art)
    for m in modelle:
        gemma(m)
    whisper()
    print("- Stimme Thorsten")
    stimmen.laden("de_DE-thorsten-high")
    shutil.rmtree(config.STIMMEN / ".hf", ignore_errors=True)
    print("Fertig.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
