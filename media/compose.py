"""ffmpeg composition: segment_mp4(segment, out_path), bulletin_mp4(segments, out_path).
1920x1080, 30fps, H.264, 48kHz stereo AAC."""
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from backend import config

W, H, FPS = 1920, 1080, 30
RED, NAVY = "0xD7182A", "0x0B1F44"
FONT = "C\\:/Windows/Fonts/arialbd.ttf"
ASSETS = config.ASSETS_DIR
VENC = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p", "-r", str(FPS)]
AENC = ["-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2"]


def _run(cmd, cwd=None):
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd)
    if r.returncode != 0:
        raise RuntimeError("ffmpeg failed: " + r.stderr[-1500:])


def _dur(path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
                         capture_output=True, text=True).stdout
    try:
        return float(json.loads(out)["format"]["duration"])
    except Exception:
        return 0.0


def resolve(ref) -> Path | None:
    """Map /files/media|assets/... URL or filesystem path to a local file."""
    if not ref:
        return None
    s = str(ref)
    if s.startswith("/files/media/"):
        p = config.MEDIA_DIR / s[len("/files/media/"):]
    elif s.startswith("/files/assets/"):
        p = ASSETS / s[len("/files/assets/"):]
    else:
        p = Path(s)
    return p.resolve() if p.exists() else None


def _clean(t) -> str:
    t = str(t or "").replace("—", ",").replace("–", "-").replace("’", "'").replace("‘", "'")
    t = t.replace("“", '"').replace("”", '"').replace("%", " percent").replace("\n", " ")
    return t.encode("ascii", "ignore").decode()


def _wrap(t: str, n: int) -> str:
    return "\n".join(re.findall(r".{1,%d}(?:\s+|$)" % n, t)).strip()


def segment_mp4(segment: dict, out_path) -> str:
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    narr = resolve(segment.get("narration_url") or segment.get("narration_path"))
    iaud = resolve(segment.get("interview_audio_url") or segment.get("interview_audio_path"))
    clip = segment.get("interview_clip") or None
    visuals = [p for p in (resolve(v) for v in (segment.get("visual_urls") or [])) if p]
    if not visuals:
        for cand in (ASSETS / "studio_bg.jpg", ASSETS / "anchor.jpg"):
            if cand.exists():
                visuals = [cand]
                break

    audio_parts = []  # (path, start, end)
    if narr:
        audio_parts.append((narr, None, None))
    if iaud:
        s = float((clip or {}).get("start") or 0)
        e = (clip or {}).get("end")
        audio_parts.append((iaud, s, float(e) if e else None))
    total = 0.0
    for p, s, e in audio_parts:
        total += ((e if e else _dur(p)) - (s or 0))
    total = max(total + 0.6, 5.0) if audio_parts else float(segment.get("duration_s") or 8)

    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        inputs, fc = [], []
        n = max(len(visuals), 1)
        per = total / n
        frames = int(per * FPS) + 2
        for i in range(n):
            if visuals:
                inputs += ["-i", str(visuals[i])]
                zin = "min(zoom+0.0007,1.2)" if i % 2 == 0 else "if(eq(on,0),1.2,max(zoom-0.0007,1.0))"
                fc.append(f"[{i}:v]scale=2400:1350:force_original_aspect_ratio=increase,crop=2400:1350,"
                          f"zoompan=z='{zin}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={W}x{H}:fps={FPS},"
                          f"setsar=1,trim=duration={per:.3f},setpts=PTS-STARTPTS[v{i}]")
            else:
                inputs += ["-f", "lavfi", "-i", f"color=c={NAVY}:s={W}x{H}:r={FPS}:d={total:.2f}"]
                fc.append(f"[{i}:v]setsar=1[v{i}]")
        base = "".join(f"[v{i}]" for i in range(n))
        fc.append(f"{base}concat=n={n}:v=1:a=0[bg]" if n > 1 else "[v0]null[bg]")

        # text files (avoid quoting hell)
        def tf(name, text):
            with open(td / name, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text if "\n" in text else _clean(text))
            return name

        headline = _wrap(_clean(segment.get("headline")).upper(), 42)
        lt = segment.get("lower_third") or {}
        name = _clean(lt.get("name")).upper()
        title = _clean(lt.get("title"))
        kicker = _clean(segment.get("kicker") or "DEVELOPING").upper()
        ticker = "   +++   ".join(_clean(t) for t in (segment.get("ticker") or ["HNN: Hackathon News Network"]))
        ticker = (ticker + "   +++   ") * 3
        f_ = f"fontfile='{FONT}'"
        d = []
        # lower third bars
        d.append(f"drawbox=x=0:y=ih-250:w=iw:h=170:color={NAVY}@0.92:t=fill")
        d.append(f"drawbox=x=0:y=ih-250:w=300:h=170:color={RED}:t=fill")
        d.append(f"drawtext={f_}:textfile={tf('kick.txt', kicker)}:fontcolor=white:fontsize=44:x=150-text_w/2:y=h-250+85-text_h/2")
        d.append(f"drawtext={f_}:textfile={tf('head.txt', headline)}:fontcolor=white:fontsize=44:x=330:y=h-240:line_spacing=6")
        if name:
            d.append(f"drawbox=x=330:y=ih-110:w=900:h=36:color={RED}:t=fill")
            nt = name + (("  |  " + title) if title else "")
            d.append(f"drawtext={f_}:textfile={tf('name.txt', nt)}:fontcolor=white:fontsize=26:x=345:y=h-107")
        # ticker bar
        d.append(f"drawbox=x=0:y=ih-70:w=iw:h=70:color={RED}:t=fill")
        d.append(f"drawbox=x=0:y=ih-70:w=170:h=70:color=white:t=fill")
        d.append(f"drawtext={f_}:textfile={tf('hnn.txt', 'HNN')}:fontcolor={RED}:fontsize=44:x=85-text_w/2:y=h-35-text_h/2")
        d.append(f"drawtext={f_}:textfile={tf('tick.txt', ticker)}:fontcolor=white:fontsize=34:x=w-mod(t*170\\,text_w/3+w)+0:y=h-35-text_h/2")
        # clip ticker so it does not run under HNN badge
        if segment.get("satire"):
            d.append(f"drawbox=x=iw-330:y=40:w=290:h=64:color=0xFFD400:t=fill")
            d.append(f"drawtext={f_}:textfile={tf('sat.txt', 'SATIRE')}:fontcolor={NAVY}:fontsize=44:x=w-185-text_w/2:y=72-text_h/2")
        d.append(f"drawbox=x=40:y=40:w=190:h=64:color={RED}:t=fill")
        d.append(f"drawtext={f_}:textfile={tf('live.txt', 'HNN LIVE')}:fontcolor=white:fontsize=34:x=135-text_w/2:y=72-text_h/2")
        fc.append("[bg]" + ",".join(d) + ",format=yuv420p[vout]")

        # audio
        ai = n
        if audio_parts:
            alabels = []
            for j, (p, s, e) in enumerate(audio_parts):
                inputs += ["-i", str(p)]
                trim = ""
                if s or e:
                    trim = f"atrim=start={s or 0}" + (f":end={e}" if e else "") + ",asetpts=PTS-STARTPTS,"
                fc.append(f"[{ai + j}:a]{trim}aresample=48000,aformat=channel_layouts=stereo[a{j}]")
                alabels.append(f"[a{j}]")
            fc.append("".join(alabels) + f"concat=n={len(alabels)}:v=0:a=1,apad=whole_dur={total:.2f}[aout]")
        else:
            inputs += ["-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo"]
            fc.append(f"[{ai}:a]atrim=duration={total:.2f}[aout]")

        cmd = ["ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex", ";".join(fc),
               "-map", "[vout]", "-map", "[aout]", "-t", f"{total:.2f}", *VENC, *AENC,
               "-movflags", "+faststart", str(out_path.resolve())]
        _run(cmd, cwd=td)
    return str(out_path)


def bulletin_mp4(segments: list, out_path, intro=True, outro=True) -> str:
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        parts = []
        if intro and (ASSETS / "intro.mp4").exists():
            parts.append(ASSETS / "intro.mp4")
        for i, s in enumerate(segments):
            p = td / f"seg{i}.mp4"
            segment_mp4(s, p)
            parts.append(p)
        if outro and (ASSETS / "outro.mp4").exists():
            parts.append(ASSETS / "outro.mp4")
        norm = []
        for i, p in enumerate(parts):  # normalise so concat is safe
            q = td / f"n{i}.mp4"
            _run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(p), "-vf",
                  f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={FPS}",
                  *VENC, *AENC, str(q)])
            norm.append(q)
        lst = td / "list.txt"
        lst.write_text("".join(f"file '{q.as_posix()}'\n" for q in norm))
        _run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy",
              "-movflags", "+faststart", str(out_path.resolve())])
    return str(out_path)
