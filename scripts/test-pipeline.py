"""End to end pipeline test. Prints PASS / FAIL / SKIP per step with timings.

  .venv/Scripts/python.exe scripts/test-pipeline.py                 against http://localhost:8000
  .venv/Scripts/python.exe scripts/test-pipeline.py --local         in process (TestClient) on a scratch db
  .venv/Scripts/python.exe scripts/test-pipeline.py --base http://localhost:8101 --no-edit

Flow: tips -> reporter -> browser interview -> fake transcript -> editor decision -> (edit, revalidate)
-> approve -> ON_AIR -> /api/broadcast/queue. Missing ai / interviewer / media modules give SKIP, not a crash.
"""
import argparse
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

RESULTS: list[tuple[str, str]] = []
TAG = f"pipetest-{int(time.time()) % 100000}"

TURNS = [
    ("agent", "This is HNN. In one sentence, what did you build today?", 0.0, 4.0),
    ("interviewee", "We built Rota Robot, an agent that writes the weekly staff rota for small cafes "
                    "and texts every barista their shifts.", 4.5, 11.0),
    ("agent", "What can you prove works right now?", 11.5, 13.5),
    ("interviewee", "The rota generation works end to end, we ran it live for one cafe in Shoreditch this "
                    "morning. The texting part is still a demo.", 14.0, 21.5),
]
FOLLOWUP = [
    ("agent", "HNN again with a follow-up. Can you clarify the timeline?", 0.0, 3.5),
    ("interviewee", "Sure. We started at ten this morning at the hackathon, and the first rota was "
                    "generated just after lunch.", 4.0, 10.0),
]


def step(name: str, status: str, t0: float, note: str = "") -> None:
    RESULTS.append((name, status))
    print(f"{status:4s} {name:34s} {time.time() - t0:6.1f}s  {note}", flush=True)


class Api:
    def __init__(self, local: bool, base: str):
        if local:
            from fastapi.testclient import TestClient
            from backend.app import app
            self.c, self.base = TestClient(app), ""
        else:
            import httpx
            self.c, self.base = httpx.Client(timeout=30), base.rstrip("/")

    def get(self, path):
        return self.c.get(self.base + path)

    def post(self, path, body=None):
        return self.c.post(self.base + path, json=body if body is not None else {})


def wait_for(fn, timeout: float, every: float = 0.5):
    end = time.time() + timeout
    while time.time() < end:
        v = fn()
        if v:
            return v
        time.sleep(every)
    return None


def story_state(api, sid):
    r = api.get(f"/api/stories/{sid}")
    return r.json() if r.status_code == 200 else {}


def do_interview(api, sid, turns, local) -> tuple[str, str]:
    """Create (or reuse) a browser interview, post turns, complete. Returns (status, note)."""
    s = story_state(api, sid)
    iv = next((i for i in s.get("interviews", []) if i.get("status") in ("pending", "calling", "in_progress")), None)
    if iv is None:
        r = api.post(f"/api/stories/{sid}/interview", {"channel": "browser"})
        if r.status_code == 200:
            iv = r.json()
        elif r.status_code in (404, 405):
            if not local:
                return "SKIP", "interviewer routes not mounted on the server"
            # local stub: write the interview row directly and call the orchestrator hook
            from backend import db, orchestrator, state
            if db.get("stories", sid)["state"] == state.DISCOVERED:
                state.transition(sid, state.INVESTIGATING, "system", "test: interview requested")
            row = db.insert("interviews", id=db.new_id("i"), story_id=sid, channel="browser", status="completed",
                            transcript=[dict(speaker=a, text=b, t_start=c, t_end=d) for a, b, c, d in turns],
                            completed_at=db.now())
            orchestrator.background(orchestrator.interview_completed, row["id"])
            return "SKIP", f"interviewer missing, stubbed interview {row['id']} via orchestrator hook"
        else:
            return "FAIL", f"POST interview -> {r.status_code} {r.text[:120]}"
    iid = iv.get("id") or iv.get("interview_id")
    for speaker, text, a, b in turns:
        r = api.post(f"/api/interviews/{iid}/turn", {"speaker": speaker, "text": text, "t_start": a, "t_end": b})
        if r.status_code != 200:
            return "FAIL", f"turn -> {r.status_code} {r.text[:120]}"
    r = api.post(f"/api/interviews/{iid}/complete")
    if r.status_code != 200:
        return "FAIL", f"complete -> {r.status_code} {r.text[:120]}"
    return "PASS", f"interview {iid} ({iv.get('channel', '?')}), {len(turns)} turns"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--local", action="store_true", help="run in process on a scratch db")
    ap.add_argument("--base", default="http://localhost:8000")
    ap.add_argument("--no-edit", action="store_true", help="skip the human edit and revalidation step")
    ap.add_argument("--timeout", type=float, default=180, help="max seconds per waiting step")
    a = ap.parse_args()
    if a.local:
        os.environ.setdefault("HNN_DB_PATH", str(ROOT / "backend" / "data" / "test-core.db"))
    print(f"HNN pipeline test ({'local TestClient, db ' + os.environ['HNN_DB_PATH'] if a.local else a.base})")

    t0 = time.time()
    try:
        api = Api(a.local, a.base)
        ok = api.get("/api/health").status_code == 200
    except Exception as e:  # noqa: BLE001
        step("health", "FAIL", t0, f"{type(e).__name__}: {e}")
        return 1
    step("health", "PASS" if ok else "FAIL", t0)
    if not ok:
        return 1

    # 1. tips
    t0 = time.time()
    before = {s["id"] for s in api.get("/api/stories").json()}
    tips = [
        {"name": "Test Founder", "team": f"Rota Robot {TAG}", "project": "Rota Robot",
         "tip": f"[{TAG}] Rota Robot built an agent that writes the staff rota for cafes and texts baristas "
                f"their shifts. They claim it ran live for a cafe in Shoreditch this morning.", "consent": False},
        {"name": "Test Tipster", "team": f"Fax Machine {TAG}", "project": "Fax to Slack",
         "tip": f"[{TAG}] A team is forwarding every fax their accountant sends into Slack with an agent "
                f"that summarises it as a haiku.", "consent": False},
    ]
    ids = []
    for tip in tips:
        r = api.post("/api/tips", tip)
        if r.status_code == 200:
            ids.append(r.json()["id"])
    step("post tips", "PASS" if len(ids) == 2 else "FAIL", t0, f"ids {ids}")

    # 2. reporter
    t0 = time.time()
    r = api.post("/api/reporter/run")
    if r.status_code != 200:
        step("reporter run", "FAIL", t0, f"-> {r.status_code} (routes_core not mounted?)")
        return summary()

    def new_stories():
        rows = [s for s in api.get("/api/stories").json() if s["id"] not in before and s["state"] != "KILLED"]
        mine = [s for s in rows if TAG in ((s.get("headline") or "") + (s.get("summary") or "") +
                                           (s.get("target_team") or ""))]
        return mine or None

    found = wait_for(new_stories, a.timeout, 1.0)
    if not found:
        anything = [s for s in api.get("/api/stories").json() if s["id"] not in before and s["state"] == "DISCOVERED"]
        found = anything or None
    if not found:
        step("reporter run", "FAIL", t0, "no new story appeared")
        return summary()
    fallback = any(e.get("data", {}).get("fallback") for e in api.get("/api/events/recent?limit=60").json()
                   if e["type"] == "reporter.run")
    story = next((s for s in found if "Rota" in ((s.get("headline") or "") + (s.get("target_team") or ""))), found[0])
    sid = story["id"]
    step("reporter run", "SKIP" if fallback else "PASS", t0,
         f"{len(found)} new stories, using {sid} \"{(story.get('headline') or '')[:50]}\""
         + (" (reporter agent missing, rule-based fallback)" if fallback else ""))

    # 3. interview + editor loop
    decided = None
    for round_no in range(1, 4):
        t0 = time.time()
        status, note = do_interview(api, sid, TURNS if round_no == 1 else FOLLOWUP, a.local)
        step(f"interview round {round_no}", status, t0, note)
        if status == "FAIL" or (status == "SKIP" and "stubbed" not in note):
            return summary()
        t0 = time.time()

        def editor_done():
            s = story_state(api, sid)
            if s.get("state") in ("AWAITING_APPROVAL", "NEEDS_HUMAN", "KILLED"):
                return s
            if s.get("state") == "INVESTIGATING" and int(s.get("reinvestigations") or 0) >= round_no:
                return s
            return None

        s = wait_for(editor_done, a.timeout)
        if not s:
            step(f"editor decision {round_no}", "FAIL", t0, f"timeout, state {story_state(api, sid).get('state')}")
            return summary()
        evs = [e for e in api.get("/api/events/recent?limit=200").json()
               if e["type"] == "editor.decision" and e.get("story_id") == sid]
        fb = bool(evs and evs[-1].get("data", {}).get("fallback"))
        step(f"editor decision {round_no}", "SKIP" if fb else "PASS", t0,
             f"state {s['state']}, claims {len(s.get('claims', []))}, sources {len(s.get('sources', []))}"
             + (" (editor agent missing, rule-based fallback)" if fb else "")
             + (f": {evs[-1]['summary'][:90]}" if evs else ""))
        decided = s
        if s["state"] != "INVESTIGATING":
            break
        wait_for(lambda: [i for i in story_state(api, sid).get("interviews", [])
                          if i.get("status") in ("pending", "calling", "in_progress")], 10)

    if decided["state"] == "NEEDS_HUMAN":
        t0 = time.time()
        r = api.post(f"/api/stories/{sid}/resolve", {"action": "draft", "note": "test: human accepts the draft"})
        s = wait_for(lambda: (lambda x: x if x.get("state") == "AWAITING_APPROVAL" else None)(story_state(api, sid)),
                     a.timeout)
        step("resolve NEEDS_HUMAN", "PASS" if (r.status_code == 200 and s) else "FAIL", t0)
        if not s:
            return summary()
    elif decided["state"] != "AWAITING_APPROVAL":
        step("reach AWAITING_APPROVAL", "FAIL", time.time(), f"state {decided['state']}")
        return summary()

    # 4. human edit invalidates approval, editor revalidates
    if not a.no_edit:
        t0 = time.time()
        cur = story_state(api, sid)
        r = api.post(f"/api/stories/{sid}/edit", {"script": (cur.get("script") or "") + " More at eleven."})
        mid = r.json() if r.status_code == 200 else {}
        back = wait_for(lambda: (lambda x: x if x.get("state") in ("AWAITING_APPROVAL", "NEEDS_HUMAN", "INVESTIGATING")
                                 else None)(story_state(api, sid)), a.timeout)
        ok = r.status_code == 200 and mid.get("state") == "DRAFTED" and mid.get("approved_version") is None and back
        step("edit and revalidate", "PASS" if ok else "FAIL", t0,
             f"edit -> {mid.get('state')}, then {back.get('state') if back else 'timeout'}, "
             f"v{(back or {}).get('script_version')}")
        if back and back["state"] == "NEEDS_HUMAN":
            api.post(f"/api/stories/{sid}/resolve", {"action": "draft", "note": "test"})
            wait_for(lambda: story_state(api, sid).get("state") == "AWAITING_APPROVAL", a.timeout)
        if story_state(api, sid).get("state") != "AWAITING_APPROVAL":
            step("reach AWAITING_APPROVAL", "FAIL", t0, f"state {story_state(api, sid).get('state')}")
            return summary()

    # 5. approve -> production -> ON_AIR
    t0 = time.time()
    r = api.post(f"/api/stories/{sid}/approve")
    step("approve", "PASS" if r.status_code == 200 and r.json().get("state") == "APPROVED" else "FAIL", t0,
         f"-> {r.status_code}, approved_version {r.json().get('approved_version') if r.status_code == 200 else '?'}")
    if r.status_code != 200:
        return summary()
    t0 = time.time()
    s = wait_for(lambda: (lambda x: x if x.get("state") == "ON_AIR" else None)(story_state(api, sid)), a.timeout)
    if not s:
        step("production to ON_AIR", "FAIL", t0, f"timeout, state {story_state(api, sid).get('state')}")
        return summary()
    seg = s.get("segment") or {}
    media_ok = bool(seg.get("narration_url"))
    step("production to ON_AIR", "PASS" if media_ok else "SKIP", t0,
         f"narration {'audio' if media_ok else 'missing, browser speech fallback'}, "
         f"{len(seg.get('visual_urls') or [])} visuals, {len(seg.get('captions') or [])} captions, "
         f"{seg.get('duration_s')}s")

    # 6. broadcast queue
    t0 = time.time()
    q = api.get("/api/broadcast/queue")
    mine = next((x for x in (q.json() if q.status_code == 200 else []) if x.get("story_id") == sid), None)
    need = ["story_id", "headline", "kicker", "satire", "lower_third", "ticker", "duration_s", "narration_url",
            "interview_audio_url", "interview_clip", "captions", "visual_urls", "quote"]
    missing = [k for k in need if mine is None or k not in mine]
    step("broadcast queue", "PASS" if mine and not missing and mine["captions"] else "FAIL", t0,
         f"{len(q.json()) if q.status_code == 200 else 0} segments, kicker {mine and mine.get('kicker')}, "
         f"missing keys {missing}")

    # 7. guards
    t0 = time.time()
    r1 = api.post(f"/api/stories/{sid}/approve")
    r2 = api.post(f"/api/stories/{sid}/edit", {"script": "sneaky"})
    step("guards (409 on bad moves)", "PASS" if r1.status_code == 409 and r2.status_code == 409 else "FAIL", t0,
         f"approve {r1.status_code}, edit {r2.status_code}")
    return summary()


def summary() -> int:
    n = {k: sum(1 for _, s in RESULTS if s == k) for k in ("PASS", "FAIL", "SKIP")}
    print(f"\nRESULT: {n['PASS']} passed, {n['FAIL']} failed, {n['SKIP']} skipped (degraded, module missing)")
    return 1 if n["FAIL"] else 0


if __name__ == "__main__":
    sys.exit(main())
