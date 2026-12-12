"""Structured decision feed. Stored in SQLite, pushed to SSE subscribers. Thread-safe emit."""
import asyncio
import json
import threading

from backend import db

_subscribers: set[asyncio.Queue] = set()
_loop: asyncio.AbstractEventLoop | None = None
_lock = threading.Lock()


def bind_loop(loop: asyncio.AbstractEventLoop) -> None:
    global _loop
    _loop = loop


def emit(type: str, summary: str, story_id: str | None = None, data: dict | None = None) -> dict:
    ev = db.insert("events", ts=db.now(), type=type, story_id=story_id, summary=summary, data=data or {})
    print(f"[event] {type} {story_id or ''} {summary}", flush=True)
    if _loop is not None:
        with _lock:
            subs = list(_subscribers)
        for q in subs:
            try:
                _loop.call_soon_threadsafe(q.put_nowait, ev)
            except RuntimeError:
                pass
    return ev


def latency(name: str, ms: float, story_id: str | None = None, ok: bool = True) -> dict:
    return emit("latency", f"{name} {'ok' if ok else 'FAILED'} in {int(ms)} ms", story_id,
                {"name": name, "ms": int(ms), "ok": ok})


def recent(limit: int = 100) -> list[dict]:
    rows = db.all("events", order="id DESC")[:limit]
    return list(reversed(rows))


async def stream():
    q: asyncio.Queue = asyncio.Queue()
    with _lock:
        _subscribers.add(q)
    try:
        yield ": connected\n\n"
        while True:
            try:
                ev = await asyncio.wait_for(q.get(), timeout=15)
                yield f"data: {json.dumps(ev)}\n\n"
            except asyncio.TimeoutError:
                yield ": ping\n\n"
    finally:
        with _lock:
            _subscribers.discard(q)
