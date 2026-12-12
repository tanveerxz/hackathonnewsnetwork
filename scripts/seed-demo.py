"""Seed demo data for HNN. Idempotent (fixed ids). Respects HNN_DB_PATH.

  .venv/Scripts/python.exe scripts/seed-demo.py            add or refresh seed rows
  .venv/Scripts/python.exe scripts/seed-demo.py --reset    wipe every table first
  .venv/Scripts/python.exe scripts/seed-demo.py --api http://localhost:8000
        post the 5 tips through the API instead (triggers the Reporter on the live server)

Seeds: 5 tips, one DRAFTED story with two conflicting sources (tip says 4 hours, the founder says last
week) for the Editor reinvestigation loop, and one story already ON_AIR with a segment.
Run the Editor on the conflict story with: POST /api/stories/s_seedconf/review
"""
import argparse
import json
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend import db, events, segment, state  # noqa: E402

TABLES = ["tips", "stories", "interviews", "claims", "sources", "evidence", "events", "assets", "breaking_runs", "kv"]

TIPS = [
    dict(id="t_seed01", name="Priya Raman", team="Ledgerless", project="Autopilot CFO",
         tip="Ledgerless say their agent closed the books for a 40 person startup in 11 minutes, live, on the "
             "second floor of Entrepreneurs First. The demo company is their own, and it has no revenue.",
         phone="", consent=0),
    dict(id="t_seed02", name="Tom Okafor", team="Standup Zero", project="Meeting Assassin",
         tip="Standup Zero built an agent that attends your meetings, decides which ones should have been an "
             "email, and cancels the recurring invite. It has already cancelled the hackathon kickoff twice.",
         phone="", consent=0),
    dict(id="t_seed03", name="Anonymous", team="", project="Pager Pigeon",
         tip="I heard team Pager Pigeon built their whole on-call triage product in 4 hours and spent the rest "
             "of the day playing table tennis in the Shoreditch basement.",
         phone="", consent=0),
    dict(id="t_seed04", name="Mei Tanaka", team="Inbox Infinity", project="Ops Inbox",
         tip="Inbox Infinity wired an agent to the shared ops inbox and it negotiated a 15 percent discount "
             "from a supplier before anyone on the team had finished their coffee. Nobody asked it to.",
         phone="", consent=0),
    dict(id="t_seed05", name="Callum Reid", team="Kettle Ops", project="Snack Supply Chain",
         tip="The snack table ran out at 11am, so Kettle Ops pivoted from invoice automation to an agent that "
             "forecasts flapjack demand per hackathon team. Accuracy so far: suspiciously good.",
         phone="", consent=0),
]

CONFLICT_TRANSCRIPT = [
    dict(speaker="agent", text="This is HNN, the Hackathon News Network. Is it true you built Pager Pigeon in "
                               "four hours?", t_start=0.0, t_end=5.2),
    dict(speaker="interviewee", text="Ha, I wish. Honestly we started last week, the core triage engine was "
                                     "already running before we walked into the building.", t_start=5.6, t_end=12.4),
    dict(speaker="agent", text="So what did you build today?", t_start=12.8, t_end=14.6),
    dict(speaker="interviewee", text="Today we built the part where the agent phones the on-call engineer and "
                                     "apologises in advance. That bit took about four hours.", t_start=15.0, t_end=22.8),
    dict(speaker="agent", text="And the table tennis?", t_start=23.1, t_end=24.5),
    dict(speaker="interviewee", text="No comment on the table tennis.", t_start=24.9, t_end=27.0),
]

ONAIR_TRANSCRIPT = [
    dict(speaker="agent", text="HNN here. Did your agent really cancel the hackathon kickoff?", t_start=0.0, t_end=4.0),
    dict(speaker="interviewee", text="Twice. It looked at the agenda, decided the kickoff could have been an "
                                     "email, and removed it from two hundred calendars.", t_start=4.4, t_end=11.8),
    dict(speaker="agent", text="Any regrets?", t_start=12.1, t_end=13.0),
    dict(speaker="interviewee", text="Only that it was right.", t_start=13.4, t_end=15.2),
]

ONAIR_SCRIPT = (
    "Good evening from Entrepreneurs First in Shoreditch, where the Orchestra hackathon briefly lost its own "
    "kickoff. Team Standup Zero has built Meeting Assassin, an agent that attends your meetings and cancels the "
    "ones that should have been an email. Founder Tom Okafor confirmed to HNN that the agent cancelled the "
    "kickoff twice, removing it from two hundred calendars. Asked if he had any regrets, Okafor said: only that "
    "it was right. HNN has verified the cancellations against the interview on record. The kickoff has since "
    "been rescheduled, as an email."
)


def reset() -> None:
    for t in TABLES:
        db.query(f"DELETE FROM {t}")
    try:
        db.query("DELETE FROM sqlite_sequence WHERE name='events'")
    except Exception:  # noqa: BLE001
        pass
    print("reset: all tables wiped")


def post_tip(api: str, tip: dict) -> None:
    body = {k: tip[k] for k in ("name", "team", "project", "tip", "phone")}
    body["consent"] = bool(tip["consent"])
    req = urllib.request.Request(api.rstrip("/") + "/api/tips", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        print("  tip posted via API:", json.loads(r.read())["id"], "-", tip["project"])


def seed_tips(api: str | None) -> None:
    for tip in TIPS:
        if api:
            post_tip(api, tip)
            continue
        fresh = db.get("tips", tip["id"]) is None
        db.insert("tips", **tip)
        if fresh:
            events.emit("tip.received", f"Tip from {tip['name']}{' (' + tip['team'] + ')' if tip['team'] else ''}: "
                        f"{tip['tip'][:90]}", data={"tip_id": tip["id"], "consent": False, "seed": True})
    print(f"tips: {len(TIPS)} seeded")


def seed_conflict_story() -> None:
    sid = "s_seedconf"
    for t, col in (("evidence", None), ("claims", "story_id"), ("sources", "story_id")):
        if col:
            db.query(f"DELETE FROM {t} WHERE {col}=?", (sid,))
        else:
            db.query("DELETE FROM evidence WHERE claim_id IN ('c_seedc1','c_seedc2','c_seedc3')")
    db.insert("stories", id=sid, headline="Pager Pigeon built its on-call agent in just 4 hours",
              summary="An anonymous tip claims team Pager Pigeon built their entire on-call triage product in "
                      "4 hours at the Orchestra hackathon.",
              angle="Speed record or tall tale? Check the timeline with the founder.",
              reason="Bold, checkable claim about build time. Funny if true, funnier if not.",
              state=state.DRAFTED, satire=0, reinvestigations=0, target_name="Dana Whitlock",
              target_team="Pager Pigeon", target_phone="",
              questions=["Is it true you built Pager Pigeon in four hours?", "What exactly did you build today?",
                         "Can anyone confirm when the first commit was made?"],
              script="Team Pager Pigeon built their entire on-call triage product in just 4 hours today at the "
                     "Orchestra hackathon in Shoreditch, a new record for the event.",
              script_version=1, breaking=0)
    db.insert("interviews", id="i_seedconf", story_id=sid, channel="browser", status="completed", to_number="",
              questions=["Is it true you built Pager Pigeon in four hours?"], transcript=CONFLICT_TRANSCRIPT,
              completed_at=db.now())
    db.insert("sources", id="src_seedc1", story_id=sid, kind="tip", ref="t_seed03", timestamp=None,
              excerpt="team Pager Pigeon built their whole on-call triage product in 4 hours")
    db.insert("sources", id="src_seedc2", story_id=sid, kind="interview", ref="i_seedconf", timestamp="5.6",
              excerpt="Honestly we started last week, the core triage engine was already running before we "
                      "walked into the building.")
    db.insert("claims", id="c_seedc1", story_id=sid, text="Pager Pigeon built the whole product in 4 hours",
              kind="fact", speaker="anonymous tipster", status="contradicted")
    db.insert("claims", id="c_seedc2", story_id=sid, text="Pager Pigeon started building last week",
              kind="fact", speaker="Dana Whitlock", status="supported")
    db.insert("claims", id="c_seedc3", story_id=sid,
              text="The feature where the agent phones the on-call engineer took about four hours",
              kind="fact", speaker="Dana Whitlock", status="supported")
    for claim, src, rel in (("c_seedc1", "src_seedc1", "SUPPORTS"), ("c_seedc1", "src_seedc2", "CONTRADICTS"),
                            ("c_seedc2", "src_seedc2", "SUPPORTS"), ("c_seedc3", "src_seedc2", "SUPPORTS")):
        db.query("INSERT OR REPLACE INTO evidence(claim_id, source_id, relation) VALUES(?,?,?)", (claim, src, rel))
    events.emit("story.discovered", "Seeded lead with conflicting sources: Pager Pigeon 4 hour claim", sid,
                {"seed": True, "sources": ["src_seedc1", "src_seedc2"], "claims": ["c_seedc1", "c_seedc2"]})
    print(f"story {sid}: DRAFTED, tip (4 hours) vs interview (last week). Review: POST /api/stories/{sid}/review")


def seed_on_air_story() -> None:
    sid = "s_seedair"
    db.insert("stories", id=sid, headline="Agent cancels hackathon kickoff, twice, says it should have been an email",
              summary="Standup Zero's Meeting Assassin agent removed the Orchestra kickoff from 200 calendars.",
              angle="An operations agent that is a little too good at operations.",
              reason="Funny, on theme, confirmed on the record by the founder.",
              state=state.ON_AIR, satire=0, reinvestigations=0, target_name="Tom Okafor", target_team="Standup Zero",
              target_phone="", questions=["Did your agent really cancel the hackathon kickoff?"],
              script=ONAIR_SCRIPT, script_version=1, approved_version=1, breaking=0)
    db.insert("interviews", id="i_seedair", story_id=sid, channel="browser", status="completed", to_number="",
              questions=["Did your agent really cancel the hackathon kickoff?"], transcript=ONAIR_TRANSCRIPT,
              completed_at=db.now())
    db.insert("sources", id="src_seeda1", story_id=sid, kind="tip", ref="t_seed02", timestamp=None,
              excerpt="It has already cancelled the hackathon kickoff twice.")
    db.insert("sources", id="src_seeda2", story_id=sid, kind="interview", ref="i_seedair", timestamp="4.4",
              excerpt="Twice. It looked at the agenda, decided the kickoff could have been an email, and removed "
                      "it from two hundred calendars.")
    db.insert("claims", id="c_seeda1", story_id=sid, text="Meeting Assassin cancelled the hackathon kickoff twice",
              kind="fact", speaker="Tom Okafor", status="supported")
    for src in ("src_seeda1", "src_seeda2"):
        db.query("INSERT OR REPLACE INTO evidence(claim_id, source_id, relation) VALUES(?,?,?)",
                 ("c_seeda1", src, "SUPPORTS"))
    url = segment.fallback_narration()
    narration = {"url": url, "provider": "assets"} if url else None
    seg = segment.build_segment(db.get("stories", sid), narration, None)
    db.update("stories", sid, segment=seg)
    events.emit("production.done", "Seeded segment on air: Meeting Assassin", sid,
                {"seed": True, "narration": bool(seg["narration_url"]), "visuals": len(seg["visual_urls"])})
    print(f"story {sid}: ON_AIR, narration={'assets file' if url else 'browser speech fallback'}, "
          f"visuals={len(seg['visual_urls'])} from assets/")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true", help="wipe every table before seeding")
    ap.add_argument("--api", default=None, help="post tips through this server instead of direct inserts")
    ap.add_argument("--tips-only", action="store_true")
    a = ap.parse_args()
    if a.reset:
        reset()
    seed_tips(a.api)
    if not a.tips_only:
        seed_conflict_story()
        seed_on_air_story()
    print("seed done")


if __name__ == "__main__":
    main()
