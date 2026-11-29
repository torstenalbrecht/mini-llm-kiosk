// mini·llm kiosk – Oberfläche
// Kein innerHTML mit Nutzertext, keine Inline-Styles (CSP), alles per DOM.
"use strict";
const $ = (s) => document.querySelector(s);
const params = new URLSearchParams(location.search);
const KIOSK = params.get("kiosk") === "1";
const IDLE_RESET_S = +(params.get("idle") || 90);       // nach so vielen Sekunden ohne Bedienung zurücksetzen
const ATTRACT_EVERY_S = +(params.get("demo") || 22);    // Demo-Schleife im Leerlauf

const SUGGESTIONS = ["ROMEO:", "To be, or not to be", "KING HENRY:\nMy lords, ", "JULIET:\nO ", "First Citizen:\n", "What is love? "];

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
}
function clear(node) { while (node.firstChild) node.removeChild(node.firstChild); }
const fmtInt = (n) => Number(n || 0).toLocaleString("de-DE");
const pct = (p) => (p * 100 >= 10 ? (p * 100).toFixed(0) : (p * 100).toFixed(1)) + " %";
function confClass(p) { return "conf-" + (p > 0.6 ? 4 : p > 0.3 ? 3 : p > 0.1 ? 2 : p > 0.02 ? 1 : 0); }
const attnColor = (t) => `rgba(76, 201, 240, ${0.06 + 0.94 * Math.max(0, Math.min(1, t))})`;

// ------------------------------------------------------------------ Zustand
let info = null, ws = null, busy = false, traces = [], viewIdx = -1, follow = true, selLayer = -1;
let pending = null;   // Eingabe, die startet, sobald die laufende (z. B. Demo) gestoppt ist

// ------------------------------------------------------------------ Verbindung
function connect() {
  ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
  ws.onmessage = (e) => onMsg(JSON.parse(e.data));
  ws.onclose = () => { setBusy(false); status("Verbindung unterbrochen – verbinde neu …", true); setTimeout(connect, 2000); };
}
function send(o) { if (ws && ws.readyState === 1) ws.send(JSON.stringify(o)); }

function onMsg(m) {
  if (m.type === "hello") { info = m; renderInfo(); status(""); }
  else if (m.type === "queued") status(`Du bist in der Warteschlange (Platz ${m.position}) …`);
  else if (m.type === "start") startOutput(m.prompt);
  else if (m.type === "token") addToken(m);
  else if (m.type === "done") {
    setBusy(false);
    if (pending) { const p = pending; pending = null; return generate(p); }
    $("#out").classList.remove("streaming");
    status(m.reason === "timeout" ? "Zeitlimit erreicht." : m.reason === "stopped" ? "Gestoppt." : "");
    if (KIOSK) scheduleAttract();
  } else if (m.type === "error") { setBusy(false); pending = null; status(m.message, true); }
}

// ------------------------------------------------------------------ Kopf & Fuß
function renderInfo() {
  const c = info.config;
  $("#badge").textContent = `${fmtInt(info.params)} Parameter · ${(info.bytes / 1e6).toFixed(1)} MB · ${c.n_layer} Schichten × ${c.n_head} Köpfe`;
  $("#prompt").maxLength = info.limits.prompt_chars;
  $("#about").textContent = info.about || "";
  const links = $("#links"); clear(links);
  for (const [label, url] of [["Impressum", info.imprint_url], ["Datenschutz", info.privacy_url]]) {
    if (!url) continue;
    const a = el("a", null, label); a.href = url; a.rel = "noopener"; links.appendChild(a);
  }
  buildLayerTabs(c.n_layer);
}

function buildLayerTabs(n) {
  const box = $("#layer-tabs"); clear(box);
  const items = [[-1, "alle"], ...[...Array(n).keys()].map((i) => [i, `Schicht ${i + 1}`])];
  for (const [v, label] of items) {
    const b = el("button", v === selLayer ? "on" : "", label); b.type = "button";
    b.onclick = () => { selLayer = v; [...box.children].forEach((c) => c.classList.remove("on")); b.classList.add("on"); show(viewIdx); };
    box.appendChild(b);
  }
}

// ------------------------------------------------------------------ Eingabe
function status(t, err) { const s = $("#status"); s.textContent = t || ""; s.classList.toggle("err", !!err); }
function setBusy(b) { busy = b; $("#go").disabled = b; $("#stop").disabled = !b; }

function generate(text) {
  text = (text ?? $("#prompt").value);
  if (!text.trim()) return;
  if (busy) { pending = text; send({ type: "stop" }); return; }
  setBusy(true); status("");
  send({ type: "generate", prompt: text, temperature: +$("#temp").value,
         slow: document.querySelector("input[name=speed]:checked").value === "slow",
         max_new: KIOSK ? 220 : 300 });
}

function startOutput(prompt) {
  const out = $("#out"); clear(out);
  out.appendChild(el("span", "p", prompt));
  out.classList.add("streaming");
  traces = []; viewIdx = -1; follow = true;
}

function addToken(m) {
  traces.push(m);
  const idx = traces.length - 1;
  const span = el("span", "t " + confClass(m.trace.chosen_p), m.text);
  span.title = `${m.label} · ${pct(m.trace.chosen_p)}`;
  span.onclick = () => { follow = false; show(idx); };
  const out = $("#out");
  out.appendChild(span);
  out.scrollTop = out.scrollHeight;
  if (follow) show(idx);
}

// ------------------------------------------------------------------ Gehirn
function show(i) {
  const m = traces[i]; if (!m) return;
  viewIdx = i;
  document.querySelectorAll("#out .t.sel").forEach((e) => e.classList.remove("sel"));
  const span = $("#out").children[i + 1]; if (span) span.classList.add("sel");
  const tr = m.trace;

  // aktuelles Zeichen
  $("#now-char").textContent = m.label;
  $("#now-line").textContent = `Gewählt mit ${pct(tr.chosen_p)} Wahrscheinlichkeit` + (tr.top[0].chosen ? " – der Favorit." : ` – Favorit wäre „${tr.top[0].label}“ gewesen.`);
  const ent = tr.entropy / Math.log(256);
  $("#meter-fill").style.width = Math.min(100, ent * 100 * 1.6) + "%";

  // Kandidaten
  const bars = $("#bars"); clear(bars);
  const mx = tr.top[0].p;
  for (const t of tr.top.slice(0, 10)) {
    const row = el("div", "bar" + (t.chosen ? " chosen" : ""));
    row.appendChild(el("span", "lbl", t.label));
    const track = el("span", "track"), fill = el("span", "fill");
    fill.style.display = "block"; fill.style.width = (t.p / mx) * 100 + "%";
    track.appendChild(fill); row.appendChild(track);
    row.appendChild(el("span", "val", pct(t.p)));
    bars.appendChild(row);
  }

  // Aufmerksamkeit über den Kontext
  const layers = selLayer < 0 ? tr.attn : [tr.attn[selLayer]];
  const n = tr.context.length, w = new Array(n).fill(0); let cnt = 0;
  layers.forEach((L) => L.forEach((h) => { h.forEach((v, j) => (w[j] += v)); cnt++; }));
  const wmx = Math.max(...w) || 1;
  const ctx = $("#attn-ctx"); clear(ctx);
  tr.context.forEach((c, j) => {
    const s = el("span", null, c); s.style.backgroundColor = attnColor(w[j] / wmx);
    s.title = (w[j] / cnt * 100).toFixed(1) + " %"; ctx.appendChild(s);
  });
  ctx.appendChild(el("span", "next", "→" + m.label));

  // Köpfe
  const heads = $("#heads");
  const need = tr.attn.length * tr.attn[0].length;
  if (heads.children.length !== need) {
    clear(heads);
    tr.attn.forEach((L, li) => L.forEach((_, hi) => {
      const r = el("div", "head-row"); r.appendChild(el("span", null, `S${li + 1} K${hi + 1}`));
      const c = document.createElement("canvas"); c.id = `h-${li}-${hi}`; r.appendChild(c); heads.appendChild(r);
    }));
  }
  tr.attn.forEach((L, li) => L.forEach((h, hi) => {
    const c = document.getElementById(`h-${li}-${hi}`); c.width = h.length; c.height = 1;
    const g = c.getContext("2d"), hm = Math.max(...h) || 1;
    h.forEach((v, j) => { g.fillStyle = attnColor(v / hm); g.fillRect(j, 0, 1, 1); });
  }));

  // Logit-Lens
  const box = $("#layers"); clear(box);
  tr.lens.forEach((top, i) => {
    const r = el("div", "layer-row");
    r.appendChild(el("span", "muted", i === 0 ? "nur Zeichen" : `Schicht ${i}`));
    for (const t of top) {
      const c = el("span", "c"); const b = el("b", null, t.label);
      c.appendChild(b); c.appendChild(document.createTextNode(pct(t.p))); r.appendChild(c);
    }
    box.appendChild(r);
  });
}

// ------------------------------------------------------------------ Bedienelemente
function buildChips() {
  const box = $("#chips");
  for (const s of SUGGESTIONS) {
    const b = el("button", null, s.replace(/\n/g, " ⏎ ")); b.type = "button";
    b.onclick = () => { stopAttract(); $("#prompt").value = s; generate(s); };
    box.appendChild(b);
  }
}
$("#form").addEventListener("submit", (e) => { e.preventDefault(); stopAttract(); generate(); });
$("#prompt").addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); stopAttract(); generate(); } });
$("#stop").addEventListener("click", () => send({ type: "stop" }));
$("#temp").addEventListener("input", (e) => ($("#o-temp").textContent = e.target.value));

// ------------------------------------------------------------------ Kiosk-Modus
let idleTimer, attractTimer, typing = null, attractIdx = 0;
function scheduleAttract() {
  clearTimeout(attractTimer);
  if (!document.body.classList.contains("idle")) return;
  attractTimer = setTimeout(runAttract, ATTRACT_EVERY_S * 1000);
}
function runAttract() {
  if (!document.body.classList.contains("idle") || busy) return scheduleAttract();
  const s = SUGGESTIONS[attractIdx++ % SUGGESTIONS.length];
  const ta = $("#prompt"); ta.value = ""; let i = 0;
  // Schreibmaschinen-Effekt, dann in Zeitlupe generieren
  typing = setInterval(() => {
    ta.value = s.slice(0, ++i);
    if (i >= s.length) { clearInterval(typing); typing = null; generate(s); }
  }, 90);
}
function stopAttract() {
  clearTimeout(attractTimer);
  if (typing) { clearInterval(typing); typing = null; }
  $("#attract").hidden = true;
}
function resetAll() {
  if (busy) send({ type: "stop" });
  $("#prompt").value = "";
  $("#temp").value = 0.8; $("#o-temp").textContent = "0.8";
  document.querySelector("input[name=speed][value=slow]").checked = true;
  clear($("#out")); $("#out").appendChild(el("span", "muted", "Hier erscheint gleich der Text – Zeichen für Zeichen."));
}
function goIdle() {
  document.body.classList.add("idle");
  resetAll();
  $("#attract").hidden = false;
  scheduleAttract();
}
function activity() {
  if (document.body.classList.contains("idle")) {
    document.body.classList.remove("idle");
    stopAttract();
    if (busy) send({ type: "stop" });
  }
  clearTimeout(idleTimer);
  idleTimer = setTimeout(goIdle, IDLE_RESET_S * 1000);
}

if (KIOSK) {
  document.body.classList.add("kiosk");
  document.querySelector("input[name=speed][value=slow]").checked = true;
  for (const ev of ["pointerdown", "keydown", "touchstart", "wheel"]) addEventListener(ev, activity, { passive: true });
  addEventListener("contextmenu", (e) => e.preventDefault());
  addEventListener("dragstart", (e) => e.preventDefault());
  // Vollbild beim ersten Tippen (Browser erlauben das nur nach einer Bedienung)
  addEventListener("pointerdown", () => {
    if (!document.fullscreenElement && document.documentElement.requestFullscreen) document.documentElement.requestFullscreen().catch(() => {});
  }, { once: true });
  // Links im Kiosk nicht öffnen (keine Ausbrüche aus der Seite)
  addEventListener("click", (e) => { if (e.target.closest("a")) e.preventDefault(); });
  setTimeout(goIdle, 1500);
}

buildChips();
connect();
