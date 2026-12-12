"""PolyAI path against a fake HTTP layer (no network, no real call). Covers: answered call -> transcript + WAV ->
completed, and unanswered call -> interview.failed -> automatic browser fallback.
  HNN_DB_PATH=backend/data/test-int.db .venv/Scripts/python.exe scripts/test-call-mock.py
"""
import io
import os
import sys
import time
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("HNN_DB_PATH", "backend/data/test-int.db")

import httpx  # noqa: E402

from backend import config, db  # noqa: E402

config.POLYAI_AUTH_TOKEN, config.POLYAI_API_KEY, config.POLYAI_AGENT_ID = "fake-token", "fake-key", "agent_x"
config.POLYAI_BASE_URL, config.POLYAI_CONVERSATIONS_BASE_URL = "https://outbound.test", "https://conv.test"

from backend.interviewer import polyai, service  # noqa: E402

polyai.DEBUG_LOG = config.DATA_DIR / "polyai_debug_test.jsonl"
polyai._backoff = lambda i: 0.01
hooks = []
service.on_complete = lambda iid: hooks.append(iid)

buf = io.BytesIO()
with wave.open(buf, "wb") as w:
    w.setnchannels(1), w.setsampwidth(2), w.setframerate(8000), w.writeframes(b"\x00\x01" * 8000)
WAV = buf.getvalue()
state = {"answer": True, "polls": 0, "seen": []}


def fake_request(method, url, headers=None, **kw):
    state["seen"].append((method, url, dict(headers or {}), kw))
    req = httpx.Request(method, url)
    if url == "https://outbound.test/v1/outbound-calling":
        assert headers["X-PolyAi-Auth-Token"] == "fake-token"
        md = kw["json"]["metadata"]
        assert all(isinstance(v, str) for v in md.values()) and md["intro"] == service.INTRO, md
        return httpx.Response(200, json={"call_sid": "OUT-abc123"}, request=req)
    if url.endswith("/OUT-abc123/status"):
        state["polls"] += 1
        st = "calling" if state["polls"] < 2 else ("success" if state["answer"] else "failure")
        return httpx.Response(200, json={"status": st, "reason": "" if state["answer"] else "not answered"}, request=req)
    assert url.startswith("https://conv.test/"), f"host families mixed: {url}"
    assert headers.get("x-api-key") == "fake-key"
    now = db.now()
    if url.endswith("/agents/agent_x/conversations"):
        return httpx.Response(200, json={"conversations": [
            {"id": "CA-old", "startedAt": "2020-01-01T00:00:00Z", "toNumber": "+447700900123", "finishedAt": "x"},
            {"id": "CA-new", "startedAt": now, "toNumber": "+447700900123", "finishedAt": now}]}, request=req)
    if url.endswith("/conversations/CA-new"):
        return httpx.Response(200, json={"conversationId": "CA-new", "startedAt": now, "finishedAt": now, "turns": [
            {"user_input": "", "agent_response": service.INTRO + " What are you building?"},
            {"user_input": "A newsroom that runs itself.", "agent_response": "Thank you, goodbye."}]}, request=req)
    if url.endswith("/conversations/CA-new/audio"):
        assert kw["params"] == {"direction": "user"}
        return httpx.Response(200, content=WAV, headers={"content-type": "audio/wav"}, request=req)
    if url.endswith("/conversations/OUT-abc123"):
        return httpx.Response(404, json={"error": "not found"}, request=req)
    raise AssertionError(f"unexpected {method} {url}")


polyai.httpx.request = fake_request
story = db.insert("stories", id=db.new_id("s"), headline="Mock call story", state="INVESTIGATING",
                  target_name="Mock Founder", target_phone="+447700900123", questions=["What are you building?"])


def wait(iid):
    for _ in range(200):
        if db.get("interviews", iid)["status"] in service.TERMINAL:
            return db.get("interviews", iid)
        time.sleep(0.05)
    raise AssertionError("interview never finished")


iv = wait(service.start_interview(story["id"]))
time.sleep(0.3)
assert iv["channel"] == "polyai" and iv["status"] == "completed", iv
assert iv["call_sid"] == "OUT-abc123" and iv["conversation_id"] == "CA-new", iv
assert [t["speaker"] for t in iv["transcript"]] == ["agent", "interviewee", "agent"], iv["transcript"]
assert Path(iv["audio_path"]).exists() and hooks == [iv["id"]]
Path(iv["audio_path"]).unlink()
log = polyai.DEBUG_LOG.read_text(encoding="utf-8")
assert "fake-token" not in log and "fake-key" not in log, "secret leaked into debug log"

state.update(answer=False, polls=0)
iv2 = wait(service.start_interview(story["id"]))
time.sleep(0.3)
assert iv2["status"] == "no_answer", iv2
latest = db.all("interviews", "story_id=?", (story["id"],), "created_at DESC")[0]
assert latest["channel"] == "browser" and latest["status"] == "pending", latest
types = [e["type"] for e in db.all("events", "story_id=?", (story["id"],), "id")]
assert "interview.failed" in types

# call-in backup: no outbound token, the founder dials the agent, we pick up the conversation
config.POLYAI_AUTH_TOKEN, config.POLYAI_INBOUND_NUMBER = "", "+442000000000"
hooks.clear()
iv3_id = service.start_interview(story["id"])
assert service.view(db.get("interviews", iv3_id))["dial_number"] == "+442000000000"
iv3 = wait(iv3_id)
time.sleep(0.3)
assert iv3["channel"] == "polyai" and iv3["status"] == "completed" and iv3["conversation_id"] == "CA-new", iv3
assert not iv3.get("call_sid") and hooks == [iv3["id"]]
Path(iv3["audio_path"]).unlink(missing_ok=True)
print(f"PASS call-in: {iv3['id']} completed via conversation CA-new")
polyai.DEBUG_LOG.unlink(missing_ok=True)
print(f"PASS polyai mock: completed {iv['id']} ({len(iv['transcript'])} turns, WAV saved, hook fired), "
      f"no answer {iv2['id']} fell back to browser {latest['id']}")
