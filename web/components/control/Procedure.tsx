"use client";

import { useEffect, useState } from "react";
import { getProgress } from "@/lib/api";
import type { Progress, StepStatus } from "@/lib/types";

const DOT: Record<StepStatus, string> = {
  done: "bg-preview",
  active: "bg-working animate-tally",
  todo: "bg-transparent border border-ink-3",
  skipped: "bg-ink-3/40",
  failed: "bg-onair",
};

/** The newsroom procedure for one story: what has happened, what is happening, what is next. */
export function Procedure({ id, refreshKey }: { id: string; refreshKey: number }) {
  const [p, setP] = useState<Progress | null>(null);
  useEffect(() => {
    let live = true;
    const pull = () => getProgress(id).then((x) => live && setP(x)).catch(() => {});
    pull();
    const t = setInterval(pull, 4000);
    return () => {
      live = false;
      clearInterval(t);
    };
  }, [id, refreshKey]);
  if (!p) return null;
  return (
    <ol aria-label="Newsroom procedure" className="mx-4 mt-2 grid shrink-0 grid-cols-6 gap-px overflow-hidden rounded-[2px] bg-rule">
      {p.steps.map((s, i) => (
        <li key={s.key} title={s.detail} className={`flex min-w-0 flex-col gap-0.5 bg-console px-2 py-1.5 ${s.status === "active" ? "bg-black" : ""}`}>
          <span className="flex items-center gap-1.5 font-display text-[12px] font-bold tracking-[0.08em] text-ink uppercase">
            <span aria-hidden className={`size-2 shrink-0 rounded-full ${DOT[s.status]}`} />
            <span className="truncate">{i + 1}. {s.label}</span>
          </span>
          <span className={`line-clamp-2 text-[12px] leading-tight ${s.status === "skipped" || s.status === "todo" ? "text-ink-3" : "text-ink-2"}`}>
            {s.detail || (s.status === "todo" ? "Next" : "")}
          </span>
        </li>
      ))}
    </ol>
  );
}
