"""Reporter agent: reads every tip, the research cache and the editorial objective, and returns ranked
stories with an interview target and questions. Dedupes against existing stories (updates, never duplicates).

run_reporter(objective=None) -> [story_id, ...] in rank order (new stories and ones not yet interviewed).
Phone numbers never go to the model: targets are chosen by tip id and the phone is looked up here,
only when that tipster consented.
"""
import json
import threading

from backend import config, db, events, graph, llm, research

_run_lock = threading.Lock()
EDITABLE = ("DISCOVERED", "INVESTIGATING")

SYSTEM = """You are the Reporter at HNN (Hackathon News Network), a live, funny, scrupulously fair newsroom \
covering a hackathon as if it were world news. You read incoming tips and decide what is a story.

For each story give:
- headline: punchy cable-news headline, under 12 words, no claim stronger than the tips support.
- angle: one sentence, the way in.
- reason: one short sentence on why it matters to the editorial objective. This is shown to the human producer.
- summary: two sentences of what we know so far, clearly as unverified tip material.
- tip_ids: the tips this story is built from.
- target_tip_id: the tip whose author we should interview. Prefer a tipster who is interviewable \
(can_call true). Use null if nobody suitable.
- target_name, target_team: who we want on the phone.
- questions: exactly 1 interview question (the live interview is about 30 seconds). Sharp, specific, funny but \
fair, short enough to say aloud in one breath. It must pressure-test the boldest claim in the tip (numbers, \
timings, "first ever").
- satire: true only if the piece is a joke treatment that viewers must not take literally.
- rank: 1 is the lead story.

Rules: merge tips about the same project into one story. If a tip belongs to an existing story, return that \
story's story_id so it is updated instead of duplicated. Every tip must end up in exactly one story. \
Rank by surprise, stakes and interviewability. Never invent facts that are not in the tips or research. \
Beat: HNN covers what happens AT this hackathon (teams, builds, demos, judges, sponsors, the room). A tip that \
is general industry news (a funding round, a valuation, a product launch elsewhere) is only a story through a \
hackathon angle: headline it that way (for example "Founder of fresh unicorn spotted building at Orchestra"), \
say in reason that the news itself happened outside the event, and rank it below genuine event stories. \
No em dashes."""

HINT = """{"stories": [{"story_id": "existing id or null", "headline": "str", "angle": "str", "reason": "str",
 "summary": "str", "tip_ids": ["t_x"], "target_tip_id": "t_x or null", "target_name": "str", "target_team": "str",
 "questions": ["str", "str"], "satire": false, "rank": 1}]}"""

_S = {"type": "string"}
_SN = {"type": ["string", "null"]}
SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["stories"],
    "properties": {"stories": {"type": "array", "items": {
        "type": "object", "additionalProperties": False,
        "required": ["story_id", "headline", "angle", "reason", "summary", "tip_ids", "target_tip_id",
                     "target_name", "target_team", "questions", "satire", "rank"],
        "properties": {"story_id": _SN, "headline": _S, "angle": _S, "reason": _S, "summary": _S,
                       "tip_ids": {"type": "array", "items": _S}, "target_tip_id": _SN, "target_name": _S,
                       "target_team": _S, "questions": {"type": "array", "items": _S},
                       "satire": {"type": "boolean"}, "rank": {"type": "integer"}}}}},
}


def _can_call(tip: dict) -> bool:
    return bool(tip.get("consent")) and bool((tip.get("phone") or "").strip())


def _story_tips(story_id: str) -> list[str]:
    return [s["ref"] for s in db.all("sources", "story_id=? AND kind='tip'", (story_id,), "created_at, rowid")]


def _prompt(objective: str, tips: list[dict], stories: list[dict]) -> str:
    tip_rows = [{"tip_id": t["id"], "name": t.get("name"), "team": t.get("team"), "project": t.get("project"),
                 "tip": t.get("tip"), "can_call": _can_call(t)} for t in tips]
    story_rows = [{"story_id": s["id"], "headline": s.get("headline"), "state": s.get("state"),
                   "target_name": s.get("target_name"), "tip_ids": _story_tips(s["id"])} for s in stories]
    web = research.snippets()
    return (f"EDITORIAL OBJECTIVE:\n{objective}\n\nTIPS:\n{json.dumps(tip_rows, indent=1)}\n\n"
            f"EXISTING STORIES:\n{json.dumps(story_rows, indent=1)}\n\n"
            f"BACKGROUND RESEARCH (may be empty):\n{web or 'none'}\n\nReturn the ranked stories.")


def _heuristic(tips: list[dict], stories: list[dict]) -> dict:
    """No model available: one story per tip that is not yet in a story. Keeps the pipeline moving."""
    taken = {tid for s in stories for tid in _story_tips(s["id"])}
    out = []
    for n, t in enumerate([t for t in tips if t["id"] not in taken], 1):
        subject = t.get("project") or t.get("team") or t.get("name") or "A hackathon team"
        tip = (t.get("tip") or "").strip()
        out.append({"story_id": None, "headline": f"{subject}: {tip[:70]}", "angle": "Straight from the tip line.",
                    "reason": "Fresh tip from the floor, not yet checked.", "summary": tip, "tip_ids": [t["id"]],
                    "target_tip_id": t["id"], "target_name": t.get("name") or "", "target_team": t.get("team") or "",
                    "questions": [f"In one sentence, what does {subject} actually do?",
                                  "Your tip made a bold claim. What is the evidence for it?",
                                  "What nearly broke today, and who fixed it?"],
                    "satire": False, "rank": n})
    return {"stories": out}


def run_reporter(objective: str | None = None) -> list[str]:
    with _run_lock:
        return _run(objective)


def _run(objective: str | None) -> list[str]:
    objective = objective or db.kv_get("objective") or config.DEFAULT_OBJECTIVE
    tips = db.all("tips", order="created_at, rowid")
    if not tips:
        events.emit("reporter.run", "Reporter found no tips to work with yet", data={"tips": 0})
        return []
    try:
        research.run_research()
    except Exception as e:  # noqa: BLE001
        print(f"[reporter] research skipped: {e}", flush=True)
    all_stories = db.all("stories", order="created_at, rowid")
    stories = [s for s in all_stories if s.get("state") != "KILLED"]
    # a human killed these leads: their tips must not come back as fresh stories
    killed_tips = {tid for s in all_stories if s.get("state") == "KILLED" for tid in _story_tips(s["id"])}
    live_tips = {tid for s in stories for tid in _story_tips(s["id"])}
    tips = [t for t in tips if t["id"] not in killed_tips or t["id"] in live_tips]
    if not tips:
        events.emit("reporter.run", "Reporter found no new tips to work with", data={"tips": 0})
        return []
    tip_by_id = {t["id"]: t for t in tips}
    used_model = True
    try:
        out = llm.complete_json(config.MODEL_FAST, SYSTEM, _prompt(objective, tips, stories), HINT, schema=SCHEMA,
                                name="reporter.rank", timeout=40, max_tokens=6000, effort="low")
    except Exception as e:  # noqa: BLE001
        used_model = False
        events.emit("system", f"Reporter model unavailable, using one story per tip: {str(e)[:120]}")
        out = _heuristic(tips, stories)

    story_by_id = {s["id"]: s for s in stories}
    tip_owner = {tid: s["id"] for s in stories for tid in _story_tips(s["id"])}
    ranked = sorted([r for r in out.get("stories") or [] if isinstance(r, dict) and r.get("headline")],
                    key=lambda r: r.get("rank") or 99)
    result: list[str] = []
    created = updated = 0
    for rank, r in enumerate(ranked, 1):
        tip_ids = [t for t in r.get("tip_ids") or [] if t in tip_by_id]
        sid = r.get("story_id") if r.get("story_id") in story_by_id else None
        if not sid:  # dedupe in code too: a tip already owned by a story pulls the update there
            sid = next((tip_owner[t] for t in tip_ids if t in tip_owner), None)
        target = tip_by_id.get(r.get("target_tip_id") or "") or next(
            (tip_by_id[t] for t in tip_ids if _can_call(tip_by_id[t])), None)
        phone = (target.get("phone") or "").strip() if target and _can_call(target) else ""
        name = (r.get("target_name") or (target or {}).get("name") or "").strip()
        team = (r.get("target_team") or (target or {}).get("team") or "").strip()
        questions = [str(q).strip() for q in r.get("questions") or [] if str(q).strip()][:3]
        fields = dict(headline=r["headline"].strip(), angle=r.get("angle") or "", reason=r.get("reason") or "",
                      summary=r.get("summary") or "", satire=int(bool(r.get("satire"))), target_name=name,
                      target_team=team, questions=questions)
        if sid:
            story = story_by_id[sid]
            if story.get("state") in EDITABLE:
                if not story.get("target_phone"):
                    fields["target_phone"] = phone
                if story.get("state") == "INVESTIGATING":
                    fields.pop("questions")  # an interview may already be using them
                    fields.pop("target_name"), fields.pop("target_team")
                db.update("stories", sid, **fields)
                updated += 1
        else:
            sid = db.new_id("s")
            db.insert("stories", id=sid, state="DISCOVERED", target_phone=phone, **fields)
            created += 1
            events.emit("story.discovered", f"Story #{rank}: {fields['headline']}. Why: {fields['reason']}", sid,
                        {"rank": rank, "headline": fields["headline"], "reason": fields["reason"],
                         "angle": fields["angle"], "target": name, "target_team": team,
                         "can_call": bool(phone), "questions": questions, "tip_ids": tip_ids,
                         "satire": bool(r.get("satire"))})
            try:  # check the claim against the web and the news before anyone is interviewed
                research.investigate_async(sid)
            except Exception as e:  # noqa: BLE001
                print(f"[reporter] web research skipped: {e}", flush=True)
        story = db.get("stories", sid)
        story_by_id[sid] = story
        try:
            graph.upsert_story(sid, story.get("headline") or "", story.get("state") or "", async_mirror=True)
            if name:
                graph.upsert_person(name, team, async_mirror=True)
        except Exception as e:  # noqa: BLE001
            print(f"[reporter] graph mirror skipped: {e}", flush=True)
        have = set(_story_tips(sid))
        for tid in tip_ids:
            if tid not in have and tid not in tip_owner:
                t = tip_by_id[tid]
                graph.add_source(sid, "tip", tid, None, (t.get("tip") or "")[:300], speaker=t.get("name"),
                                 async_mirror=True)
                tip_owner[tid] = sid
        if story.get("state") == "DISCOVERED" and story.get("target_phone"):
            _to_investigating(sid, name)
        # Returned ids are what the orchestrator may auto-interview: new stories, plus early ones nobody has
        # interviewed yet. Stories already past investigation are updated quietly and not returned.
        fresh = story.get("state") in EDITABLE and not db.all("interviews", "story_id=?", (sid,))
        if sid not in result and fresh:
            result.append(sid)

    top = db.get("stories", result[0]) if result else None
    events.emit("reporter.run",
                f"Reporter read {len(tips)} tips: {created} new, {updated} updated."
                + (f" Lead: {top['headline']}" if top else "")
                + ("" if used_model else " (fallback ranking, model unavailable)"),
                data={"tips": len(tips), "created": created, "updated": updated, "ranked": result,
                      "objective": objective, "model": config.MODEL_FAST if used_model else None})
    return result


def _to_investigating(story_id: str, name: str) -> None:
    try:
        from backend import state
        state.transition(story_id, "INVESTIGATING", "reporter",
                         f"{name or 'The tipster'} consented to a call, interview commissioned")
    except Exception as e:  # noqa: BLE001
        events.emit("system", f"Reporter could not move story to INVESTIGATING: {e}", story_id)
