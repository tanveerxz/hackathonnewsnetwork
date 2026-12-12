"""PolyAI runs the interview, our browser page is the phone line.

No outbound calling or phone number on our PolyAI plan, and the Conversations API key is refused, but the ADK
(`poly chat`, signed in on this machine) talks to the LIVE agent turn by turn in about 2.5 s and returns the reply.
The page speaks each reply, listens, records the interviewee and posts the answer here.
"""
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

from backend import config, db, events

PROJECT_DIR = Path(config.env("POLYAI_ADK_PATH", str(config.DATA_DIR / "polyai_adk" / "ws-8aa4f710" / "AGENT-XOERXY57")))
POLY_BIN = shutil.which("poly") or str(Path.home() / ".local" / "bin" / "poly.exe")
TURN_TIMEOUT_S = float(config.env("POLYAI_CHAT_TIMEOUT_S", "25"))


def available() -> bool:
    return config.env("HNN_NO_POLYAI_CHAT") != "1" and Path(POLY_BIN).exists() and (PROJECT_DIR / "project.yaml").exists()


def _run(args: list[str]) -> dict:
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "NO_COLOR": "1"}
    p = subprocess.run([POLY_BIN, "chat", "--environment", "live", "--channel", "voice", "--json", *args],
                       cwd=PROJECT_DIR, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=TURN_TIMEOUT_S, env=env)
    out = p.stdout.strip()
    start = out.find("{")
    if p.returncode != 0 or start < 0:
        raise RuntimeError(f"poly chat exit {p.returncode}: {(p.stderr or out)[-300:]}")
    return json.loads(out[start:])


def turn(interview_id: str, text: str) -> dict:
    """Send what the interviewee said, get the agent's next line. The first call opens the conversation with our
    story metadata as SIP headers (same keys as the outbound call)."""
    iv = db.get("interviews", interview_id)
    if not iv:
        raise ValueError("no such interview")
    t0 = time.time()
    args: list[str] = []
    conv_id = iv.get("conversation_id")
    if conv_id:
        args += ["--conversation-id", conv_id]
    else:
        from backend.interviewer import polyai
        for k, v in polyai.build_metadata(iv).items():
            args += ["--sip-header", f"{k}={v}"]
    args += ["-m", (text or "").strip() or "(inaudible)"]
    try:
        data = _run(args)
    except Exception as e:  # noqa: BLE001
        events.latency("polyai.chat_turn", (time.time() - t0) * 1000, iv["story_id"], ok=False)
        raise RuntimeError(str(e)[:300]) from e
    conv = (data.get("conversations") or [{}])[0]
    turns = conv.get("turns") or []
    reply = " ".join((t.get("response") or "").strip() for t in turns if t.get("response")).strip()
    ended = any(t.get("conversation_ended") for t in turns)
    ms = (time.time() - t0) * 1000
    events.latency("polyai.chat_turn", ms, iv["story_id"], ok=True)
    if not conv_id and conv.get("conversation_id"):
        db.update("interviews", interview_id, conversation_id=conv["conversation_id"], status="in_progress")
        events.emit("interview.started", "PolyAI reporter is on the line", iv["story_id"],
                    {"interview_id": interview_id, "channel": "polyai_chat",
                     "conversation_id": conv["conversation_id"], "url": conv.get("url")})
    return {"text": reply, "ended": ended, "conversation_id": conv.get("conversation_id"), "ms": int(ms)}


print(f"[polyai_chat] poly={POLY_BIN} exists={Path(POLY_BIN).exists()} project={(PROJECT_DIR / 'project.yaml').exists()} "
      f"available={available()}", flush=True)
