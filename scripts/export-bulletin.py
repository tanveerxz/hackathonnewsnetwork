"""Export the MP4 backup of the bulletin: every ON_AIR segment -> backend/data/media/bulletin.mp4 (1080p30, 48 kHz).

  .venv/Scripts/python.exe scripts/export-bulletin.py                    from the live server queue (:8000)
  .venv/Scripts/python.exe scripts/export-bulletin.py --db               read SQLite directly (server down)
  .venv/Scripts/python.exe scripts/export-bulletin.py --story s_a s_b    only these stories, in this order
  .venv/Scripts/python.exe scripts/export-bulletin.py --out D:/hnn.mp4 --no-local-tts --newest-first

Segments without narration audio (FAL_KEY missing or TTS failed) get an offline Windows voice so the backup is
never silent (skip with --no-local-tts). A segment that fails to render is skipped, not fatal.
Served at /files/media/bulletin.mp4 when written to the default path.
"""
import argparse
import hashlib
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend import config  # noqa: E402
from media import compose  # noqa: E402


def from_api(base: str) -> list[dict]:
    base = base.rstrip("/").replace("//localhost", "//127.0.0.1")
    with urllib.request.urlopen(base + "/api/broadcast/queue", timeout=10) as r:
        return json.loads(r.read().decode())


def from_db() -> list[dict]:
    from backend import db
    return [s["segment"] for s in db.all("stories", "state='ON_AIR'", (), "updated_at DESC")
            if isinstance(s.get("segment"), dict)]


def local_tts(text: str, out: Path) -> bool:
    """Offline narration with the Windows speech engine. True when a usable WAV was written."""
    txt = out.with_suffix(".txt")
    txt.write_text(text, encoding="utf-8")
    ps = ("Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
          "$s.Rate = 1; $s.SetOutputToWaveFile($args[1]); "
          "$s.Speak([System.IO.File]::ReadAllText($args[0])); $s.Dispose()")
    try:
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", f"& {{ {ps} }}", str(txt), str(out)],
                       capture_output=True, text=True, timeout=120)
    except Exception as e:  # noqa: BLE001
        print(f"  local tts failed: {e}")
    finally:
        txt.unlink(missing_ok=True)
    return out.exists() and out.stat().st_size > 2000


def probe(path: Path) -> str:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
                         capture_output=True, text=True).stdout
    try:
        info = json.loads(out)
        v = next(s for s in info["streams"] if s["codec_type"] == "video")
        a = next(s for s in info["streams"] if s["codec_type"] == "audio")
        return (f"{v['codec_name']} {v['width']}x{v['height']} {v['r_frame_rate']} fps, {a['codec_name']} "
                f"{a['sample_rate']} Hz, {float(info['format']['duration']):.1f}s, {path.stat().st_size // 1024} KB")
    except Exception:  # noqa: BLE001
        return "ffprobe could not read the file"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8000")
    ap.add_argument("--db", action="store_true", help="read SQLite directly instead of the API")
    ap.add_argument("--out", default=str(config.MEDIA_DIR / "bulletin.mp4"))
    ap.add_argument("--story", nargs="*", help="only these story ids, in this order")
    ap.add_argument("--newest-first", action="store_true", help="default is oldest first (running order)")
    ap.add_argument("--no-local-tts", action="store_true")
    ap.add_argument("--no-intro", action="store_true")
    a = ap.parse_args()

    t0 = time.time()
    try:
        segs = from_db() if a.db else from_api(a.base)
    except Exception as e:  # noqa: BLE001
        print(f"API not reachable ({e}), reading SQLite directly")
        segs = from_db()
    if a.story:
        by_id = {s.get("story_id"): s for s in segs}
        segs = [by_id[i] for i in a.story if i in by_id]
    elif not a.newest_first:
        segs = list(reversed(segs))
    if not segs:
        print("FAIL no ON_AIR segments to export")
        return 1

    tmp = config.MEDIA_DIR / "_bulletin_parts"
    tmp.mkdir(parents=True, exist_ok=True)
    ready = []
    for i, seg in enumerate(segs):
        seg = dict(seg)
        label = f"{seg.get('story_id')} {str(seg.get('headline'))[:60]!r}"
        if not compose.resolve(seg.get("narration_url")):
            seg["narration_url"] = None
            script = seg.get("script") or " ".join(c.get("text", "") for c in seg.get("captions") or [])
            if script and not a.no_local_tts:
                wav = tmp / f"tts_{hashlib.sha1(script.encode()).hexdigest()[:12]}.wav"
                if (wav.exists() and wav.stat().st_size > 2000) or local_tts(script, wav):
                    seg["narration_path"] = str(wav)
                    label += " (offline voice)"
            if not seg.get("narration_path"):
                label += " (NO narration)"
        try:  # render once here so one bad segment cannot sink the bulletin
            compose.segment_mp4(seg, tmp / f"check_{i}.mp4")
            ready.append(seg)
            print(f"  ok   {label}")
        except Exception as e:  # noqa: BLE001
            print(f"  SKIP {label}: {str(e)[-200:]}")
        (tmp / f"check_{i}.mp4").unlink(missing_ok=True)
    if not ready:
        print("FAIL no segment could be rendered")
        return 1
    out = Path(a.out)
    part = out.with_name(out.stem + ".part.mp4")
    compose.bulletin_mp4(ready, part, intro=not a.no_intro, outro=not a.no_intro)
    part.replace(out)  # the old backup stays in place until the new one is complete
    print(f"PASS {out}  {len(ready)}/{len(segs)} segments, {probe(out)}, {time.time() - t0:.0f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
