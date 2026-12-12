"""Editor conflict tests.

Mocked LLM (deterministic):  .venv/Scripts/python.exe -m backend.tests.test_editor_conflict
Live model (needs the key):  .venv/Scripts/python.exe -m backend.tests.test_editor_conflict --live   (or LIVE=1)

Uses a scratch db (backend/data/test-ai.db) and never places a real interview call.
"""
import copy
import json
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("HNN_DB_PATH", "backend/data/test-ai.db")
os.environ["HNN_NO_INTERVIEW"] = "1"
os.environ.setdefault("HNN_MAX_INTERVIEWS", "3")  # these tests exercise the follow-up loop

from backend import config, db, events, graph, llm, state  # noqa: E402
from backend.agents import editor  # noqa: E402

LIVE = "--live" in sys.argv or os.environ.get("LIVE") == "1"
FIX = Path(__file__).parent / "fixtures"
_real_complete_json = llm.complete_json


def _fixture(name: str) -> dict:
    return json.loads((FIX / f"{name}.json").read_text(encoding="utf-8"))


def _mock(responses: dict):
    """Patch llm.complete_json with canned replies keyed by the call's `name`. No-op when LIVE."""
    if LIVE:
        llm.complete_json = _real_complete_json
        return
    def fake(model, system, user, schema_hint, **kw):
        name = kw.get("name")
        assert model in (config.MODEL_EDITOR, config.MODEL_FAST)
        assert "\u2014" not in system and "\u2014" not in schema_hint, "em dash in a prompt"
        if name not in responses:
            raise llm.LLMError(f"no mock for {name}")
        return copy.deepcopy(responses[name])
    llm.complete_json = fake


def _story(fx: dict, with_interview: bool = True) -> str:
    tip = db.insert("tips", id=db.new_id("t"), **fx["tip"])
    sid = db.new_id("s")
    db.insert("stories", id=sid, state="DRAFTED", **fx["story"])
    graph.add_source(sid, "tip", tip["id"], None, tip["tip"][:300])
    if with_interview and fx.get("interview"):
        _interview(sid, fx["interview"])
    return sid


def _interview(sid: str, transcript: list) -> str:
    iid = db.new_id("i")
    db.insert("interviews", id=iid, story_id=sid, channel="browser", status="completed", transcript=transcript,
              completed_at=db.now())
    return iid


def _events(sid: str, type_: str) -> list[dict]:
    return db.all("events", "story_id=? AND type=?", (sid, type_), "id")


def _redraft(sid: str) -> None:
    state.transition(sid, "DRAFTED", "orchestrator", "follow-up interview completed")


def test_conflict_refuses_and_commissions_followup() -> str:
    fx = _fixture("conflict")
    _mock(fx["mock"])
    sid = _story(fx)
    res = editor.review_story(sid)
    s = db.get("stories", sid)
    assert res["decision"] == "reinvestigate", res
    assert s["state"] == "INVESTIGATING" and s["reinvestigations"] == 1, (s["state"], s["reinvestigations"])
    assert not s.get("script"), "a refused story must not get a script"
    assert res["followup_questions"] and s["questions"] == res["followup_questions"]

    ev = graph.story_evidence(sid)
    bad = [c for c in ev["claims"] if c["status"] == "contradicted"]
    assert bad, ev["claims"]
    assert any(e["relation"] == "CONTRADICTS" and e["claim_id"] == bad[0]["id"] for e in ev["edges"])
    src = {x["id"]: x for x in ev["sources"]}
    con_src = [src[e["source_id"]] for e in ev["edges"] if e["relation"] == "CONTRADICTS"]
    assert any(x["kind"] == "interview" and x["timestamp"] for x in con_src), "contradiction needs a timestamp"

    dec = _events(sid, "editor.decision")[-1]
    assert dec["summary"].startswith("Refused to publish"), dec["summary"]
    assert "Commissioned follow-up" in dec["summary"] and "\u2014" not in dec["summary"]
    assert dec["data"]["claim_ids"] and dec["data"]["source_ids"]
    if not LIVE:
        assert "at 00:42" in dec["summary"], dec["summary"]
        assert len(bad) == 2 and any(c["status"] == "supported" and c["kind"] == "opinion" for c in ev["claims"])
    req = _events(sid, "interview.requested")[-1]
    assert req["data"]["followup"] and req["data"]["questions"] == res["followup_questions"]
    print("  decision event:", dec["summary"])
    print("  follow-up event:", req["summary"])
    return sid


def test_third_conflict_needs_human():
    sid = test_conflict_refuses_and_commissions_followup()
    _redraft(sid)
    res2 = editor.review_story(sid)
    s = db.get("stories", sid)
    assert res2["decision"] == "reinvestigate" and s["reinvestigations"] == 2 and s["state"] == "INVESTIGATING", res2
    _redraft(sid)
    res3 = editor.review_story(sid)
    s = db.get("stories", sid)
    assert res3["decision"] == "needs_human", res3
    assert s["state"] == "NEEDS_HUMAN" and s["reinvestigations"] == 2 and not s.get("script")
    dec = _events(sid, "editor.decision")[-1]
    assert dec["summary"].startswith("Escalated to a human") and dec["data"]["claim_ids"], dec
    assert len(db.all("claims", "story_id=?", (sid,))) == len(res3["claims"]), "re-review must not duplicate claims"
    print("  decision event:", dec["summary"])


def test_followup_resolves_then_draft_ok():
    fx = _fixture("conflict")
    sid = test_conflict_refuses_and_commissions_followup()
    time.sleep(0.01)
    _interview(sid, fx["followup_interview"])
    _redraft(sid)
    _mock({**fx["mock"], "editor.review": fx["mock"]["editor.review.resolved"]})
    res = editor.review_story(sid)
    s = db.get("stories", sid)
    assert res["decision"] == "draft_ok", res
    assert s["state"] == "AWAITING_APPROVAL" and s["script"] and s["script_version"] == 1
    assert "\u2014" not in s["script"], "em dash on air"
    statuses = {c["text"]: c["status"] for c in graph.story_evidence(sid)["claims"]}
    if not LIVE:
        assert statuses["Zapdash was built in 4 hours"] == "contradicted", "the false claim stays on record"
        assert s["editor_notes"]["quote_clip"]["start"] == 58.0, s["editor_notes"].get("quote_clip")
    print("  decision event:", _events(sid, "editor.decision")[-1]["summary"])


def test_attributed_opinion_single_source_draft_ok():
    fx = _fixture("opinion")
    _mock(fx["mock"])
    sid = _story(fx)
    res = editor.review_story(sid)
    s = db.get("stories", sid)
    assert res["decision"] == "draft_ok", res
    assert s["state"] == "AWAITING_APPROVAL" and s["script"] and s["reinvestigations"] == 0
    ev = graph.story_evidence(sid)
    assert all(c["status"] == "supported" for c in ev["claims"] if c["kind"] == "opinion") and ev["edges"]
    if not LIVE:
        assert len(ev["sources"]) == 1 and ev["claims"][0]["speaker"] == "Tom Okafor"
    print("  decision event:", _events(sid, "editor.decision")[-1]["summary"])


def test_unsupported_fact_is_refused():
    fx = _fixture("opinion")
    mock = copy.deepcopy(fx["mock"])
    mock["editor.review"]["claims"].append(
        {"claim_id": None, "text": "Crumb won the hackathon", "kind": "fact", "speaker": None, "supports": [],
         "contradicts": [], "superseded": True, "resolved_by": ["M1"], "note": "Nothing supports this."})
    _mock(mock)
    if LIVE:
        return
    sid = _story(fx)
    res = editor.review_story(sid)
    assert res["decision"] == "reinvestigate" and "no supporting source" in res["reasons"][0], res


def test_no_model_rule_based_still_refuses_conflict():
    """No API key: the rule-based path must still refuse the conflict and commission a follow-up."""
    if LIVE:
        return
    fx = _fixture("conflict")
    _mock({})
    sid = _story(fx)
    db.update("stories", sid, script="Zapdash was built in 4 hours, a record.", script_version=1)  # like the seed
    res = editor.review_story(sid)
    s = db.get("stories", sid)
    assert res["decision"] == "reinvestigate" and s["state"] == "INVESTIGATING" and s["reinvestigations"] == 1, res
    dec = _events(sid, "editor.decision")[-1]
    assert dec["summary"].startswith("Refused to publish") and "at 00:42" in dec["summary"], dec["summary"]
    assert _events(sid, "interview.requested")[-1]["data"]["questions"]
    print("  decision event:", dec["summary"])
    time.sleep(0.01)
    _interview(sid, fx["followup_interview"])
    _redraft(sid)
    res = editor.review_story(sid)
    s = db.get("stories", sid)
    assert res["decision"] == "draft_ok" and s["state"] == "AWAITING_APPROVAL" and s["script"], res
    assert "a record" not in s["script"] and s["script_version"] == 2, "stale draft with the bad claim must not survive"
    print("  script:", s["script"])
    print("  after follow-up:", _events(sid, "editor.decision")[-1]["summary"])


def test_fast_script_without_model_is_attributed_and_quick():
    fx = _fixture("conflict")
    _mock({})  # model "down": the template must still deliver
    sid = _story(fx)
    t0 = time.time()
    script = editor.write_script(sid, fast=True)
    took = time.time() - t0
    assert took < 5, took
    assert script.startswith("Breaking news") and "Priya Shah" in script and "\u2014" not in script
    assert db.get("stories", sid)["script_version"] == 1
    print(f"  fast script in {took * 1000:.0f} ms: {script}")


def test_no_em_dashes_in_agent_code():
    root = Path(__file__).resolve().parents[1]
    for p in [root / "llm.py", root / "research.py", *sorted((root / "agents").glob("*.py"))]:
        assert "\u2014" not in p.read_text(encoding="utf-8"), f"em dash in {p.name}"


TESTS = [test_conflict_refuses_and_commissions_followup, test_third_conflict_needs_human,
         test_followup_resolves_then_draft_ok, test_attributed_opinion_single_source_draft_ok,
         test_unsupported_fact_is_refused, test_no_model_rule_based_still_refuses_conflict, test_fast_script_without_model_is_attributed_and_quick,
         test_no_em_dashes_in_agent_code]

if __name__ == "__main__":
    if LIVE and not llm.available():
        sys.exit("LIVE requested but ANTHROPIC_API_KEY is missing")
    print(f"mode: {'LIVE ' + config.MODEL_EDITOR if LIVE else 'mocked LLM'}, db: {config.DB_PATH}")
    failed = 0
    for t in TESTS:
        try:
            print(f"{t.__name__} ...")
            t()
            print("  PASS")
        except Exception as e:  # noqa: BLE001
            failed += 1
            import traceback
            traceback.print_exc()
            print(f"  FAIL: {e}")
    graph.flush(5) if hasattr(graph, "flush") else None
    print(f"\n{len(TESTS) - failed}/{len(TESTS)} passed")
    sys.exit(1 if failed else 0)
