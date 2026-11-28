#!/usr/bin/env python3
"""
Builds index.html from rhythmverse_songs.txt.

- Removes duplicates by "artist - song name" (case/accents/spacing-insensitive).
  The txt is sorted newest-first, so the first (newest) line of each song is kept.
- The song lines are embedded straight into the page, so index.html works when
  opened by double-click (browsers block a page from reading a local .txt file,
  which is why the data is baked in on every run instead of fetched).
- The page has ambient effects (snow, rain, falling leaves) over the whole page.
  Switch each one "on"/"off" in the window.AMBIENT block at the top of <body>
  (search for AMBIENT in TEMPLATE below, or in the generated index.html).
  An optional visitor ON/OFF button exists in the code; it is hidden unless
  button: "on" is set there.

Standalone use:  python make_index.py
"""
import re
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent

TEMPLATE = r'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="icon" type="image/png" href="favicon.png">
<title>YARG EasySR</title>
<style>
  :root {
    --bg: #12141a;
    --panel: #1b1e27;
    --panel-hover: #242836;
    --text: #e8eaf0;
    --muted: #8b90a0;
    --accent: #6c8cff;
    --sr: #2fb67c;
    --vip: #e0a93b;
    --border: #2a2e3b;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    background: var(--bg);
    color: var(--text);
    font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
  }
  .wrap { max-width: 860px; margin: 0 auto; padding: 24px 16px 60px; }
  h1 { font-size: 1.5rem; margin: 0 0 16px; }
  .search {
    position: sticky; top: 0; z-index: 5;
    background: var(--bg); padding: 8px 0 12px;
  }
  .search input {
    width: 100%; padding: 12px 14px; font-size: 1rem;
    border: 1px solid var(--border); border-radius: 10px;
    background: var(--panel); color: var(--text); outline: none;
  }
  .search input:focus { border-color: var(--accent); }
  .info { color: var(--muted); font-size: .85rem; margin: 6px 2px 0; }
  .list { margin-top: 8px; display: flex; flex-direction: column; gap: 6px; }
  .row {
    display: flex; align-items: center; gap: 10px;
    background: var(--panel); border: 1px solid var(--border);
    border-radius: 10px; padding: 10px 12px; cursor: pointer;
    transition: background .12s, border-color .12s;
  }
  .row:hover { background: var(--panel-hover); border-color: var(--accent); }
  .name { flex: 1; min-width: 0; overflow-wrap: anywhere; }
  .btns { display: flex; gap: 6px; flex-shrink: 0; }
  .btns button {
    border: 0; border-radius: 6px; padding: 6px 12px;
    font-weight: 600; font-size: .8rem; cursor: pointer; color: #fff;
  }
  .btn-sr { background: var(--sr); }
  .btn-vip { background: var(--vip); color: #1b1300 !important; }
  .btns button:hover { filter: brightness(1.15); }
  .empty { text-align: center; color: var(--muted); padding: 40px 0; }
  .pager { display: flex; flex-wrap: wrap; gap: 6px; justify-content: center; margin-top: 18px; }
  .pager button {
    min-width: 38px; padding: 8px 10px; border-radius: 8px;
    border: 1px solid var(--border); background: var(--panel);
    color: var(--text); cursor: pointer; font-size: .9rem;
  }
  .pager button:hover:not(:disabled) { border-color: var(--accent); }
  .pager button.active { background: var(--accent); border-color: var(--accent); color: #fff; }
  .pager button:disabled { opacity: .4; cursor: default; }
  .pager .dots { align-self: center; color: var(--muted); }
  #toast {
    position: fixed; bottom: 24px; left: 50%;
    transform: translateX(-50%) translateY(20px);
    background: #000c; color: #fff; padding: 10px 16px; border-radius: 8px;
    font-size: .9rem; max-width: 90vw; opacity: 0; pointer-events: none;
    transition: opacity .2s, transform .2s; backdrop-filter: blur(6px);
    overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
    z-index: 20;
  }
  #toast.show { opacity: 1; transform: translateX(-50%) translateY(0); }

  /* ---- snow & leaves ---- */
  #fx {
    position: fixed; inset: 0; width: 100%; height: 100%;
    pointer-events: none; z-index: 4;
  }
  #fxToggle {
    position: fixed; top: 12px; right: 12px; z-index: 10;
    display: flex; align-items: center; gap: 8px;
    padding: 8px 12px; border-radius: 999px;
    border: 1px solid var(--border); background: var(--panel);
    color: var(--text); font-size: .85rem; cursor: pointer;
    transition: border-color .12s, background .12s;
  }
  #fxToggle[hidden] { display: none; }
  #fxToggle:hover { border-color: var(--accent); background: var(--panel-hover); }
  #fxToggle .state {
    font-weight: 700; color: var(--muted);
  }
  #fxToggle[aria-pressed="true"] .state { color: var(--sr); }
</style>
</head>
<body>
<!-- ===================================================================
     AMBIENT EFFECTS - the ONLY place to change them. Use "on" or "off".
     (Same file for every season: winter = snow, autumn = leaves, etc.)
     button: "on" shows a small ON/OFF button for visitors (top-right).
     =================================================================== -->
<script>
window.AMBIENT = {
  snow:   "on",
  rain:   "off",
  leaves: "off",
  button: "off"
};
</script>
<canvas id="fx" aria-hidden="true"></canvas>
<!-- Visitor toggle button: kept in the code, hidden unless button: "on" above -->
<button id="fxToggle" type="button" aria-pressed="true" hidden title="Toggle ambient effects">
  <span>❄🍂 Snow &amp; leaves</span><span class="state">ON</span>
</button>
<div class="wrap">
  <img src="yarg_easysr.png" alt="YARG EasySR Logo" width="120">
  <br>
  <a>&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;Created by HalfRawProductions</a>
  <br><br>
  <style>
  .steps-list {
    padding-left: 20px;
    margin: 0;
  }

  .steps-list li {
    font-size: 1.1em;
    font-weight: bold;
    margin-bottom: 8px; /* Controls the exact space between steps */
  }

  .step-with-icon {
    display: flex;
    align-items: center; /* Vertically centers the icon with the text */
    gap: 8px; /* Space between text and icon */
  }

  .step-with-icon img {
    width: 24px; /* Keeps the icon neat and proportional */
    height: auto;
    display: block;
  }
</style>

<ol class="steps-list">
  <li>Search for a song.</li>
  <li>Click SR or VIP.</li>
  <li>
    <div class="step-with-icon">
      <span>Paste it into the twich chat.</span>
      <a href="https://www.twitch.tv/halfrawproductions" target="_blank">
        <img src="twitch-icon.png" alt="Twitch Chat">
      </a>
    </div>
  </li>
</ol>
  <div class="search">
    <input id="q" type="search" placeholder="Search by artist, song, or both (e.g. &quot;aerosmith elevator&quot;)..." autocomplete="off" autofocus>
    <div class="info" id="info"></div>
  </div>
  <div class="list" id="list"></div>
  <div class="pager" id="pager"></div>
</div>
<div id="toast"></div>

<!-- Generated from rhythmverse_songs.txt by the scraper. Do not edit by hand. -->
<script type="text/plain" id="data">
__SONG_DATA__
</script>

<script>
(function () {
  const PAGE_SIZE = 25;

  // ---------- Parse data ----------
  function norm(s) {
    return s
      .normalize("NFD").replace(/[\u0300-\u036f]/g, "")
      .toLowerCase()
      .replace(/['’`]/g, "")
      .replace(/[^a-z0-9]+/g, " ")
      .trim();
  }

  const seen = new Set();
  const songs = [];
  document.getElementById("data").textContent.split(/\r?\n/).forEach(line => {
    const raw = line.trim();
    if (!raw || seen.has(raw)) return;
    seen.add(raw);
    const parts = raw.split(";").map(p => p.trim());
    const artist = parts[0] || "";
    const title = parts[1] || "";
    if (!artist && !title) return;
    songs.push({
      raw,
      display: artist + " - " + title,
      nArtist: norm(artist),
      nTitle: norm(title),
      nBoth: norm(artist + " " + title)
    });
  });

  // ---------- Search ----------
  function search(query) {
    const q = norm(query);
    if (!q) return songs;
    const tokens = q.split(" ");
    const scored = [];
    for (const s of songs) {
      if (!tokens.every(t => s.nBoth.includes(t))) continue;
      let score = 0;
      if (s.nBoth.includes(q)) score += 50;
      if (s.nBoth.startsWith(q)) score += 30;
      if (s.nTitle === q || s.nArtist === q) score += 40;
      if (s.nTitle.includes(q)) score += 15;
      if (s.nArtist.includes(q)) score += 15;
      tokens.forEach(t => {
        if (s.nBoth.split(" ").includes(t)) score += 3;
        if (s.nTitle.startsWith(t) || s.nArtist.startsWith(t)) score += 2;
      });
      scored.push({ s, score });
    }
    scored.sort((a, b) => b.score - a.score);
    return scored.map(x => x.s);
  }

  // ---------- Clipboard ----------
  const toast = document.getElementById("toast");
  let toastTimer;
  function showToast(msg) {
    toast.textContent = msg;
    toast.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toast.classList.remove("show"), 1600);
  }
  function copy(text) {
    const done = () => showToast("Copied: " + text);
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(done).catch(() => fallback(text, done));
    } else {
      fallback(text, done);
    }
  }
  function fallback(text, cb) {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    try { document.execCommand("copy"); cb(); } catch (e) { showToast("Copy failed"); }
    document.body.removeChild(ta);
  }

  // ---------- Render ----------
  const listEl = document.getElementById("list");
  const pagerEl = document.getElementById("pager");
  const infoEl = document.getElementById("info");
  const input = document.getElementById("q");
  let results = songs;
  let page = 1;

  function render() {
    const totalPages = Math.max(1, Math.ceil(results.length / PAGE_SIZE));
    if (page > totalPages) page = totalPages;
    const start = (page - 1) * PAGE_SIZE;
    const slice = results.slice(start, start + PAGE_SIZE);

    infoEl.textContent = results.length
      ? `${results.length} song${results.length === 1 ? "" : "s"} · page ${page} of ${totalPages} · click a row to copy the full line`
      : "";

    listEl.textContent = "";
    if (!slice.length) {
      const e = document.createElement("div");
      e.className = "empty";
      e.textContent = "No songs found.";
      listEl.appendChild(e);
    }
    slice.forEach(s => {
      const row = document.createElement("div");
      row.className = "row";
      row.title = "Click to copy the full line";
      row.addEventListener("click", () => copy(s.raw));

      const name = document.createElement("div");
      name.className = "name";
      name.textContent = s.display;

      const btns = document.createElement("div");
      btns.className = "btns";
      btns.append(
        makeBtn("SR", "btn-sr", "!sr " + s.display),
        makeBtn("VIP", "btn-vip", "!vip " + s.display)
      );

      row.append(name, btns);
      listEl.appendChild(row);
    });

    renderPager(totalPages);
  }

  function makeBtn(label, cls, text) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = cls;
    b.textContent = label;
    b.addEventListener("click", e => { e.stopPropagation(); copy(text); });
    return b;
  }

  function renderPager(total) {
    pagerEl.textContent = "";
    if (total <= 1) return;
    const add = (label, p, opts = {}) => {
      const b = document.createElement("button");
      b.textContent = label;
      b.disabled = !!opts.disabled;
      if (opts.active) b.classList.add("active");
      b.addEventListener("click", () => { page = p; render(); window.scrollTo({ top: 0, behavior: "smooth" }); });
      pagerEl.appendChild(b);
    };
    const dots = () => {
      const d = document.createElement("span");
      d.className = "dots"; d.textContent = "…";
      pagerEl.appendChild(d);
    };
    add("‹", page - 1, { disabled: page === 1 });
    const pages = new Set([1, total, page - 1, page, page + 1]);
    let last = 0;
    [...pages].filter(p => p >= 1 && p <= total).sort((a, b) => a - b).forEach(p => {
      if (p - last > 1) dots();
      add(String(p), p, { active: p === page });
      last = p;
    });
    add("›", page + 1, { disabled: page === total });
  }

  let debounce;
  input.addEventListener("input", () => {
    clearTimeout(debounce);
    debounce = setTimeout(() => {
      results = search(input.value);
      page = 1;
      render();
    }, 80);
  });

  render();

  // ---------- Snow & leaves ----------
  (function () {
    const canvas = document.getElementById("fx");
    const ctx = canvas.getContext("2d");
    const btn = document.getElementById("fxToggle");
    const stateEl = btn.querySelector(".state");
    const KEY = "yargEasySR_fx";
    const LEAF_COLORS = ["#d9622b", "#e0a93b", "#b8412e", "#c98a2b", "#8f5a2a", "#a3b23c"];

    const cfg = window.AMBIENT || {};
    const on = v => String(v).toLowerCase() === "on";
    const useSnow = on(cfg.snow), useRain = on(cfg.rain), useLeaves = on(cfg.leaves);
    const showButton = on(cfg.button);
    if (showButton) btn.hidden = false;

    let enabled = useSnow || useRain || useLeaves;
    // The visitor's saved choice only applies when the button is visible.
    if (showButton && enabled) {
      try {
        const saved = localStorage.getItem(KEY);
        if (saved === "0") enabled = false;
        else if (saved === "1") enabled = true;
      } catch (e) {}
    }

    let w = 0, h = 0, dpr = 1;
    let parts = [];
    let raf = 0;
    let last = 0;

    function rand(a, b) { return a + Math.random() * (b - a); }

    function makeFlake(initial) {
      return {
        type: "snow",
        x: rand(0, w),
        y: initial ? rand(0, h) : rand(-20, -4),
        r: rand(1.2, 3.6),
        vy: rand(25, 60),
        sway: rand(10, 28),
        phase: rand(0, Math.PI * 2),
        freq: rand(0.5, 1.4),
        alpha: rand(0.5, 0.95)
      };
    }
    function makeLeaf(initial) {
      return {
        type: "leaf",
        x: rand(0, w),
        y: initial ? rand(0, h) : rand(-30, -8),
        s: rand(6, 11),
        vy: rand(35, 75),
        sway: rand(30, 70),
        phase: rand(0, Math.PI * 2),
        freq: rand(0.4, 1.0),
        rot: rand(0, Math.PI * 2),
        vrot: rand(-1.8, 1.8),
        color: LEAF_COLORS[(Math.random() * LEAF_COLORS.length) | 0],
        alpha: rand(0.75, 0.95)
      };
    }

    function makeDrop(initial) {
      return {
        type: "rain",
        x: rand(0, w + 150),
        y: initial ? rand(0, h) : rand(-60, -10),
        vy: rand(550, 850),
        vx: -rand(70, 110),
        sway: 0,
        phase: 0,
        freq: 0,
        alpha: rand(0.25, 0.55)
      };
    }

    function populate() {
      const area = w * h;
      const snowN = useSnow ? Math.min(220, Math.max(40, Math.round(area / 9000))) : 0;
      const leafN = useLeaves ? Math.min(40, Math.max(8, Math.round(area / 45000))) : 0;
      const rainN = useRain ? Math.min(400, Math.max(80, Math.round(area / 5000))) : 0;
      parts = [];
      for (let i = 0; i < snowN; i++) parts.push(makeFlake(true));
      for (let i = 0; i < leafN; i++) parts.push(makeLeaf(true));
      for (let i = 0; i < rainN; i++) parts.push(makeDrop(true));
    }

    function resize() {
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      w = window.innerWidth;
      h = window.innerHeight;
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      if (enabled) populate();
    }

    function drawLeaf(p) {
      const s = p.s;
      ctx.save();
      ctx.translate(p.x, p.y);
      ctx.rotate(p.rot);
      // fake 3D flutter by squashing one axis
      ctx.scale(Math.max(0.25, Math.abs(Math.cos(p.rot * 0.7))), 1);
      ctx.globalAlpha = p.alpha;
      ctx.fillStyle = p.color;
      ctx.beginPath();
      ctx.moveTo(0, -s);
      ctx.quadraticCurveTo(s * 0.9, -s * 0.25, 0, s);
      ctx.quadraticCurveTo(-s * 0.9, -s * 0.25, 0, -s);
      ctx.fill();
      ctx.strokeStyle = "rgba(0,0,0,.28)";
      ctx.lineWidth = 0.8;
      ctx.beginPath();
      ctx.moveTo(0, -s);
      ctx.lineTo(0, s * 1.25);
      ctx.stroke();
      ctx.restore();
    }

    function frame(t) {
      if (!enabled) return;
      const dt = Math.min((t - last) / 1000 || 0.016, 0.05);
      last = t;
      ctx.clearRect(0, 0, w, h);
      for (let i = 0; i < parts.length; i++) {
        const p = parts[i];
        p.phase += p.freq * dt;
        p.y += p.vy * dt;
        p.x += Math.sin(p.phase) * p.sway * dt + (p.vx || 0) * dt;
        if (p.type === "leaf") p.rot += p.vrot * dt;
        if (p.y > h + 20 || p.x < -40 || p.x > w + 40) {
          parts[i] = p.type === "snow" ? makeFlake(false)
                   : p.type === "rain" ? makeDrop(false)
                   : makeLeaf(false);
          continue;
        }
        if (p.type === "rain") {
          ctx.globalAlpha = p.alpha;
          ctx.strokeStyle = "#a9c8ff";
          ctx.lineWidth = 1;
          ctx.beginPath();
          ctx.moveTo(p.x, p.y);
          ctx.lineTo(p.x - p.vx * 0.025, p.y - p.vy * 0.025);
          ctx.stroke();
        } else if (p.type === "snow") {
          ctx.globalAlpha = p.alpha;
          ctx.fillStyle = "#fff";
          ctx.beginPath();
          ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
          ctx.fill();
        } else {
          drawLeaf(p);
        }
      }
      ctx.globalAlpha = 1;
      raf = requestAnimationFrame(frame);
    }

    function apply() {
      btn.setAttribute("aria-pressed", enabled ? "true" : "false");
      stateEl.textContent = enabled ? "ON" : "OFF";
      cancelAnimationFrame(raf);
      if (enabled) {
        populate();
        last = performance.now();
        raf = requestAnimationFrame(frame);
      } else {
        ctx.clearRect(0, 0, w, h);
        parts = [];
      }
    }

    btn.addEventListener("click", () => {
      enabled = !enabled;
      try { localStorage.setItem(KEY, enabled ? "1" : "0"); } catch (e) {}
      apply();
    });

    let rt;
    window.addEventListener("resize", () => {
      clearTimeout(rt);
      rt = setTimeout(resize, 150);
    });

    resize();
    apply();
  })();
})();
</script>
</body>
</html>
'''


def _key(artist, title):
    def n(s):
        s = unicodedata.normalize("NFKD", s)
        s = "".join(c for c in s if not unicodedata.combining(c))
        return re.sub(r"\s+", " ", s).strip().casefold()
    return n(artist), n(title)


def build_index(txt_path=None, html_path=None):
    """Dedupe by artist+title and write index.html. Returns (kept, total_lines)."""
    txt_path = Path(txt_path or HERE / "rhythmverse_songs.txt")
    html_path = Path(html_path or HERE / "index.html")
    seen, kept, total = set(), [], 0
    with open(txt_path, encoding="utf-8") as f:
        for ln in f:
            ln = ln.strip()
            if not ln:
                continue
            total += 1
            parts = [p.strip() for p in ln.split(";")]
            artist = parts[0] if parts else ""
            title = parts[1] if len(parts) > 1 else ""
            k = _key(artist, title)
            if k in seen:
                continue
            seen.add(k)
            kept.append(ln)
    data = "\n".join(kept).replace("</script", "<\\/script")
    html = TEMPLATE.replace("__SONG_DATA__", data)
    tmp = html_path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(html)
    tmp.replace(html_path)
    return len(kept), total


if __name__ == "__main__":
    kept, total = build_index()
    print(f"index.html: {kept} unique songs (from {total} lines)")
