"""State machine tests. Run: .venv/Scripts/python.exe -m pytest backend/tests/test_state.py -q
or without pytest:        .venv/Scripts/python.exe backend/tests/test_state.py
"""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
if "backend.db" not in sys.modules:
    os.environ["HNN_DB_PATH"] = os.path.join(tempfile.mkdtemp(prefix="hnn-test-"), "test-state.db")

from backend import db, state  # noqa: E402


def _story(st=state.DISCOVERED, **kw):
    return db.insert("stories", id=db.new_id("s"), headline="Test story", state=st, script="Hello.",
                     script_version=1, **kw)["id"]


def _last_event(sid):
    rows = db.all("events", "story_id=? AND type='story.state_changed'", (sid,), "id DESC")
    return rows[0]


def _raises(fn):
    try:
        fn()
    except state.InvalidTransition:
        return True
    return False


def test_happy_path_and_event():
    sid = _story()
    for to in [state.INVESTIGATING, state.DRAFTED, state.AWAITING_APPROVAL, state.APPROVED, state.PRODUCING,
               state.ON_AIR]:
        s = state.transition(sid, to, "system", f"move to {to}")
        assert s["state"] == to
    ev = _last_event(sid)
    assert ev["data"]["from"] == state.PRODUCING and ev["data"]["to"] == state.ON_AIR
    assert ev["data"]["actor"] == "system" and ev["data"]["reason"] == "move to ON_AIR"
    assert db.get("stories", sid)["approved_version"] == 1


def test_invalid_transitions():
    sid = _story()
    assert _raises(lambda: state.transition(sid, state.ON_AIR, "system", "skip"))
    assert _raises(lambda: state.transition(sid, state.AWAITING_APPROVAL, "system", "skip"))
    assert _raises(lambda: state.transition(sid, "NOPE", "system", "bad"))
    assert _raises(lambda: state.transition("s_missing", state.KILLED, "system", "bad"))
    assert db.get("stories", sid)["state"] == state.DISCOVERED


def test_kill_from_any_non_terminal_and_terminal_is_final():
    for st in [s for s in state.STATES if s != state.KILLED]:
        sid = _story(st)
        s = state.transition(sid, state.KILLED, "human", "not newsworthy")
        assert s["state"] == state.KILLED and s["kill_reason"] == "not newsworthy"
        for to in state.STATES:
            assert _raises(lambda: state.transition(sid, to, "human", "revive"))


def test_reinvestigation_cap_then_needs_human():
    sid = _story(state.DRAFTED)
    for n in (1, 2):
        s = state.transition(sid, state.INVESTIGATING, "editor", "sources conflict")
        assert s["state"] == state.INVESTIGATING and s["reinvestigations"] == n
        state.transition(sid, state.DRAFTED, "system", "new interview")
    s = state.transition(sid, state.INVESTIGATING, "editor", "still conflicting")
    assert s["state"] == state.NEEDS_HUMAN and s["reinvestigations"] == 2
    ev = _last_event(sid)
    assert ev["data"]["to"] == state.NEEDS_HUMAN and ev["data"]["rerouted_from"] == state.INVESTIGATING
    # human resolves: fresh budget
    s = state.transition(sid, state.INVESTIGATING, "human", "call them again")
    assert s["state"] == state.INVESTIGATING and s["reinvestigations"] == 0
    assert s["human_reason"] == "call them again"


def test_human_edit_invalidates_approval():
    sid = _story(state.AWAITING_APPROVAL, approved_version=1)
    s = state.transition(sid, state.DRAFTED, "human", "edited script")
    assert s["state"] == state.DRAFTED and s["approved_version"] is None
    assert _last_event(sid)["data"]["approval_invalidated"] is True
    assert _raises(lambda: state.transition(sid, state.APPROVED, "human", "approve stale"))


def test_needs_human_exits():
    for to in (state.INVESTIGATING, state.DRAFTED, state.KILLED):
        sid = _story(state.NEEDS_HUMAN)
        assert state.transition(sid, to, "human", "resolved")["state"] == to
    sid = _story(state.NEEDS_HUMAN)
    assert _raises(lambda: state.transition(sid, state.AWAITING_APPROVAL, "human", "skip editor"))


if __name__ == "__main__":
    fails = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"PASS {name}")
            except Exception as e:  # noqa: BLE001
                fails += 1
                print(f"FAIL {name}: {type(e).__name__}: {e}")
    sys.exit(1 if fails else 0)
