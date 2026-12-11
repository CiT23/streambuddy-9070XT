"""Eine gemeinsame Sperre für alles, was auf der KI-Grafikkarte rechnet.

Im Dauertest (11.12.2026) wurde Gemma neben dem mithörenden Whisper zeitweise 10- bis 100-mal langsamer.
Ein Prozess, der die Karte gerade nutzt, bremst den anderen offenbar stark aus. Deshalb rechnen Whisper
und Gemma nacheinander: Eine Antwort wartet höchstens auf einen laufenden Whisper-Block (ca. 1 s).
"""
import threading

KARTE = threading.RLock()
