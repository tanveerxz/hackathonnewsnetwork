"""Narration TTS via fal. narrate(text, cache_key) -> {path, url, latency_ms, provider, duration_s}.
Primary: ElevenLabs Turbo v2.5 on fal. Secondary: MiniMax speech-02-turbo. Both fail -> url None (browser TTS)."""
import json
import subprocess
import time

from media import fal_util

PROVIDERS = [
    ("fal-ai/elevenlabs/tts/turbo-v2.5", lambda t: {"text": t, "voice": "Daniel", "stability": 0.45,
                                                    "similarity_boost": 0.75, "speed": 1.05}),
    ("fal-ai/minimax/speech-02-turbo", lambda t: {"text": t, "output_format": "url", "language_boost": "English",
                                                  "voice_setting": {"voice_id": "Wise_Woman", "speed": 1.05}}),
]


def duration(path) -> float:
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
                             capture_output=True, text=True, check=True).stdout
        return round(float(json.loads(out)["format"]["duration"]), 2)
    except Exception:
        return 0.0


def _to_48k(src, dest) -> None:
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-ar", "48000", "-ac", "1",
                    "-b:a", "128k", str(dest)], check=True)


def narrate(text: str, cache_key: str, story_id: str | None = None, timeout: float = 25) -> dict:
    text = text.replace("—", ",").replace("–", " to ")
    p = fal_util.cached_path(cache_key, text, "mp3")
    if p.exists() and p.stat().st_size > 500:
        return {"path": str(p), "url": fal_util.public_url(p), "latency_ms": 0, "provider": "cache",
                "duration_s": duration(p)}
    t0 = time.time()
    for endpoint, build in PROVIDERS:
        try:
            res, _ = fal_util.call(endpoint, build(text), story_id, timeout=timeout)
            raw = p.with_suffix(".raw")
            fal_util.download(res["audio"]["url"], raw)
            _to_48k(raw, p)
            raw.unlink(missing_ok=True)
            return {"path": str(p), "url": fal_util.public_url(p), "latency_ms": int((time.time() - t0) * 1000),
                    "provider": endpoint, "duration_s": duration(p)}
        except Exception as e:
            print(f"[media.tts] {endpoint} failed: {e}")
    return {"path": None, "url": None, "latency_ms": int((time.time() - t0) * 1000), "provider": None,
            "duration_s": 0.0}
