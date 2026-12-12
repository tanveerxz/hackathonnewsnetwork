"""FLUX Schnell visuals via fal. visual(prompt, cache_key) -> {path, url, latency_ms}"""
import subprocess
import time
from pathlib import Path

from media import fal_util

ENDPOINT = "fal-ai/flux/schnell"
STYLE = ", professional television news broadcast photo, 16:9, sharp, natural lighting, no text, no logos, no watermark"


def generate_to(prompt: str, dest: Path, size="landscape_16_9", story_id=None, style=STYLE) -> int:
    res, ms = fal_util.call(ENDPOINT, {"prompt": prompt + style, "image_size": size, "num_inference_steps": 4,
                                       "num_images": 1, "output_format": "jpeg"}, story_id)
    fal_util.download(res["images"][0]["url"], dest)
    return ms


def visual(prompt: str, cache_key: str, story_id: str | None = None) -> dict:
    p = fal_util.cached_path(cache_key, prompt, "jpg")
    if p.exists() and p.stat().st_size > 1000:
        return {"path": str(p), "url": fal_util.public_url(p), "latency_ms": 0, "cached": True}
    t0 = time.time()
    try:
        generate_to(prompt, p, story_id=story_id)
    except Exception as e:
        # placeholder so compose still works; flagged
        print(f"[media.images] fal failed: {e}")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                        "color=c=0x0B1F44:s=1920x1080", "-frames:v", "1", str(p)], check=True)
        return {"path": str(p), "url": fal_util.public_url(p), "latency_ms": int((time.time() - t0) * 1000),
                "placeholder": True}
    return {"path": str(p), "url": fal_util.public_url(p), "latency_ms": int((time.time() - t0) * 1000)}
