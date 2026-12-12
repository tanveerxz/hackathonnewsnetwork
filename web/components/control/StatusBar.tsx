"use client";

import { useEffect, useRef, useState } from "react";
import { ExternalLink, Radio, Siren } from "lucide-react";
import { Lamp } from "./gallery";

const PARTS = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Europe/London",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hour12: false,
});

/** Running house timecode, HH:MM:SS:FF at 25 fps, Europe/London. */
function Timecode() {
  const [tc, setTc] = useState("--:--:--:--");
  useEffect(() => {
    const id = setInterval(() => {
      const now = Date.now();
      const ff = String(Math.floor((now % 1000) / 40)).padStart(2, "0");
      setTc(`${PARTS.format(now)}:${ff}`);
    }, 40);
    return () => clearInterval(id);
  }, []);
  return (
    <div className="flex items-baseline gap-2" title="House timecode, Europe/London">
      <span className="font-display text-[12px] font-semibold tracking-[0.12em] text-ink-3">TC</span>
      <span className="font-mono text-[18px] font-semibold tabular-nums text-ink">{tc}</span>
    </div>
  );
}

export type StepInfo = { step: string; ms?: number; ok?: boolean; note?: string };
export type BreakingRun = { start: number; steps: StepInfo[]; done: boolean; total?: number; storyId?: string };
export const BUDGET_MS = 120000;
export const mmss = (ms: number) =>
  `${Math.floor(ms / 60000)}:${String(Math.floor(ms / 1000) % 60).padStart(2, "0")}.${Math.floor((ms % 1000) / 100)}`;

export function StatusBar(props: {
  objective: string;
  objDirty: boolean;
  onObjective: (v: string) => void;
  onSetMission: () => void;
  onRunReporter: () => void;
  sseOk: boolean;
  graph?: string;
  bn: BreakingRun | null;
  bnElapsed: number;
  onBreaking: (who: { name?: string; phone?: string }) => void;
}) {
  const { objective, objDirty, onObjective, onSetMission, onRunReporter, sseOk, graph, bn, bnElapsed, onBreaking } = props;
  const [editing, setEditing] = useState(false);
  const [armed, setArmed] = useState(false);
  const [who, setWho] = useState({ name: "", phone: "" });
  const disarm = useRef<ReturnType<typeof setTimeout> | null>(null);

  // first press arms and opens the guest fields; any typing keeps it armed; second press goes live
  function keepArmed() {
    if (disarm.current) clearTimeout(disarm.current);
    disarm.current = setTimeout(() => setArmed(false), 20000);
  }

  function pressBreaking() {
    if (bn && !bn.done) return;
    if (!armed) {
      setArmed(true);
      keepArmed();
      return;
    }
    if (disarm.current) clearTimeout(disarm.current);
    setArmed(false);
    onBreaking(who);
  }

  const running = Boolean(bn && !bn.done);
  const over = bnElapsed > BUDGET_MS;

  return (
    <header className="relative z-20 flex h-14 shrink-0 items-stretch border-b border-rule bg-desk">
      {/* HNN bug */}
      <div className="flex items-center bg-onair px-4">
        <span className="font-display text-[30px] leading-none font-black tracking-tight text-white">HNN</span>
      </div>
      <div className="flex items-center border-r border-rule px-4 font-display text-[15px] font-bold tracking-[0.08em] text-ink uppercase">
        Gallery
      </div>

      {/* Objective */}
      <form
        className="flex min-w-0 flex-1 items-center gap-3 px-4"
        onSubmit={(e) => {
          e.preventDefault();
          onSetMission();
          setEditing(false);
        }}
      >
        <label htmlFor="objective" className="shrink-0 font-display text-[13px] font-bold tracking-[0.1em] text-ink-3 uppercase">
          Objective
        </label>
        {editing ? (
          <input
            id="objective"
            autoFocus
            value={objective}
            onChange={(e) => onObjective(e.target.value)}
            onBlur={() => !objDirty && setEditing(false)}
            onKeyDown={(e) => e.key === "Escape" && setEditing(false)}
            placeholder="What should the newsroom chase? e.g. the funniest demo disasters"
            className="h-9 min-w-0 flex-1 rounded-[3px] border border-rule bg-glass px-3 text-[15px] text-ink outline-none placeholder:text-ink-3 focus:border-ink-2"
          />
        ) : (
          <button
            id="objective"
            type="button"
            onClick={() => setEditing(true)}
            title={objective}
            className="h-9 min-w-0 flex-1 truncate rounded-[3px] px-1 text-left text-[15px] text-ink hover:bg-panel/60"
          >
            {objective || <span className="text-ink-3">Set the editorial objective</span>}
          </button>
        )}
        {(editing || objDirty) && (
          <button type="submit" className="key h-9 shrink-0 px-3 text-[13px]">
            Set and run
          </button>
        )}
        <button type="button" onClick={onRunReporter} className="key h-9 shrink-0 px-3 text-[13px]">
          Run reporter
        </button>
      </form>

      {/* Clock + system tallies */}
      <div className="flex items-center gap-4 border-l border-rule px-4">
        <Timecode />
        <span className="flex items-center gap-1.5 font-display text-[13px] font-bold tracking-[0.08em] text-ink-2 uppercase" title={sseOk ? "Live event stream connected" : "Event stream down, polling every 2s"}>
          <Lamp tally={sseOk ? "ready" : "needs"} /> {sseOk ? "Feed live" : "Polling"}
        </span>
        <span className="flex items-center gap-1.5 font-display text-[13px] font-bold tracking-[0.08em] text-ink-2 uppercase" title="Evidence graph backend">
          <Lamp tally={graph === "turingdb" ? "ready" : graph ? "idle" : "needs"} /> Graph {graph ?? "?"}
        </span>
        <a href="http://localhost:8080" target="_blank" rel="noreferrer" className="flex items-center gap-1 font-display text-[13px] font-bold tracking-[0.08em] text-ink-2 uppercase hover:text-ink">
          TuringDB <ExternalLink size={13} />
        </a>
        <a href="/broadcast" target="_blank" className="flex items-center gap-1 font-display text-[13px] font-bold tracking-[0.08em] text-ink-2 uppercase hover:text-ink">
          <Radio size={14} /> Broadcast
        </a>
      </div>

      {/* BREAKING bus */}
      <div className="flex items-center gap-3 border-l border-rule px-3">
        {bn && (
          <div className="flex items-baseline gap-1.5" title="Production clock against the 2 minute budget">
            <span className={`font-mono text-[20px] font-semibold tabular-nums ${over ? "text-onair-hi" : "text-ink"}`}>{mmss(bnElapsed)}</span>
            <span className="font-mono text-[13px] text-ink-3">/ 2:00</span>
          </div>
        )}
        {armed && !running && (
          <div className="flex items-center gap-2" onKeyDown={(e) => e.key === "Escape" && setArmed(false)}>
            <input
              aria-label="Guest name"
              autoFocus
              value={who.name}
              onChange={(e) => (setWho({ ...who, name: e.target.value }), keepArmed())}
              onKeyDown={(e) => e.key === "Enter" && pressBreaking()}
              placeholder="Guest name"
              className="h-9 w-36 rounded-[3px] border border-rule bg-glass px-2.5 text-[14px] text-ink outline-none placeholder:text-ink-3 focus:border-ink-2"
            />
            <input
              aria-label="Guest phone"
              type="tel"
              value={who.phone}
              onChange={(e) => (setWho({ ...who, phone: e.target.value }), keepArmed())}
              onKeyDown={(e) => e.key === "Enter" && pressBreaking()}
              placeholder="Phone, optional"
              className="h-9 w-36 rounded-[3px] border border-rule bg-glass px-2.5 font-mono text-[14px] text-ink outline-none placeholder:text-ink-3 focus:border-ink-2"
            />
          </div>
        )}
        <button
          onClick={pressBreaking}
          disabled={running}
          className={`key h-10 px-4 text-[16px] ${armed ? "key-red armed" : "key-red-outline"}`}
        >
          <Siren size={18} />
          {running ? "Breaking live" : armed ? "Confirm breaking" : "Breaking news"}
        </button>
      </div>
    </header>
  );
}

export function BreakingStrip({ bn, onDismiss }: { bn: BreakingRun; onDismiss: () => void }) {
  return (
    <div className="flex h-10 shrink-0 items-center gap-3 border-b border-rule bg-console px-4">
      <span className="font-display text-[13px] font-bold tracking-[0.1em] text-ink-2 uppercase">Breaking run</span>
      <div className="flex min-w-0 flex-1 items-center gap-1.5 overflow-x-auto scroll-thin">
        {bn.steps.map((s, i) => (
          <span
            key={i}
            className={`flex shrink-0 items-center gap-1.5 rounded-[2px] border px-2 py-0.5 font-display text-[13px] font-bold tracking-[0.06em] uppercase ${
              s.ok === false ? "border-onair-hi text-onair-hi" : "border-preview/60 text-ink"
            }`}
            title={s.note}
          >
            <Lamp tally={s.ok === false ? "onair" : "ready"} className="size-2" />
            {s.step}
            {s.ms != null && <span className="font-mono text-[12px] font-normal text-ink-2">{(s.ms / 1000).toFixed(1)}s</span>}
          </span>
        ))}
        {!bn.steps.length && <span className="text-[14px] text-ink-2">Calling the source, waiting for the first step.</span>}
      </div>
      <span className="font-display text-[13px] font-bold tracking-[0.08em] text-ink-3 uppercase">{bn.done ? "Finished" : "Running"}</span>
      <button onClick={onDismiss} className="font-display text-[13px] font-bold tracking-[0.08em] text-ink-2 uppercase underline hover:text-ink">
        Dismiss
      </button>
    </div>
  );
}
