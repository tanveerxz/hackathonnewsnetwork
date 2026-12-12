"""HNN API. Skeleton by orchestrator; core agent owns and extends it."""
import asyncio
import importlib
import threading
import traceback

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from backend import config, db, events

app = FastAPI(title="HNN")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.on_event("startup")
async def _startup():
    events.bind_loop(asyncio.get_running_loop())


def background(fn, *args):
    """Run blocking work off the request thread. Errors become a system event, never a crash."""
    def run():
        try:
            fn(*args)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            events.emit("system", f"{getattr(fn, '__name__', 'task')} failed: {e}")
    threading.Thread(target=run, daemon=True).start()


def _orchestrator():
    try:
        return importlib.import_module("backend.orchestrator")
    except Exception:  # noqa: BLE001
        return None


# ---------- tips ----------
class TipIn(BaseModel):
    name: str
    team: str = ""
    project: str = ""
    tip: str
    phone: str = ""
    consent: bool = False


@app.post("/api/tips")
def create_tip(t: TipIn):
    if not t.tip.strip():
        raise HTTPException(400, "tip is empty")
    phone = t.phone.strip() if t.consent else ""
    row = db.insert("tips", id=db.new_id("t"), name=t.name.strip(), team=t.team.strip(), project=t.project.strip(),
                    tip=t.tip.strip(), phone=phone, consent=int(t.consent))
    events.emit("tip.received", f"Tip from {row['name']}{' (' + row['team'] + ')' if row['team'] else ''}: "
                f"{row['tip'][:90]}", data={"tip_id": row["id"], "consent": bool(t.consent)})
    orch = _orchestrator()
    if orch and hasattr(orch, "tip_received"):
        background(orch.tip_received, row["id"])
    return {"id": row["id"]}


@app.get("/api/tips")
def list_tips():
    return db.all("tips", order="created_at DESC")


# ---------- stories ----------
@app.get("/api/stories")
def list_stories():
    return db.all("stories", order="updated_at DESC")


@app.get("/api/stories/{sid}")
def get_story(sid: str):
    s = db.get("stories", sid)
    if not s:
        raise HTTPException(404, "no such story")
    s["claims"] = db.all("claims", "story_id=?", (sid,), "created_at")
    s["sources"] = db.all("sources", "story_id=?", (sid,), "created_at")
    ids = [c["id"] for c in s["claims"]]
    s["evidence"] = (db.query(f"SELECT * FROM evidence WHERE claim_id IN ({','.join('?' * len(ids))})", tuple(ids))
                     if ids else [])
    s["interviews"] = db.all("interviews", "story_id=?", (sid,), "created_at")
    s["assets"] = db.all("assets", "story_id=?", (sid,), "created_at")
    return s


# ---------- events ----------
@app.get("/api/events")
async def sse():
    return StreamingResponse(events.stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/events/recent")
def recent_events(limit: int = 100):
    return events.recent(limit)


# ---------- config ----------
@app.get("/api/config/public")
def public_config():
    graph_backend = "sqlite"
    try:
        graph = importlib.import_module("backend.graph")
        graph_backend = graph.backend_name()
    except Exception:  # noqa: BLE001
        pass
    base = config.PUBLIC_BASE_URL or "http://localhost:3000"
    return {"tip_url": f"{base}/tip", "public_base_url": base,
            "mission_objective": db.kv_get("objective", config.DEFAULT_OBJECTIVE), "graph_backend": graph_backend}


@app.get("/api/health")
def health():
    return {"ok": True}


# ---------- static ----------
app.mount("/files/assets", StaticFiles(directory=str(config.ASSETS_DIR), check_dir=False), name="assets")
app.mount("/files/media", StaticFiles(directory=str(config.MEDIA_DIR)), name="media")


# ---------- optional routers (a broken module must not break the app) ----------
for mod in ("backend.routes_core", "backend.interviewer.routes", "backend.breaking"):
    try:
        m = importlib.import_module(mod)
        if hasattr(m, "router"):
            app.include_router(m.router)
            print(f"[app] mounted {mod}", flush=True)
    except ModuleNotFoundError as e:
        if not (e.name and mod.startswith(e.name)):
            traceback.print_exc()
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        print(f"[app] FAILED to mount {mod}, continuing", flush=True)
