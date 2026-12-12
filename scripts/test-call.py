"""REAL PolyAI outbound interview to config.DEMO_PHONE_NUMBER. This rings a real phone.

  .venv/Scripts/python.exe scripts/test-call.py            dry run: shows config presence and the metadata, no call
  .venv/Scripts/python.exe scripts/test-call.py --call     places the call, polls, fetches transcript + WAV, prints timings
  add --pipeline to also fire the orchestrator hook (editor, production) when the interview completes
  add --db-test to use backend/data/test-int.db instead of the live database

Raw PolyAI responses (no auth headers) are appended to backend/data/polyai_debug.jsonl.
"""
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
if "--db-test" in sys.argv:
    os.environ["HNN_DB_PATH"] = "backend/data/test-int.db"

from backend import config, db  # noqa: E402
from backend.interviewer import polyai, service  # noqa: E402

NEEDED = ["POLYAI_AUTH_TOKEN", "POLYAI_API_KEY", "POLYAI_AGENT_ID", "DEMO_PHONE_NUMBER"]


def main() -> int:
    missing = [k for k in NEEDED if not getattr(config, k)]
    phone = config.DEMO_PHONE_NUMBER
    masked = ("*" * max(0, len(phone) - 3) + phone[-3:]) if phone else "(not set)"
    print("PolyAI outbound host:      ", config.POLYAI_BASE_URL)
    print("PolyAI conversations host: ", config.POLYAI_CONVERSATIONS_BASE_URL)
    print("Target number:             ", masked)
    if missing:
        print("MISSING in .env:", ", ".join(missing))
        return 2
    if not phone.startswith("+"):
        print("DEMO_PHONE_NUMBER must be E.164, for example +447700900123")
        return 2

    story = {"id": "s_testcall", "headline": "HNN test call", "target_name": "Test Founder", "target_team": "HNN",
             "target_phone": phone, "questions": ["In one sentence, what are you building today?",
                                                  "What has surprised you most so far?"]}
    if "--call" not in sys.argv:
        iv = {"id": "i_dryrun", "story_id": story["id"], "questions": story["questions"], "to_number": phone}
        md = polyai.build_metadata(iv)
        md.update(interviewee_name=story["target_name"], headline=story["headline"])
        print("\nDRY RUN, no call placed. Metadata the agent would receive as SIP headers:")
        print(json.dumps(md, indent=2))
        print("\nRun again with --call to ring the phone.")
        return 0

    print("\n" + "!" * 70)
    print(f"WARNING: this places a REAL phone call to {masked} in 5 seconds. Ctrl+C to abort.")
    print("!" * 70, flush=True)
    time.sleep(5)

    if "--pipeline" not in sys.argv:
        service.on_complete = lambda iid: print(f"(orchestrator hook skipped for {iid}, pass --pipeline to run it)")
    db.insert("stories", state="INVESTIGATING", **story)
    iv = db.insert("interviews", id=db.new_id("i"), story_id=story["id"], channel="polyai", status="calling",
                   to_number=phone, questions=story["questions"], transcript=[])
    t0 = time.time()
    call_sid = polyai.trigger_call(iv)
    db.update("interviews", iv["id"], call_sid=call_sid)
    print(f"[{time.time() - t0:6.1f}s] call placed: {call_sid} (interview {iv['id']})", flush=True)
    timings = polyai.run_call(iv["id"], verbose=True)
    time.sleep(1)

    row = db.get("interviews", iv["id"])
    print("\n--- transcript ---")
    for t in row.get("transcript") or []:
        print(f"  [{t['t_start']}] {t['speaker']}: {t['text']}")
    print("\n--- result ---")
    print("status:      ", row["status"], row.get("error") or "")
    print("conversation:", row.get("conversation_id"))
    print("audio:       ", row.get("audio_path"))
    print("timings (s): ", json.dumps(timings))
    print("debug log:   ", polyai.DEBUG_LOG)
    return 0 if timings.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
