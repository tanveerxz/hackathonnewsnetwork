"""Pre-render HNN assets into assets/. Run from repo root: .venv/Scripts/python.exe -m scripts.prerender [step ...]
Steps: logo theme images intro fallback.  Skips existing outputs unless --force. Writes assets/MANIFEST.json."""
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from backend import config  # noqa: E402
from media import compose, fal_util, images, tts  # noqa: E402

A = config.ASSETS_DIR
FB = A / "fallback"
MAN_PATH = A / "MANIFEST.json"
FORCE = "--force" in sys.argv
FONT = "C\\:/Windows/Fonts/arialbd.ttf"


def load_manifest() -> dict:
    return json.loads(MAN_PATH.read_text()) if MAN_PATH.exists() else {}


MAN = load_manifest()


def note(name, path, ms=0, how="ffmpeg", **extra):
    MAN[name] = {"path": str(Path(path).relative_to(ROOT)).replace("\\", "/"), "latency_ms": int(ms), "how": how, **extra}
    MAN_PATH.write_text(json.dumps(MAN, indent=2))
    print(f"[prerender] {name}: {how} {int(ms)} ms")


def ff(*args):
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr[-1200:])


def want(p: Path) -> bool:
    return FORCE or not p.exists() or p.stat().st_size < 500


def logo():
    p = A / "logo.svg"
    p.write_text("""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 200" width="640" height="200">
<rect width="640" height="200" rx="14" fill="#0B1F44"/>
<rect x="0" y="0" width="250" height="200" rx="14" fill="#D7182A"/>
<rect x="236" y="0" width="14" height="200" fill="#D7182A"/>
<text x="125" y="135" font-family="Arial Black, Arial, sans-serif" font-weight="900" font-size="96" fill="#FFFFFF" text-anchor="middle">HNN</text>
<text x="275" y="95" font-family="Arial, sans-serif" font-weight="800" font-size="40" fill="#FFFFFF">HACKATHON</text>
<text x="275" y="145" font-family="Arial, sans-serif" font-weight="800" font-size="40" fill="#FFFFFF">NEWS NETWORK</text>
<rect x="275" y="160" width="340" height="6" fill="#D7182A"/>
</svg>""", encoding="utf-8")
    note("logo", p)


def theme():
    p = A / "theme.mp3"
    if not want(p):
        return
    t0 = time.time()
    n = ("if(lt(t,0.4),0,if(lt(t,0.8),4,if(lt(t,1.2),7,if(lt(t,1.6),12,if(lt(t,2.0),7,12)))))")
    ph = "if(lt(t,2.0),mod(t,0.4),t-2.0)"
    f0 = f"261.63*pow(2,({n})/12)"
    e = (f"0.35*(sin(2*PI*t*{f0})+0.5*sin(4*PI*t*{f0})+0.25*sin(6*PI*t*{f0}))*exp(-2.5*({ph}))"
         f"+if(gte(t,2.0),0.15*(sin(2*PI*t*392)+sin(2*PI*t*523.25))*exp(-1.2*(t-2.0)),0)")
    ff("-f", "lavfi", "-i", f"aevalsrc='{e}':s=48000:d=5", "-af", "afade=t=out:st=4:d=1,volume=0.9", "-ar", "48000", "-b:a", "192k", str(p))
    note("theme", p, (time.time() - t0) * 1000, "ffmpeg aevalsrc synth")


def _txt(name, text):
    p = ROOT / "scratch_prerender"
    p.mkdir(exist_ok=True)
    (p / name).write_text(text, encoding="utf-8")
    return f"scratch_prerender/{name}"


def intro():
    p, q = A / "intro.mp4", A / "outro.mp4"
    th = A / "theme.mp3"
    bg = A / "studio_bg.jpg"
    t0 = time.time()
    if want(p):
        bgin = (["-loop", "1", "-t", "5", "-i", str(bg)] if bg.exists() else ["-f", "lavfi", "-i", "color=c=0x0B1F44:s=1920x1080:d=5"])
        ff(*bgin, "-f", "lavfi", "-i", "color=c=0xD7182A:s=1920x1080:d=5", "-f", "lavfi", "-i", "color=c=white:s=1920x140:d=5",
           *(["-i", str(th)] if th.exists() else ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]),
           "-filter_complex",
           "[0:v]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,eq=brightness=-0.35,"
           "drawbox=x=0:y=0:w=1920:h=1080:color=0x0B1F44@0.65:t=fill,setsar=1,fps=30[b];"
           "[1:v]format=yuv420p[r];[b][r]overlay=x='-1920+min(t*5200\\,1920)':y=0[a];"
           "[2:v]format=yuv420p[w];[a][w]overlay=x='1920-min(max(t-0.6\\,0)*5200\\,1920)':y=700[c];"
           f"[c]drawtext=fontfile='{FONT}':text='HNN':fontcolor=white:fontsize='if(lt(t\\,1.2)\\,120+t*0\\,120+(t-1.2)*20)':"
           "x=(w-text_w)/2:y=300:enable='gte(t,0.5)':alpha='min((t-0.5)*3\\,1)',"
           f"drawtext=fontfile='{FONT}':text='HACKATHON NEWS NETWORK':fontcolor=0x0B1F44:fontsize=62:x=(w-text_w)/2:y=738:enable='gte(t,1.2)',"
           f"drawtext=fontfile='{FONT}':text='THE EVENING BULLETIN':fontcolor=white:fontsize=44:x=(w-text_w)/2:y=520:enable='gte(t,1.6)',"
           "fade=t=out:st=4.6:d=0.4,format=yuv420p[v];[3:a]atrim=0:5,aresample=48000,aformat=channel_layouts=stereo,afade=t=out:st=4.5:d=0.5[a]",
           "-map", "[v]", "-map", "[a]", "-t", "5", *compose.VENC, *compose.AENC, str(p))
        note("intro", p, (time.time() - t0) * 1000, "ffmpeg")
    if want(q):
        t0 = time.time()
        ff("-f", "lavfi", "-i", "color=c=0x0B1F44:s=1920x1080:d=4:r=30", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
           "-vf", f"drawbox=x=0:y=0:w=1920:h=24:color=0xD7182A:t=fill,drawbox=x=0:y=1056:w=1920:h=24:color=0xD7182A:t=fill,"
                  f"drawtext=fontfile='{FONT}':text='THAT IS THE NEWS':fontcolor=white:fontsize=110:x=(w-text_w)/2:y=380,"
                  f"drawtext=fontfile='{FONT}':text='STAY INFORMED. STAY SUSPICIOUS.':fontcolor=0xD7182A:fontsize=56:x=(w-text_w)/2:y=560,"
                  f"drawtext=fontfile='{FONT}':text='HNN | HACKATHON NEWS NETWORK':fontcolor=white:fontsize=36:x=(w-text_w)/2:y=700,fade=t=in:d=0.4,fade=t=out:st=3.5:d=0.5",
           "-t", "4", "-shortest", *compose.VENC, *compose.AENC, str(q))
        note("outro", q, (time.time() - t0) * 1000, "ffmpeg")


def fal_images():
    if not fal_util.have_key():
        print("[prerender] FAL_KEY missing, skipping fal images")
        return
    jobs = [
        ("studio_bg", "empty modern cable news television studio set, deep navy and red accents, glowing LED video wall, "
                      "anchor desk, wide shot, cinematic lighting, no people", "landscape_16_9"),
        ("anchor", "portrait of a fictional friendly television news anchor, mid 30s, front-facing, looking at camera, "
                   "dark suit, seated at news desk in a navy and red studio, soft studio lighting, photorealistic", "landscape_16_9"),
    ]
    for name, prompt, size in jobs:
        p = A / f"{name}.jpg"
        if want(p):
            ms = images.generate_to(prompt, p, size=size, style=", professional broadcast photo, no text, no logos, no watermark")
            note(name, p, ms, "fal-ai/flux/schnell")


STORIES = [
    {"id": "fallback_1", "headline": "Hackathon Team Discovers Wifi Is Also Competing", "kicker": "DEVELOPING", "satire": True,
     "lower_third": {"name": "HNN Newsdesk", "title": "Satire segment"},
     "ticker": ["SATIRE: Pizza arrival remains the only reliable milestone", "Local laptop battery at 4 percent and falling", "Demo gods unavailable for comment"],
     "narration": "Good evening. Tonight, a hackathon team in Shoreditch reports that the wifi is, in fact, also competing. "
                  "Sources say it has been quietly dropping connections just before every live demo, a strategy experts call incredibly effective. "
                  "Organisers insist the network is a neutral participant. The network declined to comment. This segment is satire.",
     "visuals": ["hackathon team staring at laptops in a busy startup office at night, tense, funny, wifi router in foreground",
                 "cartoonish dramatic close up of a wifi router with blinking lights on a table among laptops and coffee cups"]},
    {"id": "fallback_2", "headline": "Founder Pivots Four Times Before Lunch, Calls It Momentum", "kicker": "EXCLUSIVE", "satire": True,
     "lower_third": {"name": "HNN Newsdesk", "title": "Satire segment"},
     "ticker": ["SATIRE: Pitch deck now on version 19", "Sticky notes reach record levels", "Coffee supply described as stable but emotional"],
     "narration": "In an exclusive report, one founder has pivoted four times before lunch and is calling it momentum. "
                  "The product began as an app for dogs, became a platform for dog owners, then a marketplace, and is currently, quote, an agent. "
                  "Investors are reportedly thrilled, mostly because nobody can explain it. This segment is satire.",
     "visuals": ["startup founder pointing at a whiteboard covered in crossed out ideas and sticky notes, energetic, hackathon",
                 "pitch deck slide on a big screen at a hackathon with a confused audience, warm lighting"]},
]


def _captions(text, duration_s=None):
    """Sentence-sized captions; timings scaled to narration length when known."""
    import re
    parts = [x.strip() for x in re.split(r"(?<=[.!?])\s+", text) if x.strip()]
    est = [max(2.0, len(x.split()) / 2.6) for x in parts]
    scale = (duration_s / sum(est)) if duration_s else 1.0
    out, t = [], 0.0
    for x, d in zip(parts, est):
        out.append({"t": round(t, 2), "text": x})
        t += d * scale
    return out


def fallback():
    FB.mkdir(parents=True, exist_ok=True)
    segs = []
    for s in STORIES:
        jp = FB / f"{s['id']}.json"
        if not want(jp):
            segs.append(json.loads(jp.read_text()))
            continue
        t0 = time.time()
        nar = tts.narrate(s["narration"], s["id"])
        if nar["path"]:
            dest = FB / f"{s['id']}.mp3"
            dest.write_bytes(Path(nar["path"]).read_bytes())
            note(f"{s['id']}_narration", dest, nar["latency_ms"], nar["provider"] or "none", duration_s=nar["duration_s"])
        vis = []
        for i, vp in enumerate(s["visuals"]):
            dest = FB / f"{s['id']}_v{i + 1}.jpg"
            if want(dest):
                if fal_util.have_key():
                    r = images.visual(vp, f"{s['id']}_v{i + 1}")
                    dest.write_bytes(Path(r["path"]).read_bytes())
                    note(f"{s['id']}_v{i + 1}", dest, r["latency_ms"], "fal-ai/flux/schnell")
                elif (A / "studio_bg.jpg").exists():
                    dest.write_bytes((A / "studio_bg.jpg").read_bytes())
            if dest.exists():
                vis.append(f"/files/assets/fallback/{dest.name}")
        seg = {"story_id": s["id"], "headline": s["headline"], "kicker": s["kicker"], "satire": s["satire"],
               "lower_third": s["lower_third"], "ticker": s["ticker"], "duration_s": nar["duration_s"] or 20,
               "narration_url": f"/files/assets/fallback/{s['id']}.mp3" if nar["path"] else None,
               "interview_audio_url": None, "interview_clip": None,
               "captions": _captions(s["narration"], nar["duration_s"]), "visual_urls": vis, "quote": None}
        jp.write_text(json.dumps(seg, indent=2))
        note(f"{s['id']}_segment", jp, (time.time() - t0) * 1000, "assembled")
        segs.append(seg)
    if segs and all(x.get("narration_url") for x in segs):
        t0 = time.time()
        compose.bulletin_mp4(segs, FB / "bulletin.mp4")
        note("fallback_bulletin", FB / "bulletin.mp4", (time.time() - t0) * 1000, "ffmpeg compose")
    else:
        print("[prerender] fallback bulletin skipped (narration missing; rerun when FAL_KEY set)")


STEPS = {"logo": logo, "theme": theme, "images": fal_images, "intro": intro, "fallback": fallback}

if __name__ == "__main__":
    sel = [a for a in sys.argv[1:] if not a.startswith("--")] or ["logo", "theme", "images", "intro", "fallback"]
    for s in sel:
        try:
            STEPS[s]()
        except Exception as e:
            print(f"[prerender] step {s} FAILED: {e}")
