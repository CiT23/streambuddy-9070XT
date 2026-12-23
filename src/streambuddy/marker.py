"""Marker aus dem OBS-Skript „Local Stream Marker“ (CSV) für den Cutter.

https://github.com/honganqi/OBS-Local-Stream-Marker schreibt pro Tastendruck eine Zeile: Uhrzeit, Zeit im Stream
(wenn gestreamt wurde), Datei und Zeit in der Aufnahme (wenn aufgenommen wurde) und einen Kommentar.

So findet ein Marker seine Stelle im Video, in dieser Reihenfolge:
1. Die Zeile nennt diese Aufnahme oder einen ihrer Teile: Zeit in der Datei plus Beginn des Teils.
2. Der Nutzer hat den Stream gewählt (Twitch-Download): Zeit im Stream.
3. Der Beginn der Aufnahme ist bekannt (Dateiname von OBS, Sitzung oder Eingabe): Uhrzeit minus Beginn.
Ohne eine dieser Angaben bleibt der Marker weg. Raten würde falsche Stellen schneiden.
"""
from __future__ import annotations

import csv
import re
from datetime import datetime
from pathlib import Path, PureWindowsPath

from . import aufnahme as aufn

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


def _lang(anfang: float | None, ende: float | None) -> float | None:
    return ende - anfang if anfang is not None and ende is not None and ende > anfang else None


def lesen(ordner: str, datei: str = "") -> list[dict]:
    """Alle Marker aus den CSV-Dateien des Ordners (oder nur aus `datei`). Andere CSVs und kaputte Zeilen werden
    übergangen."""
    if not ordner or not Path(ordner).is_dir():
        return []
    out = []
    for p in sorted(Path(ordner).glob("*.csv")):
        if datei and p.name != datei:
            continue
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
            # Nach dem Ende einer Aufnahme schreibt das Skript Datei und letzte Zeit weiter mit; Spalte 7 ist dann "n/a"
            im_teil = _sek(z[8]) if _sek(z[6]) is not None else None
            # Länge aus der Zeit der ganzen Aufnahme: Die Zeit in der Datei beginnt nach einem Split wieder bei 0
            lang = _lang(_sek(z[6]), _sek(z[7])) or _lang(_sek(z[2]), _sek(z[3])) or _lang(im_teil, _sek(z[9]))
            out.append({"csv": p.name, "uhr": uhr, "stream": z[1] if _zeitpunkt(z[1]) else "", "stream_t": _sek(z[2]),
                        "video": z[5] or PureWindowsPath(z[4]).name,
                        "video_t": im_teil if im_teil is not None else _sek(z[6]), "lang": lang,
                        "kommentar": ", ".join(x for x in z[10:] if x)})   # das Skript setzt keine Anführungszeichen
    return out


def dateien(ordner: str) -> list[dict]:
    """Die CSV-Dateien mit ihren Streams, neueste zuerst (Auswahl in der Oberfläche)."""
    nach_csv: dict[str, list[dict]] = {}
    for m in lesen(ordner):
        nach_csv.setdefault(m["csv"], []).append(m)
    out = []
    for name, ms in nach_csv.items():
        streams: dict[str, int] = {}
        for m in ms:
            if m["stream"] and m["stream_t"] is not None:
                streams[m["stream"]] = streams.get(m["stream"], 0) + 1
        out.append({"datei": name, "marker": len(ms), "von": min(m["uhr"] for m in ms), "bis": max(m["uhr"] for m in ms),
                    "streams": [{"start": x, "marker": n} for x, n in sorted(streams.items(), reverse=True)]})
    return sorted(out, key=lambda d: -d["bis"])


def fuer_aufnahme(ordner: str, aufnahme: Path, dauer: float, wahl: str = "auto", beginn: float | None = None,
                  datei: str = "") -> list[dict]:
    """Marker im Video: [{"t", "ende" (oder None), "kommentar"}], nach Zeit sortiert.

    wahl: "auto", "ohne", "stream:<Stream Start aus der CSV>" oder "beginn:<JJJJ-MM-TTThh:mm[:ss]>"
    datei: nur diese CSV verwenden (leer = alle)
    """
    if wahl == "ohne":
        return []
    stream = wahl[7:] if wahl.startswith("stream:") else ""
    if wahl.startswith("beginn:"):
        beginn = _zeitpunkt(wahl[7:])
        if beginn is None:
            raise ValueError("Beginn der Aufnahme nicht lesbar. Bitte Datum und Uhrzeit angeben.")
    alle = lesen(ordner, datei)
    if not alle:
        return []
    teile = aufn.lesen(aufnahme)
    if not stream and beginn is None:
        beginn = aufn.beginn_aus_name(teile[0][0].name)
    # Stamm statt Dateiname: OBS wandelt mkv auf Wunsch in mp4 um
    ab = {p.stem.lower(): t for p, t, _ in teile}
    genannt = [m for m in alle if m["video_t"] is not None and Path(m["video"]).stem.lower() in ab]
    if wahl == "auto" and datei and not genannt and beginn is None:
        # Der Nutzer hat eine CSV mit genau einem Stream gewählt: Dann ist klar, welcher gemeint ist
        einzige = {m["stream"] for m in alle if m["stream"] and m["stream_t"] is not None}
        stream = einzige.pop() if len(einzige) == 1 else ""
    roh = []
    for m in alle:
        if m in genannt:
            t = ab[Path(m["video"]).stem.lower()] + m["video_t"]
        elif stream:
            if m["stream"] != stream or m["stream_t"] is None:
                continue
            t = m["stream_t"]
        elif beginn is not None:
            t = m["uhr"] - beginn
        else:
            continue
        if 0 <= t <= dauer:
            ende = t + m["lang"] if m["lang"] else None
            roh.append({"t": float(t), "ende": float(min(ende, dauer)) if ende else None,
                        "kommentar": m["kommentar"]})
    out: list[dict] = []
    for m in sorted(roh, key=lambda m: m["t"]):
        if out and m["t"] - out[-1]["t"] < DOPPELT:   # doppelt gedrückt oder in zwei CSVs
            out[-1]["ende"] = out[-1]["ende"] or m["ende"]
            out[-1]["kommentar"] = out[-1]["kommentar"] or m["kommentar"]
        else:
            out.append(m)
    return out
