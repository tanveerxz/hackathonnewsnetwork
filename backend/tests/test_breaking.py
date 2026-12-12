"""Breaking pipeline end to end on a scratch db, no network, no keys needed.
Run: HNN_DB_PATH=backend/data/test-breaking.db .venv/Scripts/python.exe backend/tests/test_breaking.py
(also collectable by pytest)
"""
import os
os.environ.setdefault("HNN_NO_POLYAI_CHAT", "1")  # these tests cover the browser path
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
if "backend.db" not in sys.modules:
    os.environ.setdefault("HNN_DB_PATH", "backend/data/test-breaking.db")

from fastapi.testclient import TestClient  # noqa: E402

from backend import breaking, db, orchestrator, state  # noqa: E402
from backend.app import app  # noqa: E402

c = TestClient(app)
ANSWER = ("The biggest red flag is a demo that only works on the founder's laptop. If the pitch says agents and "
          "the product is one prompt in a trench coat, I stop listening.")


def _wait(fn, timeout=20.0, what=""):
    t0 = time.time()
    while time.time() - t0 < timeout:
        v = fn()
        if v:
            return v
        time.sleep(0.1)
    raise AssertionError(f"timed out waiting for {what}")


def _answer(iid, audio=True, text=ANSWER):
    iv = c.get(f"/api/interviews/{iid}").json()
    turns = [("agent", iv["questions"][0], 0.0, 0.0), ("interviewee", text, 0.4, 9.8)]
    fq = c.post(f"/api/interviews/{iid}/followup").json()["question"]
    turns += [("agent", fq, 9.8, 9.8), ("interviewee", "Ask to see it run on someone else's machine.", 10.2, 13.0)]
    for sp, tx, a, b in turns:
        assert c.post(f"/api/interviews/{iid}/turn", json={"speaker": sp, "text": tx, "t_start": a,
                                                            "t_end": b}).status_code == 200
    if audio:
        with tempfile.TemporaryDirectory() as d:
            wav = Path(d) / "mic.wav"
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                            "sine=frequency=330:duration=13", "-ar", "16000", "-ac", "1", str(wav)], check=True)
            with open(wav, "rb") as f:
                assert c.post(f"/api/interviews/{iid}/audio", files={"file": ("mic.wav", f, "audio/wav")}).status_code == 200
    assert c.post(f"/api/interviews/{iid}/complete").status_code == 200


def test_hooks_installed_and_normal_flow_untouched():
    assert breaking.HOOKS_INSTALLED
    for name in ("interview_completed", "story_approved", "story_edited"):
        assert getattr(getattr(orchestrator, name), "_breaking_hook", False), name
    # a normal story still goes through the original production path
    sid = db.insert("stories", id=db.new_id("s"), headline="Normal story", state=state.AWAITING_APPROVAL,
                    script="A normal script, attributed and short.", script_version=1, breaking=0)["id"]
    assert c.post(f"/api/stories/{sid}/approve").status_code == 200
    _wait(lambda: db.get("stories", sid)["state"] == state.ON_AIR, 200, "normal story on air")
    assert db.get("stories", sid)["segment"]["kicker"] != "BREAKING"
    assert not db.all("breaking_runs", "story_id=?", (sid,))


def test_full_run_browser_fallback():
    r = c.post("/api/breaking/start", json={"name": "Judge Ada"}).json()
    rid, sid, iid = r["run_id"], r["story_id"], r["interview_id"]
    assert r["channel"] == "browser" and r["interview_path"] == f"/interview/{iid}"
    story = db.get("stories", sid)
    assert story["breaking"] == 1 and story["state"] == state.INVESTIGATING and story["questions"] == [breaking.QUESTION]
    v = c.get(f"/api/breaking/{rid}").json()
    assert v["current_step"] == "interview" and v["interview"]["id"] == iid and v["steps"][0]["step"] == "call"

    _answer(iid)
    _wait(lambda: db.get("stories", sid)["state"] == state.AWAITING_APPROVAL, 15, "awaiting approval")
    story = db.get("stories", sid)
    assert story["script"] and "—" not in story["script"] and "Judge Ada" in story["script"], story["script"]
    assert "demo that only works" in story["script"], story["script"]  # the judge's line is quoted
    assert c.get(f"/api/breaking/{rid}").json()["current_step"] == "approval"
    assert not db.all("assets", "story_id=? AND kind='image'", (sid,))

    time.sleep(0.5)
    assert c.post(f"/api/stories/{sid}/approve").status_code == 200
    _wait(lambda: db.get("breaking_runs", rid)["status"] == "done", 20, "run done")
    story = db.get("stories", sid)
    seg = story["segment"]
    assert story["state"] == state.ON_AIR and seg["kicker"] == "BREAKING" and seg["captions"]
    assert seg["lower_third"]["name"] == "Judge Ada" and seg["interview_audio_url"]
    assert "—" not in str(seg)
    assert any(s["story_id"] == sid for s in c.get("/api/broadcast/queue").json())

    v = c.get(f"/api/breaking/{rid}").json()
    assert [s["step"] for s in v["steps"]] == breaking.STEPS, v["steps"]
    assert all(s["end_ms"] is not None for s in v["steps"]) and v["total_ms"] < 120_000 and v["within_budget"]
    assert abs(sum(s["ms"] for s in v["steps"]) - v["total_ms"]) < 250, v  # steps tile the whole run
    evs = [e for e in db.all("events", "story_id=? AND type='breaking.step'", (sid,), "id")]
    assert [e["data"]["step"] for e in evs] == breaking.STEPS
    assert all(set(e["data"]) >= {"run_id", "step", "ms", "ok", "note"} for e in evs)
    assert "total_ms" in evs[-1]["data"] and all("total_ms" not in e["data"] for e in evs[:-1])
    assert db.all("events", "story_id=? AND type='production.done'", (sid,))
    assert not db.all("assets", "story_id=? AND kind='image'", (sid,))  # no image generation on this path
    _wait(lambda: db.all("sources", "story_id=? AND kind='interview'", (sid,)), 5, "evidence filed after air")
    assert all(cl["kind"] == "opinion" for cl in db.all("claims", "story_id=?", (sid,)))


def test_no_text_answer_and_human_edit():
    r = c.post("/api/breaking/start", json={"channel": "browser"}).json()
    rid, sid, iid = r["run_id"], r["story_id"], r["interview_id"]
    _answer(iid, audio=False, text="(spoken answer, see audio)")
    _wait(lambda: db.get("stories", sid)["state"] == state.AWAITING_APPROVAL, 15, "awaiting approval")
    assert db.get("stories", sid)["script"]
    # human edit: no full Editor pass on the breaking path, straight back to approval
    assert c.post(f"/api/stories/{sid}/edit", json={"script": "Breaking news. A judge told HNN: show me it "
                                                               "running. That is one opinion."}).status_code == 200
    _wait(lambda: db.get("stories", sid)["state"] == state.AWAITING_APPROVAL, 10, "back to approval after edit")
    assert c.post(f"/api/stories/{sid}/approve").status_code == 200
    _wait(lambda: db.get("breaking_runs", rid)["status"] == "done", 20, "run done")
    seg = db.get("stories", sid)["segment"]
    assert seg["script"].startswith("Breaking news. A judge told HNN") and seg["narration_url"] is None or seg["narration_url"]


def test_kill_stops_the_run():
    r = c.post("/api/breaking/start", json={}).json()
    assert c.post(f"/api/stories/{r['story_id']}/kill", json={"reason": "test"}).status_code == 200
    _wait(lambda: db.get("breaking_runs", r["run_id"])["status"] == "killed", 5, "run killed")
    assert c.get("/api/breaking/nope").status_code == 404


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            t0 = time.time()
            fn()
            print(f"ok {name} ({time.time() - t0:.1f}s)")
    print("ALL BREAKING TESTS PASSED")
