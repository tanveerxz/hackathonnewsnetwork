"""Interview service: start (polyai -> twilio -> browser), turns, audio, follow-up, completion hook."""
import importlib
import json
import subprocess
import threading
import time
import traceback
from pathlib import Path

from backend import config, db, events

INTRO = "I'm an AI reporter from HNN, this interview may be broadcast."
OUTRO = "Thank you for talking to HNN. You may be on air tonight."
DEFAULT_QUESTIONS = [
    "In one sentence, what are you building today?",
    "What has surprised you most so far?",
    "Why should the judges remember your project tonight?",
]
CANNED_FOLLOWUP = "Interesting. What is the one thing you would want our viewers to remember about that?"
TERMINAL = {"completed", "failed", "no_answer"}


def _bg(fn, *args):
    def run():
        try:
            fn(*args)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            events.emit("system", f"interviewer {getattr(fn, '__name__', 'task')} failed: {e}")
    threading.Thread(target=run, daemon=True).start()


# ---------- helpers ----------
def story_questions(story: dict | None) -> list[str]:
    qs = (story or {}).get("questions") or []
    if isinstance(qs, str):
        try:
            qs = json.loads(qs)
        except ValueError:
            qs = [qs]
    qs = [str(q).strip().replace("—", ", ") for q in qs if str(q).strip()]
    return (qs or DEFAULT_QUESTIONS)[:3]


def interview_path(interview_id: str) -> str:
    return f"/interview/{interview_id}"


def interview_url(interview_id: str) -> str:
    return f"{config.PUBLIC_BASE_URL}{interview_path(interview_id)}"


def view(iv: dict) -> dict:
    """Interview row plus what the page and dashboard need."""
    story = db.get("stories", iv["story_id"]) or {}
    out = dict(iv)
    out["transcript"] = iv.get("transcript") or []
    out["questions"] = iv.get("questions") or []
    out.update(intro=INTRO, outro=OUTRO, url=interview_url(iv["id"]), path=interview_path(iv["id"]),
               interviewee_name=story.get("target_name") or "", team=story.get("target_team") or "",
               headline=story.get("headline") or "")
    if iv.get("channel") == "polyai_chat":
        out["mode"] = "polyai_chat"  # the page relays each answer to the live PolyAI agent
    elif iv.get("channel") == "polyai" and not iv.get("call_sid"):
        out["mode"] = "inbound"
        out["dial_number"] = config.POLYAI_INBOUND_NUMBER  # the page shows "Call HNN on ..."
    return out


def polyai_configured() -> bool:
    return bool(config.POLYAI_AUTH_TOKEN and config.POLYAI_BASE_URL)


def polyai_inbound_configured() -> bool:
    """Call-in backup: we know the agent's number and can read its conversations."""
    return bool(config.POLYAI_INBOUND_NUMBER and config.POLYAI_AGENT_ID
                and (config.POLYAI_API_KEY or config.POLYAI_AUTH_TOKEN))


def polyai_chat_ok() -> bool:
    try:
        from backend.interviewer import polyai_chat
        return polyai_chat.available()
    except Exception as e:  # noqa: BLE001
        print(f"[interviewer] polyai_chat unavailable: {type(e).__name__}: {e}", flush=True)
        return False


def twilio_configured() -> bool:
    return bool(config.TWILIO_ACCOUNT_SID and config.TWILIO_AUTH_TOKEN and config.TWILIO_FROM_NUMBER)


def _create(story: dict, channel: str, to_number: str = "") -> dict:
    iv = db.insert("interviews", id=db.new_id("i"), story_id=story["id"], channel=channel,
                   status="pending" if channel in ("browser", "polyai_chat") else "calling", to_number=to_number,
                   questions=story_questions(story), transcript=[])
    who = story.get("target_name") or "the interviewee"
    if channel == "browser":
        summary = f"Browser interview ready for {who}: {interview_url(iv['id'])}"
    elif channel == "polyai_chat":
        summary = f"PolyAI interview ready for {who}: {interview_url(iv['id'])}"
    elif channel == "polyai" and not polyai_configured():
        summary = f"Waiting for {who} to call HNN on {config.POLYAI_INBOUND_NUMBER}"
    else:
        summary = f"Calling {who} by phone via {channel}"
    events.emit("interview.requested", summary, story["id"],
                {"interview_id": iv["id"], "channel": channel, "url": interview_url(iv["id"]),
                 "path": interview_path(iv["id"])})
    return iv


# ---------- start ----------
def start_interview(story_id: str, channel: str | None = None) -> str:
    """polyai (if configured and a phone is known) -> twilio (stub) -> browser. Returns interview_id.
    A phone channel that fails later emits interview.failed and creates a browser interview automatically."""
    story = db.get("stories", story_id)
    if not story:
        raise ValueError(f"no such story {story_id}")
    phone = (story.get("target_phone") or "").strip()
    order = [channel] if channel else ["polyai", "twilio", "browser"]
    if "browser" not in order:
        order.append("browser")
    for ch in order:
        if ch == "polyai" and polyai_configured() and phone:
            iv = _create(story, "polyai", phone)
            try:
                from backend.interviewer import polyai
                call_sid = polyai.trigger_call(iv)
                db.update("interviews", iv["id"], call_sid=call_sid)
                events.emit("interview.started", "PolyAI call placed, phone is ringing", story_id,
                            {"interview_id": iv["id"], "channel": "polyai", "call_sid": call_sid})
                _bg(polyai.run_call, iv["id"])
                return iv["id"]
            except Exception as e:  # noqa: BLE001
                fail(iv["id"], f"PolyAI call could not be placed: {e}", fallback=False)
        elif ch == "polyai" and not polyai_configured() and polyai_inbound_configured():
            # no outbound on our PolyAI plan: the interviewee calls the agent, we pick the conversation up after
            iv = _create(story, "polyai", phone)
            from backend.interviewer import polyai
            _bg(polyai.run_inbound, iv["id"])
            return iv["id"]
        elif ch == "polyai" and polyai_chat_ok():
            # no phone line: the PolyAI agent runs the interview through the browser page
            return _create(story, "polyai_chat")["id"]
        elif ch == "twilio" and twilio_configured() and phone:
            # Stub: Twilio is lowest priority and not implemented. Falls through to browser.
            events.emit("system", "Twilio interview channel is not implemented, using browser", story_id)
        elif ch == "browser":
            return _create(story, "browser")["id"]
    return _create(story, "browser")["id"]


def fail(interview_id: str, error: str, status: str = "failed", fallback: bool = True) -> str | None:
    """Mark failed, emit interview.failed, optionally create the browser fallback. Returns fallback id."""
    iv = db.get("interviews", interview_id)
    if not iv or iv["status"] in TERMINAL:
        return None
    db.update("interviews", interview_id, status=status, error=error[:500], completed_at=db.now())
    events.emit("interview.failed", f"Interview via {iv['channel']} failed ({status}): {error[:140]}", iv["story_id"],
                {"interview_id": interview_id, "channel": iv["channel"], "status": status})
    if fallback and iv["channel"] != "browser":
        story = db.get("stories", iv["story_id"])
        if story:
            return _create(story, "browser")["id"]
    return None


# ---------- turns ----------
def add_turn(interview_id: str, speaker: str, text: str, t_start=None, t_end=None) -> dict:
    iv = db.get("interviews", interview_id)
    if not iv:
        raise KeyError(interview_id)
    speaker = "agent" if speaker == "agent" else "interviewee"
    turn = {"speaker": speaker, "text": (text or "").strip(), "t_start": t_start, "t_end": t_end}
    transcript = list(iv.get("transcript") or [])
    transcript.append(turn)
    fields = {"transcript": transcript}
    if iv["status"] == "pending":
        fields["status"] = "in_progress"
        events.emit("interview.started", "Browser interview started", iv["story_id"],
                    {"interview_id": interview_id, "channel": iv["channel"]})
    db.update("interviews", interview_id, **fields)
    who = "Reporter" if speaker == "agent" else "Interviewee"
    events.emit("interview.turn", f"{who}: {turn['text'][:120]}", iv["story_id"],
                {"interview_id": interview_id, "turn": turn, "index": len(transcript) - 1})
    return turn


# ---------- audio ----------
def to_wav(src: Path, dst: Path) -> None:
    """Any container ffmpeg can read (webm/ogg/mp4/wav) -> 48 kHz mono 16 bit WAV."""
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-vn", "-ar", "48000", "-ac", "1",
                        "-c:a", "pcm_s16le", str(dst)], capture_output=True, text=True, timeout=120)
    if r.returncode != 0 or not dst.exists() or dst.stat().st_size < 100:
        raise RuntimeError(f"ffmpeg failed: {r.stderr.strip()[-300:]}")


def transcribe(interview_id: str, data: bytes, filename: str = "") -> str:
    """One answer clip -> text with fal (Wizper, Whisper as backup). Used when the phone's own speech recognition
    hears nothing (iPhones often refuse recognition while the mic is being recorded)."""
    import tempfile
    iv = db.get("interviews", interview_id) or {}
    ext = (Path(filename).suffix or ".webm") if filename else ".webm"
    with tempfile.TemporaryDirectory() as d:
        src, wav = Path(d) / f"in{ext}", Path(d) / "stt16k.wav"
        src.write_bytes(data)
        # 16 kHz mono keeps the upload small: speech models resample to this anyway
        r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-vn", "-ar", "16000", "-ac", "1",
                            "-c:a", "pcm_s16le", str(wav)], capture_output=True, text=True, timeout=60)
        if r.returncode != 0 or not wav.exists():
            to_wav(src, wav)
        from media import fal_util
        import fal_client
        url = fal_client.SyncClient(key=config.FAL_KEY).upload_file(str(wav))
        for endpoint, args in (("fal-ai/elevenlabs/speech-to-text", {"audio_url": url, "language_code": "eng"}),
                               ("fal-ai/wizper", {"audio_url": url, "task": "transcribe", "language": "en"})):
            try:
                res, _ = fal_util.call(endpoint, args, iv.get("story_id"), timeout=30)
                text = (res.get("text") or " ".join(c.get("text", "") for c in res.get("chunks") or [])).strip()
                return text
            except Exception as e:  # noqa: BLE001
                print(f"[interviewer] {endpoint} failed: {e}", flush=True)
    return ""


def save_audio(interview_id: str, data: bytes, filename: str = "", provider: str = "browser") -> dict:
    """Store interviewee-only audio as WAV under backend/data/media and register an interview_audio asset."""
    iv = db.get("interviews", interview_id)
    if not iv:
        raise KeyError(interview_id)
    if not data:
        raise ValueError("empty audio")
    t0 = time.time()
    ext = (Path(filename).suffix or ".bin").lower()
    if ext not in {".webm", ".ogg", ".mp4", ".m4a", ".wav", ".mp3", ".aac", ".bin"}:
        ext = ".bin"
    raw = config.MEDIA_DIR / f"interview_{interview_id}_raw{ext}"
    wav = config.MEDIA_DIR / f"interview_{interview_id}.wav"
    raw.write_bytes(data)
    try:
        to_wav(raw, wav)
    finally:
        raw.unlink(missing_ok=True)
    ms = int((time.time() - t0) * 1000)
    url = f"/files/media/{wav.name}"
    db.update("interviews", interview_id, audio_path=str(wav))
    db.query("DELETE FROM assets WHERE story_id=? AND kind='interview_audio' AND cache_key=?",
             (iv["story_id"], interview_id))
    asset = db.insert("assets", id=db.new_id("a"), story_id=iv["story_id"], kind="interview_audio", path=str(wav),
                      url=url, provider=provider, latency_ms=ms, cache_key=interview_id)
    events.latency("interview.audio_to_wav", ms, iv["story_id"])
    return {"audio_path": str(wav), "url": url, "asset_id": asset["id"]}


# ---------- follow-up ----------
def _clean(q: str) -> str:
    q = (q or "").replace("—", ", ").replace("–", ", ").strip().strip('"').strip()
    return q.splitlines()[0].strip() if q else ""


def followup(interview_id: str) -> str:
    """One contextual follow-up question from the answers so far. Never raises; falls back to a canned line."""
    iv = db.get("interviews", interview_id)
    if not iv:
        raise KeyError(interview_id)
    story = db.get("stories", iv["story_id"]) or {}
    answers = [t for t in (iv.get("transcript") or []) if t.get("speaker") == "interviewee" and t.get("text")]
    if not answers:
        return CANNED_FOLLOWUP
    convo = "\n".join(f"{'REPORTER' if t['speaker'] == 'agent' else 'INTERVIEWEE'}: {t['text']}"
                      for t in (iv.get("transcript") or []) if t.get("text"))
    system = ("You are a sharp, friendly TV news reporter for HNN, the Hackathon News Network, interviewing a "
              "hackathon participant live. Write ONE short follow-up question (max 22 words) that digs into the most "
              "specific or surprising thing the interviewee said. Spoken English, no preamble, no em dashes, "
              "no quotes. Do not repeat a question already asked.")
    user = f"Story: {story.get('headline') or 'hackathon project'}\n\nInterview so far:\n{convo}\n\nFollow-up question:"
    t0 = time.time()
    q = ""
    try:
        try:
            llm = importlib.import_module("backend.llm")
        except Exception:  # noqa: BLE001
            llm = None
        if llm and hasattr(llm, "complete_text"):
            q = llm.complete_text(config.MODEL_FAST, system, user, name="llm.followup", story_id=iv["story_id"],
                                  timeout=8.0, max_tokens=150, effort="low")
        elif llm and hasattr(llm, "complete_json"):
            q = (llm.complete_json(config.MODEL_FAST, system, user, '{"question": "string"}', name="llm.followup",
                                   story_id=iv["story_id"], timeout=8.0) or {}).get("question", "")
        elif config.ANTHROPIC_API_KEY:
            import anthropic
            client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY, timeout=8.0, max_retries=0)
            msg = client.messages.create(model=config.MODEL_FAST, max_tokens=120, system=system,
                                         messages=[{"role": "user", "content": user}])
            q = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
            events.latency("llm.followup", (time.time() - t0) * 1000, iv["story_id"])
    except Exception as e:  # noqa: BLE001
        print(f"[interviewer] followup fell back to canned: {type(e).__name__}", flush=True)
    q = _clean(q if isinstance(q, str) else "")
    return q if 8 <= len(q) <= 240 else CANNED_FOLLOWUP


# ---------- completion ----------
def complete(interview_id: str) -> dict:
    """Mark completed once, emit interview.completed, then fire the orchestrator hook in the background."""
    iv = db.get("interviews", interview_id)
    if not iv:
        raise KeyError(interview_id)
    if iv["status"] == "completed":
        return iv
    iv = db.update("interviews", interview_id, status="completed", completed_at=db.now(), error=None)
    turns = iv.get("transcript") or []
    n = sum(1 for t in turns if t.get("speaker") == "interviewee")
    events.emit("interview.completed",
                f"Interview completed via {iv['channel']}: {n} answers, audio {'saved' if iv.get('audio_path') else 'missing'}",
                iv["story_id"], {"interview_id": interview_id, "channel": iv["channel"], "turns": len(turns),
                                 "audio_path": iv.get("audio_path")})
    _bg(on_complete, interview_id)
    return iv


def on_complete(interview_id: str) -> None:
    try:
        orch = importlib.import_module("backend.orchestrator")
    except ModuleNotFoundError:
        return
    if hasattr(orch, "interview_completed"):
        orch.interview_completed(interview_id)
