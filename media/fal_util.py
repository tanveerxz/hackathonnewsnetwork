"""Thin fal wrapper: timing, latency events, content-addressed file cache under backend/data/media/."""
import hashlib
import re
import time
from pathlib import Path

import requests

from backend import config, events

MEDIA_DIR: Path = config.MEDIA_DIR


def key_hash(*parts) -> str:
    return hashlib.sha1("|".join(str(p) for p in parts).encode()).hexdigest()[:16]


def safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "_", name)[:40] or "x"


def cached_path(cache_key: str, tag: str, ext: str, out_dir: Path | None = None) -> Path:
    d = out_dir or MEDIA_DIR
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{safe(cache_key)}_{key_hash(cache_key, tag)}.{ext}"


def have_key() -> bool:
    return bool(config.FAL_KEY)


def call(endpoint: str, arguments: dict, story_id: str | None = None, timeout: float = 60) -> tuple[dict, int]:
    """Run a fal endpoint (queue subscribe). Returns (result, latency_ms). Logs latency, raises on failure."""
    if not have_key():
        raise RuntimeError("FAL_KEY missing")
    import fal_client
    t0 = time.time()
    try:
        client = fal_client.SyncClient(key=config.FAL_KEY, default_timeout=timeout)
        res = client.subscribe(endpoint, arguments=arguments)
    except Exception:
        events.latency(f"fal:{endpoint}", (time.time() - t0) * 1000, story_id, ok=False)
        raise
    ms = int((time.time() - t0) * 1000)
    events.latency(f"fal:{endpoint}", ms, story_id)
    return res, ms


def download(url: str, dest: Path, timeout: float = 60) -> Path:
    r = requests.get(url, timeout=timeout)
    r.raise_for_status()
    tmp = dest.with_suffix(dest.suffix + ".part")
    tmp.write_bytes(r.content)
    tmp.replace(dest)
    return dest


def public_url(path: Path) -> str:
    return f"/files/media/{path.name}"
