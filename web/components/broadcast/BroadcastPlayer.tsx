"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { Segment } from "@/lib/types";
import { MOCK_SEGMENTS, BREAKING_MOCK } from "./mock";
import { STYLES } from "./styles";
import Waveform from "./Waveform";

const API = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
const W = 1920;
const H = 1080;

type Phase = "gate" | "intro" | "bumper" | "breaking" | "segment" | "idle";
// autoplay=1 skips the gate and runs muted, for headless frame capture only. brk=1 (with demo) opens on the breaking slam.
type Mode = { demo: boolean; fallback: boolean; story: string | null; autoplay: boolean; brk: boolean };
type Seg = Segment & { __demo?: boolean; approved_at?: string | null };

function norm(s: Seg): Seg {
  return {
    ...s,
    kicker: s.kicker || "DEVELOPING",
    lower_third: s.lower_third || { name: "", title: "" },
    ticker: s.ticker || [],
    captions: s.captions || [],
    visual_urls: s.visual_urls || [],
    quote: s.quote ?? null,
  };
}

function useClock() {
  const [t, setT] = useState("");
  useEffect(() => {
    const f = new Intl.DateTimeFormat("en-GB", {
      timeZone: "Europe/London",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
      hour12: false,
    });
    const tick = () => setT(f.format(new Date()));
    tick();
    const i = setInterval(tick, 1000);
    return () => clearInterval(i);
  }, []);
  return t;
}

// Stable on-air slug per story, HNN-100..HNN-999.
function slugOf(id: string) {
  let h = 0;
  for (const c of id) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  return `HNN-${100 + (h % 900)}`;
}

const HHMM = new Intl.DateTimeFormat("en-GB", { timeZone: "Europe/London", hour: "2-digit", minute: "2-digit", hour12: false });
function approvedAt(iso?: string | null) {
  if (!iso) return null;
  const d = new Date(iso);
  return isNaN(d.getTime()) ? null : HHMM.format(d);
}

// One-line strap: shrink the headline to fit the bar instead of wrapping.
function fitSize(text: string, width: number, max: number, min: number) {
  return Math.max(min, Math.min(max, Math.floor(width / (Math.max(1, text.length) * 0.44))));
}

function CallTimer({ pausedRef }: { pausedRef: React.RefObject<boolean> }) {
  const [s, setS] = useState(0);
  useEffect(() => {
    const i = setInterval(() => {
      if (!pausedRef.current) setS((x) => x + 1);
    }, 1000);
    return () => clearInterval(i);
  }, [pausedRef]);
  return <>{String(Math.floor(s / 60)).padStart(2, "0")}:{String(s % 60).padStart(2, "0")}</>;
}

function PhoneIcon() {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="#fff" strokeWidth="2.2" strokeLinejoin="round" aria-hidden="true">
      <path d="M5 3h4l2 5-2.5 1.5a11 11 0 005 5L15 12l5 2v4a2 2 0 01-2 2A16 16 0 013 5a2 2 0 012-2z" />
    </svg>
  );
}

function Visuals({ urls, dim }: { urls: string[]; dim: boolean }) {
  const [idx, setIdx] = useState(0);
  const [prev, setPrev] = useState<number | null>(null);
  useEffect(() => {
    if (urls.length < 2) return;
    const i = setInterval(() => {
      setIdx((c) => {
        setPrev(c);
        return (c + 1) % urls.length;
      });
    }, 6500);
    return () => clearInterval(i);
  }, [urls.length]);
  return (
    <div className="bc-visuals" style={{ filter: dim ? "brightness(0.45) saturate(0.8)" : undefined }}>
      <div className="bc-visual-empty">
        <span>HNN</span>
      </div>
      {prev !== null && urls[prev] && (
        // eslint-disable-next-line @next/next/no-img-element
        <img key={"p" + prev + "-" + idx} src={urls[prev]} alt="" className={`bc-kb-${prev % 2 ? "b" : "a"} bc-fadeout`} onError={(e) => ((e.target as HTMLElement).style.display = "none")} />
      )}
      {urls[idx] && (
        // eslint-disable-next-line @next/next/no-img-element
        <img key={"c" + idx} src={urls[idx]} alt="" className={`bc-kb-${idx % 2 ? "b" : "a"} bc-fadein`} onError={(e) => ((e.target as HTMLElement).style.display = "none")} />
      )}
    </div>
  );
}

export default function BroadcastPlayer() {
  const [mode, setMode] = useState<Mode | null>(null);
  const [scale, setScale] = useState(1);
  const [phase, setPhase] = useState<Phase>("gate");
  const [paused, setPaused] = useState(false);
  const [seg, setSeg] = useState<Seg | null>(null);
  const [stage, setStage] = useState<"narration" | "interview" | null>(null);
  const [caption, setCaption] = useState("");
  const [queue, setQueue] = useState<Seg[]>([]);
  const [bumperText, setBumperText] = useState("");
  const [breakText, setBreakText] = useState("");
  const [idleIdx, setIdleIdx] = useState(0);
  const [portraitOk, setPortraitOk] = useState(true);
  const [toast, setToast] = useState("");
  const clock = useClock();

  const stageRef = useRef<HTMLDivElement>(null);
  const aliveRef = useRef(true);
  const liveRef = useRef(false);
  const pausedRef = useRef(false);
  const skipRef = useRef(false);
  const queueRef = useRef<Seg[]>([]);
  const playedRef = useRef<Set<string>>(new Set());
  const seenRef = useRef<Set<string>>(new Set());
  const initRef = useRef(false);
  const priorityRef = useRef<Seg | null>(null);
  const modeRef = useRef<Mode | null>(null);
  const ctxRef = useRef<AudioContext | null>(null);
  const analyserRef = useRef<AnalyserNode | null>(null);
  const levelsRef = useRef<Uint8Array<ArrayBuffer>>(new Uint8Array(new ArrayBuffer(64)));
  const fakeRef = useRef(false);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const introDoneRef = useRef(false);
  const mutedRef = useRef(false);

  // read query params
  useEffect(() => {
    aliveRef.current = true;
    const p = new URLSearchParams(window.location.search);
    const m: Mode = {
      demo: p.get("demo") === "1",
      fallback: p.get("fallback") === "1",
      story: p.get("story"),
      autoplay: p.get("autoplay") === "1",
      brk: p.get("brk") === "1",
    };
    modeRef.current = m;
    // URL params only exist on the client; reading them after mount keeps hydration stable
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setMode(m);
    return () => {
      aliveRef.current = false;
      try { window.speechSynthesis?.cancel(); } catch {}
    };
  }, []);

  // scale to fit
  useEffect(() => {
    const fit = () => setScale(Math.min(window.innerWidth / W, window.innerHeight / H));
    fit();
    window.addEventListener("resize", fit);
    return () => window.removeEventListener("resize", fit);
  }, []);

  const flash = useCallback((t: string) => {
    setToast(t);
    setTimeout(() => setToast(""), 1800);
  }, []);

  // ---------- queue loading ----------
  const refetch = useCallback(async () => {
    const m = modeRef.current;
    if (!m) return;
    let arr: Seg[] | null = null;
    try {
      if (m.demo) {
        arr = MOCK_SEGMENTS.map((s) => ({ ...s, __demo: true }));
      } else if (m.fallback) {
        if (initRef.current) return;
        const out: Seg[] = [];
        for (let i = 1; i <= 12; i++) {
          const r = await fetch(`/files/assets/fallback/fallback_${i}.json`, { cache: "no-store" });
          if (!r.ok) break;
          try {
            const j = await r.json();
            if (j && j.headline) out.push(j);
          } catch { break; }
        }
        arr = out;
      } else {
        const r = await fetch("/api/broadcast/queue", { cache: "no-store" });
        if (!r.ok) return;
        arr = await r.json();
        if (m.story) {
          let one = (arr || []).filter((s) => s.story_id === m.story);
          if (!one.length) {
            try {
              const sr = await fetch(`/api/stories/${m.story}`, { cache: "no-store" });
              if (sr.ok) {
                const st = await sr.json();
                if (st.segment) one = [st.segment];
              }
            } catch {}
          }
          // lead with the chosen story, then the rest of the bulletin
          arr = [...one, ...(arr || []).filter((s) => s.story_id !== m.story)];
        }
      }
    } catch {
      return;
    }
    if (!arr) return;
    const list = arr.map(norm);
    for (const s of list) {
      if (!seenRef.current.has(s.story_id)) {
        seenRef.current.add(s.story_id);
        if (initRef.current && liveRef.current && s.kicker === "BREAKING" && !m.fallback && !m.demo) {
          priorityRef.current = s;
          skipRef.current = true;
        }
      }
    }
    initRef.current = true;
    queueRef.current = list;
    setQueue(list);
  }, []);

  useEffect(() => {
    if (!mode) return;
    refetch();
    if (mode.demo || mode.fallback) return;
    const poll = setInterval(refetch, 3000);
    let es: EventSource | null = null;
    try {
      es = new EventSource(`${API}/api/events`);
      es.onmessage = (ev) => {
        try {
          const e = JSON.parse(ev.data);
          if (e.type === "story.state_changed" || e.type === "production.done") refetch();
        } catch {}
      };
    } catch {}
    return () => {
      clearInterval(poll);
      es?.close();
    };
  }, [mode, refetch]);

  // idle rotation
  useEffect(() => {
    const i = setInterval(() => setIdleIdx((c) => c + 1), 3500);
    return () => clearInterval(i);
  }, []);

  // ---------- audio engine ----------
  const ensureCtx = useCallback(() => {
    if (!ctxRef.current) {
      const C = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
      const ctx = new C();
      const an = ctx.createAnalyser();
      an.fftSize = 256;
      an.smoothingTimeConstant = 0.75;
      an.connect(ctx.destination);
      ctxRef.current = ctx;
      analyserRef.current = an;
    }
    ctxRef.current.resume().catch(() => {});
    return ctxRef.current;
  }, []);

  // level loop: analyser or fake -> levelsRef + --amp
  useEffect(() => {
    let raf = 0;
    const loop = () => {
      const lv = levelsRef.current;
      const an = analyserRef.current;
      const a = audioRef.current;
      let amp = 0;
      if (an && a && !a.paused) {
        an.getByteFrequencyData(lv);
        let s = 0;
        for (let i = 0; i < 40; i++) s += lv[i];
        amp = Math.min(1, (s / 40 / 255) * 1.8);
      } else if (fakeRef.current && !pausedRef.current) {
        const t = performance.now() / 1000;
        const base = 0.35 + 0.35 * Math.abs(Math.sin(t * 7.3)) * Math.abs(Math.sin(t * 2.1 + 1));
        for (let i = 0; i < lv.length; i++) lv[i] = Math.max(0, Math.min(255, (base * (1 - i / 90) + (Math.random() - 0.5) * 0.25) * 255));
        amp = base;
      } else {
        for (let i = 0; i < lv.length; i++) lv[i] = lv[i] * 0.85;
      }
      stageRef.current?.style.setProperty("--amp", amp.toFixed(3));
      raf = requestAnimationFrame(loop);
    };
    raf = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(raf);
  }, []);

  const sting = useCallback((kind: "bumper" | "breaking") => {
    if (mutedRef.current) return;
    try {
      const ctx = ensureCtx();
      const t0 = ctx.currentTime;
      const g = ctx.createGain();
      g.connect(ctx.destination);
      const notes = kind === "breaking" ? [392, 523.25, 659.25, 783.99, 1046.5] : [523.25, 659.25, 783.99];
      notes.forEach((f, i) => {
        const o = ctx.createOscillator();
        o.type = kind === "breaking" ? "sawtooth" : "triangle";
        o.frequency.value = f;
        const og = ctx.createGain();
        const st = t0 + i * (kind === "breaking" ? 0.16 : 0.1);
        og.gain.setValueAtTime(0.0001, st);
        og.gain.exponentialRampToValueAtTime(kind === "breaking" ? 0.16 : 0.1, st + 0.03);
        og.gain.exponentialRampToValueAtTime(0.0001, st + (kind === "breaking" ? 0.9 : 0.5));
        o.connect(og).connect(g);
        o.start(st);
        o.stop(st + 1);
      });
    } catch {}
  }, [ensureCtx]);

  const sleep = useCallback(async (ms: number) => {
    let t = 0;
    while (t < ms && !skipRef.current && aliveRef.current) {
      await new Promise((r) => setTimeout(r, 100));
      if (!pausedRef.current) t += 100;
    }
  }, []);

  // play audio clip; resolves true if audio actually played
  const playClip = useCallback(
    (url: string, start: number, end: number | null, onTime?: (t: number) => void) =>
      new Promise<boolean>((resolve) => {
        const a = new Audio();
        a.crossOrigin = "anonymous";
        a.preload = "auto";
        a.muted = mutedRef.current;
        audioRef.current = a;
        let played = false;
        let done = false;
        let waited = 0;
        const finish = () => {
          if (done) return;
          done = true;
          clearInterval(iv);
          try { a.pause(); } catch {}
          if (audioRef.current === a) audioRef.current = null;
          resolve(played);
        };
        try {
          const ctx = ensureCtx();
          const src = ctx.createMediaElementSource(a);
          src.connect(analyserRef.current!);
        } catch {}
        a.onerror = finish;
        a.onended = finish;
        a.onloadedmetadata = () => {
          if (start > 0) {
            try { a.currentTime = start; } catch {}
          }
          if (!pausedRef.current) a.play().catch(finish);
        };
        const iv = setInterval(() => {
          if (!aliveRef.current || skipRef.current) return finish();
          if (a.currentTime > start + 0.05) played = true;
          if (!pausedRef.current && a.readyState < 2) {
            waited += 100;
            if (waited > 8000) return finish();
          }
          if (onTime) onTime(a.currentTime);
          if (end != null && a.currentTime >= end) finish();
        }, 100);
        a.src = url;
      }),
    [ensureCtx]
  );

  const speak = useCallback(
    (text: string, opts?: { pitch?: number; rate?: number }) =>
      new Promise<void>((resolve) => {
        if (mutedRef.current) {
          // muted capture: hold each line for its reading time, drive the meters with synthetic levels
          fakeRef.current = true;
          sleep(Math.max(2200, text.length * 65)).then(() => {
            fakeRef.current = false;
            resolve();
          });
          return;
        }
        const synth = window.speechSynthesis;
        if (!synth) return sleep(Math.max(2000, text.length * 60)).then(() => resolve());
        const u = new SpeechSynthesisUtterance(text);
        const voices = synth.getVoices();
        const v = voices.find((x) => /en-GB/i.test(x.lang)) || voices.find((x) => /^en/i.test(x.lang));
        if (v) u.voice = v;
        u.lang = v?.lang || "en-GB";
        u.rate = opts?.rate ?? 1.02;
        u.pitch = opts?.pitch ?? 1;
        let done = false;
        let elapsed = 0;
        const finish = () => {
          if (done) return;
          done = true;
          clearInterval(iv);
          fakeRef.current = false;
          resolve();
        };
        u.onend = finish;
        u.onerror = finish;
        fakeRef.current = true;
        synth.speak(u);
        const iv = setInterval(() => {
          if (!aliveRef.current || skipRef.current) {
            try { synth.cancel(); } catch {}
            return finish();
          }
          if (!pausedRef.current) elapsed += 100;
          if (elapsed > text.length * 110 + 4000) {
            try { synth.cancel(); } catch {}
            finish();
          }
        }, 100);
      }),
    [sleep]
  );

  // ---------- playback ----------
  const playSegment = useCallback(
    async (s: Seg) => {
      setSeg(s);
      setPhase("segment");
      setCaption("");
      setStage("narration");
      let ok = false;
      if (s.narration_url) {
        let last = -1;
        ok = await playClip(s.narration_url, 0, null, (t) => {
          let idx = -1;
          for (let i = 0; i < s.captions.length; i++) if (s.captions[i].t <= t) idx = i;
          if (idx !== last) {
            last = idx;
            setCaption(idx >= 0 ? s.captions[idx].text : "");
          }
        });
      }
      if (!ok && !skipRef.current) {
        const lines = s.captions.length ? s.captions.map((c) => c.text) : [s.headline];
        for (const line of lines) {
          if (skipRef.current || !aliveRef.current) break;
          setCaption(line);
          await speak(line);
        }
      }
      if (!skipRef.current) {
        setCaption("");
        if (s.interview_audio_url) {
          setStage("interview");
          const c = s.interview_clip;
          await playClip(s.interview_audio_url, c?.start ?? 0, c?.end ?? null);
        } else if (s.__demo && s.quote) {
          setStage("interview");
          await speak(s.quote, { pitch: 0.7, rate: 0.95 });
        }
      }
      setStage(null);
      setCaption("");
      await sleep(500);
    },
    [playClip, speak, sleep]
  );

  const playIntro = useCallback(async () => {
    if (modeRef.current?.autoplay) return;
    try {
      const r = await fetch("/files/assets/intro.mp4", { method: "HEAD" });
      if (!r.ok) return;
    } catch {
      return;
    }
    introDoneRef.current = false;
    setPhase("intro");
    let t = 0;
    while (!introDoneRef.current && !skipRef.current && aliveRef.current && t < 40000) {
      await new Promise((r) => setTimeout(r, 100));
      if (!pausedRef.current) t += 100;
    }
    try { videoRef.current?.pause(); } catch {}
  }, []);

  const runLoop = useCallback(async () => {
    skipRef.current = false;
    await playIntro();
    let first = true;
    while (aliveRef.current) {
      skipRef.current = false;
      const m = modeRef.current!;
      const prio = priorityRef.current;
      let next: Seg | null = prio;
      if (!next) {
        const q = queueRef.current;
        next = q.find((s) => !playedRef.current.has(s.story_id)) || null;
        if (!next && q.length) {
          // rolling news: show the rundown, then go round the bulletin again
          setPhase("idle");
          await sleep(m.demo ? 6000 : m.fallback ? 4000 : 8000);
          playedRef.current = new Set();
          continue;
        }
      }
      if (!next) {
        setPhase("idle");
        setSeg(null);
        await sleep(1000);
        continue;
      }
      priorityRef.current = null;
      playedRef.current.add(next.story_id);
      if (prio) {
        setBreakText(next.headline);
        setPhase("breaking");
        sting("breaking");
        await sleep(3300);
      } else if (!first) {
        setBumperText(next.headline);
        setPhase("bumper");
        sting("bumper");
        await sleep(2400);
      }
      first = false;
      skipRef.current = false;
      await playSegment(next);
    }
  }, [playIntro, playSegment, sleep, sting]);

  const goLive = useCallback(() => {
    if (liveRef.current) return;
    liveRef.current = true;
    ensureCtx();
    try {
      const u = new SpeechSynthesisUtterance("");
      window.speechSynthesis?.speak(u);
    } catch {}
    setPhase("idle");
    runLoop();
  }, [ensureCtx, runLoop]);

  const togglePause = useCallback(() => {
    const p = !pausedRef.current;
    pausedRef.current = p;
    setPaused(p);
    try {
      if (p) {
        audioRef.current?.pause();
        videoRef.current?.pause();
        window.speechSynthesis?.pause();
      } else {
        audioRef.current?.play().catch(() => {});
        videoRef.current?.play().catch(() => {});
        window.speechSynthesis?.resume();
      }
    } catch {}
  }, []);

  // keyboard
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const k = e.key.toLowerCase();
      if (e.code === "Space" || k === " ") {
        e.preventDefault();
        if (!liveRef.current) return goLive();
        togglePause();
      } else if (k === "n") {
        if (!liveRef.current) return;
        if (pausedRef.current) togglePause();
        skipRef.current = true;
        flash("NEXT");
      } else if (k === "f") {
        if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
        else document.documentElement.requestFullscreen().catch(() => {});
      } else if (k === "b" && modeRef.current?.demo && liveRef.current) {
        priorityRef.current = { ...BREAKING_MOCK, __demo: true } as Seg;
        skipRef.current = true;
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [goLive, togglePause, flash]);

  // anchor.jpg may 404 before hydration, when React's onError never fires: check once mounted
  const portraitRef = useRef<HTMLImageElement>(null);
  useEffect(() => {
    const el = portraitRef.current;
    if (el && el.complete && el.naturalWidth === 0) setPortraitOk(false);
  }, []);

  // autoplay capture: skip the gate, muted
  useEffect(() => {
    if (!mode?.autoplay) return;
    mutedRef.current = true;
    if (mode.brk && mode.demo) priorityRef.current = { ...BREAKING_MOCK, __demo: true } as Seg;
    const t = setTimeout(goLive, 400);
    return () => clearTimeout(t);
  }, [mode, goLive]);

  // ---------- derived ----------
  const tickerItems = (() => {
    const own = seg?.ticker ?? [];
    const others = queue.filter((q) => q.story_id !== seg?.story_id).map((q) => q.headline);
    const all = [...own, ...others];
    return all.length ? all : ["HNN: Hackathon News Network, the autonomous newsroom, live from Shoreditch"];
  })();
  const tickerKey = tickerItems.join("|");
  const tickerDur = Math.max(30, tickerKey.length * 0.2);

  const showScene = phase === "segment" && seg;
  const interview = stage === "interview";
  const lt = seg?.lower_third;
  const idleList = queue.length ? queue.slice(0, 5) : [];
  const kicker = seg?.kicker || "DEVELOPING";
  const approved = seg && !mode?.demo && !mode?.fallback ? approvedAt(seg.approved_at) : null;
  const headSize = seg ? fitSize(seg.headline, 1612 - kicker.length * 26, 58, 36) : 58;

  return (
    <div className={"bc-root" + (mode?.autoplay ? " bc-capture" : "")}>
      <style>{STYLES}</style>
      <div
        ref={stageRef}
        className="bc-stage"
        style={{ transform: `translate(-50%,-50%) scale(${scale})`, ["--amp" as string]: 0 }}
      >
        {/* studio */}
        <div className="bc-bg" />
        <div className="bc-vignette" />

        {/* double box: anchor */}
        <div className="bc-box bc-anchor">
          <div className="bc-anchor-set" />
          {portraitOk ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img ref={portraitRef} src="/files/assets/anchor.jpg" alt="" className="bc-portrait" onError={() => setPortraitOk(false)} />
          ) : (
            <>
              <div className="bc-visual-empty"><span>HNN</span></div>
              {stage === "narration" && <div className="bc-voice"><Waveform levelsRef={levelsRef} w={520} h={160} bars={40} gap={5} /></div>}
            </>
          )}
          <div className="bc-umd">
            <b>HNN</b>
            <span>{portraitOk ? "ANCHOR DESK" : "ANCHOR DESK, AI VOICE"}</span>
            {portraitOk && stage === "narration" && <Waveform levelsRef={levelsRef} w={150} h={26} bars={18} gap={3} />}
          </div>
        </div>

        {/* double box: pictures */}
        <div className="bc-box bc-visual">
          {showScene ? (
            <Visuals key={seg.story_id} urls={seg.visual_urls} dim={interview} />
          ) : (
            <div className="bc-visuals"><div className="bc-visual-empty"><span>HNN</span></div></div>
          )}
          {!interview && <div className="bc-locator">SHOREDITCH, LONDON</div>}
          {!interview && showScene && seg.visual_urls.length > 0 && (
            <div className="bc-credit">{seg.__demo ? "DEMO PLACEHOLDER IMAGE" : "AI-GENERATED IMAGE"}</div>
          )}
          {showScene && interview && (
            <div className="bc-call">
              <div className="bc-call-head">
                <div className="bc-call-tag"><PhoneIcon />PHONE INTERVIEW</div>
                <div className="bc-call-time"><span>RECORDED</span><CallTimer pausedRef={pausedRef} /></div>
              </div>
              <div className="bc-call-body">
                <div className="bc-call-name">{lt?.name || "Our source"}</div>
                {lt?.title && <div className="bc-call-team">{lt.title}</div>}
                <div className="bc-call-wave"><Waveform levelsRef={levelsRef} w={948} h={92} bars={60} /></div>
              </div>
              {seg.quote && (
                <div className="bc-quote">
                  <p>&ldquo;{seg.quote}&rdquo;</p>
                  {lt?.name && <cite>{lt.name}</cite>}
                </div>
              )}
            </div>
          )}
          <div className="bc-umd">
            <b>{showScene ? slugOf(seg.story_id) : "HNN"}</b>
            <span>{!showScene ? "NEWSROOM" : interview ? "PHONE INTERVIEW AUDIO" : "STORY PICTURES"}</span>
          </div>
        </div>

        {/* closed captions */}
        {showScene && caption && (
          <div className="bc-cc"><p><span>{caption}</span></p></div>
        )}

        {/* lower third: wipes in on air, reverse-wipes out when the segment closes */}
        {showScene && (
          <div className={"bc-lt" + (stage === null ? " bc-lt-out" : "")} key={seg.story_id}>
            <div className="bc-lt-t1">
              <div className="bc-lt-kick">{kicker}</div>
              <div className="bc-lt-head" style={{ fontSize: headSize }}><span>{seg.headline}</span></div>
            </div>
            <div className="bc-lt-t2">
              {interview || seg.satire ? (
                <>
                  {lt?.name && <b>{lt.name}</b>}
                  {lt?.name && lt?.title && <i />}
                  {lt?.title && <span>{lt.title}</span>}
                </>
              ) : (
                <>
                  <b>HNN NEWSDESK</b>
                  {lt?.name && <i />}
                  {lt?.name && <span>Source: {lt.name}{lt.title ? `, ${lt.title}` : ""}</span>}
                </>
              )}
              <div className="bc-lt-end">
                {approved && <em>APPROVED {approved}</em>}
                <code>{slugOf(seg.story_id)}</code>
              </div>
            </div>
          </div>
        )}

        {/* coming up: rundown */}
        {phase === "idle" && (
          <div className="bc-rundown">
            <div className="bc-rd-ident">
              <div className="bc-rd-mark">HNN</div>
              <div className="bc-rd-name">HACKATHON NEWS NETWORK</div>
              <div className="bc-rd-loc">Live from Shoreditch, London</div>
            </div>
            <div className="bc-rd">
              <h2>COMING UP ON HNN</h2>
              {idleList.length === 0 ? (
                <div className="bc-rd-empty">Our newsroom is working the story. Stay with us.</div>
              ) : (
                idleList.map((q, i) => (
                  <div key={q.story_id} className={"bc-rd-row" + (i === idleIdx % idleList.length ? " on" : "")}>
                    <div className="bc-rd-kick">{q.kicker}</div>
                    <div className="bc-rd-head">
                      <span>{q.headline}</span>
                      <code>{slugOf(q.story_id)}</code>
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>
        )}

        {/* screen bug */}
        <div className="bc-bug">
          <div className="bc-mark">HNN</div>
          <div className="bc-bug-side">
            <div className="bc-bug-live"><i className="bc-lamp" />LIVE</div>
            <div className="bc-bug-clock">{clock}<span>LDN</span></div>
          </div>
        </div>

        {/* top-right flags */}
        {(mode?.fallback || mode?.demo || (showScene && seg.satire)) && (
          <div className="bc-flags">
            {mode?.fallback && <div className="bc-recorded"><i />PRE-RECORDED BULLETIN</div>}
            {mode?.demo && <div className="bc-recorded"><i />DEMO RUNDOWN, SYNTHETIC</div>}
            {showScene && seg.satire && (
              <div className="bc-satire"><b>SATIRE</b><span>NOT REAL NEWS</span></div>
            )}
          </div>
        )}

        {/* ticker */}
        <div className="bc-tk">
          <div className="bc-tk-tag">LATEST</div>
          <div className="bc-tk-clip">
            <div key={tickerKey} className="bc-tk-run" style={{ animationDuration: `${tickerDur}s` }}>
              {[0, 1].map((n) => (
                <span key={n}>
                  {tickerItems.map((t, i) => (
                    <span key={i} className="bc-tk-item">{t}<i /></span>
                  ))}
                </span>
              ))}
            </div>
          </div>
        </div>

        {/* bumper ident */}
        {phase === "bumper" && (
          <div className="bc-bumper">
            <div className="bc-bp-panel"><b>HNN</b><span>UP NEXT</span></div>
            <div className="bc-bp-copy">
              <div className="bc-bp-head">{bumperText}</div>
              <div className="bc-bp-rule" />
            </div>
          </div>
        )}

        {/* breaking slam */}
        {phase === "breaking" && (
          <div className="bc-breaking">
            <div className="bc-brk-red" />
            <div className="bc-brk-mark">HNN</div>
            <div className="bc-brk-rule" />
            <div className="bc-brk-title"><b>BREAKING</b><b>NEWS</b></div>
            <div className="bc-brk-strap"><p>{breakText.replace(/^\s*breaking(\s+news)?\s*[:,]\s*/i, "")}</p></div>
          </div>
        )}

        {/* intro */}
        {phase === "intro" && (
          <div className="bc-intro">
            <video
              ref={videoRef}
              src="/files/assets/intro.mp4"
              autoPlay
              playsInline
              onEnded={() => (introDoneRef.current = true)}
              onError={() => (introDoneRef.current = true)}
            />
          </div>
        )}

        {/* operator notices */}
        {paused && <div className="bc-paused"><i className="bc-lamp" />PAUSED</div>}
        {toast && <div className="bc-toast" key={toast}>{toast}</div>}

        {/* off-air slate */}
        {phase === "gate" && (
          <div className="bc-gate" onClick={goLive}>
            <div className="bc-slate-clock">{clock} LDN</div>
            <div className="bc-slate">
              <div className="bc-slate-mark">HNN</div>
              <div className="bc-slate-name">HACKATHON NEWS NETWORK</div>
              <div className="bc-slate-state"><i className="bc-lamp" />STANDBY</div>
              <div className="bc-slate-meta">
                <span>PROGRAM OUT</span>
                <span>
                  {mode?.demo
                    ? "DEMO RUNDOWN"
                    : mode?.fallback
                      ? "PRE-RECORDED BULLETIN"
                      : `${queue.length} SEGMENT${queue.length === 1 ? "" : "S"} QUEUED`}
                </span>
              </div>
              <button className="bc-golive"><i className="bc-lamp" />GO LIVE</button>
            </div>
            <div className="bc-slate-keys">
              <span><kbd>SPACE</kbd>Go live, pause</span>
              <span><kbd>N</kbd>Next story</span>
              <span><kbd>F</kbd>Fullscreen</span>
              {mode?.demo && <span><kbd>B</kbd>Breaking</span>}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
