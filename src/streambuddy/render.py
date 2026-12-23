"""Baut aus short.json das fertige Hochkant-Short (1080x1920).

short.json beschreibt alles, was der Editor ändern kann:
  start, ende        Ausschnitt in Sekunden innerhalb von clip.mp4
  ebenen             je Ebene quelle [x, y, b, h] (Anteil der Aufnahme) und ziel [x, y, b, h] (Anteil vom Hochformat)
  hintergrund        "unschaerfe" oder "schwarz"
  hook               {"an": bool, "text": str}
  captions           {"an": bool}
  stil               Schrift, Größe, Farben, Position
  woerter            [{"start", "ende", "text"}] relativ zu clip.mp4
"""
from __future__ import annotations

import json
import subprocess
from functools import lru_cache
from pathlib import Path

B, H = 1080, 1920
_NOWIN = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}


@lru_cache(maxsize=1)
def encoder() -> list[str]:
    """Bester Video-Encoder, den ffmpeg auf diesem PC wirklich nutzen kann."""
    kandidaten = [
        ["hevc_amf", "-quality", "quality", "-rc", "cqp", "-qp_i", "20", "-qp_p", "22", "-tag:v", "hvc1"],
        ["hevc_nvenc", "-preset", "p5", "-cq", "22", "-tag:v", "hvc1"],
        ["h264_amf", "-quality", "quality", "-rc", "cqp", "-qp_i", "18", "-qp_p", "20"],
        ["h264_nvenc", "-preset", "p5", "-cq", "21"],
        ["libx264", "-preset", "medium", "-crf", "20"],
    ]
    for k in kandidaten:
        r = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=black:s=1280x720:d=0.2",
                            "-c:v", k[0], "-f", "null", "-"], capture_output=True, **_NOWIN)
        if r.returncode == 0:
            return ["-c:v", *k]
    return ["-c:v", "libx264", "-crf", "20"]


def encoder_name() -> str:
    return encoder()[1]


def _ass_zeit(t: float) -> str:
    t = max(0.0, t)
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def _ass_farbe(hexfarbe: str) -> str:
    h = hexfarbe.lstrip("#")
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H00{b}{g}{r}".upper()


def ass_schreiben(s: dict, pfad: Path) -> None:
    st = s["stil"]
    dauer = s["ende"] - s["start"]
    weiss, akzent = _ass_farbe(st["farbe"]), _ass_farbe(st["akzent"])
    kopf = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {B}
PlayResY: {H}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{st['schrift']},{st['groesse']},{weiss},{akzent},&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,{st['rand']},3,5,60,60,0,1
Style: Hook,{st['schrift']},{int(st['groesse'] * 0.76)},&H00FFFFFF,&H00FFFFFF,&H00000000,&HC0000000,-1,0,0,0,100,100,0,0,3,18,0,5,60,60,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ev = []
    if s["hook"]["an"] and s["hook"]["text"].strip():
        ev.append(f"Dialogue: 1,{_ass_zeit(0)},{_ass_zeit(min(4.0, dauer))},Hook,,0,0,0,,"
                  f"{{\\pos({B // 2},{int(H * st['hook_y'])})}}{_esc(s['hook']['text'].upper())}")
    if s["captions"]["an"]:
        w = [x for x in s["woerter"] if x["ende"] > s["start"] and x["start"] < s["ende"] and x["text"].strip()]
        gruppen, cur = [], []
        for x in w:
            cur.append(x)
            if len(cur) >= int(st["woerter"]) or x["text"].rstrip().endswith((".", "!", "?", ",")):
                gruppen.append(cur)
                cur = []
        if cur:
            gruppen.append(cur)
        flach = [(gi, i) for gi, g in enumerate(gruppen) for i in range(len(g))]
        y = int(H * st["y"])
        for n, (gi, i) in enumerate(flach):
            g = gruppen[gi]
            a = g[i]["start"]
            e = g[i + 1]["start"] if i + 1 < len(g) else max(g[i]["ende"], a + 0.25)
            if n + 1 < len(flach):
                ng, ni = flach[n + 1]
                e = min(e, gruppen[ng][ni]["start"])
            a, e = max(a, s["start"]) - s["start"], min(e, s["ende"]) - s["start"]
            if e - a < 0.05:
                continue
            teile = [("{\\c" + akzent + "&}" + _esc(x["text"].strip().upper()) + "{\\c" + weiss + "&}") if j == i
                     else _esc(x["text"].strip().upper()) for j, x in enumerate(g)]
            ev.append(f"Dialogue: 0,{_ass_zeit(a)},{_ass_zeit(e)},Cap,,0,0,0,,{{\\pos({B // 2},{y})}}{' '.join(teile)}")
    pfad.write_text(kopf + "\n".join(ev) + "\n", encoding="utf-8")


def _esc(t: str) -> str:
    return t.replace("{", "(").replace("}", ")").replace("\n", " ")


def _gerade(v: float) -> int:
    return max(2, int(round(v / 2)) * 2)


def filter_bauen(s: dict, ass: Path, quelle_b: int, quelle_h: int) -> str:
    teile = []
    n = len(s["ebenen"])
    teile.append(f"[0:v]split={n + 1}[bg]" + "".join(f"[e{i}]" for i in range(n)))
    if s.get("hintergrund", "unschaerfe") == "unschaerfe":
        teile.append(f"[bg]scale={B}:{H}:force_original_aspect_ratio=increase,crop={B}:{H},boxblur=30:3,"
                     f"eq=brightness=-0.08[l0]")
    else:
        teile.append(f"[bg]scale={B}:{H},drawbox=c=black:t=fill[l0]")
    for i, eb in enumerate(s["ebenen"]):
        qx, qy, qb, qh = eb["quelle"]
        zx, zy, zb, zh = eb["ziel"]
        cw, ch = _gerade(qb * quelle_b), _gerade(qh * quelle_h)
        cx, cy = int(qx * quelle_b), int(qy * quelle_h)
        teile.append(f"[e{i}]crop={cw}:{ch}:{cx}:{cy},scale={_gerade(zb * B)}:{_gerade(zh * H)},setsar=1[s{i}]")
        teile.append(f"[l{i}][s{i}]overlay={int(zx * B)}:{int(zy * H)}[l{i + 1}]")
    pfad = str(ass).replace("\\", "/").replace(":", "\\:")
    teile.append(f"[l{n}]setsar=1,subtitles='{pfad}'[v]")
    return ";".join(teile)


def groesse(video: Path) -> tuple[int, int]:
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                        "-of", "json", str(video)], capture_output=True, text=True, **_NOWIN)
    d = json.loads(r.stdout)["streams"][0]
    return int(d["width"]), int(d["height"])


def dauer(video: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                       capture_output=True, text=True, **_NOWIN)
    try:
        return float(r.stdout.strip())
    except ValueError:
        raise ValueError(f"Keine lesbare Videodatei: {video.name}")


def rendern(ordner: Path, fortschritt=None) -> Path:
    s = json.loads((ordner / "short.json").read_text(encoding="utf-8"))
    clip = ordner / "clip.mp4"
    qb, qh = groesse(clip)
    ass = ordner / "captions.ass"
    ass_schreiben(s, ass)
    ziel = ordner / "short.mp4"
    tmp = ordner / "short.tmp.mp4"
    cmd = ["ffmpeg", "-v", "error", "-y", "-nostdin", "-ss", f"{s['start']:.3f}", "-i", str(clip),
           "-t", f"{s['ende'] - s['start']:.3f}", "-filter_complex", filter_bauen(s, ass, qb, qh),
           "-map", "[v]", "-map", "0:a?", "-r", "60", *encoder(), "-c:a", "aac", "-b:a", "192k",
           "-movflags", "+faststart", "-progress", "pipe:1", "-nostats", str(tmp)]
    dauer = s["ende"] - s["start"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                         errors="replace", **_NOWIN)
    for z in p.stdout:
        if fortschritt and z.startswith("out_time_us=") and z.strip()[12:].isdigit():
            fortschritt(min(0.99, int(z.strip()[12:]) / 1e6 / dauer), "rendern")
    fehler = p.stderr.read()
    if p.wait() != 0:
        raise RuntimeError("Rendern fehlgeschlagen: " + fehler[-600:])
    tmp.replace(ziel)
    s["version"] = int(s.get("version", 0)) + 1
    s["gerendert"] = True
    (ordner / "short.json").write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    return ziel
