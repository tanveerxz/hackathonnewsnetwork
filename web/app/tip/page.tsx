"use client";

import { useEffect, useState } from "react";
import { Check, CloudOff } from "lucide-react";

type Tip = { name: string; team: string; project: string; tip: string; phone: string; consent: boolean };
const QUEUE_KEY = "hnn_tip_queue";

function readQueue(): Tip[] {
  try {
    return JSON.parse(localStorage.getItem(QUEUE_KEY) || "[]");
  } catch {
    return [];
  }
}

async function postTip(t: Tip): Promise<boolean> {
  try {
    const r = await fetch("/api/tips", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(t),
    });
    return r.ok;
  } catch {
    return false;
  }
}

async function flushQueue() {
  const q = readQueue();
  if (!q.length) return;
  const left: Tip[] = [];
  for (const t of q) if (!(await postTip(t))) left.push(t);
  localStorage.setItem(QUEUE_KEY, JSON.stringify(left));
}

const empty: Tip = { name: "", team: "", project: "", tip: "", phone: "", consent: false };

const label = "mb-1.5 block font-display text-[15px] font-bold tracking-[0.08em] text-ink-2 uppercase";
const field =
  "w-full rounded-[3px] border border-rule bg-glass px-4 py-3.5 text-[18px] text-ink outline-none placeholder:text-ink-3 focus:border-ink";

export default function TipPage() {
  const [form, setForm] = useState<Tip>(empty);
  const [status, setStatus] = useState<"idle" | "sending" | "sent" | "queued">("idle");

  useEffect(() => {
    const first = setTimeout(flushQueue, 0);
    const id = setInterval(flushQueue, 10000);
    return () => {
      clearTimeout(first);
      clearInterval(id);
    };
  }, []);

  const set = (k: keyof Tip) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
    setForm({ ...form, [k]: k === "consent" ? (e.target as HTMLInputElement).checked : e.target.value });

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!form.name.trim() || !form.tip.trim()) return;
    setStatus("sending");
    const payload = { ...form, phone: form.consent ? form.phone : "" };
    if (await postTip(payload)) {
      setStatus("sent");
    } else {
      localStorage.setItem(QUEUE_KEY, JSON.stringify([...readQueue(), payload]));
      setStatus("queued");
    }
    setForm(empty);
  }

  return (
    <main className="min-h-dvh bg-desk text-ink">
      <header className="flex h-16 items-stretch border-b border-rule">
        <span className="flex items-center bg-onair px-4 font-display text-[32px] leading-none font-black text-white">HNN</span>
        <span className="flex items-center px-3 font-display text-[15px] leading-tight font-bold tracking-[0.06em] uppercase">
          Hackathon
          <br />
          News Network
        </span>
        <span className="ml-auto flex shrink-0 items-center gap-2 px-3 font-display text-[15px] font-bold tracking-[0.08em] whitespace-nowrap uppercase">
          <span aria-hidden className="size-2.5 animate-tally rounded-full bg-preview" />
          Tip line: live
        </span>
      </header>

      <div className="mx-auto max-w-md px-5 pt-7 pb-10">
        {status === "sent" || status === "queued" ? (
          <div className="flex flex-col gap-5" role="status">
            <div className="rounded-[3px] border-2 border-bezel">
              <div className="glass flex flex-col gap-3 px-5 py-6">
                <span className={`flex size-12 items-center justify-center rounded-full ${status === "sent" ? "bg-preview text-console" : "bg-working text-console"}`}>
                  {status === "sent" ? <Check size={28} strokeWidth={3} /> : <CloudOff size={26} strokeWidth={2.5} />}
                </span>
                <h1 className="font-display text-[38px] leading-[1] font-black uppercase">
                  {status === "sent" ? "Received on the wire" : "Saved on your phone"}
                </h1>
                <p className="text-[18px] leading-snug text-ink-2">
                  {status === "sent"
                    ? "Thanks. Your tip is with the HNN newsroom and our AI reporters are already on it. Watch the evening bulletin."
                    : "The newsroom is out of reach right now. Your tip is safe here and sends itself as soon as the line is back."}
                </p>
              </div>
              <div className="flex h-8 items-center gap-2 bg-black px-3 font-display text-[14px] font-bold tracking-[0.1em] uppercase">
                <span aria-hidden className={`size-2 rounded-full ${status === "sent" ? "bg-preview" : "bg-working animate-flash"}`} />
                {status === "sent" ? "Filed with the newsroom" : "Queued, retrying"}
              </div>
            </div>
            <button onClick={() => setStatus("idle")} className="key h-14 text-[18px]">
              Send another tip
            </button>
          </div>
        ) : (
          <form onSubmit={submit} className="flex flex-col gap-5">
            <div>
              <h1 className="font-display text-[42px] leading-[0.98] font-black uppercase">Seen something newsworthy?</h1>
              <p className="mt-3 text-[18px] leading-snug text-ink-2">
                A clever build, a surprise, a glorious demo disaster. Tell HNN and our AI newsroom investigates.
              </p>
            </div>
            <div>
              <label htmlFor="name" className={label}>Your name</label>
              <input id="name" className={field} autoComplete="name" value={form.name} onChange={set("name")} required />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label htmlFor="team" className={label}>Team</label>
                <input id="team" className={field} value={form.team} onChange={set("team")} />
              </div>
              <div>
                <label htmlFor="project" className={label}>Project</label>
                <input id="project" className={field} value={form.project} onChange={set("project")} />
              </div>
            </div>
            <div>
              <label htmlFor="tip" className={label}>Your tip</label>
              <textarea
                id="tip"
                className={`${field} min-h-36 resize-y leading-snug`}
                placeholder="What happened, who did it, and why it matters"
                value={form.tip}
                onChange={set("tip")}
                required
              />
            </div>
            <label className="flex items-start gap-3 rounded-[3px] border border-rule bg-panel/50 p-4">
              <input type="checkbox" className="mt-0.5 size-6 shrink-0 accent-onair" checked={form.consent} onChange={set("consent")} />
              <span className="text-[16px] leading-snug">I agree to be interviewed by an AI reporter, and that my answers may be broadcast.</span>
            </label>
            {form.consent && (
              <div>
                <label htmlFor="phone" className={label}>Phone for the interview</label>
                <input
                  id="phone"
                  className={field}
                  type="tel"
                  inputMode="tel"
                  autoComplete="tel"
                  placeholder="+447700900123"
                  value={form.phone}
                  onChange={set("phone")}
                />
              </div>
            )}
            <button type="submit" disabled={status === "sending"} className="key key-red mt-1 h-16 text-[24px] font-black">
              {status === "sending" ? "Sending..." : "Send tip"}
            </button>
            <p className="text-center text-[14px] text-ink-3">Tips are checked against sources before anything airs.</p>
          </form>
        )}
      </div>
    </main>
  );
}
