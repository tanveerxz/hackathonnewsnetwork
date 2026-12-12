"use client";

import { useState } from "react";
import { ChevronDown, ChevronRight } from "lucide-react";
import type { Story, StoryState } from "@/lib/types";
import { Lamp, MonitorLabel, TALLY, stateLabel, type Tally } from "./gallery";

const BANKS: { key: string; title: string; tally: Tally; states: StoryState[] }[] = [
  { key: "needs", title: "Needs you", tally: "needs", states: ["NEEDS_HUMAN"] },
  { key: "ready", title: "Ready for take", tally: "ready", states: ["AWAITING_APPROVAL"] },
  { key: "working", title: "Agents working", tally: "working", states: ["DISCOVERED", "INVESTIGATING", "DRAFTED"] },
  { key: "air", title: "Production and air", tally: "onair", states: ["APPROVED", "PRODUCING", "ON_AIR"] },
];

function Monitor({
  s,
  slug,
  selected,
  dim,
  onAir,
  onSelect,
}: {
  s: Story;
  slug: string;
  selected: boolean;
  dim: boolean;
  onAir: boolean;
  onSelect: () => void;
}) {
  const tally = TALLY[s.state];
  const needs = s.state === "NEEDS_HUMAN";
  return (
    <button
      onClick={onSelect}
      aria-pressed={selected}
      className={`group flex flex-col rounded-[3px] border-2 text-left transition-[transform,opacity,box-shadow] duration-200 ease-out ${
        selected
          ? "-translate-y-1 border-ink shadow-[0_10px_22px_rgba(0,0,0,0.6)]"
          : `border-bezel hover:-translate-y-0.5 hover:border-rule ${dim ? "opacity-80 hover:opacity-100" : ""}`
      }`}
    >
      <div className="glass flex h-[88px] flex-col justify-between gap-1 px-2.5 py-2">
        <div className="line-clamp-3 font-display text-[16px] leading-[1.12] font-semibold text-ink">{s.headline}</div>
        <div className="flex items-center gap-1.5 truncate text-[12px] text-ink-2">
          {s.target_name && <span className="truncate">{s.target_name}</span>}
          {s.reinvestigations > 0 && <span className="shrink-0 font-display font-semibold tracking-wide uppercase">follow-up {s.reinvestigations} of 2</span>}
          {Boolean(s.satire) && <span className="ml-auto shrink-0 rounded-[2px] border border-ink-2 px-1 font-display font-bold tracking-wide text-ink uppercase">Satire</span>}
          {Boolean(s.breaking) && <span className="ml-auto shrink-0 rounded-[2px] bg-ink px-1 font-display font-bold tracking-wide text-console uppercase">Breaking</span>}
        </div>
      </div>
      <div className={`flex h-6 items-center gap-2 bg-black px-2 ${needs ? "umd-flash" : ""}`}>
        <Lamp tally={tally} className="size-2" />
        <span className="shrink-0 font-mono text-[12px] font-semibold whitespace-nowrap">{slug}</span>
        <span className="ml-auto min-w-0 truncate font-display text-[12px] font-bold tracking-[0.08em] uppercase">
          {selected && <span className="mr-1.5 text-preview">PVW</span>}
          {onAir && <span className="mr-1.5 text-onair-hi">PGM</span>}
          {stateLabel(s.state)}
        </span>
      </div>
    </button>
  );
}

function Skeleton() {
  return (
    <div className="grid grid-cols-[repeat(auto-fill,minmax(184px,1fr))] gap-3 p-3">
      {Array.from({ length: 8 }).map((_, i) => (
        <div key={i} className="rounded-[3px] border-2 border-bezel">
          <div className="glass flex h-[88px] flex-col gap-2 p-2.5">
            <div className="skel h-3.5 w-4/5 rounded-[2px]" />
            <div className="skel h-3.5 w-3/5 rounded-[2px]" />
          </div>
          <div className="h-6 bg-black" />
        </div>
      ))}
    </div>
  );
}

export function MonitorWall({
  stories,
  slugs,
  loaded,
  previewId,
  programId,
  onSelect,
}: {
  stories: Story[];
  slugs: Record<string, string>;
  loaded: boolean;
  previewId: string | null;
  programId: string | null;
  onSelect: (id: string) => void;
}) {
  const [showKilled, setShowKilled] = useState(false);
  const bySlug = (a: Story, b: Story) => (slugs[a.id] || "").localeCompare(slugs[b.id] || "");
  const killed = stories.filter((s) => s.state === "KILLED").sort(bySlug);
  const live = stories.filter((s) => s.state !== "KILLED");

  return (
    <section className="flex min-h-0 flex-col rounded-[3px] border border-rule bg-desk" aria-label="Monitor wall">
      <MonitorLabel className="border-b border-rule text-ink">
        Monitor wall
        <span className="font-mono text-[12px] font-normal tracking-normal text-ink-3">{live.length} sources</span>
        <span className="ml-auto flex items-center gap-4 text-[12px] font-semibold text-ink-2">
          <span className="flex items-center gap-1.5"><Lamp tally="working" className="size-2" /> Agent working</span>
          <span className="flex items-center gap-1.5"><Lamp tally="needs" className="size-2" /> Needs you</span>
          <span className="flex items-center gap-1.5"><Lamp tally="ready" className="size-2" /> Ready</span>
          <span className="flex items-center gap-1.5"><Lamp tally="onair" className="size-2" /> On air</span>
        </span>
      </MonitorLabel>

      <div className="min-h-0 flex-1 overflow-y-auto scroll-thin">
        {!loaded && <Skeleton />}
        {loaded && !stories.length && (
          <div className="flex h-full flex-col items-center justify-center gap-2 p-6 text-center">
            <p className="font-display text-[22px] font-bold tracking-wide text-ink uppercase">No sources on the wall yet</p>
            <p className="max-w-[52ch] text-[15px] text-ink-2">
              Tips from the QR arrive here and the Reporter files them as stories. Press Run reporter to work the tips already in.
            </p>
          </div>
        )}
        {loaded &&
          BANKS.map((b) => {
            const list = live.filter((s) => b.states.includes(s.state)).sort(bySlug);
            if (!list.length) return null;
            return (
              <div key={b.key} className="flex gap-3 border-b border-rule/60 px-3 py-3 last:border-b-0">
                <div className="flex w-[104px] shrink-0 flex-col gap-1 pt-1">
                  <span className="flex items-center gap-1.5 font-display text-[14px] leading-tight font-bold tracking-[0.06em] text-ink uppercase">
                    <Lamp tally={b.tally} className="size-2" />
                    {b.title}
                  </span>
                  <span className="font-mono text-[12px] text-ink-3">{list.length}</span>
                </div>
                <div className="grid min-w-0 flex-1 grid-cols-[repeat(auto-fill,minmax(184px,1fr))] gap-3">
                  {list.map((s) => (
                    <Monitor
                      key={s.id}
                      s={s}
                      slug={slugs[s.id]}
                      selected={s.id === previewId}
                      dim={previewId != null && s.id !== previewId}
                      onAir={s.id === programId}
                      onSelect={() => onSelect(s.id)}
                    />
                  ))}
                </div>
              </div>
            );
          })}
      </div>

      {killed.length > 0 && (
        <div className="shrink-0 border-t border-rule">
          <button
            onClick={() => setShowKilled(!showKilled)}
            className="flex h-8 w-full items-center gap-2 px-3 font-display text-[13px] font-bold tracking-[0.08em] text-ink-3 uppercase hover:text-ink"
          >
            {showKilled ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
            Killed <span className="font-mono font-normal">{killed.length}</span>
            {!showKilled && (
              <span className="flex min-w-0 gap-2 truncate font-mono text-[12px] font-normal tracking-normal">
                {killed.map((s) => slugs[s.id]).join("  ")}
              </span>
            )}
          </button>
          {showKilled && (
            <div className="flex max-h-28 flex-wrap gap-2 overflow-y-auto px-3 pb-2 scroll-thin">
              {killed.map((s) => (
                <button
                  key={s.id}
                  onClick={() => onSelect(s.id)}
                  className={`flex max-w-[280px] items-center gap-2 rounded-[2px] border px-2 py-1 text-left ${s.id === previewId ? "border-ink" : "border-rule"} bg-black`}
                >
                  <Lamp tally="idle" className="size-2" />
                  <span className="font-mono text-[12px] text-ink-2">{slugs[s.id]}</span>
                  <span className="truncate text-[13px] text-ink-2">{s.headline}</span>
                </button>
              ))}
            </div>
          )}
        </div>
      )}
    </section>
  );
}
