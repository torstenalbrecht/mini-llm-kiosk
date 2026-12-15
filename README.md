**English** · [Deutsch](README.de.md)

# mini·llm kiosk

Public, locked-down version of the mini·llm: visitors type the start of a
sentence, the model continues it, and next to it you can watch live how it picks every
character. That's all you can do: **no training, no uploads,
no model switching, no API docs.**

Two modes, same address:

| URL | For |
|---|---|
| `https://llm.example.org/` | Website for everyone (desktop and phone) |
| `https://llm.example.org/?kiosk=1` | On-site screen: full screen, large controls, demo loop when idle, automatic reset |

Kiosk parameters: `idle=90` (seconds until reset), `demo=22`
(seconds between demo runs), e.g. `/?kiosk=1&idle=60&demo=15`.

## Running

The base model is not in the repo. The Docker build downloads it from
[torstenalbrecht/ai-lab/mini-llm](https://gitlab.com/torstenalbrecht/ai-lab/mini-llm)
(pinned to a commit, checksum verified). Without Docker:
`python scripts/fetch_model.py`.

```bash
docker compose up -d --build        # or: podman compose up -d --build
# listens on 127.0.0.1:8000 only
```

Before that, adjust at least the following in `compose.yaml`:
`ALLOWED_ORIGINS` (your public address), `IMPRINT_URL`, `PRIVACY_URL`.

### Going public via Cloudflare Tunnel

1. Create a tunnel in the Cloudflare dashboard and copy the token.
2. `cp .env.example .env` and enter `TUNNEL_TOKEN=…`.
3. Public hostname `llm.example.org` → service `http://mini-llm-kiosk:8000`.
4. `docker compose --profile tunnel up -d`

No open port needed on the server. With `TRUST_PROXY=1` the real
visitor IP is read from `CF-Connecting-IP` (for rate limiting).
**Important:** only use `TRUST_PROXY=1` behind a tunnel or reverse proxy, otherwise
visitors could spoof their IP.

Alternatively behind Traefik/Caddy/nginx: proxy to `127.0.0.1:8000`, allow the WebSocket
upgrade for `/ws`, `TRUST_PROXY=1`.

## Protection

| Area | Measure | Setting |
|---|---|---|
| Scope | Only start page, static files, `/api/info`, `/healthz`, `/ws`; everything else 404 | – |
| Input | Max. 400 characters, control characters stripped, non-text rejected, WebSocket message max. 4 KB | `MAX_PROMPT_CHARS` |
| Output | Max. 400 bytes, max. 30 s per response, parameters clamped to safe ranges | `MAX_NEW_BYTES`, `MAX_SECONDS` |
| Abuse | 12 responses per IP and minute; spoofed IP headers are ignored without `TRUST_PROXY` | `RATE_PER_MIN` |
| Load | 2 responses in parallel, max. 20 in the queue (with position display), then "busy right now" | `MAX_PARALLEL`, `MAX_QUEUE` |
| Connections | Max. 6 per IP, 300 in total | `MAX_CONN_PER_IP`, `MAX_CONN_TOTAL` |
| Third-party sites | WebSocket only from own origin; embedding via iframe forbidden | `ALLOWED_ORIGINS`, `FRAME_ANCESTORS` |
| Browser | Strict Content Security Policy (no inline scripts, own sources only), nosniff, no-referrer | – |
| Content | Optional block list for input | `BLOCKLIST`, `BLOCKLIST_FILE` |
| Container | Non-root (UID 10001), read-only file system, all capabilities dropped, RAM/CPU/PIDs limited | `compose.yaml` |
| Privacy | No cookies, no external content, input is not stored, no access log with IPs | – |
| Monitoring | `GET /api/stats` with header `X-Stats-Token` (otherwise 404): anonymous counters only | `STATS_TOKEN` |

Tested: training/upload/docs routes → 404, path traversal → 404,
too long/broken/non-text input, limits, foreign origin,
connection and rate limits (also with spoofed IP headers),
queue with 5 simultaneous visitors, running as an unprivileged
user on read-only code.

### Legal (Germany)

A publicly reachable site in Germany usually needs a **legal notice (Impressum)** and
a **privacy policy** (set `IMPRINT_URL`, `PRIVACY_URL`; they appear
in the footer). The privacy policy should cover, among other things, processing
the IP address in memory for rate limiting (not stored) and, if
used, Cloudflare as a service provider. This is not legal advice.

The model can produce nonsense or inappropriate words; the block list only checks
input. The footer text (`KIOSK_ABOUT`) tells visitors what to expect.

## Setting up a kiosk device

**Raspberry Pi / Linux** (folder `kiosk-device/`):

```bash
sudo apt install chromium unclutter
cp kiosk-device/start-kiosk.sh ~/ && chmod +x ~/start-kiosk.sh
mkdir -p ~/.config/systemd/user && cp kiosk-device/mini-llm-kiosk.service ~/.config/systemd/user/
# adjust KIOSK_URL in the .service file
systemctl --user daemon-reload && systemctl --user enable --now mini-llm-kiosk
sudo loginctl enable-linger $USER
```

The service waits until the server responds, starts Chromium in full screen,
hides the mouse pointer, prevents screen savers and restarts the
browser after a crash or when closed. Automatic login:
`sudo raspi-config` → System → Auto Login.

**Windows:** `kiosk-device/start-kiosk-windows.cmd` (Edge in full-screen kiosk mode).
For a fully locked-down device: Settings → Accounts → Set up a kiosk
(assigned access) with Edge and the kiosk URL.

A Raspberry Pi 4/5 is enough as a display. The server can be the same Pi
(then `KIOSK_URL=http://localhost:8000`), a separate server is better.

What kiosk mode does in the page itself:
- full screen on first tap, right-click/drag/text selection blocked,
  links don't open
- after `idle` seconds: reset input, output and settings,
  "Try it!" hint, demo loop with a slow-motion typewriter effect
- any touch ends the demo immediately and starts the visitor's input

## Using a different model

Put a model trained with the regular mini·llm (e.g. on German) at
`models/base.pt` and rebuild the image, or mount it as a volume:

```yaml
    volumes:
      - ./my-model.pt:/app/models/base.pt:ro
```

Adjust `KIOSK_ABOUT` and the suggestions in `frontend/kiosk.js` (`SUGGESTIONS`) to match.

## Files

```
backend/kiosk.py     hardened server (the only entry point)
backend/model.py     model (identical to mini·llm)
backend/engine.py    generation + trace (identical to mini·llm)
frontend/            index.html, kiosk.js, kiosk.css, style.css, favicon.svg
models/              put your own model here as base.pt (optional)
scripts/fetch_model.py  otherwise downloads the base model (3.4 MB) from torstenalbrecht/ai-lab/mini-llm, SHA-256 verified
kiosk-device/        start scripts for Linux/Raspberry Pi and Windows
```

