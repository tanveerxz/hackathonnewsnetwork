"""Evidence graph. SQLite (claims, sources, evidence) is always written and is the source of truth.
Every write is mirrored to TuringDB when it is reachable (backend/graph_turingdb.py). TuringDB being down
never raises here. Pass async_mirror=True on the latency-critical path: the mirror then runs on a
background thread and the call returns as soon as SQLite is written."""
import threading
from concurrent.futures import ThreadPoolExecutor

from backend import db, events

RELATIONS = ("SUPPORTS", "CONTRADICTS")
STATUSES = ("unverified", "supported", "contradicted")
SYNC_MIRROR_TIMEOUT_S = 6.0

# One worker: mirror ops keep their order whether they were queued sync or async.
_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="graph-mirror")
_pending = 0
_dirty = False  # a mirror write was dropped: replay SQLite on the next successful write
_pending_lock = threading.Lock()


def _tdb():
    try:
        from backend import graph_turingdb
        return graph_turingdb
    except Exception as e:  # import must never break the SQLite path
        print(f"[graph] turingdb mirror unavailable: {e}", flush=True)
        return None


def _run(ops: list) -> None:
    """Worker: send ops to TuringDB. If it was unreachable (apply returns None) or failed, remember that and
    replay SQLite into TuringDB on the next write that gets through, so a blip never leaves the mirror stale."""
    global _pending, _dirty
    try:
        t = _tdb()
        if t is not None:
            if t.apply(ops) is None:
                if not _dirty:
                    print("[graph] turingdb unreachable, mirror deferred (replayed from SQLite on recovery)", flush=True)
                _dirty = True
            elif _dirty:
                _dirty = False
                t.apply(_resync_ops())
                print("[graph] turingdb back, mirror replayed from SQLite", flush=True)
    except Exception as e:
        _dirty = True
        print(f"[graph] turingdb mirror failed: {type(e).__name__}: {e}", flush=True)
    finally:
        with _pending_lock:
            _pending -= 1


def _mirror(ops: list, async_mirror: bool = False) -> None:
    """Queue ops for TuringDB. Sync waits (bounded) so the visualiser is up to date on return.
    Health is checked on the worker thread, so the async path never waits on the network."""
    global _pending
    try:
        with _pending_lock:
            _pending += 1
        fut = _pool.submit(_run, ops)
        if not async_mirror:
            try:
                fut.result(timeout=SYNC_MIRROR_TIMEOUT_S)
            except Exception:
                pass
    except Exception as e:
        print(f"[graph] mirror queue error: {e}", flush=True)


def _resync_ops(story_id: str | None = None) -> list:
    w, p = ("id=?", (story_id,)) if story_id else (None, ())
    ops = []
    for s in db.all("stories", w, p):
        ops.append({"op": "story", "id": s["id"], "headline": s.get("headline") or "", "state": s.get("state") or ""})
        if s.get("target_name"):
            ops.append({"op": "person", "name": s["target_name"], "team": s.get("target_team") or ""})
    w = "story_id=?" if story_id else None
    claims = db.all("claims", w, p)
    for c in claims:
        ops.append({"op": "claim", "id": c["id"], "story_id": c["story_id"], "text": c.get("text") or "",
                    "kind": c.get("kind") or "fact", "status": c.get("status") or "unverified",
                    "speaker": c.get("speaker") or ""})
    for s in db.all("sources", w, p):
        ops.append({"op": "source", "id": s["id"], "story_id": s["story_id"], "kind": s.get("kind") or "",
                    "ref": s.get("ref") or "", "timestamp": s.get("timestamp") or "",
                    "excerpt": s.get("excerpt") or "", "speaker": ""})
    ids = {c["id"] for c in claims}
    for e in db.query("SELECT claim_id, source_id, relation FROM evidence"):
        if e["claim_id"] in ids:
            ops.append({"op": "link", **e})
    return ops


def resync(story_id: str | None = None) -> int:
    """Replay SQLite (stories, claims, sources, evidence) into TuringDB in one change. Idempotent (MERGE).
    Use after TuringDB was down or restarted: `python -m backend.graph`. Returns number of ops sent."""
    ops = _resync_ops(story_id)
    if ops:
        _mirror(ops)
    return len(ops)


def flush(timeout: float = 15.0) -> bool:
    """Wait for queued async mirrors. True if drained."""
    try:
        _pool.submit(lambda: None).result(timeout=timeout)
        return True
    except Exception:
        return False


def backend_name() -> str:
    """'turingdb' only when the TuringDB connection is healthy right now, else 'sqlite'."""
    try:
        t = _tdb()
        return "turingdb" if (t is not None and t.healthy()) else "sqlite"
    except Exception:
        return "sqlite"


def upsert_story(story_id: str, headline: str, state: str, async_mirror: bool = False) -> None:
    _mirror([{"op": "story", "id": story_id, "headline": headline or "", "state": state or ""}], async_mirror)


def upsert_person(name: str, team: str | None = None, async_mirror: bool = False) -> None:
    if not name:
        return
    _mirror([{"op": "person", "name": name, "team": team or ""}], async_mirror)


def add_claim(story_id: str, text: str, kind: str = "fact", speaker: str | None = None,
              async_mirror: bool = False) -> str:
    kind = kind if kind in ("fact", "opinion") else "fact"
    cid = db.new_id("c")
    db.insert("claims", id=cid, story_id=story_id, text=text, kind=kind, speaker=speaker, status="unverified")
    _safe_emit("claim.added", f"Claim logged ({kind}): {_short(text)}", story_id,
               {"claim_id": cid, "text": text, "kind": kind, "speaker": speaker, "status": "unverified"})
    _mirror([{"op": "claim", "id": cid, "story_id": story_id, "text": text, "kind": kind,
              "status": "unverified", "speaker": speaker or ""}], async_mirror)
    return cid


def add_source(story_id: str, kind: str, ref: str | None, timestamp=None, excerpt: str | None = None,
               speaker: str | None = None, async_mirror: bool = False) -> str:
    """speaker is optional (extra to the contract): mirrors (:Person)-[:SAID]->(:Source) in TuringDB."""
    sid = db.new_id("src")
    ts = None if timestamp is None else str(timestamp)
    db.insert("sources", id=sid, story_id=story_id, kind=kind, ref=ref, timestamp=ts, excerpt=excerpt)
    _mirror([{"op": "source", "id": sid, "story_id": story_id, "kind": kind or "", "ref": ref or "",
              "timestamp": ts or "", "excerpt": excerpt or "", "speaker": speaker or ""}], async_mirror)
    return sid


def link(claim_id: str, source_id: str, relation: str, async_mirror: bool = False) -> None:
    relation = (relation or "").upper()
    if relation not in RELATIONS:
        raise ValueError(f"relation must be one of {RELATIONS}")
    db.query("INSERT OR REPLACE INTO evidence(claim_id, source_id, relation) VALUES(?,?,?)",
             (claim_id, source_id, relation))
    claim = db.get("claims", claim_id) or {}
    src = db.get("sources", source_id) or {}
    verb = "supports" if relation == "SUPPORTS" else "contradicts"
    _safe_emit("evidence.linked",
               f"{(src.get('kind') or 'source').capitalize()} source {verb} claim: {_short(claim.get('text'))}",
               claim.get("story_id"),
               {"claim_id": claim_id, "source_id": source_id, "relation": relation,
                "source_kind": src.get("kind"), "ref": src.get("ref"), "timestamp": src.get("timestamp")})
    _mirror([{"op": "link", "claim_id": claim_id, "source_id": source_id, "relation": relation}], async_mirror)


def set_claim_status(claim_id: str, status: str, async_mirror: bool = False) -> None:
    status = (status or "").lower()
    if status not in STATUSES:
        raise ValueError(f"status must be one of {STATUSES}")
    db.query("UPDATE claims SET status=? WHERE id=?", (status, claim_id))
    _mirror([{"op": "status", "claim_id": claim_id, "status": status}], async_mirror)


def story_evidence(story_id: str) -> dict:
    """{claims: [...], sources: [...], edges: [{claim_id, source_id, relation}]} from SQLite."""
    claims = db.all("claims", "story_id=?", (story_id,), "created_at, rowid")
    sources = db.all("sources", "story_id=?", (story_id,), "created_at, rowid")
    edges = db.query(
        "SELECT e.claim_id, e.source_id, e.relation FROM evidence e JOIN claims c ON c.id = e.claim_id "
        "WHERE c.story_id=? ORDER BY e.rowid", (story_id,))
    return {"claims": claims, "sources": sources, "edges": edges}


def _short(text, n: int = 90) -> str:
    text = (text or "").strip()
    return text if len(text) <= n else text[: n - 3] + "..."


def _safe_emit(type_: str, summary: str, story_id, data: dict) -> None:
    try:
        events.emit(type_, summary, story_id, data)
    except Exception as e:
        print(f"[graph] event emit failed: {e}", flush=True)


if __name__ == "__main__":
    print("backend:", backend_name())
    print("resynced ops:", resync())
