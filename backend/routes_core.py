"""Core HTTP routes: mission, reporter, human decisions (approve, kill, edit, resolve), broadcast queue.
Mounted by app.py. Long work runs in background threads via orchestrator.background."""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from backend import db, events, orchestrator, progress, segment, state

router = APIRouter()


class MissionIn(BaseModel):
    objective: str


class KillIn(BaseModel):
    reason: str = ""


class EditIn(BaseModel):
    headline: str | None = None
    script: str | None = None


class ResolveIn(BaseModel):
    action: str
    note: str = ""


def _clean(text: str) -> str:
    return text.replace("—", ",").replace("–", " to ").strip()


def _story(sid: str) -> dict:
    s = db.get("stories", sid)
    if not s:
        raise HTTPException(404, "no such story")
    return s


def _transition(sid: str, to: str, reason: str, data: dict | None = None) -> dict:
    try:
        return state.transition(sid, to, "human", reason, data)
    except state.InvalidTransition as e:
        raise HTTPException(409, str(e))


@router.post("/api/mission")
def set_mission(m: MissionIn):
    objective = _clean(m.objective)
    if not objective:
        raise HTTPException(400, "objective is empty")
    db.kv_set("objective", objective)
    events.emit("system", f"Mission set: {objective[:160]}", data={"objective": objective})
    orchestrator.background(orchestrator.run_reporter, objective, "new mission")
    return {"ok": True, "objective": objective}


@router.post("/api/reporter/run")
def reporter_run():
    orchestrator.background(orchestrator.run_reporter, None, "manual")
    return {"ok": True}


@router.post("/api/stories/{sid}/approve")
def approve(sid: str):
    s = _story(sid)
    if s["state"] != state.AWAITING_APPROVAL:
        raise HTTPException(409, f"story is {s['state']}, approval needs AWAITING_APPROVAL")
    if not (s.get("script") or "").strip():
        raise HTTPException(409, "story has no script to approve")
    s = _transition(sid, state.APPROVED, f"Approved script v{s.get('script_version') or 0} for broadcast",
                    {"approved_version": s.get("script_version") or 0})
    orchestrator.background(orchestrator.story_approved, sid)
    return s


@router.post("/api/stories/{sid}/kill")
def kill(sid: str, body: KillIn | None = None):
    _story(sid)
    reason = _clean(body.reason) if body and body.reason else "Killed by the human editor"
    return _transition(sid, state.KILLED, reason)


@router.post("/api/stories/{sid}/edit")
def edit(sid: str, body: EditIn):
    s = _story(sid)
    if s["state"] in (state.APPROVED, state.PRODUCING, state.ON_AIR, state.KILLED):
        raise HTTPException(409, f"story is {s['state']}, it can no longer be edited")
    fields, changed = {}, []
    if body.headline is not None and _clean(body.headline) and _clean(body.headline) != (s.get("headline") or ""):
        fields["headline"] = _clean(body.headline)
        changed.append("headline")
    if body.script is not None and _clean(body.script) and _clean(body.script) != (s.get("script") or ""):
        fields["script"] = _clean(body.script)
        changed.append("script")
    if not changed:
        return s
    fields["script_version"] = int(s.get("script_version") or 0) + 1
    s = db.update("stories", sid, **fields)
    events.emit("story.edited", f"Human edited {' and '.join(changed)}, now v{fields['script_version']}", sid,
                {"actor": "human", "changed": changed, "script_version": fields["script_version"]})
    if s["state"] == state.AWAITING_APPROVAL:
        s = _transition(sid, state.DRAFTED, "Human edit invalidated the pending approval, Editor will revalidate",
                        {"changed": changed})
    if s["state"] == state.DRAFTED:
        orchestrator.background(orchestrator.story_edited, sid)
    return s


@router.post("/api/stories/{sid}/resolve")
def resolve(sid: str, body: ResolveIn):
    s = _story(sid)
    if s["state"] != state.NEEDS_HUMAN:
        raise HTTPException(409, f"story is {s['state']}, resolve needs NEEDS_HUMAN")
    note = _clean(body.note)
    if body.action == "investigate":
        s = _transition(sid, state.INVESTIGATING, note or "Human asked for another investigation")
        orchestrator.background(orchestrator.start_interview, sid, "Human asked for another investigation")
    elif body.action == "draft":
        s = _transition(sid, state.DRAFTED, note or "Human accepted the draft")
        orchestrator.background(orchestrator.human_override_draft, sid, note)
    elif body.action == "kill":
        s = _transition(sid, state.KILLED, note or "Killed by the human editor")
    else:
        raise HTTPException(400, "action must be investigate, draft or kill")
    return s


@router.post("/api/stories/{sid}/research")
def research_story(sid: str):
    if not db.get("stories", sid):
        raise HTTPException(404, "no such story")
    orchestrator.background(orchestrator.research_then_interview, sid)
    return {"started": True}


@router.post("/api/stories/{sid}/review")
def review(sid: str):
    """Ask the Editor to review a DRAFTED story now (demo button for seeded stories)."""
    s = _story(sid)
    if s["state"] != state.DRAFTED:
        raise HTTPException(409, f"story is {s['state']}, review needs DRAFTED")
    orchestrator.background(orchestrator.run_editor, sid, "manual")
    return {"ok": True}


@router.get("/api/broadcast/queue")
def broadcast_queue():
    out = []
    for s in db.all("stories", "state='ON_AIR'", (), "updated_at DESC"):
        seg = s.get("segment")
        if not isinstance(seg, dict):
            continue
        seg["ticker"] = segment.ticker_lines(s["id"])  # keep the ticker current
        out.append(seg)
    return out


@router.get("/api/stories/{sid}/progress")
def story_progress(sid: str):
    out = progress.story_progress(sid)
    if out is None:
        raise HTTPException(404, "no such story")
    return out


@router.get("/api/tips/{tid}/progress")
def tip_progress(tid: str):
    out = progress.tip_progress(tid)
    if out is None:
        raise HTTPException(404, "no such tip")
    return out
