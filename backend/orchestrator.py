"""Glue between tips, Reporter, interviews, Editor, human decisions and production.

Plain functions and threads. Every other agent's module is imported lazily, so a missing or broken
module degrades to a rule-based fallback plus a `system` event, never a crash.
Public hooks (CONTRACT): tip_received, interview_completed, story_approved, story_edited.
"""
import importlib
import inspect
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor

from backend import config, db, events, segment, state

REPORTER_DEBOUNCE_S = 45
TTS_TIMEOUT_S = 75
IMAGE_TIMEOUT_S = 60

_reporter_lock = threading.Lock()
_reporter_guard = threading.Lock()
_last_reporter_run = 0.0
_reporter_timer: threading.Timer | None = None
_story_locks: dict[str, threading.Lock] = {}
_story_locks_guard = threading.Lock()


# ---------- small utils ----------
def background(fn, *args, **kwargs) -> threading.Thread:
    """Run blocking work off the request thread. Errors become a system event, never a crash."""
    def run():
        try:
            fn(*args, **kwargs)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            events.emit("system", f"{getattr(fn, '__name__', 'task')} failed: {e}")
    t = threading.Thread(target=run, daemon=True)
    t.start()
    return t


def _module(name: str):
    """Lazy import of another agent's module. Returns None when it is missing or broken."""
    try:
        return importlib.import_module(name)
    except ModuleNotFoundError:
        return None
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        print(f"[orchestrator] {name} failed to import: {e}", flush=True)
        return None


def _story_lock(story_id: str) -> threading.Lock:
    with _story_locks_guard:
        return _story_locks.setdefault(story_id, threading.Lock())


def _events_since(ts: str, type_: str, story_id: str | None = None) -> int:
    sql, params = "SELECT COUNT(*) AS n FROM events WHERE ts >= ? AND type = ?", [ts, type_]
    if story_id:
        sql += " AND story_id = ?"
        params.append(story_id)
    return db.query(sql, tuple(params))[0]["n"]


def _short(text: str, n: int = 110) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[: n - 3].rsplit(" ", 1)[0] + "..."


def _clean(text: str) -> str:
    return (text or "").replace("—", ",").replace("–", " to ")


def _evidence_refs(story_id: str) -> dict:
    claims = db.all("claims", "story_id=?", (story_id,), "created_at")
    sources = db.all("sources", "story_id=?", (story_id,), "created_at")
    ids = [c["id"] for c in claims]
    edges = (db.query(f"SELECT * FROM evidence WHERE claim_id IN ({','.join('?' * len(ids))})", tuple(ids))
             if ids else [])
    return {"claims": claims, "sources": sources, "edges": edges}


def add_source(story_id: str, kind: str, ref: str, timestamp=None, excerpt: str | None = None) -> str:
    """Store a source via the evidence graph when available, else straight into SQLite."""
    existing = db.all("sources", "story_id=? AND kind=? AND ref=?", (story_id, kind, ref))
    if existing:
        return existing[0]["id"]
    ts = None if timestamp is None else str(timestamp)
    graph = _module("backend.graph")
    if graph is not None:
        try:
            return graph.add_source(story_id, kind, ref, ts, excerpt)
        except Exception as e:  # noqa: BLE001
            print(f"[orchestrator] graph.add_source failed, using SQLite: {e}", flush=True)
    return db.insert("sources", id=db.new_id("src"), story_id=story_id, kind=kind, ref=ref, timestamp=ts,
                     excerpt=excerpt)["id"]


def _interviewee_turns(interview: dict) -> list[dict]:
    return [t for t in (interview.get("transcript") or [])
            if isinstance(t, dict) and t.get("speaker") == "interviewee" and (t.get("text") or "").strip()]


# ---------- Reporter ----------
def tip_received(tip_id: str) -> None:
    """Run the Reporter unless one ran in the last 45s; in that case schedule one trailing run."""
    global _reporter_timer
    with _reporter_guard:
        wait = REPORTER_DEBOUNCE_S - (time.time() - _last_reporter_run)
        if wait > 0:
            if _reporter_timer is None or not _reporter_timer.is_alive():
                _reporter_timer = threading.Timer(wait + 0.5, lambda: background(run_reporter, None, "queued tips"))
                _reporter_timer.daemon = True
                _reporter_timer.start()
                events.emit("system", f"Reporter ran recently, next run in {int(wait) + 1}s will include this tip",
                            data={"tip_id": tip_id, "wait_s": int(wait) + 1})
            return
    run_reporter(None, f"tip {tip_id}")


def run_reporter(objective: str | None = None, trigger: str = "manual") -> list[str]:
    """Run the Reporter agent over all tips. Serialised: a second caller waits for the first."""
    global _last_reporter_run
    with _reporter_lock:
        with _reporter_guard:
            _last_reporter_run = time.time()
        objective = objective or db.kv_get("objective", config.DEFAULT_OBJECTIVE)
        started, t0 = db.now(), time.time()
        mod = _module("backend.agents.reporter")
        story_ids, used_fallback, error = None, False, None
        if mod is not None and hasattr(mod, "run_reporter"):
            try:
                story_ids = list(mod.run_reporter(objective) or [])
            except Exception as e:  # noqa: BLE001
                traceback.print_exc()
                error = str(e)
        if story_ids is None:
            used_fallback = True
            events.emit("system", "Reporter agent unavailable, using rule-based triage (one story per new tip)"
                        + (f": {_short(error, 120)}" if error else ""), data={"error": error})
            story_ids = _fallback_reporter()
        ms = (time.time() - t0) * 1000
        events.latency("reporter.run", ms, ok=error is None)
        with _reporter_guard:
            _last_reporter_run = time.time()
        if used_fallback or not _events_since(started, "reporter.run"):
            n_tips = db.query("SELECT COUNT(*) AS n FROM tips")[0]["n"]
            events.emit("reporter.run",
                        f"Reporter reviewed {n_tips} tips ({trigger}) and opened {len(story_ids)} new "
                        f"{'story' if len(story_ids) == 1 else 'stories'}",
                        data={"trigger": trigger, "story_ids": story_ids, "tips": n_tips, "fallback": used_fallback,
                              "ms": int(ms)})
    for sid in story_ids:  # research and the Editor check always run; they decide whether to interview
        background(research_then_interview, sid)
    return story_ids


def research_then_interview(story_id: str) -> None:
    """The newsroom procedure: research the web first, let the Editor check the claim against it, and only
    interview when something is still unconfirmed. Research hands a story with sources to the Editor itself;
    the Editor clears it or commissions an interview with its gap questions. Nothing found online: interview."""
    added = 0
    mod = _module("backend.research")
    if mod is not None and hasattr(mod, "investigate_story"):
        try:
            added = mod.investigate_story(story_id) or 0
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            events.emit("system", f"Web research failed, going straight to interview: {_short(str(e), 120)}",
                        story_id)
    story = db.get("stories", story_id) or {}
    if not added and story.get("state") in (state.DISCOVERED, state.INVESTIGATING):
        start_interview(story_id, "Nothing on the web confirms this: the tipster is the only source")


def _fallback_reporter() -> list[str]:
    out = []
    for tip in db.all("tips", order="created_at"):
        if db.all("sources", "kind='tip' AND ref=?", (tip["id"],)):
            continue
        subject = tip.get("project") or tip.get("team") or tip.get("name") or "a hackathon team"
        who = tip.get("team") or tip.get("name") or "A team"
        story = db.insert(
            "stories", id=db.new_id("s"), headline=_clean(f"{who}: {_short(subject, 70)}"),
            summary=_clean(tip["tip"]), angle="Unverified tip, needs the founder on the record",
            reason="Rule-based triage: every new tip becomes a lead until the Reporter agent is back",
            state=state.DISCOVERED, satire=0, reinvestigations=0, target_name=tip.get("name") or "",
            target_team=tip.get("team") or "", target_phone=tip.get("phone") if tip.get("consent") else "",
            questions=[f"In one sentence, what does {subject} do?",
                       "What is the most surprising thing that happened while building it?",
                       "What can you prove works right now, and what is still held together with tape?"],
            script="", script_version=0, breaking=0)
        src = add_source(story["id"], "tip", tip["id"], None, _short(tip["tip"], 240))
        events.emit("story.discovered", f"New lead: {story['headline']}", story["id"],
                    {"tip_id": tip["id"], "sources": [src], "reason": story["reason"]})
        out.append(story["id"])
    return out


# ---------- interviews ----------
def start_interview(story_id: str, why: str = "") -> str | None:
    """Ask the interviewer service for an interview. Skips when one is already open for the story."""
    story = db.get("stories", story_id)
    if not story or story["state"] in (state.KILLED, state.ON_AIR, state.PRODUCING, state.APPROVED):
        return None
    open_ivs = db.all("interviews", "story_id=? AND status IN ('pending','calling','in_progress')", (story_id,))
    if open_ivs:
        return open_ivs[0]["id"]
    svc = _module("backend.interviewer.service")
    if svc is None or not hasattr(svc, "start_interview"):
        events.emit("system", "Interviewer unavailable: start an interview for this story from the control room",
                    story_id, {"why": why})
        return None
    if story["state"] == state.DISCOVERED:
        state.transition(story_id, state.INVESTIGATING, "system", why or "Interview requested")
    try:
        return svc.start_interview(story_id)
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        events.emit("system", f"Could not start interview: {_short(str(e), 140)}", story_id, {"why": why})
        return None


def interview_completed(interview_id: str) -> None:
    """Interview finished: store it as a source, move the story to DRAFTED, run the Editor."""
    iv = db.get("interviews", interview_id)
    if not iv:
        events.emit("system", f"interview_completed: unknown interview {interview_id}")
        return
    story_id = iv["story_id"]
    story = db.get("stories", story_id)
    if not story:
        events.emit("system", f"interview_completed: interview {interview_id} has no story")
        return
    turns = _interviewee_turns(iv)
    who = story.get("target_name") or "the interviewee"
    if not turns:
        events.emit("system", f"Interview with {who} produced no usable answers, story stays {story['state']}",
                    story_id, {"interview_id": interview_id, "status": iv.get("status")})
        return
    excerpt = _short(" ".join(t["text"] for t in turns), 280)
    src = add_source(story_id, "interview", interview_id, turns[0].get("t_start"), excerpt)
    events.emit("evidence.linked", f"Interview with {who} filed as evidence: {len(turns)} answers on the record",
                story_id, {"interview_id": interview_id, "sources": [src], "channel": iv.get("channel"),
                           "answers": len(turns)})
    if story["state"] == state.DISCOVERED:
        state.transition(story_id, state.INVESTIGATING, "system", "Interview arrived before investigation was opened")
        story = db.get("stories", story_id)
    if story["state"] == state.INVESTIGATING:
        state.transition(story_id, state.DRAFTED, "system", f"Interview with {who} completed, sending to the Editor",
                         {"interview_id": interview_id, "sources": [src]})
    elif story["state"] != state.DRAFTED:
        events.emit("system", f"Interview arrived while story is {story['state']}, evidence stored, no Editor run",
                    story_id, {"interview_id": interview_id})
        return
    run_editor(story_id, trigger="interview")


# ---------- Editor ----------
def run_editor(story_id: str, trigger: str = "interview") -> dict | None:
    """Editor review of a DRAFTED story, then apply the decision if the Editor did not already."""
    with _story_lock(story_id):
        story = db.get("stories", story_id)
        if not story or story["state"] != state.DRAFTED:
            return None
        revalidate = trigger == "human_edit"
        started, t0 = db.now(), time.time()
        mod = _module("backend.agents.editor")
        res, error, used_fallback = None, None, False
        if mod is not None and hasattr(mod, "review_story"):
            try:
                if revalidate and "revalidate" in inspect.signature(mod.review_story).parameters:
                    res = mod.review_story(story_id, revalidate=True)
                else:
                    res = mod.review_story(story_id)
            except Exception as e:  # noqa: BLE001
                traceback.print_exc()
                error = str(e)
        if not isinstance(res, dict) or res.get("decision") not in ("draft_ok", "reinvestigate", "needs_human"):
            used_fallback = True
            events.emit("system", "Editor agent unavailable, using rule-based checks (attributed quotes only)"
                        + (f": {_short(error, 120)}" if error else ""), story_id, {"error": error})
            res = _fallback_review(story_id, keep_script=revalidate)
        ms = (time.time() - t0) * 1000
        events.latency("editor.review", ms, story_id, ok=error is None)

        decision = res["decision"]
        reasons = [str(r) for r in (res.get("reasons") or [])]
        reason = _short("; ".join(reasons), 300) or decision
        ev = _evidence_refs(story_id)
        refs = {"claims": [c["id"] for c in ev["claims"]], "sources": [s["id"] for s in ev["sources"]],
                "contradicted": [c["id"] for c in ev["claims"] if c.get("status") == "contradicted"]}
        if used_fallback or not _events_since(started, "editor.decision", story_id):
            label = {"draft_ok": "Editor cleared the draft", "reinvestigate": "Editor sent the story back",
                     "needs_human": "Editor escalated to a human"}[decision]
            events.emit("editor.decision", f"{label}: {reason}", story_id,
                        {"decision": decision, "reasons": reasons, "trigger": trigger, "fallback": used_fallback,
                         "ms": int(ms), **refs})

        story = db.get("stories", story_id)
        if story["state"] == state.DRAFTED:  # the Editor module did not transition itself
            target = {"draft_ok": state.AWAITING_APPROVAL, "reinvestigate": state.INVESTIGATING,
                      "needs_human": state.NEEDS_HUMAN}[decision]
            story = state.transition(story_id, target, "editor", reason, {"decision": decision, **refs})
    if decision == "reinvestigate" and story["state"] == state.INVESTIGATING:
        start_interview(story_id, f"Editor follow-up: {_short(reason, 120)}")
    return res


def _fallback_script(story: dict) -> str:
    """Safe script without a model: the summary as an unverified tip plus attributed quotes."""
    interviews = db.all("interviews", "story_id=?", (story["id"],), "created_at")
    q = segment.best_quote(interviews)
    name = story.get("target_name") or "A founder"
    team = story.get("target_team")
    parts = [f"{story.get('headline') or 'A developing story'}."]
    if story.get("summary"):
        parts.append(f"A tip to the HNN newsroom claims: {story['summary'].rstrip('.')}.")
    if q:
        parts.append(f"{name}{' of ' + team if team else ''} told HNN: \"{q['text'].rstrip('.')}.\"")
        parts.append("HNN has that on tape. Everything else remains a claim.")
    else:
        parts.append("HNN has not yet been able to put this to the team directly.")
    return _clean(" ".join(parts))


def _fallback_review(story_id: str, keep_script: bool = False) -> dict:
    story = db.get("stories", story_id)
    ev = _evidence_refs(story_id)
    bad = {e["claim_id"] for e in ev["edges"] if e["relation"] == "CONTRADICTS"}
    bad |= {c["id"] for c in ev["claims"] if c.get("status") == "contradicted"}
    facts = [c for c in ev["claims"] if c["id"] in bad and (c.get("kind") or "fact") == "fact"]
    if facts:
        return {"decision": "reinvestigate",
                "reasons": [f"Sources conflict on \"{_short(c['text'], 80)}\" (claim {c['id']})" for c in facts[:3]]}
    if not (keep_script and (story.get("script") or "").strip()):
        db.update("stories", story_id, script=_fallback_script(story),
                  script_version=int(story.get("script_version") or 0) + 1)
    n_iv = len([s for s in ev["sources"] if s["kind"] == "interview"])
    return {"decision": "draft_ok",
            "reasons": [f"No contradicted factual claims across {len(ev['sources'])} sources",
                        f"Script only uses attributed statements ({n_iv} interview on record)"]}


def story_edited(story_id: str) -> None:
    """A human edited the story: the Editor revalidates the new version."""
    story = db.get("stories", story_id)
    if not story:
        return
    if story["state"] != state.DRAFTED:
        events.emit("system", f"Edit saved, no revalidation needed while story is {story['state']}", story_id)
        return
    run_editor(story_id, trigger="human_edit")


def human_override_draft(story_id: str, note: str = "") -> None:
    """NEEDS_HUMAN resolved as 'draft': the human vouches for it, so it goes straight to approval."""
    story = db.get("stories", story_id)
    if not story or story["state"] != state.DRAFTED:
        return
    if not (story.get("script") or "").strip():
        script = None
        mod = _module("backend.agents.editor")
        if mod is not None and hasattr(mod, "write_script"):
            try:
                script = mod.write_script(story_id)
            except Exception as e:  # noqa: BLE001
                events.emit("system", f"Editor could not write the script, using a safe template: {_short(str(e))}",
                            story_id)
        story = db.get("stories", story_id)
        if not (story.get("script") or "").strip():
            db.update("stories", story_id, script=script or _fallback_script(story),
                      script_version=int(story.get("script_version") or 0) + 1)
    state.transition(story_id, state.AWAITING_APPROVAL, "human",
                     f"Human override, draft accepted for approval{': ' + note if note else ''}")


# ---------- production ----------
def _visual_prompts(story: dict) -> list[str]:
    topic = _clean(_short(story.get("headline") or "a startup hackathon", 120))
    return [
        f"Editorial news photo illustrating: {topic}. Startup hackathon in a London coworking space, laptops, "
        f"whiteboards, focused founders",
        f"Wide shot of a busy hackathon floor at night, teams around screens, warm light, story: {topic}",
    ]


def story_approved(story_id: str) -> dict | None:
    """APPROVED -> PRODUCING -> ON_AIR. Narration and visuals run in parallel; every failure has a fallback."""
    story = db.get("stories", story_id)
    if not story:
        return None
    if story["state"] == state.AWAITING_APPROVAL:
        story = state.transition(story_id, state.APPROVED, "human", "Approved for broadcast")
    try:
        story = state.transition(story_id, state.PRODUCING, "system", "Production started")
    except state.InvalidTransition as e:
        events.emit("system", f"Production not started: {e}", story_id)
        return None
    t0 = time.time()
    script = _clean(story.get("script") or story.get("summary") or story.get("headline") or "")
    version = int(story.get("script_version") or 0)
    events.emit("production.started", f"Producing segment: narration and visuals in parallel ({len(script.split())} "
                f"words, script v{version})", story_id, {"script_version": version, "words": len(script.split())})

    narration, visual_urls = None, []
    try:
        narration, visual_urls = _produce_assets(story_id, script, version, _visual_prompts(story))
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        events.emit("system", f"Asset production failed, using fallbacks: {_short(str(e), 140)}", story_id)

    story = db.get("stories", story_id)
    if story["state"] != state.PRODUCING:  # killed while producing
        events.emit("system", f"Production finished but story is {story['state']}, not going on air", story_id)
        return None
    seg = segment.build_segment(story, narration, visual_urls)
    db.update("stories", story_id, segment=seg)
    total_ms = int((time.time() - t0) * 1000)
    events.latency("production.total", total_ms, story_id)
    events.emit("production.done",
                f"Segment ready in {total_ms / 1000:.1f}s: "
                f"{'narration audio' if seg['narration_url'] else 'browser speech fallback'}, "
                f"{len(seg['visual_urls'])} visuals, {'interview clip' if seg['interview_clip'] else 'no interview clip'}",
                story_id, {"ms": total_ms, "narration": bool(seg["narration_url"]), "visuals": len(seg["visual_urls"]),
                           "interview_clip": seg["interview_clip"], "duration_s": seg["duration_s"]})
    state.transition(story_id, state.ON_AIR, "system", "Segment produced, now on air", {"ms": total_ms})
    return seg


def _produce_assets(story_id: str, script: str, version: int, prompts: list[str]) -> tuple[dict | None, list[str]]:
    tts = _module("media.tts")
    images = _module("media.images")
    if tts is None:
        events.emit("system", "Narration module unavailable, broadcast will use browser speech", story_id)
    if images is None:
        events.emit("system", "Image module unavailable, broadcast will use studio fallback visuals", story_id)

    def call(fn, *args):
        t0 = time.time()
        try:
            try:
                res = fn(*args, story_id=story_id)
            except TypeError:
                res = fn(*args)
            return res, int((time.time() - t0) * 1000), None
        except Exception as e:  # noqa: BLE001
            return None, int((time.time() - t0) * 1000), str(e)

    pool = ThreadPoolExecutor(max_workers=4)
    f_tts = pool.submit(call, tts.narrate, script, f"{story_id}-v{version}") if tts is not None and script else None
    f_imgs = [pool.submit(call, images.visual, p, f"{story_id}-img{i}") for i, p in enumerate(prompts)] \
        if images is not None else []
    pool.shutdown(wait=False)

    narration = None
    if f_tts is not None:
        try:
            res, ms, err = f_tts.result(timeout=TTS_TIMEOUT_S)
        except Exception as e:  # noqa: BLE001  (timeout)
            res, ms, err = None, TTS_TIMEOUT_S * 1000, f"timeout: {e}"
        ok = bool(res and res.get("url"))
        events.latency("production.narration", ms, story_id, ok=ok)
        if ok:
            narration = res
            db.insert("assets", id=db.new_id("a"), story_id=story_id, kind="narration", path=res.get("path"),
                      url=res["url"], provider=res.get("provider"), latency_ms=ms, cache_key=f"{story_id}-v{version}")
            events.emit("production.asset", f"Narration ready in {ms} ms via {res.get('provider') or 'tts'}", story_id,
                        {"kind": "narration", "url": res["url"], "ms": ms, "provider": res.get("provider"),
                         "duration_s": res.get("duration_s")})
        else:
            events.emit("production.asset", "Narration failed, broadcast falls back to browser speech", story_id,
                        {"kind": "narration", "ok": False, "ms": ms, "error": _short(err or "no audio returned", 160)})

    visual_urls = []
    for i, f in enumerate(f_imgs):
        try:
            res, ms, err = f.result(timeout=IMAGE_TIMEOUT_S)
        except Exception as e:  # noqa: BLE001
            res, ms, err = None, IMAGE_TIMEOUT_S * 1000, f"timeout: {e}"
        ok = bool(res and res.get("url") and not res.get("placeholder"))
        events.latency("production.image", ms, story_id, ok=ok)
        if ok:
            visual_urls.append(res["url"])
            db.insert("assets", id=db.new_id("a"), story_id=story_id, kind="image", path=res.get("path"),
                      url=res["url"], provider=res.get("provider") or "fal", latency_ms=ms,
                      cache_key=f"{story_id}-img{i}")
            events.emit("production.asset", f"Visual {i + 1} ready in {ms} ms", story_id,
                        {"kind": "image", "url": res["url"], "ms": ms})
        else:
            events.emit("production.asset", f"Visual {i + 1} failed, using studio fallback", story_id,
                        {"kind": "image", "ok": False, "ms": ms, "error": _short(err or "placeholder image", 160)})
    return narration, visual_urls
