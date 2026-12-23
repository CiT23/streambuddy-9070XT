"""Findet die besten Momente einer Stream-Aufnahme und legt daraus Shorts an.

Ablauf:
1. Whisper transkribiert die ganze Aufnahme.
2. Lautstärke und Chat werden pro 20 Sekunden zu einer Zeitleiste zusammengefasst.
3. Gemma bewertet die Zeitleiste in Abschnitten von ca. 15 Minuten. Gibt man ihm den ganzen Stream auf
   einmal, wählt es fast nur Momente vom Anfang.
   Eigene Marker aus OBS (marker.py) schaut es sich einzeln an; jeder wird ein Short, zusätzlich zur eingestellten Anzahl.
4. Optional schaut Gemma sich je drei Bilder pro Kandidat an.
5. Alle Marker und dazu die besten Momente ohne Überschneidung werden als Ordner mit clip.mp4 und short.json angelegt und gerendert.
"""
from __future__ import annotations

import base64
import json
import re
import subprocess
from pathlib import Path
from typing import Callable

import numpy as np

from . import aufnahme as aufn, config, hoeren, llm, marker, render, sitzung as stream

FENSTER = 20
PUFFER = 8          # Sekunden Rohmaterial vor und nach dem Short, damit man im Editor trimmen kann
_NOWIN = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}


def hms(t: float) -> str:
    t = max(0, int(round(t)))
    return f"{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}"


def sek(s: str) -> float:
    v = 0.0
    for x in str(s).strip().split(":"):
        v = v * 60 + float(x)
    return v


def lautheit(pcm: np.ndarray) -> np.ndarray:
    n = len(pcm) // hoeren.SR
    rms = np.sqrt(np.mean(pcm[: n * hoeren.SR].reshape(n, hoeren.SR) ** 2, axis=1) + 1e-12)
    db = 20 * np.log10(rms)
    return (db - np.median(db)) / (np.std(db) + 1e-6)


def chat_laden(sitzung: Path | None, aufnahme: Path) -> list[tuple[float, str, str]]:
    if not sitzung or not (sitzung / "chat.jsonl").exists():
        return []
    meta = json.loads((sitzung / "sitzung.json").read_text(encoding="utf-8"))
    # Chatzeit zählt ab Sitzungsstart, die Aufnahme ab ihrem Anlegen durch OBS
    versatz = meta["start"] - aufn.angelegt(aufnahme) if not meta.get("test") else 0.0
    out = []
    for z in (sitzung / "chat.jsonl").read_text(encoding="utf-8").splitlines():
        if z.strip():
            d = json.loads(z)
            out.append((float(d["t"]) + versatz, d["user"], d["msg"]))
    return out


def zeitleiste(seg: list[dict], z: np.ndarray, chat: list, dauer: float) -> list[str]:
    zeilen = []
    for f0 in range(0, int(dauer), FENSTER):
        f1 = f0 + FENSTER
        text = " ".join(s["text"] for s in seg if f0 <= s["start"] < f1)
        laut = float(np.max(z[f0:f1])) if len(z[f0:f1]) else 0.0
        cm = [m for m in chat if f0 <= m[0] < f1]
        if not text and not cm:
            continue
        info = (["SEHR LAUT"] if laut > 2.0 else ["laut"] if laut > 1.2 else []) + ([f"chat {len(cm)}"] if cm else [])
        z_chat = ("  CHAT: " + " | ".join(f"{u}: {m}" for _, u, m in cm[:8])) if cm else ""
        zeilen.append(f"[{hms(f0)}]" + (f" ({', '.join(info)})" if info else "") + f" {text}{z_chat}")
    return zeilen


def bloecke(zeilen: list[str], max_zeichen: int = 14000) -> list[list[str]]:
    blk, cur, n = [], [], 0
    for z in zeilen:
        if n + len(z) > max_zeichen and cur:
            blk.append(cur)
            cur, n = cur[-3:], sum(len(x) for x in cur[-3:])
        cur.append(z)
        n += len(z)
    if cur:
        blk.append(cur)
    return blk


SCHEMA_KAND = {"type": "object", "properties": {"highlights": {"type": "array", "items": {
    "type": "object", "properties": {
        "start": {"type": "string"}, "ende": {"type": "string"}, "titel": {"type": "string"},
        "hook": {"type": "string"}, "grund": {"type": "string"},
        "punkte": {"type": "integer", "minimum": 1, "maximum": 10}},
    "required": ["start", "ende", "titel", "hook", "grund", "punkte"]}}}, "required": ["highlights"]}

SCHEMA_BILD = {"type": "object", "properties": {"punkte": {"type": "integer", "minimum": 1, "maximum": 10},
                                                "beschreibung": {"type": "string"}},
               "required": ["punkte", "beschreibung"]}


def prompt(c: dict, a: dict, zeilen: list[str]) -> str:
    sprache = "Schreibe titel, hook und grund auf Deutsch." if a["sprache"] == "de" else "Write titel, hook and grund in English."
    wunsch = f"\nWunsch des Streamers: {c['wunsch']}" if c.get("wunsch", "").strip() else ""
    return f"""Du bist der Cutter des Streamers {a['streamer']}. Unten steht ein Abschnitt aus seinem Stream in
20-Sekunden-Schritten: was gesagt wurde, ob es laut war und was im Chat los war.

Finde darin die 2 besten Momente für Shorts. Wenn nichts Gutes passiert, gib weniger zurück und vergib ehrlich
niedrige Punkte. Gut sind: lustige Situationen, starke Reaktionen, überraschende Wendungen, Clutches, eine klare
Aussage oder Geschichte, die ohne Vorwissen funktioniert, Momente, auf die der Chat reagiert.
Schlecht sind: Begrüßungen, Technikprobleme, Pausen, Dinge, die man ohne Kontext nicht versteht.
Tabu (nie auswählen): {c['tabus']}.{wunsch}

Regeln:
- Jeder Ausschnitt ist {c['min_sek']} bis {c['max_sek']} Sekunden lang. Er beginnt kurz vor dem Moment und endet,
  wenn die Pointe durch ist. start und ende im Format h:mm:ss wie in der Zeitleiste.
- titel: kurzer Titel (max. 6 Wörter). hook: Schlagzeile oben im Bild, die neugierig macht, in eigenen Worten,
  kein Zitat (max. 6 Wörter). grund: ein Satz, warum der Moment gut ist. punkte: 1 bis 10.
- {sprache}

ZEITLEISTE:
""" + "\n".join(zeilen)


MARKER_VOR, MARKER_NACH = 90, 30    # Man drückt meist, nachdem etwas passiert ist

SCHEMA_MARKER = {"type": "object", "properties": {
    "start": {"type": "string"}, "ende": {"type": "string"}, "titel": {"type": "string"}, "hook": {"type": "string"},
    "grund": {"type": "string"}, "punkte": {"type": "integer", "minimum": 1, "maximum": 10},
    "tabu": {"type": "boolean"}}, "required": ["start", "ende", "titel", "hook", "grund", "punkte", "tabu"]}


def marker_grenzen(m: dict, start: float | None, ende: float | None, c: dict, dauer: float) -> tuple[float, float]:
    """Prüft den Vorschlag der KI. Liegt er neben dem Marker, gilt ein fester Ausschnitt um den Marker."""
    lang, kurz = float(c["max_sek"]), float(c["min_sek"])
    if m["ende"]:                                   # Anfang und Ende selbst gesetzt
        a, e = m["t"], min(m["ende"], m["t"] + lang)
    elif start is not None and ende is not None and start < ende and \
            m["t"] - MARKER_VOR <= start <= m["t"] + 5 and ende >= m["t"] - MARKER_VOR / 2:
        e = min(ende, m["t"] + MARKER_NACH)
        a = max(start, e - lang)                    # zu lang: vorne kürzen, die Pointe liegt am Marker
    else:
        e = m["t"] + 5
        a = e - min(lang, max(kurz, 40.0))
    e = min(max(e, a + kurz), dauer)
    a = max(0.0, min(a, e - kurz))
    return a, min(max(e, a + kurz), dauer)


def marker_kandidat(m: dict, seg: list[dict], c: dict, a: dict, dauer: float) -> dict | None:
    """Lässt Gemma um einen Marker herum den passenden Ausschnitt suchen. None bei einem Tabu-Thema."""
    von, bis = m["t"] - MARKER_VOR, (m["ende"] or m["t"]) + MARKER_NACH
    text = "\n".join(f"[{hms(s['start'])}] {s['text']}" for s in seg if von <= s["start"] <= bis) or "(nichts gesagt)"
    notiz = f" Notiz dazu: \"{m['kommentar']}\"." if m["kommentar"] else ""
    sprache = "Schreibe titel, hook und grund auf Deutsch." if a["sprache"] == "de" else "Write titel, hook and grund in English."
    d, _ = llm.json_fragen(f"""Du bist der Cutter des Streamers {a['streamer']}. Bei {hms(m['t'])} hat er im Stream selbst einen
Marker gesetzt, weil dort gerade etwas Gutes passiert ist.{notiz} Meist liegt der Moment kurz VOR dem Marker.
Unten steht, was rundherum gesagt wurde.

Wähle den Ausschnitt für ein Short: {c['min_sek']} bis {c['max_sek']} Sekunden lang, Beginn kurz vor dem Moment, Ende nach der
Pointe. start und ende im Format h:mm:ss wie unten. titel: max. 6 Wörter. hook: Schlagzeile, die neugierig macht,
in eigenen Worten (max. 6 Wörter). grund: ein Satz. punkte: 1 bis 10. tabu: true nur, wenn es im Ausschnitt um eines dieser
Themen geht: {c['tabus']}. {sprache}

{text}""", SCHEMA_MARKER, max_tokens=500)
    if d.pop("tabu"):
        return None
    try:
        s, e = sek(d["start"]), sek(d["ende"])
    except ValueError:
        s = e = None
    d["a"], d["e"] = marker_grenzen(m, s, e, c, dauer)
    d["start"], d["ende"], d["marker"] = hms(d["a"]), hms(d["e"]), m["t"]
    d["grund"] = f"Dein Marker bei {hms(m['t'])}" + (f" ({m['kommentar']})" if m["kommentar"] else "") + f": {d['grund']}"
    return d


def frames(video: Path, zeiten: list[float], breite: int = 640) -> list[str]:
    out = []
    for t in zeiten:
        r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-ss", f"{t:.2f}", *aufn.eingang(video), "-frames:v", "1",
                            "-vf", f"scale={breite}:-2", "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "4", "-"],
                           capture_output=True, **_NOWIN)
        if r.stdout:
            out.append(base64.b64encode(r.stdout).decode())
    return out


def bild_check(video: Path, k: dict) -> dict:
    a, e = k["a"], k["e"]
    content = [{"type": "text", "text": f"Drei Bilder aus einem Stream-Ausschnitt. Geplanter Titel: \"{k['titel']}\". "
                f"Bewerte, wie sehenswert der Ausschnitt als Hochkant-Short optisch ist (1 bis 10), und beschreibe "
                f"in einem Satz, was zu sehen ist."}]
    for b in frames(video, [a + (e - a) * x for x in (0.15, 0.5, 0.85)]):
        content.append({"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b}})
    d, _ = llm.json_fragen(content, SCHEMA_BILD, max_tokens=200)
    return d


def auswaehlen(kand: list[dict], n: int) -> list[dict]:
    """Alle Marker, dazu bis zu n Momente der KI, die sich mit nichts überschneiden."""
    kand = sorted(kand, key=lambda k: -k["gesamt"])
    raus = []
    for k in kand:   # Marker dürfen sich etwas überschneiden; zeigen zwei fast dasselbe, reicht einer
        if "marker" in k and all(min(k["e"], r["e"]) - max(k["a"], r["a"]) < (k["e"] - k["a"]) / 2 for r in raus):
            raus.append(k)
    frei = n
    for k in kand:
        if frei and "marker" not in k and all(k["e"] <= r["a"] or k["a"] >= r["e"] for r in raus):
            raus.append(k)
            frei -= 1
    return sorted(raus, key=lambda k: k["a"])


def short_anlegen(aufnahme: Path, k: dict, nr: int, ziel: Path, e: dict) -> Path:
    ordner = ziel / f"{nr:02d}"
    ordner.mkdir(parents=True, exist_ok=True)
    von = max(0.0, k["a"] - PUFFER)
    bis = k["e"] + PUFFER
    clip = ordner / "clip.mp4"
    # Rohausschnitt in voller Qualität, im Browser abspielbar (H.264); Grundlage für Editor und Rendern
    enc = render.encoder()
    h264 = ["-c:v", "h264_amf", "-quality", "quality", "-rc", "cqp", "-qp_i", "18", "-qp_p", "20"] if "amf" in enc[1] else \
        ["-c:v", "h264_nvenc", "-preset", "p5", "-cq", "19"] if "nvenc" in enc[1] else ["-c:v", "libx264", "-crf", "18"]
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-nostdin", "-ss", f"{von:.3f}", *aufn.eingang(aufnahme),
                        "-t", f"{bis - von:.3f}", "-vf", "setsar=1", *h264, "-c:a", "aac", "-b:a", "192k",
                        "-movflags", "+faststart", str(clip)], capture_output=True, text=True, errors="replace", **_NOWIN)
    if r.returncode != 0:
        raise RuntimeError("Ausschnitt fehlgeschlagen: " + r.stderr[-400:])
    woerter = hoeren.transkribieren(hoeren.audio_laden(clip), woerter=True, batch=4)
    lay = e["layouts"].get(e["cutter"]["layout"]) or next(iter(e["layouts"].values()))
    s = {
        "titel": k["titel"], "grund": k["grund"], "punkte": k["punkte"], "bild_punkte": k.get("bild_punkte"), "marker": k.get("marker"),
        "aufnahme": str(aufnahme), "aufnahme_von": von, "start": k["a"] - von, "ende": k["e"] - von,
        "layout": e["cutter"]["layout"], "ebenen": json.loads(json.dumps(lay["ebenen"])),
        "hintergrund": "unschaerfe", "hook": {"an": bool(e["cutter"]["hook"]), "text": k["hook"]},
        "captions": {"an": bool(e["cutter"]["captions"])}, "stil": dict(e["cutter"]["stil"]),
        "woerter": woerter, "version": 0, "gerendert": False,
    }
    (ordner / "short.json").write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    return ordner


def marker_laden(sitzung: Path | None, aufnahme: Path, dauer: float, wahl: str = "auto",
                 datei: str = "") -> list[dict]:
    beginn = None
    if sitzung and (sitzung / "sitzung.json").exists():
        if not json.loads((sitzung / "sitzung.json").read_text(encoding="utf-8")).get("test"):
            beginn = aufn.angelegt(aufnahme)   # wie beim Chat: von OBS angelegt, als die Aufnahme begann
    return marker.fuer_aufnahme(config.einstellungen()["cutter"]["marker_ordner"], aufnahme, dauer, wahl, beginn,
                                datei)


def ausfuehren(aufnahme: Path, sitzung: Path | None, ziel: Path,
               fortschritt: Callable[[float, str], None] = lambda p, t: None, marker_wahl: str = "auto",
               marker_datei: str = "") -> list[Path]:
    """Ganzer Lauf. ziel ist der Ordner, in dem die Shorts angelegt werden (meist <sitzung>/shorts)."""
    e = config.einstellungen()
    c, a = e["cutter"], e["allgemein"]
    ziel.mkdir(parents=True, exist_ok=True)

    fortschritt(0.02, "Ton laden")
    pcm = hoeren.audio_laden(aufnahme)
    dauer = len(pcm) / hoeren.SR
    z = lautheit(pcm)
    fortschritt(0.05, f"Transkribieren ({hms(dauer)})")
    seg = hoeren.transkribieren(pcm)
    del pcm
    (ziel / "transkript.json").write_text(json.dumps(seg, ensure_ascii=False, indent=1), encoding="utf-8")

    chat = chat_laden(sitzung, aufnahme)
    zl = zeitleiste(seg, z, chat, dauer)
    kand = []
    bl = bloecke(zl)
    for i, b in enumerate(bl):
        fortschritt(0.30 + 0.25 * i / len(bl), f"Momente suchen ({i + 1}/{len(bl)})")
        d, _ = llm.json_fragen(prompt(c, a, b), SCHEMA_KAND, max_tokens=1500)
        for k in d["highlights"]:
            try:
                k["a"], k["e"] = sek(k["start"]), sek(k["ende"])
            except ValueError:
                continue
            if k["e"] - k["a"] < c["min_sek"] * 0.5:
                k["e"] = k["a"] + c["min_sek"]
            k["e"] = min(k["e"], k["a"] + c["max_sek"], dauer)
            if 0 <= k["a"] < k["e"]:
                kand.append(k)

    eigene = marker_laden(sitzung, aufnahme, dauer, marker_wahl, marker_datei)
    for i, m in enumerate(eigene):
        fortschritt(0.55, f"Deine Marker ansehen ({i + 1}/{len(eigene)})")
        try:
            k = marker_kandidat(m, seg, c, a, dauer)
        except ValueError:   # Antwort abgeschnitten: der Marker zählt trotzdem
            s, e_ = marker_grenzen(m, None, None, c, dauer)
            k = {"start": hms(s), "ende": hms(e_), "a": s, "e": e_, "titel": m["kommentar"] or "Markierter Moment",
                 "hook": m["kommentar"], "grund": f"Dein Marker bei {hms(m['t'])}", "punkte": 6, "marker": m["t"]}
        if k:
            kand.append(k)

    for i, k in enumerate(kand):
        fortschritt(0.55 + 0.15 * i / max(1, len(kand)), f"Bilder prüfen ({i + 1}/{len(kand)})")
        if c["bildcheck"]:
            try:
                b = bild_check(aufnahme, k)
                k["bild_punkte"], k["bild"] = b["punkte"], b["beschreibung"]
            except Exception as ex:
                k["bild_punkte"], k["bild"] = 5, f"(kein Bild-Check: {ex})"
        k["gesamt"] = 0.7 * k["punkte"] + 0.3 * k.get("bild_punkte", k["punkte"])
    (ziel / "kandidaten.json").write_text(json.dumps(kand, ensure_ascii=False, indent=1), encoding="utf-8")

    wahl = auswaehlen(kand, int(c["anzahl"]))
    # Ab hier wird Gemma nicht mehr gebraucht. Die Wort-Zeitstempel von Whisper brauchen kurz über 5 GB; auf kleinen
    # Karten passt das nicht neben Gemma. Während eines Streams bleibt Gemma geladen, der Co-Host braucht es.
    live = stream.AKTIV is not None and not stream.AKTIV.stop.is_set()
    entladen = bool(wahl) and not live and hoeren.kleine_karte()
    if entladen:
        llm.stoppen()
    fertig = []
    try:
        for i, k in enumerate(wahl, 1):
            fortschritt(0.70 + 0.30 * (i - 1) / max(1, len(wahl)), f"Short {i}/{len(wahl)} bauen")
            o = short_anlegen(aufnahme, k, i, ziel, e)
            render.rendern(o)
            fertig.append(o)
    finally:
        if entladen:
            try:
                llm.starten()
            except RuntimeError:
                pass   # der Fehler steht im Status; die Shorts sind trotzdem fertig
    fortschritt(1.0, "fertig")
    return fertig


def neueste_aufnahme(ordner: str, seit: float) -> Path | None:
    """Die OBS-Aufnahme, die nach `seit` angelegt wurde (mkv, mp4, mov, flv)."""
    if not ordner or not Path(ordner).is_dir():
        return None
    dateien = [p for p in Path(ordner).iterdir() if p.suffix.lower() in aufn.VIDEOS
               and p.stat().st_mtime >= seit - 60]
    return max(dateien, key=lambda p: p.stat().st_size) if dateien else None
