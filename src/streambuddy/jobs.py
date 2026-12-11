"""Warteschlange für Cutter-Läufe und Renderings. Es läuft immer nur ein Job zur Zeit, alles im selben Prozess:
So gibt es nur ein Whisper auf der Karte, und kein Prozess gibt mitten im Stream die Grafikkarte frei.
"""
from __future__ import annotations

import queue
import threading
import time
import traceback
import uuid
from typing import Callable

_jobs: dict[str, dict] = {}
_q: queue.Queue = queue.Queue()
_lock = threading.Lock()


def _worker() -> None:
    while True:
        jid, func = _q.get()
        j = _jobs[jid]
        j.update(status="laeuft", gestartet=time.time())

        def fortschritt(p: float, schritt: str, j=j) -> None:
            j.update(fortschritt=round(float(p), 3), schritt=schritt)

        try:
            j["ergebnis"] = func(fortschritt)
            j.update(status="fertig", fortschritt=1.0)
        except Exception as ex:
            j.update(status="fehler", fehler=str(ex), log=traceback.format_exc()[-3000:])
        j["ende"] = time.time()


threading.Thread(target=_worker, daemon=True).start()


def neu(art: str, titel: str, func: Callable[[Callable[[float, str], None]], object], **info) -> dict:
    jid = uuid.uuid4().hex[:10]
    j = {"id": jid, "art": art, "titel": titel, "status": "wartet", "fortschritt": 0.0, "schritt": "",
         "fehler": "", "erstellt": time.time(), **info}
    with _lock:
        _jobs[jid] = j
    _q.put((jid, func))
    return j


def liste() -> list[dict]:
    with _lock:
        js = sorted(_jobs.values(), key=lambda j: -j["erstellt"])
    return [{k: v for k, v in j.items() if k != "ergebnis"} for j in js[:30]]


def beschaeftigt() -> bool:
    return any(j["status"] in ("wartet", "laeuft") for j in _jobs.values())
