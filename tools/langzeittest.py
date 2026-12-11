"""Langzeittest über die API einer laufenden StreamBuddy-Instanz (nur für die Entwicklung).

Pro Runde: Stream im Testmodus mit einer Aufnahme in Echtzeit, alle 2 Minuten eine Frage, danach
"Stream beenden" mit Cutter. Am Ende Antwortzeiten und Fehler.

python tools/langzeittest.py <aufnahme> [runden] [minuten_pro_runde]
"""
import json
import sys
import time
import urllib.request
from pathlib import Path

API = "http://127.0.0.1:7870"
FRAGEN = [
    "wo geht Niels heute Abend noch hin?", "will Niels sich echt eine Glatze rasieren?",
    "wie ist Niels damals aus Versehen live gegangen?", "wie heißt eigentlich der Hund von Niels?",
    "was hat Niels zu den Preisen von gebrauchten Bullis gesagt?", "wie findet Niels den Kia PV5?",
    "was trinkt Niels da eigentlich?", "welche Maus benutzt Niels?", "worüber redet ihr gerade?",
    "fass mal den Stream bis jetzt in zwei Sätzen zusammen", "was hat Niels zu KI-Thumbnails gesagt?",
]


def api(pfad, daten=None):
    req = urllib.request.Request(API + pfad, json.dumps(daten).encode() if daten is not None else None,
                                 {"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=60))


def log(*x):
    print(time.strftime("[%d.%m. %H:%M:%S]"), *x, flush=True)


def main():
    aufnahme = sys.argv[1]
    runden = int(sys.argv[2]) if len(sys.argv) > 2 else 2
    minuten = float(sys.argv[3]) if len(sys.argv) > 3 else 100
    for r in range(1, runden + 1):
        s = api("/api/stream/start", {"test_datei": aufnahme, "tempo": 1, "titel": f"Langzeittest Runde {r}"})
        sid = s["id"]
        log(f"Runde {r}: Stream {sid} gestartet")
        t0 = time.time()
        i = 0
        while time.time() - t0 < minuten * 60:
            time.sleep(120)
            api("/api/frage", {"user": f"test{i % 5}", "text": FRAGEN[(i + r) % len(FRAGEN)]})
            i += 1
            st = api("/api/status")
            z = st["sitzung"] or {}
            log(f"  {z.get('streamzeit')} Frage {i}, GPU {st['gpu'].get('belegt_gb')} GB, Fehler: {z.get('fehler') or '-'}")
        time.sleep(60)
        res = api("/api/stream/stop", {"cutter": True})
        job = res.get("job")
        log(f"Runde {r}: Stream beendet, Cutter-Job {job and job['id']}")
        while job:
            time.sleep(30)
            j = next((x for x in api("/api/status")["jobs"] if x["id"] == job["id"]), None)
            if j and j["status"] in ("fertig", "fehler"):
                log(f"Runde {r}: Cutter {j['status']} {j.get('fehler', '')} nach {j.get('ende', 0) - j.get('gestartet', 0):.0f}s")
                break
        a = Path(__file__).resolve().parents[1] / "data" / "sitzungen" / sid / "antworten.jsonl"
        sek = sorted(json.loads(z)["sek_ki"] for z in a.read_text(encoding="utf-8").splitlines()) if a.exists() else []
        if sek:
            log(f"Runde {r}: {len(sek)} Antworten, Median {sek[len(sek) // 2]}s, max {sek[-1]}s, über 10s: {sum(x > 10 for x in sek)}")
    log("LANGZEITTEST ENDE")


if __name__ == "__main__":
    main()
