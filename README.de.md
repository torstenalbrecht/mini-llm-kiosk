[English](README.md) · **Deutsch**

# mini·llm kiosk

Öffentliche, abgeschlossene Version der mini·llm: Besucher schreiben einen
Satzanfang, das Modell schreibt weiter, und daneben sieht man live, wie es jedes
Zeichen auswählt. Mehr kann man nicht tun: **kein Training, keine Uploads,
kein Modellwechsel, keine API-Doku.**

Zwei Betriebsarten, gleiche Adresse:

| URL | Für |
|---|---|
| `https://llm.example.org/` | Webseite für alle (Desktop und Handy) |
| `https://llm.example.org/?kiosk=1` | Bildschirm vor Ort: Vollbild, große Bedienelemente, Demo-Schleife im Leerlauf, automatisches Zurücksetzen |

Kiosk-Parameter: `idle=90` (Sekunden bis zum Zurücksetzen), `demo=22`
(Sekunden zwischen Demo-Durchläufen), z. B. `/?kiosk=1&idle=60&demo=15`.

## Start

Das Grundmodell ist nicht im Repo. Der Docker-Build lädt es aus
[torstenalbrecht/ai-lab/mini-llm](https://gitlab.com/torstenalbrecht/ai-lab/mini-llm)
(festgenagelt auf einen Commit, Prüfsumme wird kontrolliert). Ohne Docker:
`python scripts/fetch_model.py`.

```bash
docker compose up -d --build        # oder: podman compose up -d --build
# lauscht nur auf 127.0.0.1:8000
```

Vorher in `compose.yaml` mindestens anpassen:
`ALLOWED_ORIGINS` (deine öffentliche Adresse), `IMPRINT_URL`, `PRIVACY_URL`.

### Öffentlich machen über Cloudflare Tunnel

1. Im Cloudflare-Dashboard einen Tunnel anlegen, Token kopieren.
2. `cp .env.example .env` und `TUNNEL_TOKEN=…` eintragen.
3. Public Hostname `llm.example.org` → Service `http://mini-llm-kiosk:8000`.
4. `docker compose --profile tunnel up -d`

Kein offener Port am Server nötig. Mit `TRUST_PROXY=1` wird die echte
Besucher-IP aus `CF-Connecting-IP` gelesen (fürs Rate-Limit).
**Wichtig:** `TRUST_PROXY=1` nur hinter Tunnel oder Reverse Proxy, sonst
könnten Besucher ihre IP fälschen.

Alternativ hinter Traefik/Caddy/nginx: Proxy auf `127.0.0.1:8000`, WebSocket-
Upgrade für `/ws` erlauben, `TRUST_PROXY=1`.

## Schutzmechanismen

| Bereich | Maßnahme | Einstellung |
|---|---|---|
| Funktionsumfang | Nur Startseite, statische Dateien, `/api/info`, `/healthz`, `/ws`; alles andere 404 | – |
| Eingaben | Max. 400 Zeichen, Steuerzeichen entfernt, Nicht-Text abgelehnt, WebSocket-Nachricht max. 4 KB | `MAX_PROMPT_CHARS` |
| Ausgabe | Max. 400 Bytes, max. 30 s pro Antwort, Parameter werden auf sichere Bereiche begrenzt | `MAX_NEW_BYTES`, `MAX_SECONDS` |
| Missbrauch | 12 Antworten pro IP und Minute; gefälschte IP-Header werden ohne `TRUST_PROXY` ignoriert | `RATE_PER_MIN` |
| Last | 2 Antworten gleichzeitig, max. 20 in der Warteschlange (mit Platzanzeige), danach „gerade viel los“ | `MAX_PARALLEL`, `MAX_QUEUE` |
| Verbindungen | Max. 6 pro IP, 300 gesamt | `MAX_CONN_PER_IP`, `MAX_CONN_TOTAL` |
| Fremde Seiten | WebSocket nur von eigener Origin; Einbetten per iframe verboten | `ALLOWED_ORIGINS`, `FRAME_ANCESTORS` |
| Browser | Strenge Content-Security-Policy (keine Inline-Skripte, nur eigene Quellen), nosniff, no-referrer | – |
| Inhalte | Optionale Sperrliste für Eingaben | `BLOCKLIST`, `BLOCKLIST_FILE` |
| Container | Nicht-root (UID 10001), Dateisystem schreibgeschützt, alle Capabilities entfernt, RAM/CPU/PIDs begrenzt | `compose.yaml` |
| Datenschutz | Keine Cookies, keine externen Inhalte, Eingaben werden nicht gespeichert, kein Zugriffsprotokoll mit IPs | – |
| Monitoring | `GET /api/stats` mit Header `X-Stats-Token` (sonst 404): nur anonyme Zähler | `STATS_TOKEN` |

Getestet: Routen von Training/Upload/Docs → 404, Pfad-Traversal → 404,
zu lange/kaputte/nicht-textuelle Eingaben, Grenzwerte, fremde Origin,
Verbindungs- und Rate-Limit (auch mit gefälschten IP-Headern),
Warteschlange mit 5 gleichzeitigen Besuchern, Betrieb als unprivilegierter
Benutzer auf schreibgeschütztem Code.

### Rechtliches (Deutschland)

Eine öffentlich erreichbare Seite braucht in der Regel ein **Impressum** und
eine **Datenschutzerklärung** (`IMPRINT_URL`, `PRIVACY_URL` setzen, sie erscheinen
im Fuß der Webseite). In die Datenschutzerklärung gehören u. a. die Verarbeitung
der IP-Adresse im Arbeitsspeicher fürs Rate-Limit (nicht gespeichert) und, falls
genutzt, Cloudflare als Dienstleister. Das ist keine Rechtsberatung.

Das Modell kann Unsinn oder unpassende Wörter erzeugen, die Sperrliste prüft
nur Eingaben. Der Fußtext (`KIOSK_ABOUT`) sagt Besuchern, was sie erwartet.

## Kiosk-Gerät einrichten

**Raspberry Pi / Linux** (Ordner `kiosk-device/`):

```bash
sudo apt install chromium unclutter
cp kiosk-device/start-kiosk.sh ~/ && chmod +x ~/start-kiosk.sh
mkdir -p ~/.config/systemd/user && cp kiosk-device/mini-llm-kiosk.service ~/.config/systemd/user/
# KIOSK_URL in der .service-Datei anpassen
systemctl --user daemon-reload && systemctl --user enable --now mini-llm-kiosk
sudo loginctl enable-linger $USER
```

Der Dienst wartet, bis der Server antwortet, startet Chromium im Vollbild,
blendet den Mauszeiger aus, verhindert Bildschirmschoner und startet den
Browser nach Absturz oder Schließen neu. Automatische Anmeldung:
`sudo raspi-config` → System → Auto Login.

**Windows:** `kiosk-device/start-kiosk-windows.cmd` (Edge im Vollbild-Kiosk).
Für ein komplett gesperrtes Gerät: Einstellungen → Konten → Kiosk einrichten
(zugewiesener Zugriff) mit Edge und der Kiosk-URL.

Ein Raspberry Pi 4/5 reicht als Anzeige. Der Server kann derselbe Pi sein
(dann `KIOSK_URL=http://localhost:8000`), besser ist ein eigener Server.

Was der Kiosk-Modus in der Seite selbst tut:
- Vollbild beim ersten Tippen, Rechtsklick/Ziehen/Textauswahl gesperrt,
  Links öffnen sich nicht
- nach `idle` Sekunden: Eingabe, Ausgabe und Einstellungen zurücksetzen,
  „Probier's aus!“-Hinweis, Demo-Schleife mit Schreibmaschinen-Effekt in Zeitlupe
- jede Berührung beendet die Demo sofort und startet die Eingabe des Besuchers

## Anderes Modell verwenden

Ein mit der normalen mini·llm trainiertes Modell (z. B. auf Deutsch) als
`models/base.pt` ablegen und das Image neu bauen, oder per Volume einhängen:

```yaml
    volumes:
      - ./mein-modell.pt:/app/models/base.pt:ro
```

`KIOSK_ABOUT` und die Vorschläge in `frontend/kiosk.js` (`SUGGESTIONS`) passend ändern.

## Dateien

```
backend/kiosk.py     abgesicherter Server (einzige Einstiegsdatei)
backend/model.py     Modell (identisch mit mini·llm)
backend/engine.py    Generieren + Trace (identisch mit mini·llm)
frontend/            index.html, kiosk.js, kiosk.css, style.css, favicon.svg
models/              eigenes Modell als base.pt ablegen (optional)
scripts/fetch_model.py  lädt sonst das Grundmodell (3,4 MB) aus torstenalbrecht/ai-lab/mini-llm, SHA-256-geprüft
kiosk-device/        Start-Skripte für Linux/Raspberry Pi und Windows
```
