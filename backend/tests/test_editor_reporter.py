"""Reporter test: 5 tips in -> ranked stories with targets, reasons, questions. No duplicates on rerun.

Mocked: .venv/Scripts/python.exe -m backend.tests.test_editor_reporter      Live: add --live (or LIVE=1)
Uses its own scratch db, wiped on start, because the reporter reads every tip in the db.
"""
import copy
import json
import os
import sys
from pathlib import Path

_DB = Path("backend/data/test-ai-reporter.db")
os.environ["HNN_DB_PATH"] = str(_DB)
os.environ["HNN_NO_INTERVIEW"] = "1"
for suffix in ("", "-wal", "-shm"):
    try:
        Path(str(_DB) + suffix).unlink()
    except OSError:
        pass

from backend import config, db, llm, research  # noqa: E402
from backend.agents import reporter  # noqa: E402

LIVE = "--live" in sys.argv or os.environ.get("LIVE") == "1"
FIX = json.loads((Path(__file__).parent / "fixtures" / "tips.json").read_text(encoding="utf-8"))


def test_five_tips_to_ranked_stories():
    research.run_research = lambda *a, **k: []
    research.snippets = lambda *a, **k: ""
    ids = [db.insert("tips", id=db.new_id("t"), **t)["id"] for t in FIX["tips"]]
    calls = []
    if not LIVE:
        canned = json.loads(json.dumps(FIX["mock"]["reporter.rank"]).replace("$0", ids[0]).replace("$1", ids[1])
                            .replace("$2", ids[2]).replace("$3", ids[3]).replace("$4", ids[4]))

        def fake(model, system, user, schema_hint, **kw):
            assert model == config.MODEL_FAST and "\u2014" not in system
            assert "+44" not in user, "phone numbers must never reach the model"
            calls.append(kw.get("name"))
            return copy.deepcopy(canned)
        llm.complete_json = fake

    out = reporter.run_reporter()
    stories = [db.get("stories", s) for s in out]
    assert 3 <= len(stories) <= 5, out
    for s in stories:
        assert s["headline"] and s["reason"] and s["target_name"], s
        assert 2 <= len(s["questions"]) <= 3, s["questions"]
        assert "\u2014" not in json.dumps(s, ensure_ascii=False)
        tip_ids = [x["ref"] for x in db.all("sources", "story_id=? AND kind='tip'", (s["id"],))]
        assert tip_ids, "every story carries its tips as sources"
        consented = [t for t in (db.get("tips", i) for i in tip_ids) if t["consent"] and t["phone"]]
        if s["target_phone"]:
            assert s["target_phone"] in [t["phone"] for t in consented], "phone only from a consenting tipster"
            assert s["state"] == "INVESTIGATING", s["state"]
        else:
            assert s["state"] == "DISCOVERED", s["state"]
    assert any(s["target_phone"] for s in stories)
    n_disc = len(db.all("events", "type='story.discovered'"))
    assert n_disc == len(stories) and db.all("events", "type='reporter.run'")
    if not LIVE:
        assert stories[0]["target_name"] == "Priya Shah" and stories[0]["target_phone"] == "+440000000001"
        assert stories[3]["target_phone"] in ("", None) and stories[2]["satire"] == 1

    again = reporter.run_reporter()  # same tips: update, never duplicate
    assert len(db.all("stories")) == len(stories), "rerun duplicated stories"
    assert set(again) <= set(out) or LIVE
    for s in stories:
        print(f"  [{s['state']}] {s['headline']} | target {s['target_name']} | {s['questions'][0]}")


def test_no_model_falls_back_to_one_story_per_tip():
    if LIVE:
        return
    def boom(*a, **k):
        raise llm.LLMError("down")
    llm.complete_json = boom
    tid = db.insert("tips", id=db.new_id("t"), name="Zed", team="Late", project="Lastminute", tip="We just pivoted.",
                    consent=0, phone="")["id"]
    before = len(db.all("stories"))
    out = reporter.run_reporter()
    assert len(db.all("stories")) == before + 1 and out
    assert db.all("sources", "kind='tip' AND ref=?", (tid,))


if __name__ == "__main__":
    if LIVE and not llm.available():
        sys.exit("LIVE requested but ANTHROPIC_API_KEY is missing")
    print(f"mode: {'LIVE ' + config.MODEL_FAST if LIVE else 'mocked LLM'}, db: {config.DB_PATH}")
    failed = 0
    for t in (test_five_tips_to_ranked_stories, test_no_model_falls_back_to_one_story_per_tip):
        try:
            print(f"{t.__name__} ...")
            t()
            print("  PASS")
        except Exception as e:  # noqa: BLE001
            failed += 1
            import traceback
            traceback.print_exc()
            print(f"  FAIL: {e}")
    sys.exit(1 if failed else 0)
