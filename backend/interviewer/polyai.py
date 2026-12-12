"""PolyAI outbound interview: trigger call, poll status, find conversation, fetch transcript + user-only WAV.

Two host families, do not mix them:
  config.POLYAI_BASE_URL                (api.{region}-1.platform.polyai.app)  outbound calling, X-PolyAi-Auth-Token
  config.POLYAI_CONVERSATIONS_BASE_URL  (api.{region}.poly.ai)                agents/conversations/audio, x-api-key
Every raw response is logged (no auth headers) to backend/data/polyai_debug.jsonl so unknowns can be adapted fast.
All knobs below can be overridden from .env without code changes.
"""
import json
import re
import time
from datetime import datetime, timezone

import httpx

from backend import config, db, events
from backend.interviewer import service

DEBUG_LOG = config.DATA_DIR / "polyai_debug.jsonl"

OUTBOUND_AUTH_HEADER = config.env("POLYAI_OUTBOUND_AUTH_HEADER", "X-PolyAi-Auth-Token")
CONV_AUTH_HEADER = config.env("POLYAI_CONV_AUTH_HEADER", "x-api-key")
OUTBOUND_PATH = config.env("POLYAI_OUTBOUND_PATH", "/v1/outbound-calling")
CONV_LIST_PATH = config.env("POLYAI_CONV_LIST_PATH", "/v1/agents/{agent_id}/conversations")
CONV_GET_PATH = config.env("POLYAI_CONV_GET_PATH", "/v1/agents/{agent_id}/conversations/{conversation_id}")
CONV_AUDIO_PATH = config.env("POLYAI_CONV_AUDIO_PATH", "/v1/agents/{agent_id}/conversations/{conversation_id}/audio")
COUNTRY_CODE = config.env("POLYAI_COUNTRY_CODE")                      # optional ISO alpha-2
RING_TIMEOUT_S = float(config.env("POLYAI_RING_TIMEOUT_S", "90"))      # queued/calling -> success/failure
CALL_MAX_S = float(config.env("POLYAI_CALL_MAX_S", "420"))            # longest interview we wait for
FIND_TIMEOUT_S = float(config.env("POLYAI_FIND_TIMEOUT_S", "150"))    # give up if no conversation appears
FETCH_TIMEOUT_S = float(config.env("POLYAI_FETCH_TIMEOUT_S", "180"))  # transcript/recording latency after hangup
INBOUND_WAIT_S = float(config.env("POLYAI_INBOUND_WAIT_S", "600"))    # call-in: how long we wait for the call
MATCH_SLACK_S = float(config.env("POLYAI_MATCH_SLACK_S", "90"))       # clock skew when matching by start time

STATUS_OK = {"success", "completed", "complete", "answered", "in-progress", "in_progress", "connected", "ended"}
STATUS_FAIL = {"failure", "failed", "no-answer", "no_answer", "busy", "canceled", "cancelled", "rejected", "error"}


# ---------- http + debug log ----------
def _debug(label: str, **rec) -> None:
    try:
        with open(DEBUG_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": db.now(), "label": label, **rec}, default=str)[:6000] + "\n")
    except OSError:
        pass


def _shape(v, depth=0):
    if isinstance(v, dict):
        return {k: _shape(x, depth + 1) for k, x in list(v.items())[:40]} if depth < 4 else "dict"
    if isinstance(v, list):
        return [_shape(v[0], depth + 1), f"len={len(v)}"] if v else []
    return type(v).__name__


def _request(label: str, method: str, url: str, headers: dict, story_id=None, **kw) -> httpx.Response:
    t0 = time.time()
    try:
        r = httpx.request(method, url, headers=headers, timeout=kw.pop("timeout", 30), **kw)
    except Exception as e:  # noqa: BLE001
        ms = (time.time() - t0) * 1000
        _debug(label, method=method, url=url, error=f"{type(e).__name__}: {e}", ms=int(ms))
        events.latency(f"polyai.{label}", ms, story_id, ok=False)
        raise
    ms = (time.time() - t0) * 1000
    ctype = r.headers.get("content-type", "")
    rec = {"method": method, "url": url, "params": kw.get("params"), "status": r.status_code, "ms": int(ms),
           "content_type": ctype, "bytes": len(r.content)}
    if "json" in ctype:
        try:
            body = r.json()
            rec["shape"] = _shape(body)
            rec["body"] = json.dumps(body, default=str)[:2500]
        except ValueError:
            rec["body"] = r.text[:500]
    elif not ctype.startswith("audio"):
        rec["body"] = r.text[:500]
    _debug(label, **rec)
    events.latency(f"polyai.{label}", ms, story_id, ok=r.status_code < 400)
    return r


def _outbound_headers() -> dict:
    return {OUTBOUND_AUTH_HEADER: config.POLYAI_AUTH_TOKEN, "Content-Type": "application/json"}


def _conv_headers() -> dict:
    return {CONV_AUTH_HEADER: config.POLYAI_API_KEY or config.POLYAI_AUTH_TOKEN}


def _conv_url(path: str, conversation_id: str = "") -> str:
    return config.POLYAI_CONVERSATIONS_BASE_URL + path.format(agent_id=config.POLYAI_AGENT_ID,
                                                              conversation_id=conversation_id)


def conversations_configured() -> bool:
    return bool(config.POLYAI_AGENT_ID and (config.POLYAI_API_KEY or config.POLYAI_AUTH_TOKEN))


# ---------- outbound ----------
def build_metadata(iv: dict) -> dict:
    """All values must be strings (PolyAI limit, under 26 KB total). The agent reads them as SIP headers."""
    story = db.get("stories", iv["story_id"]) or {}
    qs = list(iv.get("questions") or service.DEFAULT_QUESTIONS)
    md = {
        "interview_id": iv["id"],
        "story_id": iv["story_id"],
        "interviewee_name": story.get("target_name") or "",
        "team": story.get("target_team") or "",
        "headline": (story.get("headline") or "")[:200],
        "intro": service.INTRO,
        "questions": json.dumps(qs),
        "num_questions": str(len(qs)),
    }
    for i, q in enumerate(qs, 1):
        md[f"question_{i}"] = q
    return {k: str(v) for k, v in md.items()}


def trigger_call(iv: dict) -> str:
    """POST outbound call. Returns call_sid (OUT-...). Raises on any failure."""
    body = {"to_number": iv["to_number"], "metadata": build_metadata(iv)}
    if COUNTRY_CODE:
        body["country_code"] = COUNTRY_CODE
    r = _request("outbound_trigger", "POST", config.POLYAI_BASE_URL + OUTBOUND_PATH, _outbound_headers(),
                 iv["story_id"], json=body)
    if r.status_code >= 400:
        raise RuntimeError(f"outbound trigger HTTP {r.status_code}: {r.text[:200]}")
    data = r.json()
    call_sid = data.get("call_sid") or data.get("callSid") or data.get("sid") or data.get("id")
    if not call_sid:
        raise RuntimeError(f"no call_sid in response keys {list(data)}")
    return str(call_sid)


def call_status(call_sid: str, story_id=None) -> dict:
    r = _request("outbound_status", "GET", f"{config.POLYAI_BASE_URL}{OUTBOUND_PATH}/{call_sid}/status",
                 _outbound_headers(), story_id)
    if r.status_code >= 400:
        return {"status": f"http_{r.status_code}", "reason": r.text[:200]}
    try:
        return r.json()
    except ValueError:
        return {"status": "unparseable", "reason": r.text[:200]}


# ---------- conversations ----------
def _find_key(obj, names: set[str]):
    """First value for any of the key names, searched recursively."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in names and v:
                return v
        for v in obj.values():
            hit = _find_key(v, names)
            if hit:
                return hit
    elif isinstance(obj, list):
        for v in obj:
            hit = _find_key(v, names)
            if hit:
                return hit
    return None


def _digits(s) -> str:
    return re.sub(r"\D", "", str(s or ""))


def _ts(v) -> float | None:
    """ISO string or epoch (s or ms) -> epoch seconds."""
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return v / 1000 if v > 1e11 else float(v)
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return d.timestamp()
    except ValueError:
        return None


def _conv_id(c: dict):
    return c.get("conversationId") or c.get("conversation_id") or c.get("id")


def _conv_started(c: dict) -> float | None:
    return _ts(c.get("startedAt") or c.get("started_at") or c.get("createdAt") or c.get("created_at"))


def _conv_finished(c: dict) -> bool:
    if c.get("finishedAt") or c.get("finished_at") or c.get("endedAt") or c.get("ended_at"):
        return True
    for k in ("in_progress", "inProgress"):
        if k in c:
            return not c[k]
    return False


def list_conversations(story_id=None, limit: int = 25) -> list[dict]:
    r = _request("conv_list", "GET", _conv_url(CONV_LIST_PATH), _conv_headers(), story_id, params={"limit": limit})
    if r.status_code >= 400:
        return []
    data = r.json()
    if isinstance(data, list):
        return [c for c in data if isinstance(c, dict)]
    for k in ("conversations", "data", "items", "results"):
        if isinstance(data.get(k), list):
            return [c for c in data[k] if isinstance(c, dict)]
    return []


def match_conversation(convs: list[dict], iv: dict, triggered_at: float) -> dict | None:
    """call_sid -> conversation mapping is undocumented. Match by interview_id/call_sid anywhere in the object,
    else by callee number and start time after the trigger. Newest wins."""
    blob_hits, number_hits, time_hits = [], [], []
    want = _digits(iv.get("to_number"))[-9:]
    for c in convs:
        started = _conv_started(c)
        blob = json.dumps(c, default=str)
        if iv["id"] in blob or (iv.get("call_sid") and iv["call_sid"] in blob):
            blob_hits.append(c)
            continue
        if started is None or started < triggered_at - MATCH_SLACK_S:
            continue
        nums = [_digits(c.get(k))[-9:] for k in ("toNumber", "to_number", "fromNumber", "from_number")]
        (number_hits if want and want in nums else time_hits).append(c)
    for hits in (blob_hits, number_hits, time_hits):
        if hits:
            return max(hits, key=lambda c: _conv_started(c) or 0)
    return None


def get_conversation(conversation_id: str, story_id=None) -> dict | None:
    r = _request("conv_get", "GET", _conv_url(CONV_GET_PATH, conversation_id), _conv_headers(), story_id)
    if r.status_code >= 400:
        return None
    data = r.json()
    return data.get("conversation") if isinstance(data.get("conversation"), dict) else data


def get_audio(conversation_id: str, story_id=None) -> bytes | None:
    r = _request("conv_audio", "GET", _conv_url(CONV_AUDIO_PATH, conversation_id), _conv_headers(), story_id,
                 params={"direction": "user"}, timeout=90, follow_redirects=True)
    ctype = r.headers.get("content-type", "")
    if r.status_code >= 400 or len(r.content) < 2000 or "json" in ctype:
        return None
    return r.content


def normalise_turns(conv: dict) -> list[dict]:
    """PolyAI turns -> [Turn]. Handles {user_input, agent_response, *_datetime} and {role/speaker, text} shapes.
    Times are seconds from conversation start (same timeline as the user-only recording)."""
    raw = conv.get("turns") or conv.get("transcript") or conv.get("messages") or []
    start = _conv_started(conv)
    out: list[dict] = []

    def rel(v):
        t = _ts(v)
        if t is None:
            return None
        if start is not None and t > 1e9:
            return round(max(0.0, t - start), 2)
        return round(t, 2) if t < 1e6 else None

    def add(speaker, text, t):
        text = str(text or "").strip()
        if text:
            out.append({"speaker": speaker, "text": text, "t_start": rel(t), "t_end": None})

    for t in raw:
        if not isinstance(t, dict):
            continue
        if "user_input" in t or "agent_response" in t or "userInput" in t or "agentResponse" in t:
            u_t = t.get("user_input_datetime") or t.get("userInputDatetime") or t.get("timestamp")
            a_t = t.get("agent_response_datetime") or t.get("agentResponseDatetime") or u_t
            add("interviewee", t.get("user_input") or t.get("userInput"), u_t)
            add("agent", t.get("agent_response") or t.get("agentResponse"), a_t)
        else:
            role = str(t.get("role") or t.get("speaker") or t.get("type") or "").lower()
            speaker = "agent" if role in {"agent", "assistant", "bot", "system", "ai"} else "interviewee"
            add(speaker, t.get("text") or t.get("content") or t.get("message"),
                t.get("timestamp") or t.get("datetime") or t.get("start") or t.get("t_start"))
    for i, turn in enumerate(out[:-1]):  # best effort end time: when the next turn starts
        nxt = out[i + 1]["t_start"]
        if turn["t_start"] is not None and nxt is not None and nxt >= turn["t_start"]:
            turn["t_end"] = nxt
    return out


# ---------- full flow ----------
def _backoff(i: int) -> float:
    return min(2.0 + i * 0.75, 8.0)


def run_call(interview_id: str, verbose: bool = False) -> dict:
    """Blocking: poll the call, then pull transcript and interviewee-only WAV. On failure emits interview.failed
    and creates the browser fallback. Returns timings for scripts/test-call.py."""
    iv = db.get("interviews", interview_id)
    sid, story_id = iv["call_sid"], iv["story_id"]
    t0 = time.time()
    timings: dict = {"call_sid": sid}

    def say(msg):
        if verbose:
            print(f"[{time.time() - t0:6.1f}s] {msg}", flush=True)

    # 1. ring: queued/calling -> success/failure
    status, last, i = "", None, 0
    while time.time() - t0 < RING_TIMEOUT_S:
        st = call_status(sid, story_id)
        status = str(st.get("status") or "").lower()
        if status != last:
            say(f"status: {status} {st.get('reason') or ''}")
            last = status
        if status in STATUS_FAIL:
            fb = service.fail(interview_id, f"call {status}: {st.get('reason') or 'not answered'}", "no_answer")
            return {**timings, "ok": False, "status": status, "fallback_interview_id": fb}
        if status in STATUS_OK:
            break
        time.sleep(_backoff(i))
        i += 1
    timings["answered_s"] = round(time.time() - t0, 1)
    db.update("interviews", interview_id, status="in_progress")
    events.emit("interview.started", "Call connected, AI reporter is interviewing", story_id,
                {"interview_id": interview_id, "channel": "polyai", "call_status": status})
    conv_hint = _find_key(st, {"conversation_id", "conversationId", "conversation_sid"}) if status else None
    if not conv_hint and conversations_configured():
        try:  # PolyAI telephony docs: a call's conversation_id is its call SID (unconfirmed for outbound)
            if get_conversation(sid, story_id):
                conv_hint = sid
        except Exception:  # noqa: BLE001
            pass
    return _collect(interview_id, iv, t0, timings, conv_hint, say, FIND_TIMEOUT_S)


def run_inbound(interview_id: str, verbose: bool = False) -> dict:
    """Call-in backup (no outbound on the plan): the interviewee dials the agent's number. We wait for a new
    conversation from their number (else any new one), then pull transcript and audio exactly like outbound."""
    iv = db.get("interviews", interview_id)
    t0 = time.time()

    def say(msg):
        if verbose:
            print(f"[{time.time() - t0:6.1f}s] {msg}", flush=True)

    return _collect(interview_id, iv, t0, {"mode": "inbound"}, None, say, INBOUND_WAIT_S, inbound=True)


def _collect(interview_id: str, iv: dict, t0: float, timings: dict, conv_hint, say, find_timeout: float,
             inbound: bool = False) -> dict:
    story_id = iv["story_id"]
    if not conversations_configured():
        fb = service.fail(interview_id, "PolyAI conversations API not configured (POLYAI_AGENT_ID / POLYAI_API_KEY)")
        return {**timings, "ok": False, "fallback_interview_id": fb}

    # 2. find the conversation and wait for it to finish
    triggered_at = _ts(iv.get("created_at")) or t0
    conv_id, finished, i = conv_hint, False, 0
    deadline, find_by = time.time() + find_timeout + CALL_MAX_S, time.time() + find_timeout
    while time.time() < deadline and (conv_id or time.time() < find_by):
        if conv_id:
            conv = get_conversation(conv_id, story_id)
            if conv and (_conv_finished(conv) or (normalise_turns(conv) and "finishedAt" not in conv
                                                    and "in_progress" not in conv and "inProgress" not in conv
                                                    and time.time() - t0 > 60 and _stable(conv_id, conv))):
                finished = True
                break
        else:
            hit = match_conversation(list_conversations(story_id), iv, triggered_at)
            if hit:
                conv_id = str(_conv_id(hit))
                timings["conversation_found_s"] = round(time.time() - t0, 1)
                db.update("interviews", interview_id, conversation_id=conv_id)
                say(f"conversation: {conv_id}")
                if inbound:
                    db.update("interviews", interview_id, status="in_progress")
                    events.emit("interview.started", "Call-in connected, AI reporter is interviewing", story_id,
                                {"interview_id": interview_id, "channel": "polyai", "mode": "inbound",
                                 "conversation_id": conv_id})
                if _conv_finished(hit):
                    finished = True
                    break
        time.sleep(_backoff(i))
        i += 1
    if not conv_id:
        fb = service.fail(interview_id, "nobody called HNN in time" if inbound
                          else "could not find the PolyAI conversation for this call", "no_answer" if inbound else "failed")
        return {**timings, "ok": False, "fallback_interview_id": fb}
    timings["call_finished_s"] = round(time.time() - t0, 1)
    say(f"call finished: {finished}")

    # 3. transcript + audio, both may lag behind hangup
    turns, audio, i = [], None, 0
    deadline = time.time() + FETCH_TIMEOUT_S
    while time.time() < deadline:
        if not turns:
            conv = get_conversation(conv_id, story_id)
            turns = normalise_turns(conv) if conv else []
            if turns:
                timings["transcript_s"] = round(time.time() - t0, 1)
                db.update("interviews", interview_id, transcript=turns)
                say(f"transcript: {len(turns)} turns")
        if audio is None:
            audio = get_audio(conv_id, story_id)
            if audio:
                timings["audio_s"] = round(time.time() - t0, 1)
                say(f"audio: {len(audio)} bytes")
        if turns and audio:
            break
        time.sleep(_backoff(i))
        i += 1

    if not any(t["speaker"] == "interviewee" for t in turns):
        fb = service.fail(interview_id, "call ended without any interviewee answers", "no_answer")
        return {**timings, "ok": False, "fallback_interview_id": fb}
    if audio:
        try:
            timings["audio_path"] = service.save_audio(interview_id, audio, "polyai.wav", provider="polyai")["audio_path"]
        except Exception as e:  # noqa: BLE001
            events.emit("system", f"PolyAI audio could not be saved: {e}", story_id)
    else:
        events.emit("system", "PolyAI recording not available yet, continuing with transcript only", story_id)
    for n, t in enumerate(turns):
        who = "Reporter" if t["speaker"] == "agent" else "Interviewee"
        events.emit("interview.turn", f"{who}: {t['text'][:120]}", story_id,
                    {"interview_id": interview_id, "turn": t, "index": n})
    service.complete(interview_id)
    timings.update(ok=True, turns=len(turns), total_s=round(time.time() - t0, 1), conversation_id=conv_id)
    return timings


_last_sig: dict[str, tuple] = {}


def _stable(conv_id: str, conv: dict) -> bool:
    """No finished flag in the payload: treat as finished when the turn count stops changing for 20 s."""
    n = len(conv.get("turns") or [])
    prev = _last_sig.get(conv_id)
    now = time.time()
    if not prev or prev[0] != n:
        _last_sig[conv_id] = (n, now)
        return False
    return now - prev[1] > 20
