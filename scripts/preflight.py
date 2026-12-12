"""HNN pre-flight check. Run 10 minutes before going on stage:

  .venv/Scripts/python.exe scripts/preflight.py            (add --no-color for plain text)

Prints a green/red table with the fix under every red row. Exit code 0 = no reds, 1 = at least one red.
Read only: GET requests, a read-only SQLite connection, `docker info`. Never reads .env: key presence comes
from `python -m backend.config`, which prints names with set/MISSING only. Stdlib only, under 20 seconds,
and every check is wrapped so a dead service is reported, never a crash.
"""
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
API = "http://localhost:8000"
WEB = "http://localhost:3000"
TDB_UI = "http://localhost:8080"
TDB_BRIDGE = "http://127.0.0.1:6667"
PY = ROOT / ".venv" / "Scripts" / "python.exe"
if not PY.exists():
    PY = ROOT / ".venv" / "bin" / "python"
PYCMD = ".venv/Scripts/python.exe"

OK, WARN, FAIL = "OK", "WARN", "FAIL"
START_ALL = "bash scripts/start-all.sh"

REQUIRED_KEYS = {
    "ANTHROPIC_API_KEY": "Reporter and Editor run rule-based without it",
    "FAL_KEY": "no fal narration or visuals, broadcast uses browser speech",
    "POLYAI_AGENT_ID": "PolyAI agent id missing",
}
OPTIONAL_KEYS = {
    # PolyAI runs through the ADK (poly chat) on the browser page: no outbound plan, no number, no conversations key
    "POLYAI_AUTH_TOKEN": "no outbound phone call (expected: PolyAI runs via the ADK on the browser page)",
    "DEMO_PHONE_NUMBER": "not needed while PolyAI runs on the browser page",
    "FIRECRAWL_API_KEY": "Firecrawl research is skipped",
    "EVENT_URL": "Firecrawl research is skipped",
}
ASSETS = [
    ("assets/intro.mp4", f"{PYCMD} -m scripts.prerender intro"),
    ("assets/theme.mp3", f"{PYCMD} -m scripts.prerender theme"),
    ("assets/anchor.jpg", f"needs FAL_KEY, then: {PYCMD} -m scripts.prerender images"),
    ("assets/studio_bg.jpg", f"needs FAL_KEY, then: {PYCMD} -m scripts.prerender images"),
    ("assets/fallback/fallback_1.json", f"{PYCMD} -m scripts.prerender fallback"),
    ("assets/fallback/fallback_2.json", f"{PYCMD} -m scripts.prerender fallback"),
    ("assets/fallback/bulletin.mp4", f"needs FAL_KEY, then: {PYCMD} -m scripts.prerender fallback --force"),
]

_local = urllib.request.build_opener(urllib.request.ProxyHandler({}))
_remote = urllib.request.build_opener()


def http(url: str, timeout: float = 4.0, local: bool = True):
    """GET. Returns (status or None, body text, error text). Never raises."""
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 hnn-preflight"})
    try:
        with (_local if local else _remote).open(req, timeout=timeout) as r:
            return r.status, r.read(200_000).decode("utf-8", "replace"), ""
    except urllib.error.HTTPError as e:
        try:
            body = e.read(20_000).decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            body = ""
        return e.code, body, ""
    except Exception as e:  # noqa: BLE001
        return None, "", (str(getattr(e, "reason", "") or e) or type(e).__name__)[:70]


def as_json(body: str):
    try:
        return json.loads(body)
    except Exception:  # noqa: BLE001
        return None


def row(name, status, detail="", fix=""):
    return {"name": name, "status": status, "detail": detail, "fix": fix}


# ---------------------------------------------------------------- checks
def check_keys():
    try:
        p = subprocess.run([str(PY), "-m", "backend.config"], cwd=str(ROOT), capture_output=True, text=True,
                           timeout=15)
    except Exception as e:  # noqa: BLE001
        return [row("keys", FAIL, f"could not run backend.config: {str(e)[:60]}",
                    "check the venv: .venv/Scripts/python.exe -m backend.config")]
    seen = {}
    for line in p.stdout.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1] in ("set", "MISSING"):
            seen[parts[0]] = parts[1] == "set"
    if not seen:
        return [row("keys", FAIL, "backend.config printed nothing usable",
                    "run .venv/Scripts/python.exe -m backend.config and read the error")]
    out = []
    for k, why in REQUIRED_KEYS.items():
        if seen.get(k):
            out.append(row(k, OK, "set"))
        else:
            out.append(row(k, FAIL, f"MISSING: {why}",
                           f"founder adds {k} to .env, then {START_ALL} (the backend reads .env at start)"))
    for k, why in OPTIONAL_KEYS.items():
        out.append(row(k, OK, "set") if seen.get(k) else
                   row(k, WARN, f"MISSING: {why}", f"optional (extra sponsor, 5%): add {k} to .env and restart"))
    return out


def check_backend(shared):
    out = []
    st, body, err = http(f"{API}/api/health")
    if st != 200:
        shared["backend_up"] = False
        return [row("backend :8000 health", FAIL, err or f"HTTP {st}", f"{START_ALL}   (log: scripts/.backend.log)")]
    shared["backend_up"] = True
    out.append(row("backend :8000 health", OK, "200"))
    restart = f"restart the backend: {START_ALL}, the log must show '[app] mounted ...' for all three routers"

    st, body, err = http(f"{API}/api/broadcast/queue")
    q = as_json(body)
    if st == 200 and isinstance(q, list):
        out.append(row("router core (/api/broadcast/queue)", OK, f"200, {len(q)} segment(s) on air"))
        if q:
            out.append(row("broadcast has a segment to open on", OK, f"{len(q)} ON_AIR"))
        else:
            out.append(row("broadcast has a segment to open on", FAIL, "queue is empty, /broadcast opens on nothing",
                           "bash scripts/seed-demo.sh   (adds the seeded ON_AIR story, keeps existing tips)"))
    else:
        out.append(row("router core (/api/broadcast/queue)", FAIL, err or f"HTTP {st}", restart))

    for name, path, want in (("router breaking (/api/breaking/x)", "/api/breaking/x", "no such breaking run"),
                             ("router interviewer (/api/interviews/x)", "/api/interviews/x", "no such interview")):
        st, body, err = http(f"{API}{path}")
        detail = (as_json(body) or {}).get("detail") if isinstance(as_json(body), dict) else None
        if st == 404 and detail == want:
            out.append(row(name, OK, "app's own 404 JSON"))
        else:
            got = err or f"HTTP {st} detail={detail!r}"
            out.append(row(name, FAIL, f"router not mounted ({got})", restart))

    st, body, err = http(f"{API}/api/config/public")
    cfg = as_json(body) if st == 200 else None
    shared["config"] = cfg if isinstance(cfg, dict) else None

    st, body, err = http(f"{API}/api/stories")
    stories = as_json(body) if st == 200 else None
    if isinstance(stories, list):
        shared["stories"] = stories
        by = {s.get("id"): s.get("state") for s in stories if isinstance(s, dict)}
        if by.get("s_seedconf") == "DRAFTED":
            out.append(row("conflict story s_seedconf armed", OK, "DRAFTED, ready for Send to editor"))
        else:
            out.append(row("conflict story s_seedconf armed", WARN, f"state is {by.get('s_seedconf') or 'absent'}",
                           "bash scripts/seed-demo.sh   (puts it back to DRAFTED so the Editor can refuse it live)"))
        ready = [i for i, s in by.items() if s == "AWAITING_APPROVAL"]
        if ready:
            out.append(row("a story is ready for TAKE", OK, ", ".join(ready[:4])))
        else:
            out.append(row("a story is ready for TAKE", WARN, "no story AWAITING_APPROVAL",
                           "rehearsal: interview one real tip (Request interview, answer on your phone); "
                           "if it lands in NEEDS_HUMAN press Draft anyway. Leave it untaken"))
    return out


def check_web():
    out, lock = [], threading.Lock()

    def one(path):
        st, _, err = http(f"{WEB}{path}", timeout=12)
        r = (row(f"web :3000 {path}", OK, "200") if st == 200 else
             row(f"web :3000 {path}", FAIL, err or f"HTTP {st}",
                 f"{START_ALL}   (or: cd web && npx next dev -p 3000; log: scripts/.web.log)"))
        with lock:
            out.append(r)

    ts = [threading.Thread(target=one, args=(p,), daemon=True) for p in ("/", "/tip", "/qr", "/broadcast")]
    for t in ts:
        t.start()
    for t in ts:
        t.join(13)
    order = {f"web :3000 {p}": i for i, p in enumerate(("/", "/tip", "/qr", "/broadcast"))}
    done = {r["name"] for r in out}
    for name in order:
        if name not in done:
            out.append(row(name, FAIL, "no answer in 13 s", f"{START_ALL}   (log: scripts/.web.log)"))
    return sorted(out, key=lambda r: order[r["name"]])


def check_tunnel(shared):
    log = ROOT / "scripts" / ".tunnel.log"
    fix = f"{START_ALL}   (restarts cloudflared and the backend with the new URL, then reload /qr)"
    try:
        m = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com", log.read_text(errors="replace"))
    except Exception:  # noqa: BLE001
        m = None
    if not m:
        shared["tunnel"] = None
        return [row("tunnel URL in scripts/.tunnel.log", FAIL, "no trycloudflare URL found", fix)]
    url = m.group(0)
    shared["tunnel"] = url
    out = [row("tunnel URL in scripts/.tunnel.log", OK, url)]
    st, body, err = http(f"{url}/tip", timeout=9, local=False)
    if st == 200 and "<html" in body.lower():
        out.append(row("tunnel serves /tip over HTTPS", OK, "200"))
    else:
        out.append(row("tunnel serves /tip over HTTPS", FAIL, err or f"HTTP {st}",
                       fix + ". No internet: join the laptop hotspot, see DEMO.md fallback ladder"))
    st, body, err = http(f"{url}/api/health", timeout=9, local=False)
    if st == 200 and (as_json(body) or {}).get("ok") is True:
        out.append(row("tunnel reaches the backend (/api/health)", OK, "200"))
    else:
        out.append(row("tunnel reaches the backend (/api/health)", FAIL, err or f"HTTP {st}",
                       "phones could not submit tips: check web :3000 and backend :8000, then " + START_ALL))
    return out


def check_turingdb():
    out = []
    st, _, err = http(TDB_UI, timeout=4)
    if st == 200:
        out.append(row("TuringDB visualiser :8080", OK, "200"))
    else:
        out.append(row("TuringDB visualiser :8080", FAIL, err or f"HTTP {st}",
                       "start Docker Desktop, then: bash scripts/turingdb-start.sh   (about 10 s)"))
    st, body, err = http(f"{TDB_BRIDGE}/health", timeout=4)
    h = as_json(body) if st == 200 else None
    if isinstance(h, dict) and h.get("ok") and "hnn" in (h.get("graphs") or []):
        out.append(row("TuringDB bridge :6667, graph hnn", OK, "healthy"))
    else:
        why = err or (f"HTTP {st}" if st != 200 else "graph 'hnn' not listed yet")
        out.append(row("TuringDB bridge :6667, graph hnn", FAIL, why,
                       f"bash scripts/turingdb-start.sh, then replay SQLite: {PYCMD} -m backend.graph"))
    return out


def check_assets():
    out = []
    for rel, fix in ASSETS:
        p = ROOT / rel
        try:
            size = p.stat().st_size if p.is_file() else -1
        except Exception:  # noqa: BLE001
            size = -1
        if size <= 0:
            out.append(row(rel, FAIL, "missing" if size < 0 else "empty file", fix))
            continue
        if rel.endswith(".json") and as_json(p.read_text(encoding="utf-8", errors="replace")) is None:
            out.append(row(rel, FAIL, "not valid JSON", fix + " --force"))
            continue
        out.append(row(rel, OK, f"{size / 1024:.0f} KB"))
    rel = "backend/data/media/bulletin.mp4"
    p = ROOT / rel
    try:
        size = p.stat().st_size if p.is_file() else -1
    except Exception:  # noqa: BLE001
        size = -1
    if size > 50_000:
        age_min = (time.time() - p.stat().st_mtime) / 60
        out.append(row(f"{rel} (MP4 backup)", OK, f"{size / 1_048_576:.1f} MB, written {age_min:.0f} min ago"))
    else:
        out.append(row(f"{rel} (MP4 backup)", FAIL, "missing" if size < 0 else f"too small ({size} bytes)",
                       f"{PYCMD} scripts/export-bulletin.py   (add --db if the server is down)"))
    return out


def _age_min(iso):
    try:
        t = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
        if t.tzinfo is None:
            t = t.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - t).total_seconds() / 60
    except Exception:  # noqa: BLE001
        return None


def check_stale():
    """Open interviews and breaking runs left behind by tests. Ids, status and age only, no personal data."""
    dbp = Path(os.environ.get("HNN_DB_PATH") or (ROOT / "backend" / "data" / "hnn.db"))
    if not dbp.exists():
        return [row("stale test data", WARN, f"no database at {dbp.name}", "bash scripts/seed-demo.sh")]
    try:
        c = sqlite3.connect(f"file:{dbp.as_posix()}?mode=ro", uri=True, timeout=2)
        ivs = c.execute(
            "SELECT i.id, i.story_id, i.channel, i.status, i.created_at, s.state FROM interviews i "
            "LEFT JOIN stories s ON s.id = i.story_id "
            "WHERE i.status IN ('pending','calling','in_progress') ORDER BY i.created_at").fetchall()
        runs = c.execute("SELECT id, story_id, status, started_at FROM breaking_runs "
                         "WHERE status IN ('running','awaiting_approval') ORDER BY started_at").fetchall()
        real_tips = c.execute("SELECT COUNT(*) FROM tips WHERE id NOT LIKE 't_seed%'").fetchone()[0]
        c.close()
    except Exception as e:  # noqa: BLE001
        return [row("stale test data", WARN, f"could not read the database: {str(e)[:60]}", "rerun preflight")]
    wipe = (f"wipe and reseed: bash scripts/seed-demo.sh --reset   (this also deletes the {real_tips} "
            f"non-seed tip(s) in the db, so only before real tips matter), otherwise Kill the story in mission control")
    out = []
    live = [r for r in ivs if r[5] not in ("KILLED", "ON_AIR")]
    if live:
        lines = []
        for iid, sid, ch, status, created, sstate in live[:12]:
            age = _age_min(created)
            lines.append(f"{iid} {ch} {status} story {sid} ({sstate}) "
                         f"{'age ?' if age is None else f'{age:.0f} min old'}")
        if len(live) > 12:
            lines.append(f"and {len(live) - 12} more")
        out.append(row("stale interviews still open", WARN, f"{len(live)} open", wipe) | {"lines": lines})
    else:
        out.append(row("stale interviews still open", OK, "none"))
    if runs:
        lines = [f"{rid} {status} story {sid} started {_age_min(started) or 0:.0f} min ago"
                 for rid, sid, status, started in runs[:8]]
        out.append(row("unfinished breaking runs", WARN, f"{len(runs)} open",
                       "Kill the BREAKING story in mission control so it cannot grab the preview monitor") |
                   {"lines": lines})
    else:
        out.append(row("unfinished breaking runs", OK, "none"))
    return out


def check_machine():
    out = []
    try:
        free = shutil.disk_usage(str(ROOT)).free / 1_073_741_824
        out.append(row("disk space", OK, f"{free:.0f} GB free") if free >= 2 else
                   row("disk space", FAIL, f"only {free:.1f} GB free", "delete old renders in backend/data/media"))
    except Exception as e:  # noqa: BLE001
        out.append(row("disk space", WARN, str(e)[:60], ""))
    try:
        p = subprocess.run(["docker", "info", "--format", "{{.ServerVersion}}"], capture_output=True, text=True,
                           timeout=9)
        if p.returncode == 0 and p.stdout.strip():
            out.append(row("Docker running", OK, f"engine {p.stdout.strip()}"))
            q = subprocess.run(["docker", "ps", "--filter", "name=hnn-turingdb", "--format", "{{.Status}}"],
                               capture_output=True, text=True, timeout=6)
            status = q.stdout.strip().splitlines()[0] if q.stdout.strip() else ""
            out.append(row("container hnn-turingdb", OK, status) if status.startswith("Up") else
                       row("container hnn-turingdb", FAIL, status or "not running", "bash scripts/turingdb-start.sh"))
        else:
            out.append(row("Docker running", FAIL, "docker info failed",
                           "start Docker Desktop, wait for the whale, then bash scripts/turingdb-start.sh"))
    except FileNotFoundError:
        out.append(row("Docker running", FAIL, "docker not on PATH", "start Docker Desktop"))
    except Exception as e:  # noqa: BLE001
        out.append(row("Docker running", FAIL, f"no answer: {str(e)[:50]}",
                       "start Docker Desktop, then bash scripts/turingdb-start.sh"))
    return out


def derived(shared):
    """Checks that combine results: tip_url must be the tunnel, graph backend must be turingdb."""
    out = []
    cfg, tunnel = shared.get("config"), shared.get("tunnel")
    if not shared.get("backend_up"):
        down = "backend is down, cannot read /api/config/public"
        return [row("tip_url is the tunnel", FAIL, down, START_ALL),
                row("graph backend is turingdb", FAIL, down, START_ALL)]
    if not cfg:
        bad = "/api/config/public did not return JSON"
        return [row("tip_url is the tunnel", FAIL, bad, START_ALL), row("graph backend is turingdb", FAIL, bad, START_ALL)]
    tip = str(cfg.get("tip_url") or "")
    fix = f"{START_ALL}   (passes the tunnel as PUBLIC_BASE_URL), then reload /qr on the projector"
    if "localhost" in tip or "127.0.0.1" in tip or not tip.startswith("https://"):
        out.append(row("tip_url is the tunnel", FAIL, f"{tip or 'empty'}: phones cannot open this", fix))
    elif tunnel and not tip.startswith(tunnel):
        out.append(row("tip_url is the tunnel", FAIL, f"{tip} is not the current tunnel {tunnel}", fix))
    else:
        out.append(row("tip_url is the tunnel", OK, tip))
    g = cfg.get("graph_backend")
    if g == "turingdb":
        out.append(row("graph backend is turingdb", OK, "turingdb"))
    else:
        out.append(row("graph backend is turingdb", FAIL, f"backend reports '{g}'",
                       f"bash scripts/turingdb-start.sh, wait 10 s, then {PYCMD} -m backend.graph to replay SQLite. "
                       "On stage: use the Evidence tab instead"))
    return out


# ---------------------------------------------------------------- runner
def main() -> int:
    color = "--no-color" not in sys.argv and not os.environ.get("NO_COLOR") and sys.stdout.isatty()
    if color and os.name == "nt":
        os.system("")  # switches the Windows console to ANSI mode
    paint = {OK: "\033[32m", WARN: "\033[33m", FAIL: "\033[31m"}

    def tag(status):
        label = f"{status:4s}"
        return f"{paint[status]}{label}\033[0m" if color else label

    t0 = time.time()
    shared, results = {}, {}
    sections = [
        ("KEYS (names only)", lambda: check_keys()),
        ("BACKEND :8000", lambda: check_backend(shared)),
        ("WEB :3000", lambda: check_web()),
        ("TUNNEL", lambda: check_tunnel(shared)),
        ("TURINGDB", lambda: check_turingdb()),
        ("ASSETS", lambda: check_assets()),
        ("TEST DATA", lambda: check_stale()),
        ("MACHINE", lambda: check_machine()),
    ]

    def run(title, fn):
        try:
            results[title] = fn()
        except Exception as e:  # noqa: BLE001
            results[title] = [row(title.lower(), FAIL, f"check crashed: {type(e).__name__}: {str(e)[:60]}",
                                  "rerun preflight; if it repeats, check this item by hand")]

    threads = [threading.Thread(target=run, args=s, daemon=True) for s in sections]
    for t in threads:
        t.start()
    deadline = t0 + 18
    for t in threads:
        t.join(max(0.1, deadline - time.time()))
    for title, _ in sections:
        results.setdefault(title, [row(title.lower(), FAIL, "check did not finish in 18 s",
                                       "something is hanging: rerun, then check this item by hand")])
    try:
        results["TUNNEL"] = results["TUNNEL"] + derived(shared)[:1]
        results["TURINGDB"] = results["TURINGDB"] + derived(shared)[1:]
    except Exception as e:  # noqa: BLE001
        results["TUNNEL"].append(row("tip_url is the tunnel", FAIL, f"check crashed: {str(e)[:60]}", START_ALL))

    print(f"HNN PRE-FLIGHT  {datetime.now().strftime('%H:%M:%S')}  {ROOT}")
    counts = {OK: 0, WARN: 0, FAIL: 0}
    for title, _ in sections:
        print(f"\n{title}")
        for r in results[title]:
            counts[r["status"]] += 1
            print(f"  {tag(r['status'])}  {r['name']:<44s} {r['detail']}")
            for line in r.get("lines", []):
                print(f"          - {line}")
            if r["status"] != OK and r["fix"]:
                print(f"          fix: {r['fix']}")
    took = time.time() - t0
    verdict = "NOT READY" if counts[FAIL] else ("READY, check the ambers" if counts[WARN] else "READY")
    line = f"{counts[OK]} green, {counts[WARN]} amber, {counts[FAIL]} red in {took:.1f} s: {verdict}"
    print("\n" + (f"{paint[FAIL if counts[FAIL] else OK]}{line}\033[0m" if color else line))
    if counts[FAIL]:
        print("Reds you cannot fix in time: use the fallback ladder in scripts/DEMO.md and say the honest line.")
    return 1 if counts[FAIL] else 0


if __name__ == "__main__":
    try:
        code = main()
    except Exception as e:  # noqa: BLE001
        print(f"FAIL  preflight itself broke: {type(e).__name__}: {e}")
        code = 1
    sys.stdout.flush()
    os._exit(code)  # do not wait for a check thread that is still hanging
