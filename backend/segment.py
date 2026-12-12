"""Build the Segment JSON that /broadcast plays (see CONTRACT.md "Segment JSON")."""
import json
import re
from pathlib import Path

from backend import config, db

WORDS_PER_SEC = 2.6
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp"}
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".ogg", ".webm"}
FILLER_TICKER = [
    "HNN: the only newsroom at Orchestra that never sleeps, mostly because it cannot",
    "Entrepreneurs First Shoreditch reports record levels of caffeine and ambition",
    "Got a story? Scan the QR code and tip the newsroom",
    "Every claim on this channel is checked against the evidence graph before air",
]


def path_to_url(path) -> str | None:
    """Map a local file path to its served URL (/files/media or /files/assets). None if not served."""
    if not path:
        return None
    s = str(path)
    if s.startswith("/files/") or s.startswith("http://") or s.startswith("https://"):
        return s
    try:
        p = Path(s).resolve()
    except OSError:
        return None
    for root, prefix in ((config.MEDIA_DIR, "/files/media/"), (config.ASSETS_DIR, "/files/assets/")):
        try:
            rel = p.relative_to(Path(root).resolve())
            return prefix + rel.as_posix()
        except ValueError:
            continue
    return None


def _asset_files(exts: set, prefer: tuple = ()) -> list[Path]:
    root = Path(config.ASSETS_DIR)
    if not root.exists():
        return []
    files = [p for p in sorted(root.rglob("*")) if p.is_file() and p.suffix.lower() in exts]
    files.sort(key=lambda p: (0 if any(w in p.as_posix().lower() for w in prefer) else 1, p.as_posix()))
    return files


def fallback_visuals(limit: int = 3) -> list[str]:
    """Pre-rendered studio images from assets/, used when image generation fails."""
    files = _asset_files(IMAGE_EXT, prefer=("studio", "fallback"))
    files = [p for p in files if "logo" not in p.name.lower() and "qr" not in p.name.lower()] or files
    return [path_to_url(p) for p in files[:limit]]


def fallback_narration() -> str | None:
    files = [p for p in _asset_files(AUDIO_EXT, prefer=("narration",)) if "narration" in p.name.lower()]
    return path_to_url(files[0]) if files else None


def captions_from_script(script: str, duration_s: float | None = None, max_words: int = 9) -> tuple[list, float]:
    """Split a script into caption chunks with start times. Returns (captions, duration_s).
    Timing is ~2.6 words/sec, or scaled to the narration duration when it is known."""
    script = (script or "").replace("—", ",").replace("–", " to ")
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", script) if s.strip()]
    chunks: list[str] = []
    for sent in sentences:
        words = sent.split()
        while len(words) > max_words + 3:
            cut = max_words
            for i in range(max_words, 3, -1):  # prefer breaking after a comma
                if words[i - 1].endswith((",", ";", ":")):
                    cut = i
                    break
            chunks.append(" ".join(words[:cut]))
            words = words[cut:]
        if words:
            chunks.append(" ".join(words))
    total_words = sum(len(c.split()) for c in chunks)
    if not total_words:
        return [], float(duration_s or 0)
    wps = (total_words / duration_s) if duration_s and duration_s > 1 else WORDS_PER_SEC
    captions, seen = [], 0
    for c in chunks:
        captions.append({"t": round(seen / wps, 2), "text": c})
        seen += len(c.split())
    return captions, round(duration_s if duration_s and duration_s > 1 else total_words / wps + 0.6, 2)


def best_quote(interviews: list[dict], script: str = "") -> dict | None:
    """Pick the interviewee turn to play as the clip. Prefers a turn quoted in the script, then a
    medium-length answer with timestamps. Returns {text, start, end, interview} or None."""
    best, best_score = None, -1.0
    script_l = (script or "").lower()
    for iv in interviews:
        for turn in iv.get("transcript") or []:
            if not isinstance(turn, dict) or turn.get("speaker") != "interviewee":
                continue
            text = (turn.get("text") or "").strip()
            n = len(text.split())
            if n < 4:
                continue
            score = 10 - abs(n - 18) / 4  # sweet spot: one or two sentences
            if turn.get("t_start") is not None and turn.get("t_end") is not None:
                score += 5
            if iv.get("audio_path"):
                score += 3
            if text.lower()[:40] in script_l or any(
                    frag.strip().lower() in script_l for frag in re.split(r"[.!?]", text) if len(frag.split()) >= 5):
                score += 8
            if score > best_score:
                best_score = score
                best = {"text": text, "start": turn.get("t_start"), "end": turn.get("t_end"), "interview": iv}
    return best


def ticker_lines(story_id: str, limit: int = 8) -> list[str]:
    # Only stories a human approved: an unverified or refused lead must never scroll across the broadcast.
    rows = db.query("SELECT id, headline, state FROM stories WHERE id != ? AND state IN ('ON_AIR','PRODUCING','APPROVED') "
                    "AND headline IS NOT NULL AND headline != '' ORDER BY updated_at DESC LIMIT ?", (story_id, limit))
    lines = [r["headline"] for r in rows]
    for f in FILLER_TICKER:
        if len(lines) >= 4:
            break
        lines.append(f)
    return lines


def build_segment(story: dict, narration: dict | None = None, visual_urls: list | None = None) -> dict:
    """story: stories row. narration: media.tts.narrate() result or None. visual_urls: generated image urls."""
    sid = story["id"]
    script = story.get("script") or story.get("summary") or story.get("headline") or ""
    narration = narration or {}
    narration_url = narration.get("url") or None
    duration = narration.get("duration_s") or None
    captions, duration_s = captions_from_script(script, duration if narration_url else None)

    interviews = db.all("interviews", "story_id=?", (sid,), "created_at")
    q = best_quote(interviews, script)
    interview_audio_url, clip, quote = None, None, None
    if q:
        quote = q["text"] if len(q["text"]) <= 220 else q["text"][:217].rsplit(" ", 1)[0] + "..."
        iv = q["interview"]
        interview_audio_url = path_to_url(iv.get("audio_path"))
        if not interview_audio_url:
            rows = db.all("assets", "story_id=? AND kind='interview_audio'", (sid,), "created_at DESC")
            interview_audio_url = (rows[0].get("url") or path_to_url(rows[0].get("path"))) if rows else None
        if interview_audio_url and q["start"] is not None and q["end"] is not None:
            start = max(0.0, float(q["start"]) - 0.15)
            end = max(start + 1.0, float(q["end"]) + 0.2)
            clip = {"start": round(start, 2), "end": round(min(end, start + 20), 2)}

    visuals = [u for u in (visual_urls or []) if u] or fallback_visuals()
    kicker = "BREAKING" if story.get("breaking") else ("EXCLUSIVE" if q else "DEVELOPING")
    name = (story.get("target_name") or "").strip()
    team = (story.get("target_team") or "").strip()
    return {
        "story_id": sid,
        "headline": story.get("headline") or "Untitled story",
        "kicker": kicker,
        "satire": bool(story.get("satire")),
        "lower_third": {"name": name or "HNN Newsdesk", "title": team or ("Founder" if name else "Hackathon News Network")},
        "ticker": ticker_lines(sid),
        "duration_s": duration_s,
        "narration_url": narration_url,
        "interview_audio_url": interview_audio_url,
        "interview_clip": clip,
        "captions": captions,
        "visual_urls": visuals,
        "quote": quote,
        # extras beyond the contract (safe to ignore)
        "script": script,
        "script_version": story.get("script_version") or 0,
        "narration_provider": narration.get("provider"),
        "built_at": db.now(),
        # when a human moved this story to APPROVED (null if it never was, e.g. seeded or fallback)
        "approved_at": approved_at(sid),
    }


def approved_at(story_id: str) -> str | None:
    """ISO time of the latest human transition to APPROVED, from the event log."""
    rows = db.query(
        "SELECT ts, data FROM events WHERE type='story.state_changed' AND story_id=? ORDER BY id DESC",
        (story_id,))
    for r in rows:
        try:
            d = json.loads(r["data"] or "{}")
        except (TypeError, ValueError):
            continue
        if d.get("to") == "APPROVED" and d.get("actor") == "human":
            return r["ts"]
    return None
