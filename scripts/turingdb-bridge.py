"""HNN TuringDB bridge. Runs INSIDE the TuringDB container next to the server, because the official
Python client is a native extension with no Windows build. The Windows backend talks to this over HTTP.

GET  /health                          -> {ok, graphs}
POST /apply {graph, phases: [[{q, p}, ...], ...]}   one change; COMMIT after each phase; CHANGE SUBMIT
POST /query {graph, q, p}             -> {columns, rows}
Nodes created in a change are only visible to a later MATCH after COMMIT, hence the phases
(phase 1 nodes, phase 2 edges).
"""
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from turingdb import TuringDB

HOST = os.environ.get("TURINGDB_HOST", "localhost")
PORT = int(os.environ.get("TURINGDB_PORT", "6666"))
BRIDGE_PORT = int(os.environ.get("HNN_BRIDGE_PORT", "6667"))

_lock = threading.Lock()
_client = None
_ready_graphs = set()


def client():
    global _client
    if _client is None:
        _client = TuringDB(host=HOST, port=PORT)
        _ready_graphs.clear()
    return _client


def reset():
    global _client
    _client = None
    _ready_graphs.clear()


def use_graph(c, name):
    if name not in _ready_graphs:
        if name not in c.list_loaded_graphs():
            if name in c.list_available_graphs():
                c.query(f"LOAD GRAPH {name}")
            else:
                c.create_graph(name)
        _ready_graphs.add(name)
    c.set_graph(name)
    c.checkout()


def apply(graph, phases):
    c = client()
    use_graph(c, graph)
    errors, n = [], 0
    change = c.new_change()
    c.checkout(change=change)
    try:
        for phase in phases:
            ran = False
            for st in phase:
                try:
                    c.query(st["q"], st.get("p") or None)
                    n += 1
                    ran = True
                except Exception as e:
                    errors.append(f"{st['q'][:80]} -> {str(e)[:200]}")
            if ran:
                c.query("COMMIT")
        c.query("CHANGE SUBMIT")
    finally:
        c.checkout()
    return {"ok": not errors, "statements": n, "errors": errors}


def query(graph, q, p):
    c = client()
    use_graph(c, graph)
    df = c.query(q, p or None)
    return {"columns": list(df.columns), "rows": json.loads(df.to_json(orient="values"))}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _guarded(self, fn):
        with _lock:
            for attempt in (1, 2):
                try:
                    return self._send(200, fn())
                except Exception as e:
                    reset()  # stale socket or server restart: reconnect once
                    if attempt == 2:
                        return self._send(503, {"ok": False, "error": f"{type(e).__name__}: {str(e)[:300]}"})

    def do_GET(self):
        self._guarded(lambda: {"ok": True, "graphs": client().list_loaded_graphs()})

    def do_POST(self):
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        except ValueError:
            return self._send(400, {"ok": False, "error": "bad json"})
        graph = body.get("graph") or "hnn"
        if not graph.replace("_", "").isalnum():
            return self._send(400, {"ok": False, "error": "bad graph name"})
        if self.path.startswith("/apply"):
            self._guarded(lambda: apply(graph, body.get("phases") or []))
        elif self.path.startswith("/query"):
            self._guarded(lambda: query(graph, body["q"], body.get("p")))
        else:
            self._send(404, {"ok": False, "error": "not found"})


if __name__ == "__main__":
    for _ in range(60):  # wait for the server daemon
        try:
            use_graph(client(), os.environ.get("HNN_TURINGDB_GRAPH", "hnn"))  # visible in the UI right away
            break
        except Exception:
            reset()
            time.sleep(0.5)
    print(f"[bridge] listening on 0.0.0.0:{BRIDGE_PORT}, turingdb {HOST}:{PORT}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", BRIDGE_PORT), H).serve_forever()
