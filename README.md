# StreamBuddy

Dein KI-Team für den Stream, komplett lokal auf deiner Grafikkarte:

- **Co-Host:** hört deinen Stream mit, liest den Twitch-Chat und beantwortet Fragen der Zuschauer mit eigener Stimme. Er kennt alles, was du im Stream gesagt hast, und sagt ehrlich, wenn er etwas nicht weiß.
- **Cutter:** sucht nach dem Stream die besten Momente aus Ton, Bild und Chat und baut daraus fertige Hochkant-Shorts mit Captions.
- **Shorts-Editor:** Ausschnitte verschieben und skalieren, Anfang und Ende trimmen, Hook und Wörter korrigieren, neu rendern.

> 🇬🇧 A local AI co-host and clip cutter for streamers, running entirely on your own GPU (16 GB or more). The interface is German for now, English voices and answers are available.

**[Als ZIP herunterladen](https://github.com/CiT23/streambuddy-9070XT/archive/refs/heads/main.zip)** (Windows 10/11)

Dies ist ein Fork von [Nilson89/streambuddy](https://github.com/Nilson89/streambuddy), angepasst für Karten mit 16 GB (AMD Radeon RX 9070 XT) und mit Unterstützung für OBS-Marker im Cutter.

Status: im Aufbau (Beta).

## Voraussetzungen

- Grafikkarte mit 32 GB Grafikspeicher (getestet: AMD Radeon AI PRO R9700). Mit 24 GB geht es mit kleinerem Kontext (Seite Cutter → Kontext 16k).
- Mit 16 GB (z. B. RX 9070 XT) wählt die Installation Gemma 12B mit 16k Kontext. Läuft das Spiel auf derselben Karte, auf der Seite Cutter → Gemma-Größe 4B einstellen und StreamBuddy neu starten.
- 32 GB RAM, etwa 25 GB freier Speicher
- OBS Studio für Stream und Aufnahme

Modelle: Gemma 3 QAT (27B, 12B oder 4B) (Gemma Terms of Use) für Text und Bilder, Whisper large-v3-turbo (MIT) für die Sprache, Piper-Stimmen für den Co-Host. Alles läuft offline auf deinem PC, nichts geht in die Cloud.

## Installation (Windows 10/11)

[ZIP herunterladen](https://github.com/CiT23/streambuddy-9070XT/archive/refs/heads/main.zip), dorthin entpacken, wo StreamBuddy bleiben soll, und darin `install.bat` doppelklicken. Das Skript installiert bei Bedarf Git, uv und ffmpeg (per winget), richtet Python mit dem passenden PyTorch für deine Grafikkarte ein und lädt llama.cpp und die Modelle (12 bis 20 GB, je nach Karte). Warnt Windows vor der Datei, kannst du sie vorher im Editor ansehen: Es ist ein lesbares Skript.

Danach startest du StreamBuddy mit `streambuddy.cmd` im Zielordner. Die Oberfläche öffnet sich unter http://127.0.0.1:7870. **Update:** Neues ZIP über den alten Ordner entpacken und `install.bat` noch einmal starten. Wer das Projekt mit `git clone` geholt hat, startet nur `install.bat`. Einstellungen, Streams und Shorts im Ordner `data` bleiben erhalten.

## So richtest du es ein

1. **Co-Host:** Namen vergeben, Stimme wählen (Probehören), deinen Twitch-Kanal und das Mikrofon mit deiner Stimme eintragen.
2. **Overlay:** In OBS eine Browserquelle mit `http://127.0.0.1:7870/overlay` anlegen (1920×1080, „Audio über OBS steuern“ an). Dort erscheinen Frage und Antwort, und die Stimme kommt über diese Quelle in deinen Stream.
3. **Cutter:** OBS-Aufnahmeordner eintragen. Unter „Layout“ ein Standbild aus einer Aufnahme laden und die Ausschnitte für Facecam und Spiel aufziehen.
   Nutzt du das OBS-Skript [Local Stream Marker](https://github.com/honganqi/OBS-Local-Stream-Marker), trag den Ordner mit den CSVs ein: Jeder Marker wird dann ein eigenes Short, zusätzlich zur eingestellten Anzahl. Teilt OBS die Aufnahme automatisch auf, setzt der Cutter die Teile selbst wieder zusammen.
4. **Stream:** Auf der Seite Start „Stream starten“ drücken. Zuschauer fragen mit `!frage …` oder `@Name …`. Nach „Stream beenden“ schneidet der Cutter die Aufnahme, und die Shorts liegen auf der Seite Shorts.

Wichtig: In OBS die Aufnahme beim Streamen mitlaufen lassen (Einstellungen → Ausgabe), sonst hat der Cutter nichts zu schneiden.

## Mehrere Grafikkarten

StreamBuddy rechnet auf der Karte mit dem meisten Grafikspeicher. Spiel und OBS bleiben auf deiner Gaming-Karte, wenn die Bildschirme dort angeschlossen sind. Mit `set STREAMBUDDY_GPU=gfx1201` (AMD) oder `set STREAMBUDDY_GPU=cuda` (NVIDIA) vor der Installation lässt sich die Wahl erzwingen.

## StreamBuddy auf einem eigenen PC (Dual-PC)

Steckt die KI-Karte nicht in deinem Stream-PC, läuft StreamBuddy auf dem zweiten Rechner, und OBS schickt den Ton übers Netzwerk:

0. StreamBuddy auf dem zweiten Rechner mit `streambuddy.cmd --host 0.0.0.0` starten (z. B. über eine Verknüpfung). Ohne `--host 0.0.0.0` ist die Oberfläche nur auf diesem Rechner selbst erreichbar.
1. Auf der Seite Co-Host bei Mikrofon „Netzwerk: OBS auf einem anderen PC sendet den Ton“ wählen.
2. In OBS auf dem Stream-PC unter Einstellungen → Stream „Benutzerdefiniert“ wählen, Server `rtmp://<IP des StreamBuddy-PCs>/live`, Streamschlüssel `streambuddy`. Am besten in einem eigenen OBS-Profil oder zusätzlich zu Twitch mit einem Multistream-Plugin.
3. Die Overlay-Quelle zeigt dann auf `http://<IP des StreamBuddy-PCs>:7870/overlay`.
4. Auf dem StreamBuddy-PC in der Windows-Firewall eingehend TCP 7870 (Oberfläche, Overlay) und 1935 (Ton) für dein lokales Netz freigeben.

## Lizenz

MIT. Die Modelle haben eigene Lizenzen (siehe oben).
