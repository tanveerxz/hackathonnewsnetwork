"""Story state machine. One function, `transition`, validates, persists and emits `story.state_changed`.

DISCOVERED -> INVESTIGATING -> DRAFTED -> AWAITING_APPROVAL -> APPROVED -> PRODUCING -> ON_AIR
Any non-terminal -> KILLED (ON_AIR can also be killed: pulled off air).
DRAFTED -> INVESTIGATING is the editor reinvestigation loop: max 2, the third attempt lands in NEEDS_HUMAN.
AWAITING_APPROVAL -> DRAFTED happens on a human edit: the approval is invalidated.
NEEDS_HUMAN -> INVESTIGATING | DRAFTED | KILLED (human only).
"""
import threading

from backend import db, events

DISCOVERED = "DISCOVERED"
INVESTIGATING = "INVESTIGATING"
DRAFTED = "DRAFTED"
AWAITING_APPROVAL = "AWAITING_APPROVAL"
APPROVED = "APPROVED"
PRODUCING = "PRODUCING"
ON_AIR = "ON_AIR"
KILLED = "KILLED"
NEEDS_HUMAN = "NEEDS_HUMAN"

STATES = [DISCOVERED, INVESTIGATING, DRAFTED, AWAITING_APPROVAL, APPROVED, PRODUCING, ON_AIR, KILLED, NEEDS_HUMAN]
TERMINAL = {KILLED}
MAX_REINVESTIGATIONS = 2

TRANSITIONS = {
    DISCOVERED: {INVESTIGATING, KILLED},
    INVESTIGATING: {DRAFTED, NEEDS_HUMAN, KILLED},
    DRAFTED: {AWAITING_APPROVAL, INVESTIGATING, NEEDS_HUMAN, KILLED},
    AWAITING_APPROVAL: {APPROVED, DRAFTED, KILLED},
    APPROVED: {PRODUCING, KILLED},
    PRODUCING: {ON_AIR, KILLED},
    ON_AIR: {KILLED},
    NEEDS_HUMAN: {INVESTIGATING, DRAFTED, KILLED},
    KILLED: set(),
}

_lock = threading.RLock()


class InvalidTransition(Exception):
    pass


def can_transition(from_state: str, to_state: str) -> bool:
    return to_state in TRANSITIONS.get(from_state, set())


def _mirror_graph(story_id: str, headline: str, new_state: str) -> None:
    """Best effort mirror to the evidence graph, off thread so a slow graph never blocks a transition."""
    def run():
        try:
            from backend import graph  # lazy: owned by the graph agent, may be missing
            graph.upsert_story(story_id, headline, new_state)
        except Exception:  # noqa: BLE001
            pass
    threading.Thread(target=run, daemon=True).start()


def transition(story_id: str, to_state: str, actor: str, reason: str, data: dict | None = None) -> dict:
    """Move a story to `to_state`. Returns the updated story row.

    The returned row's `state` can differ from `to_state` in exactly one case: a third editor
    reinvestigation (DRAFTED -> INVESTIGATING) is rerouted to NEEDS_HUMAN.
    Raises InvalidTransition on an unknown story, unknown state or a move the machine does not allow.
    """
    if to_state not in TRANSITIONS:
        raise InvalidTransition(f"unknown state {to_state}")
    actor = actor or "system"
    reason = (reason or "").strip()
    with _lock:
        story = db.get("stories", story_id)
        if not story:
            raise InvalidTransition(f"no such story {story_id}")
        frm = story.get("state") or DISCOVERED
        if not can_transition(frm, to_state):
            raise InvalidTransition(f"{frm} -> {to_state} is not allowed (story {story_id})")

        fields: dict = {}
        extra: dict = {}
        reinv = int(story.get("reinvestigations") or 0)

        if frm == DRAFTED and to_state == INVESTIGATING:
            if reinv >= MAX_REINVESTIGATIONS:
                to_state = NEEDS_HUMAN
                extra["rerouted_from"] = INVESTIGATING
                reason = (f"Reinvestigation limit reached ({MAX_REINVESTIGATIONS}), a human must decide. "
                          f"Editor wanted: {reason or 'another reinvestigation'}")
            else:
                reinv += 1
                fields["reinvestigations"] = reinv
        elif frm == NEEDS_HUMAN and to_state == INVESTIGATING:
            reinv = 0  # the human granted a fresh investigation budget
            fields["reinvestigations"] = 0
        elif frm == AWAITING_APPROVAL and to_state == DRAFTED:
            fields["approved_version"] = None  # human edit invalidates any approval
            extra["approval_invalidated"] = True
        elif to_state == APPROVED:
            fields["approved_version"] = int(story.get("script_version") or 0)
        if to_state == KILLED:
            fields["kill_reason"] = reason or "killed"
        if actor == "human" and reason:
            fields["human_reason"] = reason

        fields["state"] = to_state
        story = db.update("stories", story_id, **fields)

    payload = {"from": frm, "to": to_state, "actor": actor, "reason": reason, "reinvestigations": reinv,
               "max_reinvestigations": MAX_REINVESTIGATIONS, **extra, **(data or {})}
    headline = story.get("headline") or story_id
    summary = f"{headline}: {frm} to {to_state} by {actor}"
    if reason:
        summary += f". {reason}"
    events.emit("story.state_changed", summary, story_id, payload)
    _mirror_graph(story_id, headline, to_state)
    return story
