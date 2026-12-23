"""Aufnahmen, die OBS oder ein Schnittprogramm in Teile zerlegt hat, als eine durchgehende Aufnahme behandeln.

Einzeln geschnitten gingen Momente an den Übergängen verloren: Wer kurz nach einem Split einen Marker setzt, meint
etwas, das noch im vorherigen Teil steckt. Darum bekommt ffmpeg eine Liste aller Teile (Datei aufnahme.ffconcat im
Ordner der Sitzung) und liest sie wie eine Datei. Umgerechnet oder kopiert wird nichts.
"""
from __future__ import annotations

import os
import re
import subprocess
from datetime import datetime
from functools import lru_cache
from pathlib import Path

VIDEOS = (".mkv", ".mp4", ".mov", ".flv")
ENDUNG = ".ffconcat"
LUECKE = 3.0   # So viele Sekunden dürfen zwischen Ende und Beginn zweier Teile liegen (Namen haben nur ganze Sekunden)
_NOWIN = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}


def beginn_aus_name(name: str) -> float | None:
    """OBS benennt Aufnahmen (und jeden Teil) nach ihrem Beginn, z. B. „2026-12-23 20-15-00.mkv“."""
    m = re.search(r"(\d{4})-(\d\d)-(\d\d)[ _T](\d\d)[-:.](\d\d)[-:.](\d\d)", name)
    try:
        return datetime(*map(int, m.groups())).timestamp() if m else None
    except ValueError:
        return None


@lru_cache(maxsize=512)
def _dauer(pfad: str, groesse: int, geaendert: int) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", pfad],
                       capture_output=True, text=True, **_NOWIN)
    try:
        return float(r.stdout.strip())
    except ValueError:
        raise ValueError(f"Keine lesbare Videodatei: {Path(pfad).name}")


def _datei_dauer(p: Path) -> float:
    s = p.stat()
    return _dauer(str(p), s.st_size, s.st_mtime_ns)


def _nachbarn_nach_zeit(datei: Path) -> list[Path]:
    """Teile mit Startzeit im Namen: Der nächste beginnt, wo der vorige aufhört."""
    alle = sorted((beginn_aus_name(p.name), p.name, p) for p in datei.parent.iterdir()
                  if p.suffix.lower() == datei.suffix.lower() and p.is_file() and beginn_aus_name(p.name) is not None)
    dateien = [(b, p) for b, _, p in alle]
    i = next(n for n, (_, p) in enumerate(dateien) if p.name == datei.name)

    def schliesst_an(a, b) -> bool:
        if b[0] - a[0] > 6 * 3600:   # spart das Auslesen; so lange Teile macht niemand
            return False
        try:
            return abs(a[0] + _datei_dauer(a[1]) - b[0]) <= LUECKE
        except ValueError:
            return False             # z. B. eine beschädigte Datei daneben
    von = bis = i
    while von > 0 and schliesst_an(dateien[von - 1], dateien[von]):
        von -= 1
    while bis + 1 < len(dateien) and schliesst_an(dateien[bis], dateien[bis + 1]):
        bis += 1
    return [p for _, p in dateien[von:bis + 1]]


def _nachbarn_nach_nummer(datei: Path) -> list[Path]:
    """Teile mit laufender Nummer am Ende, z. B. stream_001.mp4, stream_002.mp4 (ohne Lücke in der Zählung)."""
    m = re.fullmatch(r"(.*[ _\-.(]|.*(?:teil|part))(\d{1,4})(\)?)", datei.stem, re.I)
    if not m:
        return [datei]
    nummern = {}
    for p in datei.parent.iterdir():
        n = re.fullmatch(re.escape(m[1]) + r"(\d{1,4})" + re.escape(m[3]), p.stem, re.I)
        if n and p.suffix.lower() == datei.suffix.lower() and p.is_file():
            nummern[int(n[1])] = p
    von = bis = int(m[2])
    while von - 1 in nummern:
        von -= 1
    while bis + 1 in nummern:
        bis += 1
    return [nummern[n] for n in range(von, bis + 1)]


def teile(datei: Path) -> list[Path]:
    """Alle Teile der Aufnahme, zu der `datei` gehört, in der richtigen Reihenfolge."""
    if beginn_aus_name(datei.name) is not None:
        return _nachbarn_nach_zeit(datei)
    return _nachbarn_nach_nummer(datei)


def verbinden(dateien: list[Path], ordner: Path) -> Path:
    """Ein Pfad für alles Weitere: die Datei selbst oder bei mehreren Teilen eine Liste für ffmpeg."""
    if len(dateien) == 1:
        return dateien[0]
    zeilen = ["ffconcat version 1.0"]
    for p in dateien:
        name = str(p.resolve()).replace("\\", "/").replace("'", "'\\''")
        zeilen += [f"file '{name}'", f"duration {_datei_dauer(p):.6f}"]
    liste = ordner / ("aufnahme" + ENDUNG)
    liste.write_text("\n".join(zeilen) + "\n", encoding="utf-8")
    return liste


def lesen(aufnahme: Path) -> list[tuple[Path, float, float]]:
    """[(Datei, Beginn in der ganzen Aufnahme, Dauer)], bei einer einzelnen Datei genau ein Eintrag."""
    if aufnahme.suffix != ENDUNG:
        return [(aufnahme, 0.0, _datei_dauer(aufnahme))]
    out, t, datei = [], 0.0, None
    for z in aufnahme.read_text(encoding="utf-8").splitlines():
        if z.startswith("file "):
            datei = Path(z[6:-1].replace("'\\''", "'"))
        elif z.startswith("duration ") and datei:
            d = float(z[9:])
            out.append((datei, t, d))
            t += d
    return out


def dauer(aufnahme: Path) -> float:
    return sum(d for _, _, d in lesen(aufnahme))


def angelegt(aufnahme: Path) -> float:
    """Wann OBS die Aufnahme (bei mehreren Teilen: den ersten) angelegt hat."""
    return os.path.getctime(lesen(aufnahme)[0][0] if aufnahme.suffix == ENDUNG else aufnahme)


def eingang(aufnahme: Path | str) -> list[str]:
    """Die Argumente, mit denen ffmpeg die Aufnahme liest."""
    if Path(aufnahme).suffix == ENDUNG:
        return ["-f", "concat", "-safe", "0", "-i", str(aufnahme)]
    return ["-i", str(aufnahme)]
