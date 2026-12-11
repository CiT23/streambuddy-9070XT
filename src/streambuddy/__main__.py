"""Start: python -m streambuddy  (öffnet die Oberfläche unter http://127.0.0.1:7870)."""
import argparse
import webbrowser

from .server import run


def main() -> None:
    ap = argparse.ArgumentParser(prog="streambuddy")
    ap.add_argument("--host", default="127.0.0.1", help="0.0.0.0, wenn OBS auf einem zweiten PC läuft")
    ap.add_argument("--port", type=int, default=7870)
    ap.add_argument("--kein-browser", action="store_true")
    a = ap.parse_args()
    from . import geraet

    karte = geraet.apply()  # vor allem anderen: Prozessorgrafik ausblenden, richtige Karte festlegen
    if karte:
        print(f"StreamBuddy rechnet auf: {karte['name']} ({karte['gb']} GB)")
    print(f"Oberfläche: http://127.0.0.1:{a.port}   Overlay für OBS: http://127.0.0.1:{a.port}/overlay")
    if not a.kein_browser:
        webbrowser.open(f"http://127.0.0.1:{a.port}")
    run(a.host, a.port)


if __name__ == "__main__":
    main()
