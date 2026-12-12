"use client";

import { useSyncExternalStore } from "react";
import type { HNNEvent, Story, StoryState } from "@/lib/types";

export type Tally = "working" | "needs" | "ready" | "onair" | "idle";

export const TALLY: Record<StoryState, Tally> = {
  DISCOVERED: "working",
  INVESTIGATING: "working",
  DRAFTED: "working",
  PRODUCING: "working",
  NEEDS_HUMAN: "needs",
  AWAITING_APPROVAL: "ready",
  ON_AIR: "onair",
  APPROVED: "idle",
  KILLED: "idle",
};

export const stateLabel = (s?: string | null) => (s ? s.replace(/_/g, " ") : "");

/** Parse a backend timestamp. ISO strings with an offset parse as-is; bare ones are UTC. */
export function parseTs(iso?: string | null): number {
  if (!iso) return NaN;
  let t = Date.parse(iso);
  if (isNaN(t) && !/(Z|[+-]\d\d:?\d\d)$/.test(iso)) t = Date.parse(iso + "Z");
  return t;
}

const LONDON = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Europe/London",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hour12: false,
});

export function londonClock(ms: number): string {
  if (isNaN(ms)) return "--:--:--";
  return LONDON.format(new Date(ms));
}

/** Strict HNN-### sequence by created_at order. */
export function slugMap(stories: Story[]): Record<string, string> {
  const sorted = [...stories].sort((a, b) => {
    const d = (parseTs(a.created_at) || 0) - (parseTs(b.created_at) || 0);
    return d !== 0 ? d : a.id.localeCompare(b.id);
  });
  const m: Record<string, string> = {};
  sorted.forEach((s, i) => (m[s.id] = `HNN-${String(i + 1).padStart(3, "0")}`));
  return m;
}

export function mediaUrl(p?: string | null) {
  if (!p) return null;
  if (p.startsWith("http") || p.startsWith("/files/")) return p;
  return "/files/media/" + p.split(/[\\/]/).pop();
}

export function fmtSecs(s: number) {
  const m = Math.floor(s / 60);
  return `${m}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
}

export function fmtMs(ms: number) {
  if (isNaN(ms)) return "";
  return ms >= 1000 ? `${(ms / 1000).toFixed(1)}s` : `${Math.round(ms)}ms`;
}

const noop = () => () => {};
export function useOrigin(): string {
  return useSyncExternalStore(
    noop,
    () => window.location.origin,
    () => "",
  );
}

/* ---------- event log vocabulary ---------- */

const CODES: Record<string, string> = {
  "tip.received": "TIP",
  "story.discovered": "NEW",
  "story.state_changed": "STATE",
  "story.edited": "EDIT",
  "reporter.run": "REPORTER",
  "interview.requested": "IV REQ",
  "interview.started": "IV LIVE",
  "interview.turn": "IV TURN",
  "interview.completed": "IV DONE",
  "interview.failed": "IV FAIL",
  "editor.decision": "EDITOR",
  "claim.added": "CLAIM",
  "evidence.linked": "EVIDENCE",
  "production.started": "PROD",
  "production.asset": "ASSET",
  "production.done": "PROD DONE",
  "breaking.step": "BREAKING",
  latency: "LAT",
  system: "SYS",
};
export const evCode = (t: string) => CODES[t] ?? t.split(".").pop()!.toUpperCase().slice(0, 8);

export function evTally(e: HNNEvent): Tally | "human" | "info" {
  const d = (e.data || {}) as Record<string, unknown>;
  if (d.actor === "human") return "human";
  if (e.type === "story.state_changed") {
    const to = String(d.to ?? "") as StoryState;
    return TALLY[to] ?? "working";
  }
  if (e.type === "production.done" || e.type === "breaking.step") return "onair";
  if (e.type === "tip.received" || e.type === "system") return "info";
  return "working";
}

export function evidenceIds(e: HNNEvent): string[] {
  const d = e.data || {};
  const out: string[] = [];
  for (const k of ["evidence_ids", "claim_ids", "source_ids", "claim_id", "source_id", "claims", "sources"]) {
    const v = (d as Record<string, unknown>)[k];
    if (Array.isArray(v)) out.push(...v.map(String));
    else if (typeof v === "string") out.push(v);
  }
  return [...new Set(out)].slice(0, 5);
}

/* ---------- primitives ---------- */

const LAMP: Record<Tally, string> = {
  working: "bg-working animate-tally",
  needs: "bg-working animate-flash",
  ready: "bg-preview",
  onair: "bg-onair-hi",
  idle: "bg-ink-3/60",
};

export function Lamp({ tally, className = "" }: { tally: Tally; className?: string }) {
  return <span aria-hidden className={`inline-block size-2.5 shrink-0 rounded-full ${LAMP[tally]} ${className}`} />;
}

/** Monitor header label strip. */
export function MonitorLabel({ children, className = "" }: { children: React.ReactNode; className?: string }) {
  return (
    <div className={`flex h-9 shrink-0 items-center gap-2.5 px-3 font-display text-[14px] font-bold tracking-[0.08em] uppercase ${className}`}>
      {children}
    </div>
  );
}
