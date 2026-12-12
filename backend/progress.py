"""The newsroom procedure as a step list, for the control room and for the tipster's phone.

Tip -> Research -> Editor check -> Interview (only when needed) -> Editor verdict -> Producer.
Each step: {key, label, status: done|active|todo|skipped|failed, detail}. Built from the story row, its
interviews and its event log, so it always shows what really happened."""
from backend import db, state

OPEN_IV = ("pending", "calling", "in_progress")


def _short(text: str | None, n: int = 140) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def _step(key, label, status="todo", detail=""):
    return {"key": key, "label": label, "status": status, "detail": detail}


def story_progress(story_id: str) -> dict | None:
    story = db.get("stories", story_id)
    if not story:
        return None
    st = story.get("state")
    evs = db.all("events", "story_id=?", (story_id,), "id")
    ivs = db.all("interviews", "story_id=?", (story_id,), "created_at, rowid")
    tips = db.all("sources", "story_id=? AND kind='tip'", (story_id,), "created_at, rowid")
    tip = db.get("tips", tips[0]["ref"]) if tips else None
    research = [e for e in evs if e["type"] == "research.done"]
    decisions = [e for e in evs if e["type"] == "editor.decision"]
    web = db.all("sources", "story_id=? AND kind='web'", (story_id,))
    closed = st in (state.KILLED,)

    steps = [_step("tip", "Tip in", "done", _short((tip or {}).get("tip") or story.get("summary"), 120))]

    # Research
    if research:
        d = research[-1].get("data") or {}
        n = len(d.get("results") or web)
        steps.append(_step("research", "Web research", "done",
                           f"{n} source{'s' if n != 1 else ''} found" if n else "Nothing online: the tip is the only source"))
    elif web:
        steps.append(_step("research", "Web research", "done", f"{len(web)} sources found"))
    elif st in (state.DISCOVERED, state.INVESTIGATING) and not ivs and not closed:
        steps.append(_step("research", "Web research", "active", "Searching the news and the web"))
    else:
        steps.append(_step("research", "Web research", "skipped", "Not run"))

    # Editor first check: a decision made before any interview finished
    first_iv_done = next((iv for iv in ivs if iv.get("status") == "completed"), None)
    pre = [e for e in decisions if not first_iv_done or e["ts"] < (first_iv_done.get("completed_at") or "")]
    post = [e for e in decisions if e not in pre]
    if pre:
        dd = pre[0].get("data") or {}
        label = {"draft_ok": "Confirmed by the web", "reinvestigate": "Gaps found, interview needed",
                 "needs_human": "Escalated to the producer"}.get(dd.get("decision"), "Checked")
        steps.append(_step("check", "Editor fact check", "done", label))
    elif web and st == state.DRAFTED and not ivs:
        steps.append(_step("check", "Editor fact check", "active", "Checking every claim against the sources"))
    elif ivs or post:
        steps.append(_step("check", "Editor fact check", "skipped", "Went straight to the interview"))
    elif research and not web:
        steps.append(_step("check", "Editor fact check", "skipped", "Nothing online to check against"))
    else:
        steps.append(_step("check", "Editor fact check"))

    # Interview
    iv = ivs[-1] if ivs else None
    q = ((iv or {}).get("questions") or story.get("questions") or [None])[0]
    cleared_early = pre and (pre[0].get("data") or {}).get("decision") == "draft_ok" and not ivs
    if iv and iv.get("status") == "completed":
        n = sum(1 for t in iv.get("transcript") or [] if t.get("speaker") == "interviewee")
        steps.append(_step("interview", "Interview", "done", f"{n} answer{'s' if n != 1 else ''} on the record"))
    elif iv and iv.get("status") in OPEN_IV:
        who = story.get("target_name") or "the tipster"
        msg = f"Live with {who}" if iv["status"] == "in_progress" else f"Waiting for {who} to answer"
        steps.append(_step("interview", "Interview", "active", msg + (f": {_short(q, 90)}" if q else "")))
    elif iv:
        steps.append(_step("interview", "Interview", "failed", f"Interview {iv.get('status')}"))
    elif cleared_early:
        steps.append(_step("interview", "Interview", "skipped", "Not needed: the sources confirm it"))
    else:
        steps.append(_step("interview", "Interview"))

    # Editor verdict after the interview
    if post:
        dd = post[-1].get("data") or {}
        label = {"draft_ok": "Cleared", "reinvestigate": "Sent back for a follow-up",
                 "needs_human": "Escalated to the producer"}.get(dd.get("decision"), "Reviewed")
        steps.append(_step("verdict", "Editor verdict", "done", label))
    elif first_iv_done and st == state.DRAFTED:
        steps.append(_step("verdict", "Editor verdict", "active", "Checking the answers against the sources"))
    elif cleared_early:
        steps.append(_step("verdict", "Editor verdict", "skipped", "Cleared at the fact check"))
    else:
        steps.append(_step("verdict", "Editor verdict"))

    # Producer (the human)
    if st == state.ON_AIR:
        steps.append(_step("human", "Producer", "done", "On air"))
    elif st in (state.APPROVED, state.PRODUCING):
        steps.append(_step("human", "Producer", "done", "Approved, building the package"))
    elif st == state.KILLED:
        steps.append(_step("human", "Producer", "failed", _short(story.get("kill_reason") or "Killed", 90)))
    elif st == state.AWAITING_APPROVAL:
        steps.append(_step("human", "Producer", "active", "Waiting for TAKE or KILL"))
    elif st == state.NEEDS_HUMAN:
        steps.append(_step("human", "Producer", "active", _short(story.get("human_reason") or "Needs a decision", 90)))
    else:
        steps.append(_step("human", "Producer"))

    open_iv = iv if iv and iv.get("status") in OPEN_IV else None
    return {"story_id": story_id, "headline": story.get("headline"), "state": st, "steps": steps,
            "target_name": story.get("target_name"),
            "interview": {"id": open_iv["id"], "status": open_iv["status"], "question": q,
                          "url": f"/interview/{open_iv['id']}"} if open_iv else None}


def tip_progress(tip_id: str) -> dict | None:
    tip = db.get("tips", tip_id)
    if not tip:
        return None
    src = db.all("sources", "kind='tip' AND ref=?", (tip_id,), "created_at, rowid")
    if not src:
        return {"story_id": None, "headline": None, "state": None, "interview": None, "steps": [
            _step("tip", "Tip in", "done", _short(tip.get("tip"), 120)),
            _step("research", "Web research", "active", "The Reporter is reading your tip"),
            _step("check", "Editor fact check"), _step("interview", "Interview"),
            _step("verdict", "Editor verdict"), _step("human", "Producer")]}
    out = story_progress(src[-1]["story_id"]) or {}
    # only the person the newsroom wants to talk to gets the interview button
    if out.get("interview"):
        norm = lambda x: (x or "").strip().lower()  # noqa: E731
        refs = [r["ref"] for r in db.all("sources", "story_id=? AND kind='tip'", (src[-1]["story_id"],),
                                         "created_at, rowid")]
        tips = [t for t in (db.get("tips", r) for r in refs) if t]
        named = [t["id"] for t in tips if norm(t.get("name")) and norm(t.get("name")) == norm(out.get("target_name"))]
        mine = (named or [tips[0]["id"] if tips else tip_id])[0] == tip_id
        if not mine:
            out["interview"] = None
    return out
