"""Run: HNN_DB_PATH=backend/data/test-graph.db .venv/Scripts/python.exe -m backend.tests.test_graph
(also works under pytest). Passes with or without TuringDB running."""
import os
import time

os.environ.setdefault("HNN_DB_PATH", "backend/data/test-graph.db")
os.environ.setdefault("HNN_TURINGDB_GRAPH", "hnn_test")  # keep test data out of the demo graph

from backend import db, graph  # noqa: E402


def test_sqlite_graph():
    sid = db.new_id("s")
    graph.upsert_story(sid, "Team claims 10x speedup", "INVESTIGATING")
    graph.upsert_person("Ada Tester", "Team Rocket")
    c1 = graph.add_claim(sid, "The demo runs 10x faster than baseline", "fact", "Ada Tester")
    c2 = graph.add_claim(sid, "It is the best project here", "opinion", "Ada Tester")
    s1 = graph.add_source(sid, "interview", "i_abc123", 12.5, "we measured ten times faster")
    s2 = graph.add_source(sid, "web", "https://example.com/bench", None, "benchmark shows 2x")
    graph.link(c1, s1, "SUPPORTS")
    graph.link(c1, s2, "contradicts")
    graph.link(c1, s2, "CONTRADICTS")  # idempotent
    graph.set_claim_status(c1, "contradicted")
    ev = graph.story_evidence(sid)
    assert [c["id"] for c in ev["claims"]] == [c1, c2], ev["claims"]
    assert ev["claims"][0]["status"] == "contradicted" and ev["claims"][1]["status"] == "unverified"
    assert ev["claims"][1]["kind"] == "opinion" and ev["claims"][0]["speaker"] == "Ada Tester"
    assert {s["id"] for s in ev["sources"]} == {s1, s2}
    assert next(s for s in ev["sources"] if s["id"] == s1)["timestamp"] == "12.5"
    assert sorted((e["claim_id"], e["source_id"], e["relation"]) for e in ev["edges"]) == sorted(
        [(c1, s1, "SUPPORTS"), (c1, s2, "CONTRADICTS")])
    types = [e["type"] for e in db.all("events", "story_id=?", (sid,))]
    assert types.count("claim.added") == 2 and types.count("evidence.linked") == 3, types
    for bad in (lambda: graph.link(c1, s1, "LIKES"), lambda: graph.set_claim_status(c1, "maybe")):
        try:
            bad()
            raise AssertionError("expected ValueError")
        except ValueError:
            pass


def test_async_mirror_is_fast_and_never_raises():
    sid = db.new_id("s")
    t0 = time.perf_counter()
    graph.upsert_story(sid, "Breaking", "DISCOVERED", async_mirror=True)
    c = graph.add_claim(sid, "Async claim", "opinion", "Bob", async_mirror=True)
    s = graph.add_source(sid, "interview", "i_x", "3.0", "quote", async_mirror=True)
    graph.link(c, s, "SUPPORTS", async_mirror=True)
    graph.set_claim_status(c, "supported", async_mirror=True)
    ms = (time.perf_counter() - t0) * 1000
    assert ms < 1500, f"async path took {ms:.0f} ms"
    ev = graph.story_evidence(sid)
    assert ev["claims"][0]["status"] == "supported" and len(ev["edges"]) == 1
    assert graph.flush(30)
    assert graph.backend_name() in ("turingdb", "sqlite")
    if graph.backend_name() == "turingdb":
        from backend import graph_turingdb as t
        r = t.query("MATCH (p:Person)-[:MAKES]->(c:Claim {id: $c})<-[r]-(s:Source) RETURN p.name, c.status, type(r), s.id",
                    {"c": c})
        assert r["rows"] == [["Bob", "supported", "SUPPORTS", s]], r
        r = t.query("MATCH (c:Claim {id: $c})-[:ABOUT]->(st:Story) RETURN st.id, st.headline", {"c": c})
        assert r["rows"] == [[sid, "Breaking"]], r
        print("turingdb mirror verified")
    print(f"async path {ms:.0f} ms, backend={graph.backend_name()}")


if __name__ == "__main__":
    test_sqlite_graph()
    test_async_mirror_is_fast_and_never_raises()
    print("OK graph tests passed, backend =", graph.backend_name())
