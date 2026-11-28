#!/usr/bin/env python3
"""
RhythmVerse scraper -> text file, one line per song file:

  artist; song name; game; charter; drums; piano; playable; date; descr;

- Uses RhythmVerse's own JSON endpoint (the same one the website calls), so no
  browser / Playwright is needed. Pure standard library, zero installs.
- Resumable: Ctrl+C anytime, run again and it continues where it stopped.
- Incremental: after the first full scan, re-runs only read the newest pages and
  stop at the first page that has nothing new (usually 1 request, a few seconds).
- Dedupe: state lives in a tiny SQLite file (file_id + update stamp). A song file
  is written again only if it's new OR its update date changed (a revision).

Usage:
  python rv_scrapper.py              # scan / resume / update
  python rv_scrapper.py --debug      # print first raw record (to check field names)
  python rv_scrapper.py --records 100 --delay 0.2
  python rv_scrapper.py --full       # ignore saved state and rescan everything
"""
import argparse
import json
import os
import sqlite3
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from make_index import build_index

API_URL = "https://rhythmverse.co/api/all/songfiles/list"
HERE = Path(__file__).resolve().parent
DB_PATH = HERE / "rhythmverse_state.db"
OUT_PATH = HERE / "rhythmverse_songs.txt"
HTML_PATH = HERE / "index.html"
UA = "Mozilla/5.0 (personal-catalog-script)"

GAME_NAMES = {
    "ch": "CloneHero", "clonehero": "CloneHero", "clone hero": "CloneHero",
    "yarg": "YARG", "rb3": "RB3", "rb2": "RB2", "rb1": "RB1",
    "gh": "GH", "ps": "PhaseShift", "phaseshift": "PhaseShift",
}

SPECIAL_FOLD = {
    "ß": "ss", "ẞ": "SS",
    "æ": "ae", "Æ": "AE",
    "œ": "oe", "Œ": "OE",
    "ø": "o",  "Ø": "O",
    "đ": "d",  "Đ": "D",
    "ł": "l",  "Ł": "L",
    "ð": "d",  "Ð": "D",
    "þ": "th", "Þ": "TH",
}


def strip_accents(text):
    """Translate accented characters like 'ó' -> 'o', 'ñ' -> 'n', etc."""
    s = str(text)
    for k, v in SPECIAL_FOLD.items():
        s = s.replace(k, v)
    s = unicodedata.normalize("NFKD", s)
    return "".join(ch for ch in s if not unicodedata.combining(ch))


# ----------------------------------------------------------------- network
# The default API order is NOT newest-first; ask for it explicitly.
SORT = {"sort[0][sort_by]": "release_date", "sort[0][sort_order]": "DESC"}


def fetch_page(page, records, retries=6, route="all", extra=None):
    params = {"records": records, "page": page, "data_type": "full"}
    params.update(extra or {})
    body = urllib.parse.urlencode(params).encode()
    req = urllib.request.Request(
        f"https://rhythmverse.co/api/{route}/songfiles/list", data=body,
        headers={"User-Agent": UA, "Accept": "application/json"},
    )
    last = None
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.load(r)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            last = e
            time.sleep(min(2 ** attempt, 30))
    raise RuntimeError(f"page {page} failed after {retries} tries: {last}")


# ----------------------------------------------------------------- parsing
def first(d, *keys):
    for k in keys:
        v = d.get(k)
        if v not in (None, ""):
            return v
    return None


def flatten(song):
    """Merge top-level scalars + 'data' + 'file' blocks into one dict."""
    flat = {k: v for k, v in song.items() if not isinstance(v, dict)}
    for part in ("data", "file"):
        if isinstance(song.get(part), dict):
            flat.update(song[part])
    return flat


def name_of(v):
    if isinstance(v, dict):
        return first(v, "name", "shortname", "username", "title") or ""
    return v or ""


def fmt_date(v):
    if v in (None, ""):
        return ""
    s = str(v).strip()
    try:
        if s.replace(".", "", 1).isdigit():
            n = float(s)
            if n > 1e11:  # milliseconds
                n /= 1000
            return datetime.fromtimestamp(n, timezone.utc).strftime("%Y-%m-%d")
    except (ValueError, OverflowError, OSError):
        pass
    return s[:10]


def has_instrument(s, word):
    """True if any 'real/pro' difficulty field for the instrument is > 0."""
    for k, v in s.items():
        kl = k.lower()
        if word in kl and ("real" in kl or "pro" in kl):
            try:
                if float(v) > 0:
                    return 1
            except (TypeError, ValueError):
                pass
    return 0


def clean(x):
    s = strip_accents(x)
    return s.replace(";", ",").replace("\n", " ").replace("\r", " ").strip()


def parse(song):
    s = flatten(song)
    file_id = first(s, "file_id", "id", "song_id")
    raw_date = first(s, "record_updated", "update_date", "release_date",
                     "upload_date", "record_created", "date")
    game_raw = name_of(first(s, "gameformat", "game_format", "game", "gamesource"))
    game = GAME_NAMES.get(str(game_raw).lower(), game_raw)
    charter = name_of(first(s, "author", "author_name", "charter", "uploader"))
    artist = name_of(first(s, "artist", "artist_name"))
    title = name_of(first(s, "title", "song_name", "name"))
    drums = has_instrument(s, "drums")
    keys = has_instrument(s, "keys")
    date = fmt_date(raw_date)
    line = "; ".join(
        clean(x) for x in (artist, title, game, charter, drums, keys, 1, date, "")
    ) + ";"
    return (str(file_id) if file_id is not None else None), str(raw_date or ""), line, date


# ------------------------------------------------------------------- state
def open_db(full):
    con = sqlite3.connect(DB_PATH)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA synchronous=NORMAL")
    con.execute("CREATE TABLE IF NOT EXISTS songs(file_id TEXT PRIMARY KEY, stamp TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS lines("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT, line TEXT)")
    con.execute("CREATE INDEX IF NOT EXISTS idx_lines_date ON lines(date)")
    if full:
        con.execute("DELETE FROM songs")
        con.execute("DELETE FROM lines")
        con.execute("DELETE FROM meta")
        con.commit()
    return con


def import_legacy(con):
    """One-time: pull lines written by the older (unsorted) version into the DB."""
    if meta_get(con, "legacy_imported") == "1":
        return False
    imported = False
    if OUT_PATH.exists() and con.execute("SELECT COUNT(*) FROM lines").fetchone()[0] == 0:
        rows = []
        with open(OUT_PATH, encoding="utf-8") as f:
            for ln in f:
                ln = strip_accents(ln).rstrip("\n")
                if not ln:
                    continue
                parts = ln.split("; ")
                date = parts[7] if len(parts) > 7 else ""
                rows.append((date, ln))
        if rows:
            con.executemany("INSERT INTO lines(date, line) VALUES(?,?)", rows)
            imported = True
    meta_set(con, "legacy_imported", 1)
    con.commit()
    return imported


def write_sorted(con):
    """Rewrite the output newest-date-first, in one sequential pass (atomic swap)."""
    tmp = OUT_PATH.with_suffix(".tmp")
    cur = con.execute("SELECT line FROM lines ORDER BY date DESC, id DESC")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        while True:
            chunk = cur.fetchmany(5000)
            if not chunk:
                break
            f.write("\n".join(strip_accents(r[0]) for r in chunk) + "\n")
    os.replace(tmp, OUT_PATH)


def meta_get(con, k, default=None):
    r = con.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
    return r[0] if r else default


def meta_set(con, k, v):
    con.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (k, str(v)))


# ---------------------------------------------------------------- progress
class Progress:
    def __init__(self):
        self.t0 = time.time()
        self.pages = 0

    def show(self, label, page, total_pages, new):
        self.pages += 1
        rate = self.pages / max(time.time() - self.t0, 0.001)
        if total_pages:
            frac = min(page / total_pages, 1)
            bar = "#" * int(frac * 25) + "-" * (25 - int(frac * 25))
            txt = f"\r{label} [{bar}] {page}/{total_pages} pages | new {new} | {rate:.1f} p/s "
        else:
            txt = f"\r{label} page {page} | new {new} | {rate:.1f} p/s "
        sys.stderr.write(txt)
        sys.stderr.flush()


# -------------------------------------------------------------------- scan
def run_phase(con, args, start_page, incremental, label, prog, counters, records):
    """Returns True if the end of the catalog was reached."""
    page = start_page
    while True:
        resp = fetch_page(page, records, extra=SORT)
        data = resp.get("data") or {}
        songs = data.get("songs") or []
        recs = data.get("records") or {}
        total = recs.get("total_filtered") or recs.get("total_available") or 0
        total_pages = -(-int(total) // records) if total else 0
        if total_pages:
            counters["total_pages"] = total_pages
        known_pages = counters.get("total_pages", 0)

        # The API silently clamps deep pages (asking page 900 returns page 250 again).
        try:
            got_page = int((data.get("pagination") or {}).get("page", page))
        except (TypeError, ValueError):
            got_page = page
        if got_page != page:
            counters["capped"] = got_page
            return False

        if not songs:
            # An empty page is the end ONLY if we are past the known last page.
            # Otherwise the API is refusing/capping deep pages -> stop loudly,
            # keep progress, and never mark the scan as finished.
            if known_pages and page <= known_pages:
                raise SystemExit(
                    f"\nStopped: API returned no songs for page {page}, but it reports "
                    f"{known_pages} pages total. Looks like a page cap or error "
                    f"(status={resp.get('status')!r}, message={resp.get('error') or resp.get('message')!r}).\n"
                    f"Run:  python rv_scrapper.py --diag   and send me the output.")
            return True

        lines, rows, changed = [], [], 0
        ids = []
        parsed = []
        for song in songs:
            fid, stamp, line, date = parse(song)
            if fid is None:
                continue
            parsed.append((fid, stamp, line, date))
            ids.append(fid)
        known = {}
        if ids:
            q = ",".join("?" * len(ids))
            known = dict(con.execute(
                f"SELECT file_id, stamp FROM songs WHERE file_id IN ({q})", ids))
        for fid, stamp, line, date in parsed:
            if known.get(fid) != stamp:
                changed += 1
                lines.append((date, line))
                rows.append((fid, stamp))

        if lines:
            con.executemany("INSERT INTO lines(date, line) VALUES(?,?)", lines)
            con.executemany("INSERT OR REPLACE INTO songs VALUES(?,?)", rows)
        counters["new"] += changed
        if not incremental:
            meta_set(con, "page", page)
        con.commit()
        prog.show(label, page, total_pages, counters["new"])

        if incremental and changed == 0:
            return False  # nothing new on this page -> we are caught up
        if total_pages and page >= total_pages:
            return True
        page += 1
        time.sleep(args.delay)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--records", type=int, default=1000,
                    help="songs per request (default 1000; the API caps pages at 250, "
                         "so records x 250 must exceed the catalog size)")
    ap.add_argument("--delay", type=float, default=0.3, help="pause between requests (s)")
    ap.add_argument("--full", action="store_true", help="forget saved state, rescan all")
    ap.add_argument("--debug", action="store_true", help="print first raw record and exit")
    ap.add_argument("--diag", action="store_true",
                    help="probe page counts / deep pages and exit (a handful of requests)")
    ap.add_argument("--probe", action="store_true",
                    help="test records sizes, game routes, sort and filter params (~35 requests)")
    ap.add_argument("--reopen", action="store_true",
                    help="clear the 'finished' flag so the scan continues from the saved page")
    args = ap.parse_args()

    if args.probe:
        def total_of(r):
            d = r.get("data") or {}
            return (d.get("records") or {}).get("total_filtered"), len(d.get("songs") or [])

        def first_of(r):
            sg = ((r.get("data") or {}).get("songs") or [None])[0]
            if not sg:
                return None
            fid, _, _, date = parse(sg)
            return f"{fid}@{date}"

        def go(label, **kw):
            try:
                r = fetch_page(kw.pop("page", 1), kw.pop("records", 25), retries=2, **kw)
                t, n = total_of(r)
                print(f"{label:55s} total={t} returned={n} first={first_of(r)} "
                      f"status={r.get('status')!r}")
            except Exception as e:  # noqa: BLE001
                print(f"{label:55s} ERROR {str(e)[:80]}")
            time.sleep(args.delay)

        print("== records per page ==")
        for n in (50, 100, 250, 500, 1000):
            go(f"records={n}", records=n)
        print("== game routes ==")
        for g in ("all", "ch", "clonehero", "cloneHero", "yarg", "rb3", "rb4", "gh", "ps"):
            go(f"route={g}", route=g)
        print("== sorting (compare 'first=' with default) ==")
        go("default")
        for col in ("release_date", "record_updated", "record_created", "artist", "title", "downloads"):
            for o in ("ASC", "DESC"):
                go(f"sort {col} {o}", extra={"sort[0][sort_by]": col, "sort[0][sort_order]": o})
        print("== filters (total should drop below 143934 if it works) ==")
        for k, v in (("text", "metallica"), ("search", "metallica"), ("query", "metallica"),
                     ("artist", "Metallica"), ("title", "One"), ("author", "ChewyMushroom"),
                     ("gameformat", "ch"), ("gameformat", "yarg"), ("game", "ch"),
                     ("instrument[]", "drums"), ("diff_drums_real", "1"),
                     ("year", "2020"), ("date_from", "2026-11-01"), ("release_date_from", "2026-11-01")):
            go(f"{k}={v}", extra={k: v})
        return

    if args.diag:
        for pg in (1, 2, 100, 250, 251, 252, 500, 2000):
            try:
                r = fetch_page(pg, args.records)
            except Exception as e:  # noqa: BLE001
                print(f"page {pg}: ERROR {e}")
                continue
            d = r.get("data") or {}
            print(f"page {pg}: status={r.get('status')!r} returned={len(d.get('songs') or [])} "
                  f"records={d.get('records')} pagination={d.get('pagination')} "
                  f"error={r.get('error') or r.get('message')!r}")
            time.sleep(args.delay)
        return

    if args.debug:
        r = fetch_page(1, 2)
        print(json.dumps(r, indent=2)[:6000])
        return

    con = open_db(args.full)
    if args.reopen:
        meta_set(con, "done", 0)
        # an earlier buggy run may have saved a page beyond the API cap
        meta_set(con, "page", min(int(meta_get(con, "page", 1)), 250))
        con.commit()
    if args.full and OUT_PATH.exists():
        # keep the old output as a backup and don't re-import it as "legacy" lines
        os.replace(OUT_PATH, OUT_PATH.with_suffix(".bak.txt"))
        meta_set(con, "legacy_imported", 1)
        con.commit()
    done = meta_get(con, "done") == "1"
    resume = int(meta_get(con, "page", 1))
    # a saved resume page only makes sense for the page size it was saved with
    saved_size = meta_get(con, "records_size")
    if saved_size and saved_size != str(args.records) and not done:
        resume = 1
        meta_set(con, "page", 1)
    meta_set(con, "records_size", args.records)
    con.commit()
    prog = Progress()
    counters = {"new": 0}

    dirty = import_legacy(con) or not OUT_PATH.exists()
    stopped = False
    try:
        # 1) catch up on newest uploads (stops at first page with nothing new)
        if done or resume > 1:
            run_phase(con, args, 1, True, "Updating... ", prog, counters,
                      min(args.records, 100))
        # 2) continue the initial full scan where it stopped
        if not done:
            reached_end = run_phase(con, args, max(1, resume - 1), False,
                                    "backfill", prog, counters, args.records)
            if reached_end:
                meta_set(con, "done", 1)
                con.commit()
    except KeyboardInterrupt:
        stopped = True
        con.commit()
        sys.stderr.write("\nStopped, saving sorted output...\n")

    # Sorted rewrite only when something changed (a no-news re-scan touches no disk).
    try:
        if dirty or counters["new"] > 0:
            write_sorted(con)
    except KeyboardInterrupt:
        sys.stderr.write("\nInterrupted while writing; data is safe, run again.\n")
    finally:
        con.close()

    if stopped:
        sys.stderr.write("Progress saved, run again to continue.\n")
    if counters.get("capped"):
        sys.stderr.write(
            f"\nAPI page cap hit (deepest reachable page: {counters['capped']}). "
            "Only the newest ~{} files are reachable this way; run --probe to find "
            "a way to split the catalog.\n".format(counters["capped"] * args.records))
    sys.stderr.write(f"\nDone. {counters['new']} new/updated lines.\n")

    # Rebuild the searchable page (deduped by artist - song name) when data changed
    # or when index.html does not exist yet.
    if OUT_PATH.exists() and (dirty or counters["new"] > 0 or not HTML_PATH.exists()):
        kept, total = build_index(OUT_PATH, HTML_PATH)
        sys.stderr.write(f"index.html: {kept} unique songs (from {total} lines) -> {HTML_PATH}\n")


if __name__ == "__main__":
    main()