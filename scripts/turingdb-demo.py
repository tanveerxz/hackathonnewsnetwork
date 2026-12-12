"""Builds a visible example in TuringDB graph "hnn": one Story with a CONTRADICTED claim linked to its
two sources (one SUPPORTS, one CONTRADICTS) plus the people who said them. Idempotent (MERGE), does not
touch SQLite. Run from repo root after scripts/turingdb-start.sh:
    .venv/Scripts/python.exe scripts/turingdb-demo.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend import graph_turingdb as t  # noqa: E402

STORY = "s_demo01"
OPS = [
    {"op": "story", "id": STORY, "headline": "Team Turbo says its agent is 10x faster. The benchmark disagrees.",
     "state": "NEEDS_HUMAN"},
    {"op": "person", "name": "Maya Okafor", "team": "Team Turbo"},
    {"op": "person", "name": "Jonas Reed", "team": "Team Latency"},
    {"op": "claim", "id": "c_demo01", "story_id": STORY, "kind": "fact", "status": "contradicted",
     "speaker": "Maya Okafor", "text": "Our agent answers 10x faster than the baseline"},
    {"op": "claim", "id": "c_demo02", "story_id": STORY, "kind": "opinion", "status": "supported",
     "speaker": "Maya Okafor", "text": "Maya Okafor thinks this is the most fun project in the room"},
    {"op": "source", "id": "src_demo01", "kind": "interview", "ref": "i_demo01", "timestamp": "42.5",
     "speaker": "Maya Okafor", "excerpt": "We measured it last night, it is ten times faster than the baseline."},
    {"op": "source", "id": "src_demo02", "kind": "interview", "ref": "i_demo02", "timestamp": "17.0",
     "speaker": "Jonas Reed", "excerpt": "I ran their benchmark myself. It came out at about two times, not ten."},
    {"op": "source", "id": "src_demo03", "kind": "interview", "ref": "i_demo01", "timestamp": "63.0",
     "speaker": "Maya Okafor", "excerpt": "Honestly this is the most fun project in the room."},
    {"op": "link", "claim_id": "c_demo01", "source_id": "src_demo01", "relation": "SUPPORTS"},
    {"op": "link", "claim_id": "c_demo01", "source_id": "src_demo02", "relation": "CONTRADICTS"},
    {"op": "link", "claim_id": "c_demo02", "source_id": "src_demo03", "relation": "SUPPORTS"},
]

VIS_QUERY = ('MATCH (p:Person)-[said:SAID]->(src:Source)-[ev]->(c:Claim {status: "contradicted"})-[about:ABOUT]->(s:Story) '
             'RETURN p, said, src, ev, c, about, s')
VIS_ALL = "MATCH (a)-[r]->(b) RETURN a, r, b"

if __name__ == "__main__":
    if not t.healthy(force=True):
        print("TuringDB is not reachable. Start it first: bash scripts/turingdb-start.sh")
        sys.exit(1)
    res = t.apply(OPS)
    print(f"wrote demo story to graph '{t.GRAPH}': {res}")
    r = t.query("MATCH (p:Person)-[:SAID]->(src:Source)-[ev]->(c:Claim {id: $c}) "
                "RETURN p.name, src.id, type(ev), c.status, c.text", {"c": "c_demo01"})
    for row in r["rows"]:
        print("  ", row)
    assert sorted(x[2] for x in r["rows"]) == ["CONTRADICTS", "SUPPORTS"], "demo graph incomplete"
    print("\nOpen http://localhost:8080 , pick graph 'hnn', and paste:\n")
    print("  " + VIS_QUERY)
    print("\nWhole graph:\n\n  " + VIS_ALL)
