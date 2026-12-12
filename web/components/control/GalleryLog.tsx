"use client";

import { useEffect, useMemo, useState } from "react";
import { QRCodeSVG } from "qrcode.react";
import type { HNNEvent } from "@/lib/types";
import { Lamp, MonitorLabel, evCode, evTally, evidenceIds, fmtMs, londonClock, parseTs } from "./gallery";

const CODE_COLOR: Record<string, string> = {
  working: "text-working",
  needs: "text-working",
  ready: "text-preview",
  onair: "text-onair-hi",
  idle: "text-ink-3",
  human: "text-ink",
  info: "text-ink-2",
};

export function GalleryLog({
  events,
  slugs,
  sseOk,
  tipUrl,
  onSelect,
}: {
  events: HNNEvent[];
  slugs: Record<string, string>;
  sseOk: boolean;
  tipUrl: string;
  onSelect: (id: string) => void;
}) {
  const [bigQr, setBigQr] = useState(false);
  useEffect(() => {
    if (!bigQr) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setBigQr(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [bigQr]);
  const latency = useMemo(() => {
    const m: Record<string, number> = {};
    for (const e of events) {
      if (e.type !== "latency") continue;
      const d = (e.data || {}) as Record<string, unknown>;
      const name = String(d.name ?? e.summary.split(/[ :]/)[0]);
      if (!(name in m)) m[name] = Number(d.ms ?? d.latency_ms ?? NaN);
    }
    return Object.entries(m).slice(0, 6);
  }, [events]);
  const lines = events.filter((e) => e.type !== "latency");

  return (
    <section className="flex min-h-0 flex-col rounded-[3px] border border-rule bg-desk" aria-label="Gallery log">
      <div className="flex shrink-0 items-center gap-3 border-b border-rule pr-2">
        <MonitorLabel className="min-w-0 flex-1 text-ink">
          Gallery log
          <span className="ml-auto flex items-center gap-1.5 text-[12px] text-ink-2">
            <Lamp tally={sseOk ? "ready" : "needs"} className="size-2" />
            {sseOk ? "Live" : "Polling"}
          </span>
        </MonitorLabel>
        {tipUrl && (
          <button type="button" onClick={() => setBigQr(true)} title="Enlarge the tip line QR" className="flex cursor-zoom-in items-center gap-2 py-1.5">
            <span className="text-right font-display text-[12px] leading-tight font-bold tracking-[0.08em] text-ink-2 uppercase">
              Tip
              <br />
              line
            </span>
            <span className="rounded-[2px] bg-white p-1">
              <QRCodeSVG value={tipUrl} size={44} fgColor="#07142e" />
            </span>
          </button>
        )}
        {bigQr && tipUrl && (
          <div
            role="dialog"
            aria-label="Tip line QR code"
            onClick={() => setBigQr(false)}
            className="fixed inset-0 z-50 flex cursor-zoom-out flex-col items-center justify-center gap-6 bg-console/95 p-6"
          >
            <span className="font-display text-[clamp(32px,5vw,64px)] leading-none font-black tracking-[0.04em] text-ink uppercase">
              Got a tip? Scan me
            </span>
            <span className="rounded-[6px] bg-white p-[2vmin]">
              <QRCodeSVG value={tipUrl} size={512} fgColor="#07142e" style={{ width: "min(68vh, 80vw)", height: "min(68vh, 80vw)" }} />
            </span>
            <a
              href={tipUrl}
              target="_blank"
              onClick={(e) => e.stopPropagation()}
              className="cursor-pointer font-mono text-[clamp(14px,1.6vw,22px)] text-ink-2 underline decoration-ink-3 underline-offset-4 hover:text-ink"
            >
              {tipUrl}
            </a>
            <span className="font-display text-[13px] font-bold tracking-[0.1em] text-ink-3 uppercase">Click anywhere or press Esc to close</span>
          </div>
        )}
      </div>

      {latency.length > 0 && (
        <div className="flex shrink-0 flex-wrap items-center gap-x-3 gap-y-1 border-b border-rule bg-console px-3 py-1.5">
          <span className="font-display text-[12px] font-bold tracking-[0.1em] text-ink-3 uppercase">Latency</span>
          {latency.map(([n, ms]) => (
            <span key={n} className="flex items-baseline gap-1 text-[12px]">
              <span className="font-display font-semibold tracking-wide text-ink-2 uppercase">{n}</span>
              <span className="font-mono text-ink">{fmtMs(ms)}</span>
            </span>
          ))}
        </div>
      )}

      <ol className="min-h-0 flex-1 overflow-y-auto scroll-thin">
        {lines.map((e) => {
          const tally = evTally(e);
          const ids = evidenceIds(e);
          return (
            <li key={`${e.id}-${e.ts}`} className="border-b border-rule/50 px-3 py-2">
              <div className="flex items-center gap-2">
                <span className="font-mono text-[12px] text-ink-3 tabular-nums">{londonClock(parseTs(e.ts))}</span>
                <span className={`font-display text-[13px] font-bold tracking-[0.08em] uppercase ${CODE_COLOR[tally]}`}>{evCode(e.type)}</span>
                {e.story_id && slugs[e.story_id] && (
                  <button
                    onClick={() => onSelect(e.story_id!)}
                    className="ml-auto rounded-[2px] border border-rule bg-black px-1.5 font-mono text-[12px] text-ink hover:border-ink-2"
                  >
                    {slugs[e.story_id]}
                  </button>
                )}
              </div>
              <p className="mt-0.5 text-[15px] leading-snug break-words text-ink">{e.summary}</p>
              {ids.length > 0 && (
                <div className="mt-1 flex flex-wrap gap-1">
                  {ids.map((i) => (
                    <span key={i} className="rounded-[2px] bg-panel px-1 font-mono text-[12px] text-ink-2">
                      {i}
                    </span>
                  ))}
                </div>
              )}
            </li>
          );
        })}
        {!lines.length && (
          <li className="p-4 text-[15px] text-ink-2">Quiet on the wire. Agent decisions, tips and interviews log here as they happen.</li>
        )}
      </ol>
    </section>
  );
}
