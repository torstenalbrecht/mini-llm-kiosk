"""
mini·llm kiosk – öffentliche, abgeschlossene Demo-Version.

Besucher können Text eingeben, das Modell schreibt weiter und man sieht live,
wie es "denkt". Es gibt bewusst KEIN Training, KEINE Uploads, KEINEN Modell-
wechsel und KEINE API-Dokumentation. Eingaben werden nicht gespeichert.

Konfiguration ausschließlich über Umgebungsvariablen (siehe README).
"""
from __future__ import annotations

import asyncio
import hmac
import json
import logging
import os
import threading
import time
import unicodedata
from collections import defaultdict, deque
from pathlib import Path

import torch
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from engine import generate_stream
from model import load_model

# --------------------------------------------------------------------------- #
# Konfiguration
# --------------------------------------------------------------------------- #
def env_int(name, default):
    return int(os.getenv(name, default))


def env_float(name, default):
    return float(os.getenv(name, default))


ROOT = Path(__file__).resolve().parent.parent
MODEL_PATH = os.getenv("MODEL_PATH", str(ROOT / "models" / "base.pt"))
FRONT = ROOT / "frontend"

MAX_PARALLEL = env_int("MAX_PARALLEL", max(1, (os.cpu_count() or 2)))   # gleichzeitige Generierungen
MAX_QUEUE = env_int("MAX_QUEUE", 20)                 # Wartende, danach "ausgelastet"
MAX_PROMPT_CHARS = env_int("MAX_PROMPT_CHARS", 400)
MAX_NEW_BYTES = env_int("MAX_NEW_BYTES", 400)
MAX_SECONDS = env_float("MAX_SECONDS", 30)           # harte Obergrenze pro Generierung
MIN_TOKEN_DELAY = env_float("MIN_TOKEN_DELAY_MS", 15) / 1000
SLOW_TOKEN_DELAY = env_float("SLOW_TOKEN_DELAY_MS", 160) / 1000
RATE_PER_MIN = env_int("RATE_PER_MIN", 12)           # Generierungen pro IP und Minute
MAX_CONN_TOTAL = env_int("MAX_CONN_TOTAL", 300)
MAX_CONN_PER_IP = env_int("MAX_CONN_PER_IP", 6)
TRUST_PROXY = os.getenv("TRUST_PROXY", "0") == "1"   # 1 hinter Cloudflare/Reverse Proxy
ALLOWED_ORIGINS = {o.strip().rstrip("/") for o in os.getenv("ALLOWED_ORIGINS", "").split(",") if o.strip()}
FRAME_ANCESTORS = os.getenv("FRAME_ANCESTORS", "'none'")   # z. B. "https://torstenalbrecht.com"
IMPRINT_URL = os.getenv("IMPRINT_URL", "")
PRIVACY_URL = os.getenv("PRIVACY_URL", "")
TITLE = os.getenv("KIOSK_TITLE", "mini·llm")
STATS_TOKEN = os.getenv("STATS_TOKEN", "")
ABOUT = os.getenv("KIOSK_ABOUT", "Dieses Modell rechnet hier auf dem Server – ohne Cloud-KI. Es hat nur Shakespeare "
                  "gelesen und kennt keine Fakten.")
BLOCKLIST = [w.strip().casefold() for w in os.getenv("BLOCKLIST", "").split(",") if w.strip()]
if os.getenv("BLOCKLIST_FILE") and Path(os.environ["BLOCKLIST_FILE"]).exists():
    BLOCKLIST += [w.strip().casefold() for w in Path(os.environ["BLOCKLIST_FILE"]).read_text().splitlines()
                  if w.strip() and not w.startswith("#")]

torch.set_num_threads(env_int("TORCH_THREADS", 1))   # 1 Thread je Generierung, Parallelität über MAX_PARALLEL
log = logging.getLogger("kiosk")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

MODEL, META = load_model(MODEL_PATH)
MODEL_INFO = {"title": TITLE, "params": MODEL.num_params(), "bytes": os.path.getsize(MODEL_PATH),
              "config": MODEL.cfg.to_dict(), "steps": META.get("steps"),
              "limits": {"prompt_chars": MAX_PROMPT_CHARS, "max_new": MAX_NEW_BYTES},
              "imprint_url": IMPRINT_URL, "privacy_url": PRIVACY_URL, "about": ABOUT}

# Nur anonyme Zähler, keine Inhalte
STATS = {"generations": 0, "bytes": 0, "rejected_rate": 0, "rejected_busy": 0, "started": time.time()}

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


# --------------------------------------------------------------------------- #
# Sicherheits-Header für alle Antworten
# --------------------------------------------------------------------------- #
CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
       "connect-src 'self' ws: wss:; font-src 'self'; object-src 'none'; base-uri 'none'; "
       f"form-action 'none'; frame-ancestors {FRAME_ANCESTORS}")


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp: Response = await call_next(request)
    resp.headers["Content-Security-Policy"] = CSP
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), interest-cohort=()"
    resp.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    if FRAME_ANCESTORS == "'none'":
        resp.headers["X-Frame-Options"] = "DENY"
    if request.url.path.startswith("/static/"):
        resp.headers["Cache-Control"] = "public, max-age=3600"
    return resp


def client_ip(headers, fallback: str) -> str:
    if TRUST_PROXY:
        for h in ("cf-connecting-ip", "x-real-ip"):
            if headers.get(h):
                return headers[h].strip()
        xff = headers.get("x-forwarded-for")
        if xff:
            return xff.split(",")[0].strip()
    return fallback or "unknown"


# --------------------------------------------------------------------------- #
# Begrenzungen
# --------------------------------------------------------------------------- #
class RateLimiter:
    """Gleitendes Fenster: höchstens N Generierungen je IP und Minute."""

    def __init__(self, per_min: int):
        self.per_min = per_min
        self.hits: dict[str, deque] = defaultdict(deque)
        self.lock = threading.Lock()

    def allow(self, ip: str) -> tuple[bool, int]:
        now = time.monotonic()
        with self.lock:
            q = self.hits[ip]
            while q and now - q[0] > 60:
                q.popleft()
            if len(q) >= self.per_min:
                return False, int(60 - (now - q[0])) + 1
            q.append(now)
            if len(self.hits) > 10000:  # Speicher begrenzen
                for k in [k for k, v in self.hits.items() if not v][:5000]:
                    del self.hits[k]
            return True, 0


rate = RateLimiter(RATE_PER_MIN)
slots = asyncio.Semaphore(MAX_PARALLEL)
waiting = 0
conns: dict[str, int] = defaultdict(int)
conn_total = 0


def clean_prompt(text: str) -> str:
    """Steuerzeichen entfernen (außer Zeilenumbruch/Tab), Länge begrenzen."""
    text = unicodedata.normalize("NFC", str(text))
    text = "".join(c for c in text if c in "\n\t" or unicodedata.category(c)[0] != "C")
    return text[:MAX_PROMPT_CHARS]


def blocked(text: str) -> bool:
    t = text.casefold()
    return any(w in t for w in BLOCKLIST)


# --------------------------------------------------------------------------- #
# Routen
# --------------------------------------------------------------------------- #
@app.api_route("/", methods=["GET", "HEAD"])
def index():
    return FileResponse(FRONT / "index.html")


@app.get("/favicon.ico")
def favicon():
    return FileResponse(FRONT / "favicon.svg", media_type="image/svg+xml")


@app.get("/robots.txt")
def robots():
    return Response("User-agent: *\nAllow: /\n", media_type="text/plain")


app.mount("/static", StaticFiles(directory=FRONT), name="static")


@app.get("/api/info")
def info():
    return MODEL_INFO


@app.api_route("/healthz", methods=["GET", "HEAD"])
def health():
    return {"ok": True, "busy": MAX_PARALLEL - slots._value, "waiting": waiting}


@app.get("/api/stats")
def stats(request: Request):
    # Nur mit geheimem Token (STATS_TOKEN) abrufbar – sonst existiert die Route "nicht".
    # Bewusst kein "nur localhost": hinter Tunnel/Proxy käme jeder Besucher von localhost.
    if not STATS_TOKEN or not hmac.compare_digest(request.headers.get("x-stats-token", ""), STATS_TOKEN):
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    return {**STATS, "uptime_s": int(time.time() - STATS["started"]), "connections": conn_total}


@app.exception_handler(404)
async def not_found(request, exc):
    return JSONResponse({"detail": "Not Found"}, status_code=404)


# --------------------------------------------------------------------------- #
# WebSocket: eine Verbindung = ein Besucher
# --------------------------------------------------------------------------- #
@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    global conn_total, waiting
    origin = (ws.headers.get("origin") or "").rstrip("/")
    if ALLOWED_ORIGINS and origin not in ALLOWED_ORIGINS:
        await ws.close(code=1008)
        return
    ip = client_ip(ws.headers, ws.client.host if ws.client else "")
    if conn_total >= MAX_CONN_TOTAL or conns[ip] >= MAX_CONN_PER_IP:
        await ws.close(code=1013)
        return
    await ws.accept()
    conn_total += 1
    conns[ip] += 1
    stop = threading.Event()
    gen_task: asyncio.Task | None = None

    async def send(msg):
        try:
            await ws.send_json(msg)
        except Exception:  # noqa: BLE001
            stop.set()

    async def run(req):
        global waiting
        raw_prompt = req.get("prompt", "")
        if not isinstance(raw_prompt, str):
            await send({"type": "error", "message": "Ungültige Eingabe."})
            return
        prompt = clean_prompt(raw_prompt)
        if not prompt.strip():
            await send({"type": "error", "message": "Bitte zuerst etwas eingeben."})
            return
        if blocked(prompt):
            await send({"type": "error", "message": "Diese Eingabe ist hier nicht erlaubt."})
            return
        ok, wait_s = rate.allow(ip)
        if not ok:
            STATS["rejected_rate"] += 1
            await send({"type": "error", "message": f"Kurze Pause bitte – in {wait_s} s geht es weiter."})
            return
        if slots.locked() and waiting >= MAX_QUEUE:
            STATS["rejected_busy"] += 1
            await send({"type": "error", "message": "Gerade sehr viel los. Bitte gleich noch einmal versuchen."})
            return

        waiting += 1
        try:
            if slots.locked():
                await send({"type": "queued", "position": waiting})
            await slots.acquire()
        finally:
            waiting -= 1
        try:
            stop.clear()
            slow = bool(req.get("slow"))
            def num(key, default, lo, hi, cast):
                try:
                    v = cast(req.get(key, default))
                except (TypeError, ValueError):
                    v = default
                if v != v:  # NaN
                    v = default
                return max(lo, min(v, hi))
            params = dict(max_new=num("max_new", 250, 1, MAX_NEW_BYTES, int),
                          temperature=num("temperature", 0.8, 0.0, 1.6, float),
                          top_k=num("top_k", 40, 0, 256, int),
                          top_p=num("top_p", 0.95, 0.05, 1.0, float))
            await send({"type": "start", "prompt": prompt, **params})
            loop = asyncio.get_running_loop()
            q: asyncio.Queue = asyncio.Queue()
            delay = SLOW_TOKEN_DELAY if slow else MIN_TOKEN_DELAY
            deadline = time.monotonic() + MAX_SECONDS

            def worker():
                n = 0
                try:
                    for ev in generate_stream(MODEL, prompt, trace=True, **params):
                        t0 = time.monotonic()
                        if stop.is_set() or t0 > deadline:
                            break
                        loop.call_soon_threadsafe(q.put_nowait, ev)
                        n += 1
                        rest = delay - (time.monotonic() - t0)
                        if rest > 0:
                            time.sleep(rest)
                finally:
                    STATS["generations"] += 1
                    STATS["bytes"] += n
                    loop.call_soon_threadsafe(q.put_nowait, None)

            th = threading.Thread(target=worker, daemon=True)
            th.start()
            while True:
                ev = await q.get()
                if ev is None:
                    break
                await send({"type": "token", **ev})
            reason = "stopped" if stop.is_set() else ("timeout" if time.monotonic() > deadline else "done")
            await send({"type": "done", "reason": reason})
        finally:
            slots.release()

    try:
        await send({"type": "hello", **MODEL_INFO})
        while True:
            raw = await ws.receive_text()
            if len(raw) > 4096:
                await send({"type": "error", "message": "Eingabe zu lang."})
                continue
            try:
                req = json.loads(raw)
                if not isinstance(req, dict):
                    raise ValueError
            except ValueError:
                continue
            if req.get("type") == "stop":
                stop.set()
            elif req.get("type") == "generate":
                if gen_task and not gen_task.done():
                    await send({"type": "error", "message": "Einen Moment – die vorige Antwort läuft noch."})
                    continue
                gen_task = asyncio.create_task(run(req))
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        stop.set()
        conn_total -= 1
        conns[ip] -= 1
        if conns[ip] <= 0:
            del conns[ip]
