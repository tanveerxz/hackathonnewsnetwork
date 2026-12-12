"use client";

import { useCallback, useEffect, useRef, useState, type ReactNode, type RefObject } from "react";
import { useParams } from "next/navigation";
import { ArrowRight, Mic, MicOff, RotateCcw, Square, TriangleAlert, Volume2 } from "lucide-react";
import { Waveform, type LineMode } from "@/components/interview/Waveform";

type Turn = { speaker: "agent" | "interviewee"; text: string; t_start: number | null; t_end: number | null };
type Interview = {
  id: string;
  status: string;
  questions: string[];
  intro: string;
  outro: string;
  interviewee_name: string;
  team: string;
  headline: string;
  mode?: string;
  dial_number?: string;
};
type Phase = "loading" | "missing" | "callin" | "callfailed" | "ready" | "speaking" | "listening" | "thinking" | "uploading" | "done" | "error";

type MicProblem = "denied" | "nomic" | "busy" | "unsupported" | "other";
const NO_TEXT = "(spoken answer, see audio)";

/* eslint-disable @typescript-eslint/no-explicit-any */
function recognitionCtor(): any {
  if (typeof window === "undefined") return null;
  if (new URLSearchParams(window.location.search).get("stt") === "0") return null;
  return (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition || null;
}

function pickMime(): string {
  if (typeof MediaRecorder === "undefined") return "";
  for (const m of ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"]) {
    if (MediaRecorder.isTypeSupported(m)) return m;
  }
  return "";
}

function speak(text: string): Promise<void> {
  return new Promise((resolve) => {
    const synth = typeof window !== "undefined" ? window.speechSynthesis : undefined;
    const fallbackMs = Math.min(20000, 1800 + text.length * 75);
    if (!synth) {
      setTimeout(resolve, Math.min(fallbackMs, 4000));
      return;
    }
    let done = false;
    const finish = () => {
      if (!done) {
        done = true;
        clearTimeout(timer);
        resolve();
      }
    };
    // Some phones never fire onend, so never wait forever.
    const timer = setTimeout(finish, fallbackMs);
    try {
      synth.cancel();
      const u = new SpeechSynthesisUtterance(text);
      const voices = synth.getVoices();
      const v =
        voices.find((x) => /en-GB/i.test(x.lang) && /Google|Daniel|Serena/i.test(x.name)) ||
        voices.find((x) => /^en/i.test(x.lang));
      if (v) u.voice = v;
      u.lang = v?.lang || "en-GB";
      u.rate = 1.02;
      u.onend = finish;
      u.onerror = finish;
      synth.speak(u);
    } catch {
      finish();
    }
  });
}

async function api(path: string, init?: RequestInit) {
  const r = await fetch(path, init);
  if (!r.ok) throw new Error(`${path} ${r.status}`);
  return r.json();
}

export default function InterviewPage() {
  const { id } = useParams<{ id: string }>();
  const [iv, setIv] = useState<Interview | null>(null);
  const [phase, setPhase] = useState<Phase>("loading");
  const [error, setError] = useState("");
  const [current, setCurrent] = useState("");
  const [step, setStep] = useState(0);
  const [total, setTotal] = useState(0);
  const [answer, setAnswer] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [sttOn, setSttOn] = useState(false);
  const [recording, setRecording] = useState(false);
  const [micProblem, setMicProblem] = useState<MicProblem | null>(null);
  const [elapsed, setElapsed] = useState(0);
  const [starting, setStarting] = useState(false);

  const recorder = useRef<MediaRecorder | null>(null);
  const stream = useRef<MediaStream | null>(null);
  const chunks = useRef<Blob[]>([]);
  const mime = useRef("");
  const blob = useRef<Blob | null>(null);
  // Clock on the recorded audio timeline: only advances while the mic is recording.
  const recMs = useRef(0);
  const resumedAt = useRef<number | null>(null);
  const recog = useRef<any>(null);
  const finalText = useRef("");
  const typed = useRef(false);
  const answerRef = useRef("");
  const nextResolve = useRef<(() => void) | null>(null);
  const answerStart = useRef(0);
  const audioCtx = useRef<AudioContext | null>(null);
  const analyser = useRef<AnalyserNode | null>(null);
  const callStart = useRef<number | null>(null);
  const wake = useRef<any>(null);

  useEffect(() => {
    api(`/api/interviews/${id}`)
      .then((d: Interview) => {
        setIv(d);
        setTotal(d.mode === "polyai_chat" ? 2 : (d.questions?.length || 0) + 1);
        if (d.status === "completed") setPhase("done");
        else if (d.mode === "inbound") setPhase(d.status === "failed" || d.status === "no_answer" ? "callfailed" : "callin");
        else setPhase("ready");
      })
      .catch(() => setPhase("missing"));
    return () => {
      try {
        window.speechSynthesis?.cancel();
        recog.current?.abort?.();
        stream.current?.getTracks().forEach((t) => t.stop());
        void audioCtx.current?.close?.();
        wake.current?.release?.();
      } catch {}
    };
  }, [id]);

  // Call-in backup: the guest phones the PolyAI reporter; we only watch the interview status here.
  useEffect(() => {
    if (phase !== "callin") return;
    const t = setInterval(() => {
      api(`/api/interviews/${id}`)
        .then((d: Interview) => {
          setIv(d);
          if (d.status === "completed") setPhase("done");
          else if (d.status === "failed" || d.status === "no_answer") setPhase("callfailed");
        })
        .catch(() => {});
    }, 3000);
    return () => clearInterval(t);
  }, [phase, id]);

  const onLine = phase === "speaking" || phase === "listening" || phase === "thinking";

  // Call timer: wall clock from the moment the mic is granted, frozen when the line drops.
  useEffect(() => {
    if (!onLine) return;
    const tick = () => {
      if (callStart.current != null) setElapsed(Math.floor((Date.now() - callStart.current) / 1000));
    };
    tick();
    const t = setInterval(tick, 500);
    return () => clearInterval(t);
  }, [onLine]);

  const clock = () =>
    Math.round((recMs.current + (resumedAt.current != null ? performance.now() - resumedAt.current : 0)) / 10) / 100;

  const micOn = () => {
    const r = recorder.current;
    if (!r) return;
    try {
      if (r.state === "paused") r.resume();
    } catch {}
    if (resumedAt.current == null) resumedAt.current = performance.now();
    setRecording(true);
  };

  const micOff = () => {
    const r = recorder.current;
    if (!r) return;
    try {
      if (r.state === "recording") {
        r.pause();
        if (resumedAt.current != null) recMs.current += performance.now() - resumedAt.current;
        resumedAt.current = null;
      }
    } catch {}
    setRecording(false);
  };

  const postTurn = useCallback(
    (t: Turn) => {
      setTurns((prev) => [...prev, t]);
      return fetch(`/api/interviews/${id}/turn`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(t),
      }).catch(() => undefined);
    },
    [id],
  );

  const startRecognition = () => {
    const Ctor = recognitionCtor();
    finalText.current = "";
    if (!Ctor) {
      setSttOn(false);
      return;
    }
    try {
      const r = new Ctor();
      r.continuous = true;
      r.interimResults = true;
      r.lang = "en-GB";
      r.onresult = (e: any) => {
        let interim = "";
        for (let i = e.resultIndex; i < e.results.length; i++) {
          const res = e.results[i];
          if (res.isFinal) finalText.current += res[0].transcript + " ";
          else interim += res[0].transcript;
        }
        if (!typed.current) {
          const text = (finalText.current + interim).trim();
          answerRef.current = text;
          setAnswer(text);
        }
      };
      r.onerror = (e: any) => {
        if (e?.error === "not-allowed" || e?.error === "service-not-allowed") setSttOn(false);
      };
      r.onend = () => {
        // Chrome stops after a pause in speech. Restart while we are still on this answer.
        if (recog.current === r && nextResolve.current) {
          try {
            r.start();
          } catch {}
        }
      };
      recog.current = r;
      r.start();
      setSttOn(true);
    } catch {
      setSttOn(false);
    }
  };

  const stopRecognition = async () => {
    const r = recog.current;
    recog.current = null;
    if (!r) return;
    try {
      r.stop();
    } catch {}
    await new Promise((res) => setTimeout(res, 500)); // let the last final result land
  };

  const ask = async (question: string, n: number) => {
    setStep(n);
    setCurrent(question);
    setPhase("speaking");
    micOff();
    const t0 = clock();
    void postTurn({ speaker: "agent", text: question, t_start: t0, t_end: t0 });
    await speak(question);

    typed.current = false;
    answerRef.current = "";
    setAnswer("");
    micOn();
    answerStart.current = clock();
    // a clip of just this answer, so the server can transcribe it if the phone's recognizer hears nothing
    let clip: MediaRecorder | null = null;
    const clipChunks: Blob[] = [];
    try {
      if (stream.current) {
        clip = new MediaRecorder(stream.current, mime.current ? { mimeType: mime.current } : undefined);
        clip.ondataavailable = (e) => {
          if (e.data && e.data.size > 0) clipChunks.push(e.data);
        };
        clip.start();
      }
    } catch {
      clip = null;
    }
    setPhase("listening");
    const waitNext = new Promise<void>((res) => {
      nextResolve.current = res;
    });
    startRecognition();
    // end the answer on its own: once they have spoken, 1.6 s of quiet moves on (the button still works), 25 s cap
    const vad = (() => {
      const an = analyser.current;
      const buf = an ? new Uint8Array(an.fftSize) : null;
      let spoke = false;
      let quietSince = 0;
      const began = Date.now();
      return setInterval(() => {
        if (Date.now() - began > 25000) return nextResolve.current?.();
        if (!an || !buf) return;
        an.getByteTimeDomainData(buf);
        let sum = 0;
        for (let i = 0; i < buf.length; i++) {
          const v = (buf[i] - 128) / 128;
          sum += v * v;
        }
        const rms = Math.sqrt(sum / buf.length);
        if (rms > 0.045) {
          spoke = true;
          quietSince = 0;
        } else if (spoke && rms < 0.025) {
          quietSince = quietSince || Date.now();
          if (Date.now() - quietSince > 1600) nextResolve.current?.();
        }
      }, 100);
    })();
    await waitNext;
    clearInterval(vad);
    nextResolve.current = null;
    await stopRecognition();
    const end = clock();
    micOff();
    if (clip && clip.state !== "inactive") {
      await new Promise<void>((res) => {
        clip!.onstop = () => res();
        try {
          clip!.stop();
        } catch {
          res();
        }
      });
    }
    let text = answerRef.current.trim();
    if (!text && clipChunks.length) {
      setPhase("thinking");
      setCurrent("Getting that down...");
      try {
        const ext = mime.current.includes("mp4") ? "mp4" : mime.current.includes("ogg") ? "ogg" : "webm";
        const fd = new FormData();
        fd.append("file", new Blob(clipChunks, { type: mime.current || "audio/webm" }), `answer.${ext}`);
        const r = await fetch(`/api/interviews/${id}/transcribe`, { method: "POST", body: fd });
        if (r.ok) text = String((await r.json())?.text || "").trim();
      } catch {}
    }
    text = text || NO_TEXT;
    await postTurn({ speaker: "interviewee", text, t_start: answerStart.current, t_end: end });
    return text;
  };

  // PolyAI-run interview: the live agent decides every line, this page is the phone line.
  const agentTurn = async (said: string): Promise<{ text: string; ended: boolean }> => {
    const d = await api(`/api/interviews/${id}/agent`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: said === NO_TEXT ? "(inaudible)" : said }),
    });
    // the platform's generic recording notice is covered by the consent on this page; our AI disclosure stays
    const text = String(d?.text || "").replace(/This call will be recorded for training and quality purposes\.?\s*/i, "").trim();
    return { text, ended: Boolean(d?.ended) };
  };

  // PolyAI's first turn (new conversation plus opening line) takes 8 to 13 s: start it while the guest reads the
  // consent screen, so the reporter is ready the moment they tap Start
  const warm = useRef<Promise<{ text: string; ended: boolean }> | null>(null);
  useEffect(() => {
    if (!iv || iv.mode !== "polyai_chat" || warm.current || iv.status !== "pending") return;
    const g = iv.interviewee_name?.trim() || "";
    warm.current = agentTurn(g ? `Hello, this is ${g}.` : "Hello?");
    warm.current.catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [iv]);

  const upload = async () => {
    setPhase("uploading");
    setError("");
    try {
      if (blob.current && blob.current.size > 0) {
        const ext = mime.current.includes("mp4") ? "mp4" : mime.current.includes("ogg") ? "ogg" : "webm";
        const fd = new FormData();
        fd.append("file", blob.current, `mic.${ext}`);
        let ok = false;
        for (let i = 0; i < 2 && !ok; i++) {
          ok = await fetch(`/api/interviews/${id}/audio`, { method: "POST", body: fd })
            .then((r) => r.ok)
            .catch(() => false);
        }
        if (!ok) throw new Error("audio upload failed");
      }
      await api(`/api/interviews/${id}/complete`, { method: "POST" });
      setPhase("done");
    } catch {
      setError("We could not send your interview. Check your connection and try again.");
      setPhase("error");
    }
  };

  const start = async () => {
    if (!iv) return;
    setError("");
    // Unlock speech on phones: must happen inside the tap, before any await.
    try {
      const u = new SpeechSynthesisUtterance(" ");
      u.volume = 0;
      window.speechSynthesis?.speak(u);
    } catch {}
    // Level meter only: created inside the tap so phones let it run. Never routed to the speaker.
    try {
      const AC = window.AudioContext || (window as any).webkitAudioContext;
      if (AC && (!audioCtx.current || audioCtx.current.state === "closed")) audioCtx.current = new AC();
    } catch {}
    setMicProblem(null);
    try {
      const s = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 },
      });
      stream.current = s;
      mime.current = pickMime();
      const r = new MediaRecorder(s, mime.current ? { mimeType: mime.current } : undefined);
      mime.current = r.mimeType || mime.current;
      chunks.current = [];
      r.ondataavailable = (e) => {
        if (e.data && e.data.size > 0) chunks.current.push(e.data);
      };
      recorder.current = r;
      r.start(1000);
      resumedAt.current = performance.now();
      micOff(); // the reporter speaks first, keep her voice out of the interviewee track
    } catch (e: any) {
      const name = String(e?.name || "");
      stream.current?.getTracks().forEach((t) => t.stop());
      setMicProblem(
        !navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined"
          ? "unsupported"
          : name === "NotAllowedError" || name === "SecurityError"
            ? "denied"
            : name === "NotFoundError" || name === "OverconstrainedError"
              ? "nomic"
              : name === "NotReadableError" || name === "AbortError"
                ? "busy"
                : "other",
      );
      return;
    }
    try {
      const ac = audioCtx.current;
      if (ac && stream.current) {
        void ac.resume?.();
        const an = ac.createAnalyser();
        an.fftSize = 1024;
        ac.createMediaStreamSource(stream.current).connect(an);
        analyser.current = an;
      }
    } catch {}
    try {
      wake.current = await (navigator as any).wakeLock?.request?.("screen");
    } catch {}
    callStart.current = Date.now();

    try {
      let polyDone = false;
      if (iv.mode === "polyai_chat") {
        setPhase("thinking");
        setCurrent("Connecting you to the HNN reporter...");
        try {
          const greet = guest ? `Hello, this is ${guest}.` : "Hello?";
          let reply = warm.current ? await warm.current.catch(() => agentTurn(greet)) : await agentTurn(greet);
          // short and punchy: the question, one follow-up, out
          let n = 1;
          while (reply.text && !reply.ended && n <= 2) {
            const said = await ask(reply.text, n++);
            if (n > 2) {
              void agentTurn(said).catch(() => {}); // keep PolyAI's own record complete, do not wait for it
              reply = { text: iv.outro, ended: true };
              break;
            }
            setPhase("thinking");
            setCurrent("The reporter is thinking...");
            reply = await agentTurn(said);
          }
          if (reply.text) {
            setCurrent(reply.text);
            setPhase("speaking");
            const t = clock();
            void postTurn({ speaker: "agent", text: reply.text, t_start: t, t_end: t });
            await speak(reply.text);
          }
          polyDone = true;
        } catch {
          // PolyAI unreachable mid-call: the built-in reporter finishes the interview
          polyDone = false;
        }
      }
      if (!polyDone) {
      setCurrent(iv.intro);
      setPhase("speaking");
      void postTurn({ speaker: "agent", text: iv.intro, t_start: 0, t_end: 0 });
      await speak(iv.intro);

      const qs = iv.questions || [];
      for (let i = 0; i < qs.length; i++) await ask(qs[i], i + 1);

      setPhase("thinking");
      setCurrent("One more question coming up...");
      let fq = "What is the one thing you would want our viewers to remember?";
      try {
        const d = await api(`/api/interviews/${id}/followup`, { method: "POST" });
        if (d?.question) fq = d.question;
      } catch {}
      await ask(fq, qs.length + 1);

      setCurrent(iv.outro);
      setPhase("speaking");
      const t = clock();
      void postTurn({ speaker: "agent", text: iv.outro, t_start: t, t_end: t });
      await speak(iv.outro);
      }
    } finally {
      const r = recorder.current;
      if (r && r.state !== "inactive") {
        await new Promise<void>((res) => {
          r.onstop = () => res();
          try {
            r.stop();
          } catch {
            res();
          }
        });
      }
      stream.current?.getTracks().forEach((t) => t.stop());
      setRecording(false);
      blob.current = new Blob(chunks.current, { type: mime.current || "audio/webm" });
      try {
        void audioCtx.current?.close?.();
        wake.current?.release?.();
      } catch {}
    }
    await upload();
  };

  const next = () => nextResolve.current?.();

  const qCount = Math.max(0, total - 1);
  const isFollowUp = phase === "thinking" || (step > qCount && step > 0);
  const isLast = step >= total && total > 0;
  const guest = iv?.interviewee_name?.trim() || "";
  const lineMode: LineMode =
    phase === "listening" && recording ? "live" : phase === "speaking" ? "reporter" : phase === "thinking" ? "hold" : "off";
  const progress = step === 0 ? "Intro" : isFollowUp ? "Follow-up" : `Q${step} of ${qCount}`;

  const tally =
    lineMode === "live"
      ? { label: "Recording", cls: "bg-onair text-white", dot: true }
      : onLine
        ? { label: "On the line", cls: "bg-working text-console", dot: false }
        : phase === "uploading"
          ? { label: "Sending", cls: "bg-working text-console", dot: false }
          : phase === "done"
            ? { label: "Filed", cls: "border border-preview text-preview", dot: false }
            : phase === "callin"
              ? iv?.status === "in_progress"
                ? { label: "On the line", cls: "bg-working text-console", dot: false }
                : { label: "Call HNN", cls: "border border-working text-working", dot: false }
            : phase === "error"
              ? { label: "Not sent", cls: "border border-working text-working", dot: false }
              : { label: "Standby", cls: "border border-rule text-ink-2", dot: false };

  const begin = async () => {
    if (starting) return;
    setStarting(true);
    try {
      await start();
    } finally {
      setStarting(false);
    }
  };

  return (
    <main className="flex min-h-dvh flex-col bg-console text-ink">
      <style>{CSS}</style>

      <header className="flex h-14 shrink-0 items-center justify-between border-b border-rule bg-desk px-4">
        <div className="flex items-center gap-2.5">
          <span className="bg-onair px-2 pb-0.5 font-display text-[28px] font-extrabold leading-none text-white">HNN</span>
          <span className="font-display text-[11px] font-semibold uppercase leading-[1.15] tracking-[0.14em] text-ink-2">
            Hackathon
            <br />
            News Network
          </span>
        </div>
        <div
          role="status"
          aria-live="polite"
          className={`flex h-8 items-center gap-2 px-3 font-display text-[16px] font-bold uppercase tracking-[0.12em] ${tally.cls}`}
        >
          {tally.dot && <span className="size-2.5 animate-tally rounded-full bg-white" />}
          {tally.label}
        </div>
      </header>

      <section className="mx-auto flex w-full max-w-xl flex-1 flex-col px-4 pt-5">
        {phase === "loading" && (
          <div className="flex flex-1 flex-col justify-center pb-24">
            <h1 className="font-display text-[40px] font-extrabold uppercase leading-none">Patching you through</h1>
            <div className="hnn-send mt-5 h-1 w-full overflow-hidden bg-rule">
              <span className="block h-full w-1/3 bg-working" />
            </div>
          </div>
        )}

        {phase === "missing" && (
          <div className="flex flex-1 flex-col justify-center pb-24">
            <h1 className="font-display text-[44px] font-extrabold uppercase leading-[0.95]">This line is closed</h1>
            <p className="mt-4 text-[18px] leading-snug text-ink-2">
              We could not find this interview. The link may be old or mistyped. Ask the HNN desk for a fresh link or
              scan the QR code again.
            </p>
            <button
              onClick={() => window.location.reload()}
              className="mt-8 flex h-16 w-full items-center justify-center gap-3 rounded-md border border-ink-3 font-display text-[22px] font-bold uppercase tracking-[0.06em] text-ink active:translate-y-px"
            >
              <RotateCcw className="size-5" aria-hidden="true" />
              Try the link again
            </button>
          </div>
        )}

        {phase === "callin" && iv && (
          <div className="flex flex-1 flex-col justify-center pb-24">
            <h1 className="text-balance font-display text-[40px] font-extrabold uppercase leading-[0.95]">
              {iv.status === "in_progress" ? "You are on air with the reporter" : "Call the HNN reporter"}
            </h1>
            {iv.headline && (
              <p className="mt-3 text-[16px] leading-snug text-ink-2">
                About the story <span className="font-semibold text-ink">{iv.headline}</span>
              </p>
            )}
            {iv.status !== "in_progress" && iv.dial_number && (
              <a
                href={`tel:${iv.dial_number.replace(/\s/g, "")}`}
                className="mt-8 flex h-20 w-full items-center justify-center rounded-md bg-onair font-mono text-[30px] font-bold tracking-[0.04em] text-white active:translate-y-px"
              >
                {iv.dial_number}
              </a>
            )}
            <p className="mt-4 text-[17px] leading-snug text-ink-2">
              {iv.status === "in_progress"
                ? "Answer each question in a sentence or two. This page files the story when you hang up."
                : "Tap to call. An AI reporter answers, tells you the call may be broadcast, then asks a few short questions. Calling is your consent."}
            </p>
          </div>
        )}

        {phase === "callfailed" && (
          <div className="flex flex-1 flex-col justify-center pb-24">
            <h1 className="font-display text-[44px] font-extrabold uppercase leading-[0.95]">No call came in</h1>
            <p className="mt-4 text-[18px] leading-snug text-ink-2">
              The desk has opened a browser interview instead. Scan the QR code on the control room screen again.
            </p>
          </div>
        )}

        {phase === "ready" && iv && (
          <div className="flex flex-1 flex-col">
            <h1 className="text-balance font-display text-[40px] font-extrabold uppercase leading-[0.95]">
              {guest ? `${guest}, the newsroom is on the line` : "The newsroom is on the line"}
            </h1>
            {iv.headline && (
              <p className="mt-3 text-[16px] leading-snug text-ink-2">
                About the story <span className="font-semibold text-ink">{iv.headline}</span>
              </p>
            )}

            {!micProblem && (
              <Monitor analyser={analyser} mode="off" guest={guest} state="Mic off" stateCls="text-ink-2" height="h-10" />
            )}

            {micProblem ? (
              <MicHelp problem={micProblem} />
            ) : (
              <>
                <div className="mt-5">
                  <p className="text-[15px] text-ink-2">The reporter opens with these words:</p>
                  <blockquote className="mt-1.5 text-[20px] font-medium leading-[1.25] text-ink">
                    &ldquo;{iv.intro}&rdquo;
                  </blockquote>
                  <p className="mt-2.5 text-[15px] leading-snug text-ink-2">
                    Your voice and your words are recorded and may be aired in tonight&rsquo;s bulletin. Starting the
                    interview is your consent.
                  </p>
                </div>

                <dl className="mt-5 border-b border-rule text-[16px]">
                  {[
                    ["Questions", `${qCount} short ${qCount === 1 ? "question" : "questions"}, then one follow-up`],
                    ["Your mic", "Recorded only while you answer"],
                    ["Runtime", "About two minutes"],
                  ].map(([k, v]) => (
                    <div key={k} className="grid grid-cols-[96px_1fr] items-baseline border-t border-rule py-2">
                      <dt className="font-display text-[15px] font-semibold uppercase tracking-[0.12em] text-ink-3">{k}</dt>
                      <dd className="text-ink">{v}</dd>
                    </div>
                  ))}
                </dl>
              </>
            )}

            <div className="flex-1" />
            <ControlBar>
              <button onClick={begin} disabled={starting} className={`${BTN} bg-onair text-white disabled:opacity-70`}>
                <Mic className="size-7" strokeWidth={2.5} aria-hidden="true" />
                {starting ? "Connecting" : micProblem ? "Try again" : "Start interview"}
              </button>
              <p className="mt-2.5 flex items-center justify-center gap-2 text-[14px] text-ink-2">
                <Volume2 className="size-4 shrink-0" aria-hidden="true" />
                Volume up. Allow the microphone when asked.
              </p>
            </ControlBar>
          </div>
        )}

        {onLine && (
          <div className="flex flex-1 flex-col">
            <Monitor
              analyser={analyser}
              mode={lineMode}
              guest={guest}
              state={lineMode === "live" ? "Mic live" : "Mic muted"}
              stateCls={lineMode === "live" ? "text-onair-hi" : "text-working"}
              height="h-[128px]"
              timer={clockText(elapsed)}
              first
            />

            <div className="mt-4">
              <div className="bg-paper px-4 py-3.5 text-console">
                <h2 className="text-balance text-[23px] font-semibold leading-[1.2]">{current}</h2>
              </div>
              <div className="flex h-10 items-center justify-between gap-3 bg-panel px-4 font-display text-[16px] font-semibold uppercase tracking-[0.08em]">
                <span className="flex min-w-0 items-center gap-2.5">
                  <span className={`hnn-eq ${phase === "speaking" ? "is-on text-working" : "text-ink-3"}`} aria-hidden="true">
                    <span />
                    <span />
                    <span />
                    <span />
                  </span>
                  <span className="whitespace-nowrap text-ink">
                    <span className="sr-only">Reporter </span>
                    <span className={phase === "listening" ? "text-ink-2" : "text-working"}>
                      {phase === "speaking" ? "speaking" : phase === "thinking" ? "thinking" : "listening"}
                    </span>
                  </span>
                </span>
                <span className="flex shrink-0 items-center gap-2.5">
                  <span className="flex items-center gap-1" aria-hidden="true">
                    {Array.from({ length: total }, (_, i) => {
                      const n = i + 1;
                      const cur = isFollowUp ? n === total : n === step;
                      const done = isFollowUp ? n < total : n < step;
                      return (
                        <span
                          key={n}
                          className={`h-2 ${n === total ? "ml-0.5 w-2 rounded-full" : "w-3"} ${
                            cur ? (lineMode === "live" ? "bg-onair-hi" : "bg-working") : done ? "bg-ink" : "bg-rule"
                          }`}
                        />
                      );
                    })}
                  </span>
                  <span className="text-ink">{progress}</span>
                </span>
              </div>
            </div>

            {phase === "listening" ? (
              <div className="mt-4 flex flex-1 flex-col">
                <label htmlFor="answer" className="text-[15px] leading-snug text-ink-2">
                  {sttOn
                    ? "Speak your answer now. Your words appear below and you can correct them."
                    : "Live captions do not work in this browser. Keep speaking, your voice is still recorded, and type a short version of your answer below."}
                </label>
                <textarea
                  id="answer"
                  value={answer}
                  onChange={(e) => {
                    typed.current = true;
                    answerRef.current = e.target.value;
                    setAnswer(e.target.value);
                  }}
                  rows={3}
                  placeholder={sttOn ? "Listening for your voice" : "Type your answer here"}
                  className="mt-2 min-h-[96px] w-full flex-1 resize-none rounded-sm border border-rule bg-glass p-3 text-[19px] font-medium leading-[1.3] text-ink placeholder:font-normal placeholder:text-ink-3 focus:border-ink focus:outline-none"
                />
              </div>
            ) : (
              <p className="mt-4 flex flex-1 items-start gap-2.5 text-[16px] leading-snug text-ink-2">
                <MicOff className="mt-0.5 size-5 shrink-0 text-working" aria-hidden="true" />
                {phase === "thinking"
                  ? "The reporter is choosing one last question from what you said. Stay on the line."
                  : "Your mic is muted while the reporter speaks. Answer when the tally turns red."}
              </p>
            )}

            <ControlBar>
              {phase === "listening" ? (
                <button
                  onClick={next}
                  className={`${BTN} ${isLast ? "bg-onair text-white" : "bg-ink text-console"}`}
                >
                  {isLast ? (
                    <>
                      <Square className="size-5 fill-current" aria-hidden="true" />
                      End interview
                    </>
                  ) : (
                    <>
                      Done, next question
                      <ArrowRight className="size-7" strokeWidth={2.5} aria-hidden="true" />
                    </>
                  )}
                </button>
              ) : (
                <button disabled className={`${BTN} border border-rule bg-desk text-ink-3 shadow-none`}>
                  {phase === "thinking" ? "One more question" : "Listen to the reporter"}
                </button>
              )}
            </ControlBar>
          </div>
        )}

        {phase === "uploading" && (
          <div className="flex flex-1 flex-col justify-center pb-24">
            <h2 className="font-display text-[44px] font-extrabold uppercase leading-[0.95]">Sending your interview to the newsroom</h2>
            <div className="hnn-send mt-6 h-1 w-full overflow-hidden bg-rule">
              <span className="block h-full w-1/3 bg-working" />
            </div>
            <p className="mt-4 text-[18px] text-ink-2">Keep this page open for a few seconds.</p>
          </div>
        )}

        {phase === "error" && (
          <div className="flex flex-1 flex-col">
            <div className="flex flex-1 flex-col justify-center pb-6">
              <TriangleAlert className="size-9 text-working" aria-hidden="true" />
              <h2 className="mt-4 font-display text-[44px] font-extrabold uppercase leading-[0.95]">
                Your interview did not reach the newsroom
              </h2>
              <p className="mt-4 text-[18px] leading-snug text-ink-2">{error}</p>
              <p className="mt-2 text-[18px] leading-snug text-ink-2">
                Your recording is still safe on this phone. Stay on this page, check your signal, then send it again.
              </p>
            </div>
            <ControlBar>
              <button onClick={upload} className={`${BTN} bg-onair text-white`}>
                <RotateCcw className="size-6" strokeWidth={2.5} aria-hidden="true" />
                Send again
              </button>
            </ControlBar>
          </div>
        )}

        {phase === "done" && (
          <div className="flex flex-1 flex-col justify-center py-8">
            <div className="border-2 border-bezel bg-glass px-5 pb-6 pt-7">
              <span className="inline-block bg-onair px-3 pb-1 font-display text-[44px] font-extrabold leading-none text-white">
                HNN
              </span>
              <h1 className="mt-6 font-display text-[60px] font-extrabold uppercase leading-[0.88]">
                You&rsquo;re on the wire.
              </h1>
              <p className="mt-4 text-[21px] font-medium leading-snug text-ink">Watch tonight&rsquo;s HNN bulletin.</p>
              <dl className="mt-7 border-b border-rule text-[16px]">
                {(
                  [
                    guest ? ["Guest", guest, false] : null,
                    iv?.headline ? ["Story", iv.headline, false] : null,
                    ["Line", String(id), true],
                    elapsed > 0 ? ["Runtime", clockText(elapsed), true] : null,
                    ["Status", "Filed with the HNN editor", false],
                  ] as ([string, string, boolean] | null)[]
                )
                  .filter((r): r is [string, string, boolean] => r !== null)
                  .map(([k, v, mono]) => (
                    <div key={k} className="grid grid-cols-[88px_1fr] items-baseline border-t border-rule py-2">
                      <dt className="font-display text-[15px] font-semibold uppercase tracking-[0.12em] text-ink-3">{k}</dt>
                      <dd className={mono ? "font-mono text-[15px] text-ink" : "text-ink"}>{v}</dd>
                    </div>
                  ))}
              </dl>
            </div>
            <p className="mt-4 text-[15px] leading-snug text-ink-2">
              A human editor checks every claim before anything airs. You can close this page.
            </p>
          </div>
        )}

        {turns.length > 0 && phase !== "ready" && (
          <div className="mt-2 border-t border-rule pb-8 pt-4">
            <h3 className="font-display text-[16px] font-semibold uppercase tracking-[0.12em] text-ink-2">Line log</h3>
            <ol className="mt-2 space-y-2.5 text-[15px] leading-snug">
              {turns.map((t, i) => (
                <li key={i} className="grid grid-cols-[48px_1fr] gap-2">
                  <span className="pt-0.5 font-mono text-[12px] text-ink-3">{clockText(t.t_start ?? 0)}</span>
                  <span className={t.speaker === "agent" ? "text-ink-2" : "text-ink"}>
                    <span className="font-display font-bold uppercase tracking-[0.08em]">
                      {t.speaker === "agent" ? "HNN " : "You "}
                    </span>
                    {t.text}
                  </span>
                </li>
              ))}
            </ol>
          </div>
        )}
      </section>
    </main>
  );
}

const BTN =
  "flex h-[72px] w-full items-center justify-center gap-3 rounded-md font-display text-[27px] font-extrabold uppercase tracking-[0.05em] shadow-[0_10px_22px_-10px_rgba(0,0,0,0.9)] transition-transform duration-100 active:translate-y-0.5";

const CSS = `
.hnn-eq { display: inline-flex; align-items: center; gap: 2px; height: 16px; }
.hnn-eq span { display: block; width: 3px; height: 100%; background: currentColor; transform: scaleY(0.2); }
.hnn-eq.is-on span { animation: hnn-eq 0.72s cubic-bezier(0.16, 1, 0.3, 1) infinite alternate; }
.hnn-eq.is-on span:nth-child(2) { animation-delay: -0.5s; animation-duration: 0.56s; }
.hnn-eq.is-on span:nth-child(3) { animation-delay: -0.2s; animation-duration: 0.84s; }
.hnn-eq.is-on span:nth-child(4) { animation-delay: -0.65s; animation-duration: 0.62s; }
@keyframes hnn-eq { from { transform: scaleY(0.2); } to { transform: scaleY(1); } }
.hnn-send span { animation: hnn-send 1.1s cubic-bezier(0.65, 0, 0.35, 1) infinite; }
@keyframes hnn-send { from { transform: translateX(-100%); } to { transform: translateX(300%); } }
@media (prefers-reduced-motion: reduce) {
  .hnn-eq.is-on span { animation: none; transform: scaleY(0.7); }
  .hnn-send span { animation: none; width: 100%; }
}
`;

function clockText(sec: number): string {
  const s = Math.max(0, Math.floor(sec));
  return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
}

/** Thumb zone: the one primary control, pinned to the bottom edge of the phone. */
function ControlBar({ children }: { children: ReactNode }) {
  return (
    <div className="sticky bottom-0 -mx-4 mt-4 border-t border-rule bg-console px-4 pb-[max(14px,env(safe-area-inset-bottom))] pt-3">
      {children}
    </div>
  );
}

/** The guest's return monitor: black glass, bezel, and an under-monitor strip with mic state. */
function Monitor({
  analyser,
  mode,
  guest,
  state,
  stateCls,
  height,
  timer,
  first,
}: {
  analyser: RefObject<AnalyserNode | null>;
  mode: LineMode;
  guest: string;
  state: string;
  stateCls: string;
  height: string;
  timer?: string;
  first?: boolean;
}) {
  return (
    <div className={`${first ? "" : "mt-5"} rounded-sm border-2 ${mode === "live" ? "border-onair" : "border-bezel"} bg-glass`}>
      <Waveform analyser={analyser} mode={mode} className={`block w-full ${height}`} />
      <div className="flex h-8 items-center justify-between gap-3 bg-bezel px-2.5 font-display text-[15px] font-semibold uppercase tracking-[0.12em]">
        <span className="min-w-0 truncate text-ink-2">
          Guest{guest ? <span className="text-ink"> {guest}</span> : " line"}
        </span>
        <span className="flex shrink-0 items-center gap-3">
          <span className={stateCls}>{state}</span>
          {timer && <span className="font-mono text-[14px] font-semibold tracking-normal text-ink">{timer}</span>}
        </span>
      </div>
    </div>
  );
}

const MIC_HELP: Record<MicProblem, { title: string; body: string }> = {
  denied: {
    title: "The microphone is blocked",
    body: "HNN cannot hear you until this page is allowed to use the microphone. Change it, then tap Try again.",
  },
  nomic: {
    title: "No microphone found",
    body: "This device did not offer a microphone. Unplug or reconnect any headset, or open this link on your phone, then tap Try again.",
  },
  busy: {
    title: "The microphone is in use",
    body: "Another app or call is holding the microphone. End the call or close that app, then tap Try again.",
  },
  unsupported: {
    title: "This browser cannot record",
    body: "Open this link in Safari on iPhone or Chrome on Android. Links opened inside a chat or QR scanner app often cannot use the microphone.",
  },
  other: {
    title: "The microphone did not start",
    body: "Reload this page and tap Start interview again. If it keeps failing, open the link in Safari or Chrome.",
  },
};

function MicHelp({ problem }: { problem: MicProblem }) {
  const h = MIC_HELP[problem];
  return (
    <div role="alert" className="mt-5 border border-working bg-desk p-4">
      <h2 className="flex items-center gap-2.5 font-display text-[24px] font-bold uppercase leading-none text-working">
        <MicOff className="size-6 shrink-0" aria-hidden="true" />
        {h.title}
      </h2>
      <p className="mt-2.5 text-[16px] leading-snug text-ink">{h.body}</p>
      {problem === "denied" && (
        <dl className="mt-3 space-y-2.5 border-t border-rule pt-3 text-[15px] leading-snug text-ink-2">
          <div>
            <dt className="font-semibold text-ink">iPhone, Safari</dt>
            <dd>
              Tap the page menu at the left of the address bar (it may show as aA), then Website Settings, Microphone,
              Allow. Reload the page.
            </dd>
          </div>
          <div>
            <dt className="font-semibold text-ink">Android, Chrome</dt>
            <dd>
              Tap the icon at the left of the address bar, then Permissions, Microphone, Allow. Reload the page.
            </dd>
          </div>
          <div>
            <dt className="font-semibold text-ink">Opened inside another app?</dt>
            <dd>Use its menu to open this link in Safari or Chrome.</dd>
          </div>
        </dl>
      )}
    </div>
  );
}
