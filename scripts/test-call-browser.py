"""Scripted browser interview, end to end, no network: story -> interview -> turns -> follow-up -> audio -> complete.
Run from repo root:
  HNN_DB_PATH=backend/data/test-int.db .venv/Scripts/python.exe scripts/test-call-browser.py
"""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("HNN_DB_PATH", "backend/data/test-int.db")

from fastapi.testclient import TestClient  # noqa: E402

from backend import db  # noqa: E402
from backend.app import app  # noqa: E402
from backend.interviewer import service  # noqa: E402

hook_calls = []
service.on_complete = lambda iid: hook_calls.append(iid)  # observe the orchestrator hook

c = TestClient(app)
story = db.insert("stories", id=db.new_id("s"), headline="Test team builds a newsroom", state="INVESTIGATING",
                  target_name="Test Founder", target_team="Team Test",
                  questions=["What are you building?", "What surprised you most?"])

iv = c.post(f"/api/stories/{story['id']}/interview", json={"channel": "browser"}).json()
assert iv["channel"] == "browser" and iv["status"] == "pending", iv
assert iv["intro"] == "I'm an AI reporter from HNN, this interview may be broadcast."
assert iv["path"] == f"/interview/{iv['id']}" and len(iv["questions"]) == 2
iid = iv["id"]
assert c.post("/api/stories/nope/interview", json={}).status_code == 404
assert c.get("/api/interviews/nope").status_code == 404

turns = [("agent", iv["intro"], 0.0, 3.0), ("agent", iv["questions"][0], 3.2, 5.0),
         ("interviewee", "An autonomous newsroom that phones founders.", 5.4, 9.1),
         ("agent", iv["questions"][1], 9.5, 11.0), ("interviewee", "How fast the judges picked up.", 11.4, 14.0)]
for sp, tx, a, b in turns:
    r = c.post(f"/api/interviews/{iid}/turn", json={"speaker": sp, "text": tx, "t_start": a, "t_end": b})
    assert r.status_code == 200, r.text
fq = c.post(f"/api/interviews/{iid}/followup").json()["question"]
assert fq and "—" not in fq, fq
c.post(f"/api/interviews/{iid}/turn", json={"speaker": "agent", "text": fq, "t_start": 14.5, "t_end": 17.0})
c.post(f"/api/interviews/{iid}/turn", json={"speaker": "interviewee", "text": "That it works live.", "t_start": 17.5,
                                             "t_end": 19.5})

with tempfile.TemporaryDirectory() as d:
    webm = Path(d) / "mic.webm"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=3",
                    "-c:a", "libopus", str(webm)], check=True)
    with open(webm, "rb") as f:
        r = c.post(f"/api/interviews/{iid}/audio", files={"file": ("mic.webm", f, "audio/webm")})
    assert r.status_code == 200, r.text
    assert c.post(f"/api/interviews/{iid}/audio", files={"file": ("x.webm", b"garbage", "audio/webm")}).status_code == 400

done = c.post(f"/api/interviews/{iid}/complete").json()
c.post(f"/api/interviews/{iid}/complete")  # idempotent, hook must fire once
time.sleep(0.5)

row = db.get("interviews", iid)
assert row["status"] == "completed" and row["completed_at"], row
assert len(row["transcript"]) == 7 and set(row["transcript"][0]) == {"speaker", "text", "t_start", "t_end"}
wav = Path(row["audio_path"])
assert wav.exists() and wav.suffix == ".wav"
probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=sample_rate,channels,codec_name", "-of",
                        "csv=p=0", str(wav)], capture_output=True, text=True).stdout.strip()
assert probe == "pcm_s16le,48000,1", probe
assets = db.all("assets", "story_id=? AND kind='interview_audio'", (story["id"],))
assert len(assets) == 1 and assets[0]["url"] == f"/files/media/{wav.name}", assets
assert c.get(assets[0]["url"]).status_code == 200
types = [e["type"] for e in db.all("events", "story_id=?", (story["id"],), "id")]
for t in ("interview.requested", "interview.started", "interview.turn", "interview.completed"):
    assert t in types, (t, types)
assert types.count("interview.completed") == 1 and hook_calls == [iid], hook_calls

# phone channel requested but PolyAI not configured or no phone -> browser fallback
iv2 = c.post(f"/api/stories/{story['id']}/interview", json={"channel": "polyai"}).json()
assert iv2["channel"] == "browser", iv2
wav.unlink(missing_ok=True)
print(f"PASS browser interview {iid}: {len(row['transcript'])} turns, wav {probe}, asset {assets[0]['id']}, "
      f"orchestrator hook fired once, follow-up: {fq!r}")
