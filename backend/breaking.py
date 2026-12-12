"""Breaking-news pipeline: judge interview to ON_AIR in under two minutes.

POST /api/breaking/start {phone?, name?, channel?} -> {run_id, story_id, interview_id?, interview_url?, channel?}
GET  /api/breaking/{run_id} -> steps, elapsed, total, current interview (url for the QR)
GET  /api/breaking -> recent runs, newest first

Steps (each emits `breaking.step` {run_id, step, ms, ok, note}, the last one also total_ms):
call, interview, transcript, script, approval, tts, compose, on_air.

The run is event driven and its state lives in the breaking_runs row, so it survives a server reload:
  start                  -> call step, then a watcher thread waits for the interview
  interview completed    -> transcript, script, AWAITING_APPROVAL   (hook or watcher, whichever is first)
  POST /stories/x/approve -> tts, compose, ON_AIR                    (hook on orchestrator.story_approved)
The hooks are thin wrappers installed on backend.orchestrator at import time. They only act on stories with
breaking=1 and pass everything else to the original functions, so the normal flow is untouched.
Nothing here waits on TuringDB, image generation or MP4 rendering.
"""
import importlib
import inspect
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from backend import config, db, events, segment, state

router = APIRouter()

STEPS = ["call", "interview", "transcript", "script", "approval", "tts", "compose", "on_air"]
BUDGET_S = {"call": 8, "interview": 30, "transcript": 7, "script": 5, "approval": 5, "tts": 10, "compose": 8,
            "on_air": 0}
TOTAL_BUDGET_MS = 120_000

QUESTION = "What's the biggest red flag you've seen in AI startup pitches?"
PHONE_FOLLOWUP = "Interesting. Can you give our viewers one concrete example of that from a pitch you have seen?"
DEFAULT_NAME = "A judge"
JUDGE_TITLE = "Judge, Orchestra hackathon"
PLACEHOLDER_HEADLINE = "Breaking: a judge speaks"

INTERVIEW_MAX_S = 900      # watcher gives up after this, the run is marked failed
SCRIPT_TIMEOUT_S = 6.0     # editor.write_script(fast=True) has its own 4.2 s model budget
TTS_TIMEOUT_S = 10.0       # hard limit after approval, then browser speech
TTS_PROVIDER_TIMEOUT_S = 8.0

_pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="breaking")
_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()
_narr: dict[str, tuple] = {}   # story_id -> (script, future): narration prewarmed while the human reads


class StartIn(BaseModel):
    phone: str | None = None
    name: str | None = None
    channel: str | None = None


# ---------------------------------------------------------------- small utils
def _clean(text) -> str:
    return " ".join(str(text or "").replace("—", ", ").replace("–", " to ").split())


def _short(text: str, n: int = 140) -> str:
    text = _clean(text)
    return text if len(text) <= n else text[: n - 3].rsplit(" ", 1)[0] + "..."


def _lock(run_id: str) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(run_id, threading.Lock())


def _bg(fn, *args) -> None:
    def run():
        try:
            fn(*args)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            try:
                events.emit("system", f"breaking {getattr(fn, '__name__', 'task')} failed: {_short(str(e))}")
            except Exception:  # noqa: BLE001
                pass
    threading.Thread(target=run, daemon=True).start()


def _module(name: str):
    try:
        return importlib.import_module(name)
    except Exception as e:  # noqa: BLE001
        print(f"[breaking] {name} unavailable: {type(e).__name__}: {e}", flush=True)
        return None


def _epoch(iso: str) -> float:
    try:
        return datetime.fromisoformat(iso).timestamp()
    except (TypeError, ValueError):
        return time.time()


def _now_ms(run: dict) -> int:
    return max(0, int((time.time() - _epoch(run["started_at"])) * 1000))


def _run_for_story(story_id: str) -> dict | None:
    rows = db.all("breaking_runs", "story_id=?", (story_id,), "started_at DESC")
    return rows[0] if rows else None


# ---------------------------------------------------------------- step bookkeeping
def _begin(run_id: str, step: str, at_ms: int | None = None) -> None:
    run = db.get("breaking_runs", run_id)
    steps = dict(run.get("steps") or {})
    if step in steps:
        return
    steps[step] = {"start_ms": _now_ms(run) if at_ms is None else at_ms, "end_ms": None, "ok": None, "note": ""}
    db.update("breaking_runs", run_id, steps=steps)


def _end(run_id: str, step: str, ok: bool = True, note: str = "", at_ms: int | None = None,
         final: bool = False, extra: dict | None = None) -> int:
    """Close a step, persist it and emit breaking.step. Returns the step duration in ms."""
    run = db.get("breaking_runs", run_id)
    steps = dict(run.get("steps") or {})
    end = _now_ms(run) if at_ms is None else at_ms
    st = dict(steps.get(step) or {"start_ms": end})
    end = max(end, int(st.get("start_ms") or 0))
    st.update(end_ms=end, ok=bool(ok), note=_clean(note))
    steps[step] = st
    fields = {"steps": steps}
    ms = end - int(st["start_ms"])
    data = {"run_id": run_id, "step": step, "ms": ms, "ok": bool(ok), "note": st["note"], "elapsed_ms": end,
            "budget_ms": BUDGET_S.get(step, 0) * 1000, **(extra or {})}
    if final:
        fields.update(total_ms=end, status="done")
        data["total_ms"] = end
    db.update("breaking_runs", run_id, **fields)
    label = f"Breaking {step}: {ms / 1000:.1f}s" + ("" if ok else " (degraded)") + (f". {st['note']}" if st["note"] else "")
    if final:
        label += f". Total {end / 1000:.1f}s, {'inside' if end < TOTAL_BUDGET_MS else 'OVER'} the 2:00 budget"
    events.emit("breaking.step", label, run["story_id"], data)
    return ms


def _done(run: dict, step: str) -> bool:
    return ((run.get("steps") or {}).get(step) or {}).get("end_ms") is not None


def _fail(run_id: str, note: str, status: str = "failed") -> None:
    run = db.get("breaking_runs", run_id)
    if not run or run.get("status") in ("done", "failed", "killed"):
        return
    db.update("breaking_runs", run_id, status=status, total_ms=_now_ms(run))
    events.emit("system", f"Breaking run {run_id} {status}: {_short(note, 200)}", run["story_id"],
                {"run_id": run_id, "status": status})


# ---------------------------------------------------------------- interviews
def _interview_view(iv: dict | None) -> dict | None:
    if not iv:
        return None
    path = f"/interview/{iv['id']}"
    return {"id": iv["id"], "channel": iv.get("channel"), "status": iv.get("status"), "path": path,
            "url": f"{config.PUBLIC_BASE_URL}{path}", "answers": len(_answers(iv)),
            "audio": bool(iv.get("audio_path"))}


def _interviews(story_id: str) -> list[dict]:
    return db.all("interviews", "story_id=?", (story_id,), "created_at, rowid")


def _current_interview(story_id: str) -> dict | None:
    """Completed one first, else the newest open one (a failed phone call spawns a new browser interview)."""
    ivs = _interviews(story_id)
    done = [iv for iv in ivs if iv.get("status") == "completed"]
    if done:
        return done[-1]
    open_ = [iv for iv in ivs if iv.get("status") in ("pending", "calling", "in_progress")]
    return (open_ or ivs or [None])[-1]


def _answers(iv: dict) -> list[dict]:
    return [t for t in (iv.get("transcript") or [])
            if isinstance(t, dict) and t.get("speaker") == "interviewee" and (t.get("text") or "").strip()]


def _usable(text: str) -> bool:
    text = (text or "").strip()
    return len(text.split()) >= 4 and not text.startswith("(")


def _best_line(story_id: str) -> dict | None:
    """The judge's best line: the first real answer (it answers the red flag question), else the longest."""
    turns = [t for iv in _interviews(story_id) if iv.get("status") == "completed" for t in _answers(iv)
             if _usable(t["text"])]
    if not turns:
        return None
    first = turns[0]
    best = first if len(first["text"].split()) >= 6 else max(turns, key=lambda t: len(t["text"].split()))
    words = _clean(best["text"]).split()
    text = " ".join(words)
    if len(words) > 42:  # keep whole sentences inside about 42 words
        cut = " ".join(words[:42])
        stop = max(cut.rfind(". "), cut.rfind("? "), cut.rfind("! "))
        text = cut[: stop + 1] if stop > 40 else cut.rstrip(",;:") + "..."
    return {"text": text.strip().strip('"'), "turn": best}


def _start_interview(story_id: str, channel: str | None) -> dict | None:
    """Phone via the interviewer service when configured, else (or on any failure) a browser interview."""
    svc = _module("backend.interviewer.service")
    iid = None
    if svc is not None:
        for ch in ([channel, "browser"] if channel != "browser" else ["browser"]):
            try:
                iid = svc.start_interview(story_id, ch)
                break
            except Exception as e:  # noqa: BLE001
                events.emit("system", f"Breaking: interview via {ch or 'auto'} could not start, trying browser: "
                            f"{_short(str(e))}", story_id)
    if not iid:  # interviewer module missing or broken: plain browser row, the page only needs the row
        iv = db.insert("interviews", id=db.new_id("i"), story_id=story_id, channel="browser", status="pending",
                       to_number="", questions=[QUESTION], transcript=[])
        iid = iv["id"]
        events.emit("interview.requested", f"Browser interview ready: {config.PUBLIC_BASE_URL}/interview/{iid}",
                    story_id, {"interview_id": iid, "channel": "browser", "path": f"/interview/{iid}",
                               "url": f"{config.PUBLIC_BASE_URL}/interview/{iid}"})
    return db.get("interviews", iid)


def _will_phone(phone: str, channel: str | None) -> bool:
    if not phone or channel == "browser":
        return False
    svc = _module("backend.interviewer.service")
    try:
        return bool(svc and svc.polyai_configured())
    except Exception:  # noqa: BLE001
        return False


# ---------------------------------------------------------------- phase A: start + call
def start_run(phone: str | None = None, name: str | None = None, channel: str | None = None) -> dict:
    name = _clean(name) or DEFAULT_NAME
    phone = (phone or config.DEMO_PHONE_NUMBER or "").strip()
    if channel not in (None, "polyai", "twilio", "browser"):
        channel = None
    phone_call = _will_phone(phone, channel)
    story = db.insert(
        "stories", id=db.new_id("s"), headline=PLACEHOLDER_HEADLINE,
        summary="A judge at Orchestra is asked on the record for the biggest red flag in AI startup pitches.",
        angle="One attributed opinion from a judge, straight to air",
        reason="Breaking run started from the control room: one consenting source, opinion only, human approval "
               "before air",
        state=state.DISCOVERED, satire=0, reinvestigations=0, target_name=name, target_team="",
        target_phone=phone, questions=[QUESTION, PHONE_FOLLOWUP] if phone_call else [QUESTION],
        script="", script_version=0, breaking=1)
    sid = story["id"]
    run = db.insert("breaking_runs", id=db.new_id("b"), story_id=sid, phone=phone, name=name, started_at=db.now(),
                    steps={}, total_ms=None, status="running")
    rid = run["id"]
    events.emit("story.discovered", f"Breaking run started: asking {name} for the biggest AI pitch red flag", sid,
                {"run_id": rid, "breaking": True, "reason": story["reason"]})
    try:
        state.transition(sid, state.INVESTIGATING, "system", "Breaking run: interview requested", {"run_id": rid})
    except Exception as e:  # noqa: BLE001
        print(f"[breaking] could not move story to INVESTIGATING: {e}", flush=True)
    _begin(rid, "call", 0)
    out = {"run_id": rid, "story_id": sid}
    if phone_call:
        _bg(_call_then_wait, rid, channel)   # the outbound trigger is a network call, keep the request fast
    else:
        iv = _place_call(rid, channel)       # browser interview is instant: return the url for the QR
        v = _interview_view(iv) or {}
        out.update(interview_id=v.get("id"), interview_url=v.get("url"), interview_path=v.get("path"),
                   channel=v.get("channel"))
        _bg(_wait_for_interview, rid)
    return out


def _place_call(run_id: str, channel: str | None) -> dict | None:
    run = db.get("breaking_runs", run_id)
    sid = run["story_id"]
    iv = _start_interview(sid, channel)
    v = _interview_view(iv) or {}
    ch = v.get("channel") or "browser"
    wanted_phone = bool(run.get("phone")) and channel != "browser"
    if ch == "polyai_chat":
        note = "PolyAI interview ready: scan the QR"
    elif ch == "browser":
        if (db.get("stories", sid) or {}).get("questions") != [QUESTION]:
            db.update("stories", sid, questions=[QUESTION])  # the browser page adds its own contextual follow-up
            if iv:
                db.update("interviews", iv["id"], questions=[QUESTION])
        note = ("Phone channel unavailable, browser interview ready: scan the QR" if wanted_phone
                else "Browser interview ready: scan the QR")
    elif iv and not iv.get("call_sid") and ch == "polyai":
        note = f"Call-in ready: waiting for a call to HNN on {config.POLYAI_INBOUND_NUMBER}"
    else:
        note = f"Outbound call placed via {ch}"
    _end(run_id, "call", ok=(ch != "browser" or not wanted_phone), note=note,
         extra={"interview_id": v.get("id"), "channel": ch, "url": v.get("url"), "path": v.get("path")})
    _begin(run_id, "interview")
    return iv


def _call_then_wait(run_id: str, channel: str | None) -> None:
    _place_call(run_id, channel)
    _wait_for_interview(run_id)


def _wait_for_interview(run_id: str) -> None:
    """Watcher: the completion hook normally gets there first, this is the belt to its braces."""
    run = db.get("breaking_runs", run_id)
    sid = run["story_id"]
    seen_fallback = False
    deadline = time.time() + INTERVIEW_MAX_S
    while time.time() < deadline:
        run = db.get("breaking_runs", run_id)
        if not run or run.get("status") != "running" or _done(run, "interview"):
            return
        story = db.get("stories", sid)
        if not story or story["state"] == state.KILLED:
            _fail(run_id, "story was killed during the interview", "killed")
            return
        ivs = _interviews(sid)
        if any(iv.get("status") == "completed" for iv in ivs):
            time.sleep(0.4)  # give the completion hook the first go
            _after_interview(run_id)
            return
        if not seen_fallback and len(ivs) > 1 and ivs[-1].get("channel") == "browser":
            seen_fallback = True
            if ivs[-1].get("questions") != [QUESTION]:
                db.update("interviews", ivs[-1]["id"], questions=[QUESTION])
            events.emit("system", "Breaking: phone interview failed, a volunteer can answer in the browser: "
                        f"{config.PUBLIC_BASE_URL}/interview/{ivs[-1]['id']}", sid,
                        {"run_id": run_id, "interview_id": ivs[-1]["id"], "path": f"/interview/{ivs[-1]['id']}"})
        time.sleep(0.25)
    _fail(run_id, f"no interview completed within {INTERVIEW_MAX_S}s")


# ---------------------------------------------------------------- phase B: transcript, script, approval gate
def _after_interview(run_id: str) -> None:
    with _lock(run_id):
        run = db.get("breaking_runs", run_id)
        if not run or run.get("status") != "running" or _done(run, "interview"):
            return
        sid = run["story_id"]
        iv = _current_interview(sid)
        if not iv or iv.get("status") != "completed":
            return
        name = run.get("name") or DEFAULT_NAME

        # interview ends at the judge's last answer; transcript covers upload, conversion and completion
        now_ms = _now_ms(run)
        start_ms = int(((run.get("steps") or {}).get("interview") or {}).get("start_ms") or 0)
        cut_ms = now_ms
        rows = db.query("SELECT ts, data FROM events WHERE story_id=? AND type='interview.turn' ORDER BY id DESC "
                        "LIMIT 12", (sid,))
        for r in rows:
            if '"speaker": "interviewee"' in (r.get("data") or ""):
                t = int((_epoch(r["ts"]) - _epoch(run["started_at"])) * 1000)
                if start_ms < t < now_ms:
                    cut_ms = t
                break
        answers = _answers(iv)
        _begin(run_id, "interview", 0)
        _end(run_id, "interview", ok=bool(answers), at_ms=cut_ms,
             note=f"{len(answers)} answer{'s' if len(answers) != 1 else ''} from {name} via {iv.get('channel')}"
             if answers else f"No answer recorded via {iv.get('channel')}",
             extra={"interview_id": iv["id"], "channel": iv.get("channel")})

        _begin(run_id, "transcript", cut_ms)
        t_wait = time.time()
        while not iv.get("audio_path") and time.time() - t_wait < 1.5:  # audio normally lands before completion
            time.sleep(0.15)
            iv = db.get("interviews", iv["id"])
        line = _best_line(sid)
        if line:
            db.update("stories", sid, headline=f"Breaking: {name} on the biggest red flag in AI pitches")
        _end(run_id, "transcript", ok=bool(answers),
             note=f"{len(iv.get('transcript') or [])} turns, audio {'saved' if iv.get('audio_path') else 'missing'}",
             extra={"interview_id": iv["id"], "audio": bool(iv.get("audio_path"))})

        story = db.get("stories", sid)
        if story["state"] == state.KILLED:
            _fail(run_id, "story was killed before the script", "killed")
            return
        for frm, to, why in ((state.DISCOVERED, state.INVESTIGATING, "Breaking run: interview arrived"),
                             (state.INVESTIGATING, state.DRAFTED, f"Breaking run: interview with {name} completed")):
            if story["state"] == frm:
                story = state.transition(sid, to, "system", why, {"run_id": run_id, "interview_id": iv["id"]})

        _begin(run_id, "script")
        script, how = _write_script(sid, name, line)
        story = db.get("stories", sid)
        _end(run_id, "script", ok=(how == "editor"),
             note=f"{len(script.split())} words, {'Editor fast path' if how == 'editor' else 'template: ' + how}, "
                  f"attributed opinion only", extra={"words": len(script.split()), "script_version":
                                                     story.get("script_version")})
        if story["state"] == state.KILLED:
            _fail(run_id, "story was killed before approval", "killed")
            return
        if story["state"] == state.DRAFTED:
            state.transition(sid, state.AWAITING_APPROVAL, "editor",
                             f"Breaking script v{story.get('script_version')} ready: one source, attributed opinion "
                             f"only. A human must approve before air", {"run_id": run_id, "breaking": True})
        db.update("breaking_runs", run_id, status="awaiting_approval")
        _begin(run_id, "approval")
        _prewarm_narration(sid)


def _template_script(name: str, line: dict | None, has_audio: bool) -> str:
    """Deterministic fallback: quote the judge's best line with attribution, assert nothing else."""
    who = name if name != DEFAULT_NAME else "a judge at tonight's hackathon"
    Who = who[0].upper() + who[1:]
    intro = (f"Breaking news from Orchestra. HNN has just asked {who} for the biggest red flag in A I startup "
             f"pitches. ")
    if line:
        said = line["text"].rstrip()
        if said[-1:] not in ".!?":
            said += "."
        return _clean(intro + f"{Who} told HNN: \"{said}\" That is one judge's opinion, on tape and on the record. "
                      "HNN reports it as opinion, not as fact. Founders, check your slides.")
    if has_audio:
        return _clean(intro + f"{Who} answered on tape, and you are about to hear it. HNN reports it as one "
                      "judge's opinion, not as fact. Founders, check your slides.")
    return _clean(intro + "No answer was recorded before air. HNN will keep asking. Founders, check your slides "
                  "anyway.")


def _write_script(story_id: str, name: str, line: dict | None) -> tuple[str, str]:
    """editor.write_script(story_id, fast=True) under a hard timeout, else the template. Returns (script, how)."""
    why, late, fut = "no usable answer text", False, None
    if line:
        editor = _module("backend.agents.editor")
        llm = _module("backend.llm")
        if editor is None or not hasattr(editor, "write_script"):
            why = "Editor unavailable"
        elif llm is not None and hasattr(llm, "available") and not llm.available():
            why = "no model key"  # the Editor would only reach its own template, ours quotes whole sentences
        else:
            def call():
                try:
                    return editor.write_script(story_id, fast=True)
                except TypeError:
                    return editor.write_script(story_id)
            fut = _pool.submit(call)
            try:
                script = _clean(fut.result(timeout=SCRIPT_TIMEOUT_S))
                if len(script.split()) >= 12:
                    story = db.get("stories", story_id)
                    if _clean(story.get("script")) != script or not story.get("script_version"):
                        db.update("stories", story_id, script=script,
                                  script_version=int(story.get("script_version") or 0) + 1)
                    elif story.get("script") != script:
                        db.update("stories", story_id, script=script)
                    return script, "editor"
                why = "Editor returned no script"
            except Exception as e:  # noqa: BLE001  (timeout or editor error)
                late = "Timeout" in type(e).__name__
                why = f"Editor {'timed out' if late else 'failed'}"
                print(f"[breaking] write_script fallback: {type(e).__name__}: {e}", flush=True)
    story = db.get("stories", story_id)
    has_audio = any(iv.get("audio_path") for iv in _interviews(story_id))
    script = _template_script(name, line, has_audio)
    db.update("stories", story_id, script=script, script_version=int(story.get("script_version") or 0) + 1)
    if late:  # the Editor is still running: when it lands, keep the script the human is already reading
        def keep(f, script=script):
            try:
                st = db.get("stories", story_id) or {}
                if (f.exception() is None and st.get("state") in (state.DRAFTED, state.AWAITING_APPROVAL)
                        and _clean(st.get("script")) == _clean(f.result()) != _clean(script)):
                    db.update("stories", story_id, script=script, script_version=int(st.get("script_version") or 0) + 1)
            except Exception:  # noqa: BLE001
                pass
        fut.add_done_callback(keep)
    events.emit("editor.decision", f"Breaking script from the safe template ({why}): one attributed quote from "
                f"{name}, no facts asserted", story_id, {"decision": "breaking_fast", "fallback": True, "fast": True})
    return script, why


# ---------------------------------------------------------------- narration
def _narrate(script: str, cache_key: str, story_id: str) -> dict | None:
    tts = _module("media.tts")
    if tts is None or not hasattr(tts, "narrate"):
        return None
    kwargs = {}
    params = inspect.signature(tts.narrate).parameters
    if "story_id" in params:
        kwargs["story_id"] = story_id
    if "timeout" in params:
        kwargs["timeout"] = TTS_PROVIDER_TIMEOUT_S
    return tts.narrate(script, cache_key, **kwargs)


def _narration_future(story_id: str):
    story = db.get("stories", story_id)
    script = _clean(story.get("script"))
    if not script:
        return None
    cached = _narr.get(story_id)
    if cached and cached[0] == script:
        return cached[1]
    fut = _pool.submit(_narrate, script, f"{story_id}-v{int(story.get('script_version') or 0)}", story_id)
    _narr[story_id] = (script, fut)
    return fut


def _prewarm_narration(story_id: str) -> None:
    """Render narration while the human reads the script. Nothing is published before approval."""
    try:
        _narration_future(story_id)
    except Exception as e:  # noqa: BLE001
        print(f"[breaking] narration prewarm skipped: {e}", flush=True)


# ---------------------------------------------------------------- phase C: tts, compose, on air
def _produce(story_id: str) -> dict | None:
    """Runs when a breaking story is approved. Narration (hard timeout) + cached assets only, then ON_AIR."""
    run = _run_for_story(story_id)
    rid = run["id"] if run and run.get("status") in ("running", "awaiting_approval") else None
    lock = _lock(rid or f"story:{story_id}")
    with lock:
        story = db.get("stories", story_id)
        if not story:
            return None
        if story["state"] == state.AWAITING_APPROVAL:
            story = state.transition(story_id, state.APPROVED, "human", "Approved for broadcast")
        if story["state"] != state.APPROVED:
            return None
        t0 = time.time()
        if rid:
            _begin(rid, "approval")
            _end(rid, "approval", note=f"Human approved script v{story.get('script_version') or 0}")
            db.update("breaking_runs", rid, status="running")
            _begin(rid, "tts")
        story = state.transition(story_id, state.PRODUCING, "system",
                                 "Breaking production: narration plus cached studio assets, no image generation",
                                 {"run_id": rid, "breaking": True})
        script = _clean(story.get("script") or story.get("summary") or story.get("headline"))
        if script != (story.get("script") or ""):
            story = db.update("stories", story_id, script=script)
        version = int(story.get("script_version") or 0)
        events.emit("production.started", f"Breaking segment: narration only ({len(script.split())} words, script "
                    f"v{version}), visuals from cache", story_id, {"script_version": version, "breaking": True,
                                                                  "words": len(script.split())})

        # --- tts
        narration, err = None, None
        fut = _narration_future(story_id)
        if fut is None:
            err = "no script"
        else:
            try:
                res = fut.result(timeout=max(0.5, TTS_TIMEOUT_S - (time.time() - t0)))
                if res and res.get("url"):
                    narration = res
                else:
                    err = "no audio returned (TTS provider unavailable)"
            except Exception as e:  # noqa: BLE001
                err = f"timed out after {TTS_TIMEOUT_S:.0f}s" if "Timeout" in type(e).__name__ else _short(str(e), 120)
        tts_ms = int((time.time() - t0) * 1000)
        events.latency("breaking.narration", tts_ms, story_id, ok=bool(narration))
        if narration:
            db.insert("assets", id=db.new_id("a"), story_id=story_id, kind="narration", path=narration.get("path"),
                      url=narration["url"], provider=narration.get("provider"),
                      latency_ms=int(narration.get("latency_ms") or tts_ms), cache_key=f"{story_id}-v{version}")
            events.emit("production.asset", f"Narration ready via {narration.get('provider') or 'tts'}", story_id,
                        {"kind": "narration", "url": narration["url"], "ms": tts_ms,
                         "provider": narration.get("provider"), "duration_s": narration.get("duration_s")})
        else:
            events.emit("production.asset", "Narration unavailable, broadcast falls back to browser speech", story_id,
                        {"kind": "narration", "ok": False, "ms": tts_ms, "error": err})
        if rid:
            _end(rid, "tts", ok=bool(narration),
                 note=f"Narration via {narration.get('provider')}" if narration else f"Browser speech fallback: {err}",
                 extra={"narration": bool(narration)})
            _begin(rid, "compose")

        # --- compose: cached assets only (studio visuals, interview clip). No images, no MP4, no graph wait.
        story = db.get("stories", story_id)
        if story["state"] != state.PRODUCING:
            if rid:
                _fail(rid, f"story is {story['state']}, not going on air", "killed")
            return None
        try:
            seg = segment.build_segment(story, narration, None)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            events.emit("system", f"Segment builder failed, using a minimal segment: {_short(str(e))}", story_id)
            seg = _minimal_segment(story, narration)
        seg["kicker"] = "BREAKING"
        seg["lower_third"] = {"name": story.get("target_name") or DEFAULT_NAME, "title": JUDGE_TITLE}
        seg = _scrub(seg)
        db.update("stories", story_id, segment=seg)
        if rid:
            _end(rid, "compose", ok=True,
                 note=f"{len(seg.get('captions') or [])} captions, {len(seg.get('visual_urls') or [])} cached visuals, "
                      f"{'interview clip' if seg.get('interview_clip') else 'interview audio' if seg.get('interview_audio_url') else 'no interview audio'}",
                 extra={"interview_clip": seg.get("interview_clip"), "duration_s": seg.get("duration_s")})
            _begin(rid, "on_air")

        # --- on air
        prod_ms = int((time.time() - t0) * 1000)
        state.transition(story_id, state.ON_AIR, "system", "Breaking segment on air", {"ms": prod_ms, "run_id": rid})
        events.emit("production.done",
                    f"Breaking segment ready in {prod_ms / 1000:.1f}s: "
                    f"{'narration audio' if seg.get('narration_url') else 'browser speech fallback'}, "
                    f"{'interview clip' if seg.get('interview_clip') else 'no interview clip'}", story_id,
                    {"ms": prod_ms, "narration": bool(seg.get("narration_url")), "breaking": True, "run_id": rid,
                     "visuals": len(seg.get("visual_urls") or []), "interview_clip": seg.get("interview_clip"),
                     "duration_s": seg.get("duration_s")})
        if rid:
            _end(rid, "on_air", ok=True, note="Segment on air", final=True)
        _narr.pop(story_id, None)
    _bg(_file_evidence, story_id)  # graph writes after ON_AIR, mirrored async
    return seg


def _minimal_segment(story: dict, narration: dict | None) -> dict:
    script = story.get("script") or story.get("headline") or ""
    words = script.split()
    caps = [{"t": round(i / 2.6, 2), "text": " ".join(words[i:i + 9])} for i in range(0, len(words), 9)]
    return {"story_id": story["id"], "headline": story.get("headline") or "Breaking news", "kicker": "BREAKING",
            "satire": False, "lower_third": {"name": story.get("target_name") or DEFAULT_NAME, "title": JUDGE_TITLE},
            "ticker": [], "duration_s": round(len(words) / 2.6 + 0.6, 2),
            "narration_url": (narration or {}).get("url"), "interview_audio_url": None, "interview_clip": None,
            "captions": caps, "visual_urls": [], "quote": None, "script": script,
            "script_version": story.get("script_version") or 0, "built_at": db.now()}


def _scrub(obj):
    if isinstance(obj, str):
        return obj.replace("—", ", ").replace("–", " to ")
    if isinstance(obj, list):
        return [_scrub(x) for x in obj]
    if isinstance(obj, dict):
        return {k: _scrub(v) for k, v in obj.items()}
    return obj


def _file_evidence(story_id: str) -> None:
    """After ON_AIR: make sure the evidence graph has the interview source and one attributed opinion claim."""
    story = db.get("stories", story_id) or {}
    name = story.get("target_name") or DEFAULT_NAME
    done = [iv for iv in _interviews(story_id) if iv.get("status") == "completed"]
    if not done:
        return
    iv = done[-1]
    line = _best_line(story_id)
    has_claims = bool(db.all("claims", "story_id=?", (story_id,)))
    has_source = bool(db.all("sources", "story_id=? AND kind='interview'", (story_id,)))
    if has_claims and has_source:
        return
    excerpt = _short(line["text"] if line else " ".join(t["text"] for t in _answers(iv)), 280)
    ts = (line or {}).get("turn", {}).get("t_start")
    graph = _module("backend.graph")
    try:
        if graph is not None:
            src = (db.all("sources", "story_id=? AND kind='interview'", (story_id,)) or [{}])[0].get("id") \
                or graph.add_source(story_id, "interview", iv["id"], None if ts is None else str(ts), excerpt,
                                    async_mirror=True)
            if line and not has_claims:
                cid = graph.add_claim(story_id, f"{name} says: {line['text']}", "opinion", name, async_mirror=True)
                graph.link(cid, src, "SUPPORTS", async_mirror=True)
                graph.set_claim_status(cid, "supported", async_mirror=True)
        elif not has_source:
            db.insert("sources", id=db.new_id("src"), story_id=story_id, kind="interview", ref=iv["id"],
                      timestamp=None if ts is None else str(ts), excerpt=excerpt)
        events.emit("evidence.linked", f"Breaking evidence filed after air: interview with {name}, attributed opinion",
                    story_id, {"interview_id": iv["id"], "breaking": True})
    except Exception as e:  # noqa: BLE001
        print(f"[breaking] evidence filing skipped: {e}", flush=True)


# ---------------------------------------------------------------- hooks on the orchestrator
def _is_breaking(story_id: str | None) -> bool:
    return bool(story_id and (db.get("stories", story_id) or {}).get("breaking"))


def _hook_interview_completed(orig):
    def interview_completed(interview_id: str):
        iv = db.get("interviews", interview_id)
        if iv and _is_breaking(iv.get("story_id")):
            run = _run_for_story(iv["story_id"])
            if run and run.get("status") == "running":
                return _after_interview(run["id"])
            events.emit("system", "Breaking story: late interview stored, no Editor review", iv["story_id"],
                        {"interview_id": interview_id})
            return None
        return orig(interview_id)
    return interview_completed


def _hook_story_approved(orig):
    def story_approved(story_id: str):
        if _is_breaking(story_id):
            return _produce(story_id)
        return orig(story_id)
    return story_approved


def _hook_story_edited(orig):
    def story_edited(story_id: str):
        story = db.get("stories", story_id)
        if story and story.get("breaking") and story["state"] == state.DRAFTED and (story.get("script") or "").strip():
            run = _run_for_story(story_id)
            if run and run.get("status") == "awaiting_approval":
                state.transition(story_id, state.AWAITING_APPROVAL, "editor",
                                 f"Breaking run: human edit saved as v{story.get('script_version')}, the human editor "
                                 f"owns this wording, awaiting approval again", {"run_id": run["id"]})
                _prewarm_narration(story_id)
                return None
        return orig(story_id)
    return story_edited


def install_hooks() -> bool:
    """Wrap orchestrator.interview_completed / story_approved / story_edited for breaking stories. Idempotent.
    Callers look these up on the module at call time (routes_core, interviewer.service), so wrapping is enough."""
    orch = _module("backend.orchestrator")
    if orch is None:
        return False
    for attr, wrap in (("interview_completed", _hook_interview_completed), ("story_approved", _hook_story_approved),
                       ("story_edited", _hook_story_edited)):
        fn = getattr(orch, attr, None)
        if fn is None or getattr(fn, "_breaking_hook", False):
            continue
        wrapped = wrap(fn)
        wrapped._breaking_hook = True
        wrapped.__wrapped__ = fn
        wrapped.__name__ = attr
        setattr(orch, attr, wrapped)
    return True


HOOKS_INSTALLED = install_hooks()


def _warm() -> None:
    """Cold imports cost seconds on this laptop (anthropic, fal). Pay that at startup, not inside a timed run."""
    for name in ("backend.agents.editor", "anthropic", "media.tts", "fal_client", "backend.interviewer.service",
                 "backend.graph"):
        try:
            importlib.import_module(name)
        except Exception:  # noqa: BLE001
            pass


threading.Thread(target=_warm, daemon=True).start()


# ---------------------------------------------------------------- HTTP
def run_view(run: dict) -> dict:
    steps = run.get("steps") or {}
    finished = run.get("status") in ("done", "failed", "killed")
    elapsed = int(run["total_ms"]) if finished and run.get("total_ms") is not None else _now_ms(run)
    out_steps, current = [], None
    for name in STEPS:
        st = steps.get(name)
        if not st:
            continue
        end = st.get("end_ms")
        if end is None and current is None and not finished:
            current = name
        out_steps.append({"step": name, "start_ms": st.get("start_ms"), "end_ms": end,
                          "ms": (end if end is not None else elapsed) - int(st.get("start_ms") or 0),
                          "running": end is None and not finished, "ok": st.get("ok"), "note": st.get("note") or "",
                          "budget_ms": BUDGET_S[name] * 1000})
    story = db.get("stories", run["story_id"]) or {}
    return {"run_id": run["id"], "id": run["id"], "story_id": run["story_id"], "status": run.get("status"),
            "name": run.get("name"), "started_at": run.get("started_at"), "steps": out_steps,
            "current_step": current, "elapsed_ms": elapsed, "total_ms": run.get("total_ms") if finished else None,
            "budget_ms": TOTAL_BUDGET_MS, "within_budget": elapsed < TOTAL_BUDGET_MS,
            "story_state": story.get("state"), "headline": story.get("headline"), "script": story.get("script"),
            "interview": _interview_view(_current_interview(run["story_id"])), "hooks": HOOKS_INSTALLED}


@router.post("/api/breaking/start")
def start(body: StartIn | None = None):
    body = body or StartIn()
    return start_run(body.phone, body.name, body.channel)


@router.get("/api/breaking")
def list_runs(limit: int = 10):
    return [run_view(r) for r in db.all("breaking_runs", order="started_at DESC")[:limit]]


@router.get("/api/breaking/{run_id}")
def get_run(run_id: str):
    run = db.get("breaking_runs", run_id)
    if not run:
        raise HTTPException(404, "no such breaking run")
    return run_view(run)
