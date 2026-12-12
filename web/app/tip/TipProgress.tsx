"use client";

import { useEffect, useState } from "react";
import { getTipProgress } from "@/lib/api";
import type { Progress, StepStatus } from "@/lib/types";

const DOT: Record<StepStatus, string> = {
  done: "bg-preview",
  active: "bg-working animate-tally",
  todo: "border-2 border-ink-3",
  skipped: "bg-ink-3/40",
  failed: "bg-onair",
};

/** Live view of what the newsroom is doing with this tip, and the interview button when we need the tipster. */
export function TipProgress({ tipId }: { tipId: string }) {
  const [p, setP] = useState<Progress | null>(null);
  useEffect(() => {
    let live = true;
    const pull = () => getTipProgress(tipId).then((x) => live && setP(x)).catch(() => {});
    pull();
    const t = setInterval(pull, 3000);
    return () => {
      live = false;
      clearInterval(t);
    };
  }, [tipId]);
  if (!p) return null;
  return (
    <section aria-label="Your tip, live" className="flex flex-col gap-3">
      {p.interview && (
        <a
          href={p.interview.url}
          className="flex flex-col gap-1 rounded-[3px] bg-onair px-5 py-4 text-white"
        >
          <span className="font-display text-[26px] leading-none font-black uppercase">We need you: 1 question</span>
          {p.interview.question && <span className="text-[17px] leading-snug">{p.interview.question}</span>}
          <span className="mt-1 font-display text-[15px] font-bold tracking-[0.08em] uppercase">Tap to answer, about 30 seconds</span>
        </a>
      )}
      {p.headline && <h2 className="font-display text-[22px] leading-tight font-black uppercase">{p.headline}</h2>}
      <ol className="flex flex-col overflow-hidden rounded-[3px] border border-rule">
        {p.steps.map((s) => (
          <li key={s.key} className={`flex items-start gap-3 border-b border-rule px-4 py-3 last:border-b-0 ${s.status === "active" ? "bg-black" : ""}`}>
            <span aria-hidden className={`mt-1.5 size-3 shrink-0 rounded-full ${DOT[s.status]}`} />
            <span className="flex min-w-0 flex-col">
              <span className="font-display text-[16px] font-bold tracking-[0.06em] uppercase">{s.label}</span>
              {s.detail && <span className={`text-[16px] leading-snug ${s.status === "todo" || s.status === "skipped" ? "text-ink-3" : "text-ink-2"}`}>{s.detail}</span>}
            </span>
          </li>
        ))}
      </ol>
    </section>
  );
}
