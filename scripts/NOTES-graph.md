# NOTES from graph agent (for orchestrator)

- TuringDB has no Windows build (wheels are Linux/macOS only, client is a native extension). It runs in Docker:
  `bash scripts/turingdb-start.sh` (or `.\scripts\turingdb-start.ps1`). Needs Docker Desktop running.
  Ports on 127.0.0.1: 6666 server, 8080 visualiser, 6667 HNN bridge (backend talks to the bridge over HTTP).
  Suggest `scripts/start-all*` calls `bash scripts/turingdb-start.sh` first (takes about 10 s, safe to rerun).
- `graph.add_source(...)` accepts an optional `speaker=` kwarg (extra to the contract). Pass the interviewee/tipster
  name so the visualiser shows (:Person)-[:SAID]->(:Source). Editor agent: please pass it when known.
- All writes take `async_mirror=True`. Sync mirror costs about 150 to 300 ms per write; SQLite only is about 3 ms.
  Breaking path should use `async_mirror=True`.
- If TuringDB was down/restarted while stories were written: `.venv/Scripts/python.exe -m backend.graph`
  replays SQLite into TuringDB (idempotent).
- `backend_name()` is cached (10 s when up, 8 s when down; a down check costs at most 0.8 s).
- Demo graph: `.venv/Scripts/python.exe scripts/turingdb-demo.py` (writes only to TuringDB, story id s_demo01).
- Tests use graph `hnn_test` in TuringDB and `backend/data/test-graph.db`; please gitignore `backend/data/`.
