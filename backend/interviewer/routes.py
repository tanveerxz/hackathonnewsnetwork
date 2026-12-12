"""Interviewer HTTP routes (mounted by backend/app.py)."""
from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel

from backend import db
from backend.interviewer import service

router = APIRouter(prefix="/api")


class StartIn(BaseModel):
    channel: str | None = None


class TurnIn(BaseModel):
    speaker: str
    text: str
    t_start: float | None = None
    t_end: float | None = None


def _iv(iid: str) -> dict:
    iv = db.get("interviews", iid)
    if not iv:
        raise HTTPException(404, "no such interview")
    return iv


@router.post("/stories/{sid}/interview")
def start(sid: str, body: StartIn | None = None):
    if not db.get("stories", sid):
        raise HTTPException(404, "no such story")
    channel = body.channel if body else None
    if channel not in (None, "polyai", "twilio", "browser"):
        raise HTTPException(400, "channel must be polyai, twilio or browser")
    return service.view(_iv(service.start_interview(sid, channel)))


@router.get("/interviews/{iid}")
def get(iid: str):
    return service.view(_iv(iid))


@router.post("/interviews/{iid}/turn")
def turn(iid: str, t: TurnIn):
    _iv(iid)
    if not t.text.strip():
        raise HTTPException(400, "empty turn")
    return {"ok": True, "turn": service.add_turn(iid, t.speaker, t.text, t.t_start, t.t_end)}


@router.post("/interviews/{iid}/followup")
def followup(iid: str):
    _iv(iid)
    return {"question": service.followup(iid)}


@router.post("/interviews/{iid}/audio")
async def audio(iid: str, file: UploadFile = File(...)):
    _iv(iid)
    data = await file.read()
    try:
        return {"ok": True, **service.save_audio(iid, data, file.filename or "")}
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, f"could not process audio: {e}") from e


@router.post("/interviews/{iid}/complete")
def complete(iid: str):
    _iv(iid)
    return service.view(service.complete(iid))
