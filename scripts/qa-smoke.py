"""HNN integration smoke test. Fast (under 60 s), repeatable, stdlib only. Prints PASS / FAIL / WARN per check.

  .venv/Scripts/python.exe scripts/qa-smoke.py              DEFAULT, run after every merge. Two parts:
        A. full flow on a throwaway server (port 8010, scratch db backend/data/test-qa.db, TuringDB graph hnn_test)
           started from the code on disk, so it tests what was just merged and adds nothing to the live db.
           Keys are blanked for that server (rule-based agents, no fal): fast, free, deterministic.
           Add --with-keys to run it with the real model and media keys (3 to 5 min).
        B. read-only checks of the live server on :8000 (routes, queue segments, s_seedconf evidence, SSE, mp4)
  .venv/Scripts/python.exe scripts/qa-smoke.py --read-only  part B only (safe during the show)
  .venv/Scripts/python.exe scripts/qa-smoke.py --live-full  full flow against --base itself. ADDS a tip and a story
        to that db (killed at the end unless --keep; the Reporter may reopen a lead for the tip). Add --seedconf
        to also burn s_seedconf through the loop (restore it with scripts/seed-demo.py).

Full flow:
 1 tip -> reporter -> story with target and questions
 2 browser interview via API (turns, webm upload, complete) whose answers contradict the tip
   -> Editor must refuse and commission a follow-up (reinvestigation loop) -> follow-up interview
   -> AWAITING_APPROVAL -> approve -> ON_AIR -> /api/broadcast/queue Segment matches CONTRACT
 3 s_seedconf: review -> refused with evidence ids -> again -> NEEDS_HUMAN; evidence in the API and in TuringDB
 4 SSE delivered the events emitted from background threads
 5 every endpoint the web app calls exists with the right method
 6 media.compose.segment_mp4 on a real segment is a valid 1080p30 48 kHz MP4; bulletin.mp4 backup is valid
 7 graph.backend_name() survives a dead TuringDB bridge
Exit code 1 on any FAIL.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
PY = sys.executable
TAG = f"qa-smoke-{int(time.time()) % 1000000}"
RESULTS: list[tuple[str, str, str]] = []
T0 = time.time()
SLOW = 1  # timeout multiplier, raised by --with-keys (real model and media calls)

SEGMENT_SPEC = {  # CONTRACT "Segment JSON" + what web/components/broadcast reads
    "story_id": str, "headline": str, "kicker": str, "satire": bool, "lower_third": dict, "ticker": list,
    "duration_s": (int, float), "narration_url": (str, type(None)), "interview_audio_url": (str, type(None)),
    "interview_clip": (dict, type(None)), "captions": list, "visual_urls": list, "quote": (str, type(None)),
}
# Calls made outside web/lib/api.ts (tip, qr, interview and broadcast pages).
PAGE_CALLS = [("POST", "/api/tips"), ("GET", "/api/config/public"), ("GET", "/api/broadcast/queue"),
              ("GET", "/api/events"), ("GET", "/api/stories/{}"), ("GET", "/api/interviews/{}"),
              ("POST", "/api/interviews/{}/turn"), ("POST", "/api/interviews/{}/audio"),
              ("POST", "/api/interviews/{}/complete"), ("POST", "/api/interviews/{}/followup")]


def result(name: str, status: str, note: str = "") -> bool:
    RESULTS.append((name, status, note))
    print(f"{status:4s} {name:44s} {time.time() - T0:5.1f}s  {note}", flush=True)
    return status == "PASS"


def check(name: str, ok: bool, note: str = "", warn: bool = False) -> bool:
    return result(name, "PASS" if ok else ("WARN" if warn else "FAIL"), note)


class Api:
    def __init__(self, base: str):
        self.base = base.rstrip("/").replace("//localhost", "//127.0.0.1")  # urllib on Windows: 2 s per call via ::1

    def call(self, method: str, path: str, body=None, timeout: float = 15, raw: bytes | None = None,
             ctype: str | None = None):
        data, headers = None, {}
        if raw is not None:
            data, headers = raw, {"Content-Type": ctype or "application/octet-stream"}
        elif body is not None:
            data, headers = json.dumps(body).encode(), {"Content-Type": "application/json"}
        req = urllib.request.Request(self.base + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                txt = r.read().decode("utf-8", "replace")
                return r.status, (json.loads(txt) if txt.strip().startswith(("{", "[")) else txt)
        except urllib.error.HTTPError as e:
            txt = e.read().decode("utf-8", "replace")
            try:
                return e.code, json.loads(txt)
            except ValueError:
                return e.code, txt
        except Exception as e:  # noqa: BLE001
            return 0, f"{type(e).__name__}: {e}"

    def get(self, path, **kw):
        return self.call("GET", path, **kw)

    def post(self, path, body=None, **kw):
        return self.call("POST", path, body if body is not None else {}, **kw)


def wait_for(fn, timeout: float, every: float = 0.4):
    end = time.time() + timeout * SLOW
    while True:
        v = fn()
        if v or time.time() > end:
            return v
        time.sleep(every)


# ---------- SSE ----------
class Sse(threading.Thread):
    def __init__(self, base: str):
        super().__init__(daemon=True)
        self.url, self.events, self.connected, self.error = base.rstrip("/").replace("//localhost", "//127.0.0.1") + "/api/events", [], False, None

    def run(self):
        try:
            with urllib.request.urlopen(self.url, timeout=90) as r:
                for line in r:
                    line = line.decode("utf-8", "replace").strip()
                    if line.startswith(":"):
                        self.connected = True
                    elif line.startswith("data:"):
                        self.connected = True
                        try:
                            self.events.append(json.loads(line[5:].strip()))
                        except ValueError:
                            pass
        except Exception as e:  # noqa: BLE001
            self.error = f"{type(e).__name__}: {e}"

    def seen(self, type_: str, story_id: str | None = None) -> list:
        return [e for e in list(self.events) if e.get("type") == type_ and (not story_id or e.get("story_id") == story_id)]


# ---------- helpers ----------
def make_webm(seconds: float = 9.0) -> bytes | None:
    """A small opus/webm like the browser MediaRecorder uploads. None when ffmpeg is missing."""
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "mic.webm"
        r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                            f"sine=frequency=220:duration={seconds}", "-c:a", "libopus", "-b:a", "32k", str(out)],
                           capture_output=True, text=True)
        if r.returncode != 0 or not out.exists():
            out = Path(td) / "mic.wav"
            r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                                f"sine=frequency=220:duration={seconds}", str(out)], capture_output=True, text=True)
            if r.returncode != 0:
                return None
        return out.read_bytes()


def multipart(field: str, filename: str, data: bytes, ctype: str) -> tuple[bytes, str]:
    b = uuid.uuid4().hex
    body = (f"--{b}\r\nContent-Disposition: form-data; name=\"{field}\"; filename=\"{filename}\"\r\n"
            f"Content-Type: {ctype}\r\n\r\n").encode() + data + f"\r\n--{b}--\r\n".encode()
    return body, f"multipart/form-data; boundary={b}"


def do_interview(api: Api, iid: str, turns: list, audio: bytes | None) -> tuple[bool, str]:
    for speaker, text, a, b in turns:
        st, r = api.post(f"/api/interviews/{iid}/turn", {"speaker": speaker, "text": text, "t_start": a, "t_end": b})
        if st != 200 or not (isinstance(r, dict) and r.get("ok")):
            return False, f"turn -> {st} {str(r)[:120]}"
    note = "no audio (ffmpeg missing)"
    if audio:
        body, ctype = multipart("file", "mic.webm", audio, "audio/webm")
        st, r = api.call("POST", f"/api/interviews/{iid}/audio", raw=body, ctype=ctype, timeout=30)
        if st != 200 or not (isinstance(r, dict) and r.get("url")):
            return False, f"audio -> {st} {str(r)[:160]}"
        st2, _ = api.get(r["url"])
        if st2 != 200:
            return False, f"uploaded audio not served at {r['url']} ({st2})"
        note = f"audio {r['url']}"
    st, r = api.post(f"/api/interviews/{iid}/complete")
    if st != 200 or not (isinstance(r, dict) and r.get("status") == "completed"):
        return False, f"complete -> {st} {str(r)[:120]}"
    return True, note


def open_interviews(api: Api, sid: str) -> list:
    """The Editor transitions first and commissions the follow-up a moment later: wait for it."""
    def find():
        return [i for i in story(api, sid).get("interviews", []) if i.get("status") in ("pending", "calling", "in_progress")]
    return wait_for(find, 15) or []


def story(api: Api, sid: str) -> dict:
    st, s = api.get(f"/api/stories/{sid}")
    return s if st == 200 and isinstance(s, dict) else {}


def ffprobe(path) -> dict:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
                         capture_output=True, text=True).stdout
    try:
        return json.loads(out)
    except ValueError:
        return {}


def mp4_ok(path) -> tuple[bool, str]:
    info = ffprobe(path)
    v = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), None)
    a = next((s for s in info.get("streams", []) if s.get("codec_type") == "audio"), None)
    if not v or not a:
        return False, "missing video or audio stream"
    dur = float(info.get("format", {}).get("duration") or 0)
    note = (f"{v.get('codec_name')} {v.get('width')}x{v.get('height')} {v.get('r_frame_rate')} fps, "
            f"{a.get('codec_name')} {a.get('sample_rate')} Hz, {dur:.1f}s")
    ok = (v.get("width") == 1920 and v.get("height") == 1080 and v.get("r_frame_rate") in ("30/1", "30")
          and v.get("codec_name") == "h264" and a.get("sample_rate") == "48000" and a.get("codec_name") == "aac"
          and dur > 2)
    return ok, note


def segment_problems(seg: dict) -> list[str]:
    bad = [k for k, t in SEGMENT_SPEC.items() if k not in seg or not isinstance(seg[k], t)]
    if bad:
        return bad
    if seg["kicker"] not in ("BREAKING", "EXCLUSIVE", "DEVELOPING"):
        bad.append("kicker value")
    if not all(isinstance(c, dict) and isinstance(c.get("t"), (int, float)) and c.get("text") for c in seg["captions"]):
        bad.append("captions[]{t,text}")
    if not (isinstance(seg["lower_third"].get("name"), str) and isinstance(seg["lower_third"].get("title"), str)):
        bad.append("lower_third{name,title}")
    if seg["interview_clip"] and not all(isinstance(seg["interview_clip"].get(k), (int, float)) for k in ("start", "end")):
        bad.append("interview_clip{start,end}")
    if not seg["captions"]:
        bad.append("captions empty")
    return bad


def check_queue_readonly(api: Api) -> dict | None:
    st, q = api.get("/api/broadcast/queue")
    if not check("2 GET /api/broadcast/queue", st == 200 and isinstance(q, list), f"{st}, "
                 f"{len(q) if isinstance(q, list) else 0} segments on air"):
        return None
    if not q:
        result("2 Segments match CONTRACT", "WARN", "queue is empty, nothing on air")
        return None
    bad = {s.get("story_id"): segment_problems(s) for s in q if segment_problems(s)}
    check("2 Segments match CONTRACT", not bad, f"{len(q)} segments" if not bad else f"bad or missing: {bad}")
    urls = {u for s in q for u in [s.get("narration_url"), s.get("interview_audio_url"), *s.get("visual_urls", [])] if u}
    dead = [u for u in urls if u.startswith("/") and api.get(u)[0] != 200]
    check("2 segment media urls are served", not dead, f"{len(urls)} urls" if not dead else "404: " + ", ".join(dead))
    silent = [s["story_id"] for s in q if not s.get("narration_url")]
    blank = [s["story_id"] for s in q if not s.get("visual_urls")]
    check("2 every segment has narration audio", not silent, f"browser speech fallback for: {', '.join(silent)}", warn=True)
    check("2 every segment has visuals", not blank, f"no visuals for: {', '.join(blank)}", warn=True)
    return q[0]


# ---------- checks ----------
def check_endpoints(api: Api) -> None:
    st, spec = api.get("/openapi.json")
    if st != 200 or not isinstance(spec, dict):
        check("5 web endpoints exist", False, f"openapi.json -> {st}")
        return
    have = {(m.upper(), re.sub(r"\{[^}]*\}", "{}", p)) for p, v in spec.get("paths", {}).items() for m in v}
    wanted = list(PAGE_CALLS)
    src = (ROOT / "web" / "lib" / "api.ts").read_text(encoding="utf-8")
    for m in re.finditer(r"api(?:<[^>]*>)?\(\s*[`\"]([^`\"]+)[`\"]\s*(?:,\s*\"(\w+)\")?", src):
        path = re.sub(r"\$\{[^}]*\}", "{}", m.group(1)).split("?")[0]
        wanted.append(((m.group(2) or "GET").upper(), path))
    missing = sorted({f"{m} {p}" for m, p in wanted if (m, p) not in have})
    check("5 web endpoints exist", not missing, f"{len(set(wanted))} calls checked" if not missing
          else "MISSING on server: " + ", ".join(missing))


def check_tip_to_story(api: Api) -> dict | None:
    tip = {"name": "Quinn Smoke", "team": "Smoke Signals", "project": f"Smokebot {TAG}",
           "tip": f"[{TAG}] Team Smoke Signals built Smokebot, an agent that files expense reports, "
                  f"in just 4 hours today at the hackathon.", "phone": "", "consent": False}
    st, r = api.post("/api/tips", tip)
    if not check("1 POST /api/tips", st == 200 and isinstance(r, dict) and "id" in r, f"{st} {str(r)[:80]}"):
        return None
    tip_id = r["id"]
    api.post("/api/reporter/run")

    def find():
        st, stories = api.get("/api/stories")
        for s in (stories if isinstance(stories, list) else []):
            if TAG in json.dumps(s):
                return story(api, s["id"])
            if s.get("created_at", "") >= started:
                d = story(api, s["id"])
                if any(x.get("ref") == tip_id for x in d.get("sources", [])):
                    return d
        return None

    started = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - 5))
    s = wait_for(find, 40, 1.0)
    if not check("1 reporter opened a story for the tip", bool(s), f"tip {tip_id}" + ("" if s else ", no story in 40s")):
        return None
    qs = s.get("questions") or []
    check("1 story has target and questions", bool(s.get("target_name")) and isinstance(qs, list) and len(qs) >= 1,
          f"{s['id']} {s['state']} target={s.get('target_name')!r} questions={len(qs)}")
    return s


def check_pipeline(api: Api, sse: Sse, s: dict, audio: bytes | None) -> dict | None:
    sid = s["id"]
    st, iv = api.post(f"/api/stories/{sid}/interview", {"channel": "browser"})
    if not check("2 create browser interview", st == 200 and isinstance(iv, dict) and iv.get("id") and iv.get("path"),
                 f"{st} {str(iv)[:100]}" if st != 200 else f"{iv['id']} {iv.get('path')}"):
        return None
    turns1 = [
        ("agent", "This is HNN. Is it true you built Smokebot in four hours?", 0.0, 0.0),
        ("interviewee", "Honestly, no. We started last week, the expense engine was already running before we "
                        "walked into the building.", 0.2, 4.4),
        ("agent", "So what did you build today?", 4.4, 4.4),
        ("interviewee", "Today we built the part where the agent argues with the finance team about receipts.",
         4.6, 8.6),
    ]
    ok, note = do_interview(api, iv["id"], turns1, audio)
    if not check("2 turns, audio upload, complete", ok, note):
        return None

    def decided():
        d = story(api, sid)
        return d if d.get("state") in ("INVESTIGATING", "AWAITING_APPROVAL", "NEEDS_HUMAN") and (
            d.get("editor_notes") or d.get("state") != "INVESTIGATING" or d.get("reinvestigations")) else None

    d = wait_for(decided, 45) or story(api, sid)
    refused = d.get("state") == "INVESTIGATING" and int(d.get("reinvestigations") or 0) >= 1
    check("2 editor refused the conflict (reinvestigation)", refused,
          f"state {d.get('state')}, reinvestigations {d.get('reinvestigations')}, claims {len(d.get('claims', []))}, "
          f"sources {len(d.get('sources', []))}")
    if refused:
        contradicted = [e for e in d.get("evidence", []) if e.get("relation") == "CONTRADICTS"]
        check("2 conflict recorded as evidence", bool(contradicted) and bool(d.get("claims")),
              f"{len(d.get('claims', []))} claims, {len(d.get('evidence', []))} edges, {len(contradicted)} CONTRADICTS")
        turns2 = [
            ("agent", "HNN again with a follow-up. Which is right, four hours or longer?", 0.0, 0.0),
            ("interviewee", "For the record: the core engine was built over the previous fortnight, and today at "
                            "the hackathon we built the receipts feature in about four hours.", 0.2, 6.5),
        ]
        for attempt in (1, 2):
            fu = open_interviews(api, sid)
            if not check("2 follow-up interview commissioned", bool(fu),
                         f"{fu[-1]['id']} questions={len(fu[-1].get('questions') or [])}" if fu else "no open interview"):
                break
            ok, note = do_interview(api, fu[-1]["id"], turns2, audio)
            check("2 follow-up interview filed", ok, note)
            d = wait_for(lambda: (lambda x: x if x.get("state") in ("AWAITING_APPROVAL", "NEEDS_HUMAN") or
                                  int(x.get("reinvestigations") or 0) > attempt else None)(story(api, sid)), 45) \
                or story(api, sid)
            if d.get("state") != "INVESTIGATING":
                break
            result("2 editor cleared the story after the clarification", "WARN",
                   f"refused again (reinvestigation {d.get('reinvestigations')}): "
                   + str((d.get("editor_notes") or {}).get("summary") if isinstance(d.get("editor_notes"), dict) else "")[:160])
    if d.get("state") == "NEEDS_HUMAN":
        result("2 editor escalated, human accepts draft", "WARN", "NEEDS_HUMAN, resolving with action=draft")
        api.post(f"/api/stories/{sid}/resolve", {"action": "draft", "note": "qa-smoke"})
        d = wait_for(lambda: (lambda x: x if x.get("state") == "AWAITING_APPROVAL" else None)(story(api, sid)), 20) \
            or story(api, sid)
    if not check("2 story reaches AWAITING_APPROVAL with a script", d.get("state") == "AWAITING_APPROVAL"
                 and bool((d.get("script") or "").strip()),
                 f"state {d.get('state')}, script v{d.get('script_version')}, {len((d.get('script') or '').split())} words"):
        return None
    st, r = api.post(f"/api/stories/{sid}/approve")
    check("2 approve", st == 200, f"{st} {str(r)[:100]}" if st != 200 else f"approved_version {r.get('approved_version')}")
    d = wait_for(lambda: (lambda x: x if x.get("state") == "ON_AIR" else None)(story(api, sid)), 100) or story(api, sid)
    if not check("2 production -> ON_AIR", d.get("state") == "ON_AIR", f"state {d.get('state')}"):
        return None
    st, q = api.get("/api/broadcast/queue")
    seg = next((x for x in (q if isinstance(q, list) else []) if x.get("story_id") == sid), None)
    if not check("2 segment in /api/broadcast/queue", bool(seg), f"{st}, {len(q) if isinstance(q, list) else 0} segments"):
        return None
    bad = segment_problems(seg)
    check("2 Segment matches CONTRACT", not bad, "bad or missing: " + ", ".join(bad) if bad else
          f"kicker {seg['kicker']}, {len(seg['captions'])} captions, {seg['duration_s']}s")
    urls = [u for u in [seg.get("narration_url"), seg.get("interview_audio_url"), *seg.get("visual_urls", [])] if u]
    dead = [u for u in urls if u.startswith("/") and api.get(u)[0] != 200]
    check("2 segment media urls are served", not dead, f"{len(urls)} urls" if not dead else "404: " + ", ".join(dead))
    check("2 segment has narration audio", bool(seg.get("narration_url")),
          "narration_url null: browser speech fallback (FAL_KEY missing?)", warn=True)
    check("2 segment has visuals", bool(seg.get("visual_urls")),
          "visual_urls empty: assets/fallback has no images and image generation failed", warn=True)
    if audio:
        check("2 segment has interview clip", bool(seg.get("interview_audio_url")) and bool(seg.get("interview_clip")),
              f"{seg.get('interview_audio_url')} {seg.get('interview_clip')}")
    return seg


def tdb_query(bridge: str, graph: str, q: str, p: dict) -> list | None:
    try:
        req = urllib.request.Request(bridge.rstrip("/") + "/query", data=json.dumps({"graph": graph, "q": q, "p": p}).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=8) as r:
            return json.loads(r.read().decode()).get("rows")
    except Exception:  # noqa: BLE001
        return None


def check_evidence(api: Api, sid: str, label: str, bridge: str, graph: str, need_conflict: bool = True) -> None:
    d = story(api, sid)
    if not d:
        result(f"3 {label} evidence in GET /api/stories/{{id}}", "WARN", f"{sid} not in this db (seed: scripts/seed-demo.py)")
        return
    claims, sources, ev = d.get("claims", []), d.get("sources", []), d.get("evidence", [])
    conflict = any(e.get("relation") == "CONTRADICTS" for e in ev)
    check(f"3 {label} evidence in GET /api/stories/{{id}}", bool(claims) and bool(sources) and bool(ev)
          and (conflict or not need_conflict),
          f"{len(claims)} claims, {len(sources)} sources, {len(ev)} edges, conflict={conflict}, state {d.get('state')}")
    if not bridge:
        return
    st, cfg = api.get("/api/config/public")
    if not (isinstance(cfg, dict) and cfg.get("graph_backend") == "turingdb"):
        result(f"3 {label} mirrored in TuringDB", "WARN", "graph_backend is sqlite (TuringDB down), mirror not checked")
        return
    missing, rows = [], None
    for c in claims:
        rows = tdb_query(bridge, graph, "MATCH (c:Claim {id: $id}) RETURN c.id, c.status", {"id": c["id"]})
        if not rows:
            missing.append(c["id"])
    check(f"3 {label} mirrored in TuringDB", bool(claims) and not missing,
          f"{len(claims)} claims found in graph '{graph}'" if not missing else
          f"{len(missing)}/{len(claims)} claims missing in graph '{graph}' ({', '.join(missing[:4])}). "
          f"Fix: .venv/Scripts/python.exe -m backend.graph", warn=True)


def check_seedconf_loop(api: Api, sse: Sse) -> None:
    sid = "s_seedconf"
    d = story(api, sid)
    if d.get("state") != "DRAFTED":
        result("3 s_seedconf loop", "WARN", f"state is {d.get('state') or 'missing'}, not DRAFTED: re-seed with scripts/seed-demo.py")
        return
    st, events0 = api.get("/api/events/recent?limit=1")
    last_id = events0[-1]["id"] if isinstance(events0, list) and events0 else 0
    for rnd in (1, 2, 3):
        d = story(api, sid)
        if d.get("state") == "INVESTIGATING":  # put the same unresolved answers back in front of the Editor
            fu = open_interviews(api, sid)
            if not fu:
                check(f"3 s_seedconf round {rnd}", False, "no follow-up interview was commissioned")
                return
            do_interview(api, fu[-1]["id"], [
                ("agent", "HNN follow-up. Four hours or last week?", 0.0, 0.0),
                ("interviewee", "Actually yes, the whole product took four hours. Well, no, not really, it was "
                                "weeks. I never said either, you can not hold me to that.", 0.2, 6.0)], None)
        else:
            st, r = api.post(f"/api/stories/{sid}/review")
            if st != 200:
                check(f"3 s_seedconf round {rnd}", False, f"review -> {st} {str(r)[:100]}")
                return
        want = "NEEDS_HUMAN" if rnd == 3 else "INVESTIGATING"
        d = wait_for(lambda: (lambda x: x if (x.get("state") in ("NEEDS_HUMAN", "AWAITING_APPROVAL") or (
            x.get("state") == "INVESTIGATING" and int(x.get("reinvestigations") or 0) >= rnd)) else None)(story(api, sid)), 30) \
            or story(api, sid)
        rb = isinstance(d.get("editor_notes"), dict) and d["editor_notes"].get("rule_based")
        check(f"3 s_seedconf round {rnd} -> {want}", d.get("state") == want,
              f"state {d.get('state')}, reinvestigations {d.get('reinvestigations')}"
              + (" (rule-based Editor accepts any follow-up answer, NEEDS_HUMAN is unreachable without the model)"
                 if rb and d.get("state") != want else ""), warn=bool(rb) and rnd > 1)
        if d.get("state") not in ("INVESTIGATING", "NEEDS_HUMAN"):
            break
        if d.get("state") == "NEEDS_HUMAN":
            break
    st, evs = api.get("/api/events/recent?limit=300")
    decisions = [e for e in (evs if isinstance(evs, list) else []) if e.get("type") == "editor.decision"
                 and e.get("story_id") == sid and e["id"] > last_id]
    with_ids = [e for e in decisions if any(k in json.dumps(e.get("data") or {}) for k in ("c_", "src_"))]
    check("3 editor.decision events carry evidence ids", bool(decisions) and len(with_ids) == len(decisions),
          f"{len(decisions)} decisions, {len(with_ids)} with claim/source ids. "
          + (decisions[-1]["summary"][:110] if decisions else ""))


def check_sse(sse: Sse, sid: str | None) -> None:
    if not check("4 SSE connects", sse.connected, sse.error or f"{len(sse.events)} events received"):
        return
    types = {e.get("type") for e in sse.events}
    shape = all(all(k in e for k in ("id", "ts", "type", "story_id", "summary", "data")) for e in sse.events)
    if sse.events or sid:
        check("4 SSE event shape {id,ts,type,story_id,summary,data}", shape and bool(sse.events), f"{len(sse.events)} events")
    if sid:
        bg = [t for t in ("story.state_changed", "editor.decision", "production.done", "interview.requested")
              if sse.seen(t, sid)]
        check("4 SSE carried background-thread events", {"story.state_changed", "editor.decision"} <= set(bg),
              f"for {sid}: {', '.join(bg) or 'none'} (all types seen: {len(types)})")


def check_media(seg: dict | None, api: Api, bulletin: bool = True) -> None:
    if not seg:
        st, q = api.get("/api/broadcast/queue")
        seg = q[0] if isinstance(q, list) and q else None
    if not seg:
        result("6 compose.segment_mp4", "WARN", "no segment available")
        return
    try:
        from backend import config
        from media import compose
    except Exception as e:  # noqa: BLE001
        check("6 compose.segment_mp4", False, f"import failed: {e}")
        return
    out = Path(config.MEDIA_DIR) / "qa-smoke-segment.mp4"
    short = dict(seg)
    short["duration_s"] = min(float(seg.get("duration_s") or 6), 6.0)  # keep the smoke test fast
    t0 = time.time()
    try:
        compose.segment_mp4(short, out)
        ok, note = mp4_ok(out)
        check("6 compose.segment_mp4 -> 1080p30 48k MP4", ok, f"{note}, rendered in {time.time() - t0:.1f}s")
    except Exception as e:  # noqa: BLE001
        check("6 compose.segment_mp4 -> 1080p30 48k MP4", False, str(e)[-300:])
    b = Path(config.MEDIA_DIR) / "bulletin.mp4"
    if not bulletin:
        return
    if b.exists():
        ok, note = mp4_ok(b)
        check("6 bulletin.mp4 backup is valid", ok, f"{note}, {b.stat().st_size // 1024} KB, "
              f"age {int((time.time() - b.stat().st_mtime) / 60)} min")
    else:
        result("6 bulletin.mp4 backup is valid", "WARN", "not exported yet: .venv/Scripts/python.exe scripts/export-bulletin.py")


def check_graph_resilience() -> None:
    code = ("import time; t=time.time(); from backend import graph; n=graph.backend_name(); "
            "c=graph.add_claim('s_qa','claim while TuringDB is down','fact','qa'); "
            "s=graph.add_source('s_qa','tip','t_qa',None,'x'); graph.link(c,s,'SUPPORTS'); "
            "print('RESULT', n, len(graph.story_evidence('s_qa')['edges'])>0, round(time.time()-t,1))")
    with tempfile.TemporaryDirectory() as td:
        env = dict(os.environ, TURINGDB_BRIDGE_PORT="1", TURINGDB_BRIDGE_URL="", HNN_DB_PATH=str(Path(td) / "g.db"))
        try:
            r = subprocess.run([PY, "-c", code], cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=40)
            line = next((ln for ln in r.stdout.splitlines() if ln.startswith("RESULT")), "")
            parts = line.split()
            ok = len(parts) == 4 and parts[1] == "sqlite" and parts[2] == "True" and float(parts[3]) < 15
            check("7 graph survives a dead TuringDB bridge", ok, line or (r.stderr.strip()[-200:] or "no output"))
        except Exception as e:  # noqa: BLE001
            check("7 graph survives a dead TuringDB bridge", False, f"{type(e).__name__}: {e}")


def run(a, base: str, graph: str, full: bool, seedconf: bool, part: str) -> None:
    api = Api(base)
    print(f"\n== {part}: {base} ({'full flow' if full else 'read-only'}, graph {graph})")
    st, h = api.get("/api/health", timeout=5)
    if not check("0 backend is up", st == 200, f"{st} {str(h)[:80]}"):
        return
    sse = Sse(base)
    sse.start()
    check_endpoints(api)
    s = seg = None
    if full:
        audio_box: list = []
        threading.Thread(target=lambda: audio_box.append(make_webm()), daemon=True).start()
        s = check_tip_to_story(api)
        wait_for(lambda: audio_box, 10, 0.1)
        seg = check_pipeline(api, sse, s, audio_box[0] if audio_box else None) if s else None
        if s:
            check_evidence(api, s["id"], "smoke story", a.bridge, graph, need_conflict=False)
    else:
        seg = check_queue_readonly(api)
    if seedconf:
        check_seedconf_loop(api, sse)
    # the scratch seed writes SQLite directly, so only the live s_seedconf is expected in TuringDB
    check_evidence(api, "s_seedconf", "s_seedconf", a.bridge if part != "A scratch" else "", graph)
    if not full:
        wait_for(lambda: sse.connected, 5, 0.1)
        st, evs = api.get("/api/events/recent?limit=5")
        check("4 GET /api/events/recent", st == 200 and isinstance(evs, list), f"{st}")
    check_sse(sse, s["id"] if s else None)
    check_media(seg, api, bulletin=not a.read_only and part != "A scratch")
    if s and not a.keep:
        st, r = api.post(f"/api/stories/{s['id']}/kill", {"reason": "qa-smoke cleanup, not a real story"})
        print(f"     cleanup: smoke story {s['id']} killed ({st})")


def scratch_server(port: int, with_keys: bool = False):
    """Start a throwaway backend from the code on disk: scratch db, TuringDB graph hnn_test. Returns (proc, base)."""
    db_path = ROOT / "backend" / "data" / "test-qa.db"
    for suffix in ("", "-wal", "-shm"):
        Path(str(db_path) + suffix).unlink(missing_ok=True)
    env = dict(os.environ, HNN_DB_PATH=str(db_path), HNN_TURINGDB_GRAPH="hnn_test", HNN_AUTO_INTERVIEW="",
               PYTHONIOENCODING="utf-8")
    if not with_keys:  # an empty value wins over .env: rule-based agents, no fal calls. Fast, free, deterministic.
        env.update(ANTHROPIC_API_KEY="", FAL_KEY="", FIRECRAWL_API_KEY="", POLYAI_AUTH_TOKEN="")
    seed = subprocess.run([PY, str(ROOT / "scripts" / "seed-demo.py")], cwd=str(ROOT), env=env, capture_output=True,
                          text=True, timeout=60)
    if seed.returncode != 0:
        check("0 scratch db seeded", False, seed.stderr.strip()[-300:])
        return None, None
    log = open(ROOT / "scripts" / ".qa-smoke-server.log", "w", encoding="utf-8")
    proc = subprocess.Popen([PY, "-m", "uvicorn", "backend.app:app", "--port", str(port), "--log-level", "warning"],
                            cwd=str(ROOT), env=env, stdout=log, stderr=subprocess.STDOUT)
    base = f"http://127.0.0.1:{port}"
    up = wait_for(lambda: Api(base).get("/api/health", timeout=2)[0] == 200 or proc.poll() is not None, 30, 0.5)
    if not up or proc.poll() is not None:
        check("0 scratch backend starts from the code on disk", False, "see scripts/.qa-smoke-server.log")
        proc.kill()
        return None, None
    txt = (ROOT / "scripts" / ".qa-smoke-server.log").read_text(encoding="utf-8", errors="replace")
    failed = re.findall(r"FAILED to mount (\S+)", txt)
    check("0 scratch backend starts from the code on disk", not failed and "Traceback" not in txt,
          "all routers mounted" if not failed and "Traceback" not in txt else
          f"import errors, see scripts/.qa-smoke-server.log {failed}")
    return proc, base


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8000")
    ap.add_argument("--bridge", default="http://127.0.0.1:6667")
    ap.add_argument("--graph", default=os.environ.get("HNN_TURINGDB_GRAPH", "hnn"))
    ap.add_argument("--read-only", action="store_true", help="only read-only checks of --base")
    ap.add_argument("--live-full", action="store_true", help="full flow against --base (adds a tip and a story)")
    ap.add_argument("--seedconf", action="store_true", help="with --live-full: burn s_seedconf through the loop")
    ap.add_argument("--keep", action="store_true", help="leave the smoke story ON_AIR instead of killing it")
    ap.add_argument("--scratch-port", type=int, default=8010)
    ap.add_argument("--with-keys", action="store_true",
                    help="scratch server uses the real keys from .env (model, fal): slow, about 3 to 5 min, costs tokens")
    a = ap.parse_args()
    global SLOW
    SLOW = 5 if (a.with_keys or a.live_full) else 1
    print(f"HNN qa-smoke (tag {TAG})")
    if a.live_full:
        run(a, a.base, a.graph, True, a.seedconf, "live full")
    else:
        if not a.read_only:
            proc, base = scratch_server(a.scratch_port, a.with_keys)
            if proc:
                try:
                    run(a, base, "hnn_test", True, True, "A scratch")
                finally:
                    proc.terminate()
        run(a, a.base, a.graph, False, False, "B live")
        check_graph_resilience() if not a.read_only else None
    if a.live_full:
        check_graph_resilience()
    fails = [r for r in RESULTS if r[1] == "FAIL"]
    warns = [r for r in RESULTS if r[1] == "WARN"]
    print(f"\nRESULT: {len([r for r in RESULTS if r[1] == 'PASS'])} passed, {len(fails)} failed, {len(warns)} warnings "
          f"in {time.time() - T0:.0f}s")
    for r in fails:
        print(f"  FAIL {r[0]}: {r[2]}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
