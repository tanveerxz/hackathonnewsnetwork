"""Timed breaking-news run against a live HNN backend. Prints a per-step table against the budget.

  .venv/Scripts/python.exe scripts/timed-breaking-news-run.py                       # real demo: human answers, human approves
  .venv/Scripts/python.exe scripts/timed-breaking-news-run.py --simulate --auto-approve 3
  options: --base http://localhost:8000  --name "Judge Ada"  --phone +44...  --channel browser|polyai
           --answer-seconds 20 (simulated speaking time)  --timeout 600

--simulate   forces the browser channel and plays the judge: posts realistic turns, a generated audio file
             (ffmpeg sine, silence if that fails) and completes the interview. Without it the script waits for a
             real person on the phone or on the /interview page.
--auto-approve N   approves N seconds after the script reaches AWAITING_APPROVAL. Default off: the real demo
             approves by hand in the control room.
Exit code 0 = PASS (on air in under 120 s), 1 = FAIL.
"""
import argparse
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

BUDGET_S = {"call": 8, "interview": 30, "transcript": 7, "script": 5, "approval": 5, "tts": 10, "compose": 8,
            "on_air": 0}
LIMIT_S = 120
ANSWERS = [
    "The biggest red flag is a demo that only works on the founder's laptop. If the pitch says autonomous agents "
    "and the product is one prompt in a trench coat, I stop listening.",
    "Last month a team showed me a dashboard full of numbers, and when I asked where the data came from, nobody "
    "on stage could tell me.",
]
CANNED_FOLLOWUP = "Can you give our viewers one concrete example of that?"


def log(t0, msg):
    print(f"[{time.time() - t0:6.1f}s] {msg}", flush=True)


def make_audio(seconds: float, out: Path) -> bool:
    for src in (f"sine=frequency=220:duration={seconds:.1f}", f"anullsrc=r=16000:cl=mono:d={seconds:.1f}"):
        try:
            cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", src]
            if src.startswith("anullsrc"):
                cmd += ["-t", f"{seconds:.1f}"]
            subprocess.run(cmd + ["-ar", "16000", "-ac", "1", str(out)], check=True, timeout=30)
            if out.exists() and out.stat().st_size > 1000:
                return True
        except Exception:  # noqa: BLE001
            continue
    return False


def simulate_interview(c: httpx.Client, iid: str, speak_s: float, t0: float) -> None:
    """Play the judge on the browser channel, with the same calls the /interview page makes."""
    iv = c.get(f"/api/interviews/{iid}").json()
    qs = iv.get("questions") or ["What's the biggest red flag you've seen in AI startup pitches?"]
    clock = 0.0  # seconds on the interviewee audio timeline (mic is paused while the reporter speaks)

    def turn(speaker, text, a, b):
        c.post(f"/api/interviews/{iid}/turn", json={"speaker": speaker, "text": text, "t_start": a, "t_end": b})

    if iv.get("intro"):
        turn("agent", iv["intro"], 0.0, 0.0)
    per = max(0.0, speak_s) / 2
    turn("agent", qs[0], clock, clock)
    time.sleep(per)
    turn("interviewee", ANSWERS[0], clock + 0.3, clock + max(per, 3.0))
    clock += max(per, 3.0) + 0.3
    log(t0, f"judge answered question 1 ({per:.0f}s simulated speaking)")
    try:
        fq = c.post(f"/api/interviews/{iid}/followup").json().get("question") or CANNED_FOLLOWUP
    except Exception:  # noqa: BLE001
        fq = CANNED_FOLLOWUP
    turn("agent", fq, clock, clock)
    time.sleep(per)
    turn("interviewee", ANSWERS[1], clock + 0.3, clock + max(per, 3.0))
    clock += max(per, 3.0) + 0.3
    log(t0, f"judge answered the follow-up: {fq[:70]}")
    if iv.get("outro"):
        turn("agent", iv["outro"], clock, clock)
    with tempfile.TemporaryDirectory() as d:
        wav = Path(d) / "judge.wav"
        if make_audio(clock, wav):
            with open(wav, "rb") as f:
                r = c.post(f"/api/interviews/{iid}/audio", files={"file": ("judge.wav", f, "audio/wav")})
            log(t0, f"audio uploaded ({wav.stat().st_size // 1024} KB, HTTP {r.status_code})")
        else:
            log(t0, "ffmpeg not available, continuing without interview audio")
    c.post(f"/api/interviews/{iid}/complete")
    log(t0, "interview completed")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", default="http://localhost:8000")
    ap.add_argument("--name", default="Judge Ada")
    ap.add_argument("--phone", default=None)
    ap.add_argument("--channel", default=None, choices=[None, "polyai", "twilio", "browser"])
    ap.add_argument("--simulate", action="store_true")
    ap.add_argument("--auto-approve", type=float, default=None, metavar="N")
    ap.add_argument("--answer-seconds", type=float, default=20.0)
    ap.add_argument("--timeout", type=float, default=600.0)
    a = ap.parse_args()

    c = httpx.Client(base_url=a.base.rstrip("/"), timeout=30)
    try:
        c.get("/api/health").raise_for_status()
    except Exception as e:  # noqa: BLE001
        print(f"backend not reachable at {a.base}: {e}")
        return 1
    body = {"name": a.name}
    if a.phone:
        body["phone"] = a.phone
    if a.simulate:
        body["channel"] = "browser"
    elif a.channel:
        body["channel"] = a.channel
    t0 = time.time()
    r = c.post("/api/breaking/start", json=body)
    if r.status_code != 200:
        print(f"POST /api/breaking/start -> HTTP {r.status_code}: {r.text[:200]}\n"
              "Is backend/breaking.py mounted? Restart the backend if it was started before the file existed.")
        return 1
    start = r.json()
    rid, sid = start["run_id"], start["story_id"]
    log(t0, f"run {rid}, story {sid}")

    simulated, approve_at, approved, last_step, told = set(), None, False, None, set()
    run = {}
    while time.time() - t0 < a.timeout:
        run = c.get(f"/api/breaking/{rid}").json()
        if run.get("current_step") != last_step:
            last_step = run.get("current_step")
            if last_step:
                log(t0, f"step: {last_step}")
        if run.get("status") in ("done", "failed", "killed"):
            break
        iv = run.get("interview") or {}
        if iv.get("id") and iv.get("channel") == "browser" and iv.get("status") == "pending" and iv["id"] not in simulated:
            if a.simulate:
                simulated.add(iv["id"])
                log(t0, f"simulating the judge on {iv.get('path')}")
                simulate_interview(c, iv["id"], a.answer_seconds, t0)
                continue
            if iv["id"] not in told:
                told.add(iv["id"])
                log(t0, f"waiting for a human: open {iv.get('url') or iv.get('path')} on a phone (QR in the control room)")
        elif iv.get("id") and iv.get("channel") != "browser" and iv["id"] not in told:
            told.add(iv["id"])
            log(t0, f"phone interview via {iv.get('channel')} in progress")
        if run.get("story_state") == "AWAITING_APPROVAL" and not approved:
            if a.auto_approve is None:
                if "approval" not in told:
                    told.add("approval")
                    log(t0, f"script ready, waiting for a human to approve story {sid} in the control room")
            else:
                approve_at = approve_at or time.time() + a.auto_approve
                if time.time() >= approve_at:
                    rr = c.post(f"/api/stories/{sid}/approve")
                    approved = rr.status_code == 200
                    log(t0, f"auto-approved after {a.auto_approve:.0f}s (HTTP {rr.status_code})")
        time.sleep(0.2)

    wall = time.time() - t0
    print()
    print(f"{'step':<11}{'actual':>9}{'budget':>9}  {'':<5} note")
    print("-" * 78)
    for s in run.get("steps") or []:
        sec, bud = (s.get("ms") or 0) / 1000, BUDGET_S.get(s["step"], 0)
        flag = "run.." if s.get("running") else ("ok" if s.get("ok") else "degr") + ("" if sec <= bud or not bud else "+")
        print(f"{s['step']:<11}{sec:>8.1f}s{bud:>8}s  {flag:<5} {(s.get('note') or '')[:60]}")
    print("-" * 78)
    total_ms = run.get("total_ms")
    status = run.get("status")
    if status == "done" and total_ms is not None:
        total = total_ms / 1000
        ok = total < LIMIT_S
        print(f"{'TOTAL':<11}{total:>8.1f}s{LIMIT_S:>8}s  (buffer {LIMIT_S - total:.1f}s, client wall clock {wall:.1f}s)")
        seg = (c.get(f"/api/stories/{sid}").json().get("segment") or {})
        print(f"segment: kicker {seg.get('kicker')}, narration {'audio' if seg.get('narration_url') else 'browser speech fallback'}, "
              f"interview {'clip' if seg.get('interview_clip') else 'audio' if seg.get('interview_audio_url') else 'none'}, "
              f"{len(seg.get('captions') or [])} captions")
        print(f"script: {(run.get('script') or '')[:300]}")
        print(f"\n{'PASS' if ok else 'FAIL'}: on air in {total:.1f}s ({'under' if ok else 'over'} {LIMIT_S}s)")
        return 0 if ok else 1
    print(f"FAIL: run status {status or 'timeout'} after {wall:.1f}s, story state {run.get('story_state')}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
