"""Marker aus dem OBS-Skript „Local Stream Marker“ (CSV) für den Cutter.

https://github.com/honganqi/OBS-Local-Stream-Marker schreibt pro Tastendruck eine Zeile: Uhrzeit, Zeit im Stream
(wenn gestreamt wurde), Datei und Zeit in der Aufnahme (wenn aufgenommen wurde) und einen Kommentar.

So findet ein Marker seine Stelle im Video, in dieser Reihenfolge:
1. Die Zeile nennt genau diese Aufnahme: Zeit in der Datei.
2. Der Nutzer hat den Stream gewählt (Twitch-Download): Zeit im Stream.
3. Der Beginn der Aufnahme ist bekannt (Dateiname von OBS, Sitzung oder Eingabe): Uhrzeit minus Beginn.
Ohne eine dieser Angaben bleibt der Marker weg. Raten würde falsche Stellen schneiden.
"""
from __future__ import annotations

import csv
import re
from datetime import datetime
from pathlib import Path, PureWindowsPath

DOPPELT = 5   # Marker, die näher als so viele Sekunden beieinander liegen, zählen als einer


def _zeitpunkt(s: str) -> float | None:
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%d %I:%M:%S %p"):
        try:
            return datetime.strptime(s.strip(), fmt).timestamp()
        except ValueError:
            pass
    return None


def _sek(s: str) -> float | None:
    m = re.fullmatch(r"(\d+):(\d\d):(\d\d)", s.strip())
    return int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3]) if m else None


def lesen(ordner: str) -> list[dict]:
    """Alle Marker aus allen CSV-Dateien des Ordners. Andere CSVs und kaputte Zeilen werden übergangen."""
    if not ordner or not Path(ordner).is_dir():
        return []
    out = []
    for p in sorted(Path(ordner).glob("*.csv")):
        try:
            zeilen = list(csv.reader(p.read_text(encoding="utf-8-sig", errors="replace").splitlines(),
                                     skipinitialspace=True))
        except (OSError, csv.Error):
            continue
        if not zeilen or [x.strip() for x in zeilen[0][:2]] != ["Date Time", "Stream Start"]:
            continue
        for z in zeilen[1:]:
            z = [x.strip() for x in z] + [""] * (11 - len(z))
            uhr = _zeitpunkt(z[0])
            if uhr is None:
                continue
            datei = _sek(z[8])
            out.append({"uhr": uhr, "stream": z[1] if _zeitpunkt(z[1]) else "", "stream_t": _sek(z[2]),
                        "stream_ende": _sek(z[3]), "datei": z[5] or PureWindowsPath(z[4]).name,
                        "datei_t": datei if datei is not None else _sek(z[6]),
                        "datei_ende": _sek(z[9]) if datei is not None else _sek(z[7]),
                        "kommentar": ", ".join(x for x in z[10:] if x)})   # das Skript setzt keine Anführungszeichen
    return out


def streams(ordner: str) -> list[dict]:
    """Streams, zu denen es Marker gibt, neueste zuerst (Auswahl in der Oberfläche)."""
    zahl: dict[str, set] = {}
    for m in lesen(ordner):
        if m["stream"] and m["stream_t"] is not None:
            zahl.setdefault(m["stream"], set()).add(m["stream_t"])
    return [{"start": s, "marker": len(n)} for s, n in sorted(zahl.items(), reverse=True)]


def beginn_aus_name(name: str) -> float | None:
    """OBS benennt Aufnahmen nach ihrem Beginn, z. B. „2026-12-23 20-15-00.mkv“."""
    m = re.search(r"(\d{4}-\d\d-\d\d)[ _T](\d\d)[-:.](\d\d)[-:.](\d\d)", name)
    return _zeitpunkt(f"{m[1]} {m[2]}:{m[3]}:{m[4]}") if m else None


def fuer_aufnahme(ordner: str, aufnahme: Path, dauer: float, wahl: str = "auto",
                  beginn: float | None = None) -> list[dict]:
    """Marker im Video: [{"t", "ende" (oder None), "kommentar"}], nach Zeit sortiert.

    wahl: "auto", "ohne", "stream:<Stream Start aus der CSV>" oder "beginn:<JJJJ-MM-TTThh:mm[:ss]>"
    """
    if wahl == "ohne":
        return []
    stream = wahl[7:] if wahl.startswith("stream:") else ""
    if wahl.startswith("beginn:"):
        beginn = _zeitpunkt(wahl[7:])
        if beginn is None:
            raise ValueError("Beginn der Aufnahme nicht lesbar. Bitte Datum und Uhrzeit angeben.")
    elif not stream and beginn is None:
        beginn = beginn_aus_name(aufnahme.name)
    roh = []
    for m in lesen(ordner):
        # Stamm statt Dateiname: OBS wandelt mkv auf Wunsch in mp4 um
        if m["datei"] and m["datei_t"] is not None and Path(m["datei"]).stem.lower() == aufnahme.stem.lower():
            t, ende = m["datei_t"], m["datei_ende"]
        elif stream:
            if m["stream"] != stream or m["stream_t"] is None:
                continue
            t, ende = m["stream_t"], m["stream_ende"]
        elif beginn is not None:
            t = m["uhr"] - beginn
            ende = t + m["stream_ende"] - m["stream_t"] if m["stream_ende"] and m["stream_t"] is not None else None
        else:
            continue
        if 0 <= t <= dauer:
            roh.append({"t": float(t), "ende": float(min(ende, dauer)) if ende and ende > t else None,
                        "kommentar": m["kommentar"]})
    out: list[dict] = []
    for m in sorted(roh, key=lambda m: m["t"]):
        if out and m["t"] - out[-1]["t"] < DOPPELT:   # doppelt gedrückt oder in zwei CSVs
            out[-1]["ende"] = out[-1]["ende"] or m["ende"]
            out[-1]["kommentar"] = out[-1]["kommentar"] or m["kommentar"]
        else:
            out.append(m)
    return out
