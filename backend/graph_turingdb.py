"""TuringDB mirror for the evidence graph.

TuringDB has no Windows build, so the server, the visualiser (localhost:8080) and a small HTTP bridge
run in Docker (scripts/turingdb-start.sh). This module turns graph ops into Cypher and posts them to
the bridge (localhost:6667), which runs them through the official client in ONE change:
phase 1 MERGE nodes, COMMIT, phase 2 MERGE edges, COMMIT, CHANGE SUBMIT.

Schema: (:Person {name, team}) (:Team {name}) (:Story {id, headline, state})
(:Claim {id, text, kind, status}) (:Source {id, kind, ref, timestamp, excerpt})
Edges: MEMBER_OF, ABOUT (Claim->Story), MAKES (Person->Claim), SUPPORTS / CONTRADICTS (Source->Claim),
SAID (Person->Source).
"""
import json
import os
import threading
import time
import urllib.request

from backend import config

GRAPH = os.environ.get("HNN_TURINGDB_GRAPH", "hnn")
_host = "127.0.0.1" if config.TURINGDB_HOST in ("localhost", "") else config.TURINGDB_HOST
BRIDGE_URL = os.environ.get("TURINGDB_BRIDGE_URL") or f"http://{_host}:{os.environ.get('TURINGDB_BRIDGE_PORT', '6667')}"
HEALTH_TTL_UP_S = 10.0
HEALTH_TTL_DOWN_S = 8.0

_lock = threading.Lock()  # serialises writes
_health = {"ok": False, "at": 0.0}


def _http(path: str, body: dict | None = None, timeout: float = 5.0) -> dict:
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(BRIDGE_URL + path, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def healthy(force: bool = False) -> bool:
    """Cached health of bridge + TuringDB server. Never raises."""
    now = time.monotonic()
    ttl = HEALTH_TTL_UP_S if _health["ok"] else HEALTH_TTL_DOWN_S
    if not force and _health["at"] and now - _health["at"] < ttl:
        return _health["ok"]
    try:
        ok = bool(_http("/health", timeout=0.8).get("ok"))
    except Exception:
        ok = False
    _health.update(ok=ok, at=time.monotonic())
    return ok


def enabled() -> bool:
    return healthy()


def _phases(ops: list) -> list:
    nodes, edges = [], []

    def n(q, **p):
        nodes.append({"q": q, "p": p})

    def e(q, **p):
        edges.append({"q": q, "p": p})

    def person(name, team=""):
        if team:
            n("MERGE (p:Person {name: $name}) SET p.team = $team", name=name, team=team)
            n("MERGE (t:Team {name: $team})", team=team)
            e("MATCH (p:Person {name: $name}), (t:Team {name: $team}) MERGE (p)-[:MEMBER_OF]->(t)",
              name=name, team=team)
        else:
            n("MERGE (p:Person {name: $name})", name=name)

    for op in ops:
        k = op["op"]
        if k == "story":
            n("MERGE (s:Story {id: $id}) SET s.headline = $headline, s.state = $state",
              id=op["id"], headline=op.get("headline") or "", state=op.get("state") or "")
        elif k == "person":
            person(op["name"], op.get("team") or "")
        elif k == "claim":
            n("MERGE (s:Story {id: $id})", id=op["story_id"])
            n("MERGE (c:Claim {id: $id}) SET c.text = $text, c.kind = $kind, c.status = $status",
              id=op["id"], text=op.get("text") or "", kind=op.get("kind") or "fact",
              status=op.get("status") or "unverified")
            e("MATCH (c:Claim {id: $cid}), (s:Story {id: $sid}) MERGE (c)-[:ABOUT]->(s)",
              cid=op["id"], sid=op["story_id"])
            if op.get("speaker"):
                person(op["speaker"])
                e("MATCH (p:Person {name: $name}), (c:Claim {id: $cid}) MERGE (p)-[:MAKES]->(c)",
                  name=op["speaker"], cid=op["id"])
        elif k == "source":
            n("MERGE (s:Source {id: $id}) SET s.kind = $kind, s.ref = $ref, s.timestamp = $timestamp, "
              "s.excerpt = $excerpt", id=op["id"], kind=op.get("kind") or "", ref=op.get("ref") or "",
              timestamp=op.get("timestamp") or "", excerpt=op.get("excerpt") or "")
            if op.get("speaker"):
                person(op["speaker"])
                e("MATCH (p:Person {name: $name}), (s:Source {id: $sid}) MERGE (p)-[:SAID]->(s)",
                  name=op["speaker"], sid=op["id"])
        elif k == "link":
            rel = "CONTRADICTS" if op["relation"] == "CONTRADICTS" else "SUPPORTS"
            e(f"MATCH (s:Source {{id: $sid}}), (c:Claim {{id: $cid}}) MERGE (s)-[:{rel}]->(c)",
              sid=op["source_id"], cid=op["claim_id"])
        elif k == "status":
            n("MATCH (c:Claim {id: $id}) SET c.status = $status", id=op["claim_id"], status=op["status"])
    return [p for p in (nodes, edges) if p]


def apply(ops: list) -> dict | None:
    """Mirror a batch of ops in one TuringDB change. Raises on failure (graph.py swallows it)."""
    if not ops or not healthy():
        return None
    phases = _phases(ops)
    if not phases:
        return None
    with _lock:
        try:
            res = _http("/apply", {"graph": GRAPH, "phases": phases}, timeout=30.0)
        except Exception:
            _health.update(ok=False, at=time.monotonic())
            raise
    if res.get("errors"):
        print(f"[graph] turingdb statement errors: {res['errors'][:3]}", flush=True)
    return res


def query(cypher: str, params: dict | None = None) -> dict:
    """Read helper: {columns, rows}. Raises if TuringDB is down."""
    return _http("/query", {"graph": GRAPH, "q": cypher, "p": params or {}}, timeout=15.0)
