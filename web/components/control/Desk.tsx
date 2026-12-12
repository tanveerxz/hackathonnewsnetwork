"use client";

import { useEffect, useRef, useState } from "react";
import { QRCodeSVG } from "qrcode.react";
import { toast } from "sonner";
import { Check, ExternalLink, FileText, Gavel, Mic, Pencil, Send, Skull, X } from "lucide-react";
import * as api from "@/lib/api";
import type { Claim, Interview, Source, Story, StoryDetail as SD } from "@/lib/types";
import { Procedure } from "./Procedure";
import { Lamp, MonitorLabel, TALLY, fmtSecs, mediaUrl, stateLabel, useOrigin } from "./gallery";

type Tab = "evidence" | "script" | "interview";
type Mode = null | "edit" | "kill";

const EDITABLE = (s?: string) => !!s && !["APPROVED", "PRODUCING", "ON_AIR", "KILLED"].includes(s);

function newestInterview(d: SD | null): Interview | undefined {
  const ivs = d?.interviews ?? [];
  if (!ivs.length) return undefined;
  return [...ivs].sort((a, b) => (b.created_at || "").localeCompare(a.created_at || ""))[0];
}

function turnIndex(iv: Interview | undefined, ts: number): number {
  let best = -1;
  (iv?.transcript || []).forEach((t, i) => {
    if (t.t_start != null && t.t_start <= ts + 0.5) best = i;
  });
  return best;
}

function interviewLink(iv: Interview, origin: string) {
  const path = iv.path || `/interview/${iv.id}`;
  if (iv.url && !iv.url.includes("localhost")) return iv.url;
  return `${origin}${path}`;
}

/* ---------------- evidence ---------------- */

function SourceChip({
  s,
  rel,
  onJump,
  open,
  onToggle,
}: {
  s: Source;
  rel: string;
  onJump: (ivId: string, ts: number) => void;
  open: boolean;
  onToggle: () => void;
}) {
  const ts = s.timestamp != null && s.timestamp !== "" ? parseFloat(s.timestamp) : NaN;
  const contra = rel === "CONTRADICTS";
  const base = `inline-flex items-center gap-1.5 rounded-[2px] border bg-black px-2 py-0.5 text-[13px] ${
    contra ? "border-onair-hi/70" : "border-preview/50"
  } hover:border-ink-2`;
  const relEl = (
    <span className={`flex items-center gap-0.5 font-display font-bold tracking-[0.06em] uppercase ${contra ? "text-onair-hi" : "text-preview"}`}>
      {contra ? <X size={13} /> : <Check size={13} />}
      {contra ? "Contradicts" : "Supports"}
    </span>
  );
  if (s.kind === "web") {
    let host = s.ref;
    try {
      host = new URL(s.ref).hostname;
    } catch {}
    return (
      <a className={base} href={s.ref} target="_blank" rel="noreferrer" title={s.ref}>
        {relEl}
        <span className="font-display font-semibold tracking-wide text-ink uppercase">Web</span>
        <span className="max-w-[22ch] truncate text-ink-2">{host}</span>
        <ExternalLink size={12} className="text-ink-2" />
      </a>
    );
  }
  if (s.kind === "interview") {
    return (
      <button className={base} onClick={() => onJump(s.ref, ts)} title="Jump to this moment in the transcript">
        {relEl}
        <Mic size={13} className="text-ink-2" />
        <span className="font-display font-semibold tracking-wide text-ink uppercase">Interview</span>
        {!isNaN(ts) && <span className="font-mono text-[12px] text-ink">{fmtSecs(ts)}</span>}
      </button>
    );
  }
  return (
    <button className={base} onClick={onToggle} aria-expanded={open}>
      {relEl}
      <FileText size={13} className="text-ink-2" />
      <span className="font-display font-semibold tracking-wide text-ink uppercase">Tip</span>
      <span className="font-mono text-[12px] text-ink-2">{s.ref}</span>
    </button>
  );
}

function ClaimRow({ c, d, onJump }: { c: Claim; d: SD; onJump: (ivId: string, ts: number) => void }) {
  const [openTip, setOpenTip] = useState<string | null>(null);
  const links = d.evidence.filter((e) => e.claim_id === c.id);
  const statusCls = { supported: "claim-supported", contradicted: "claim-contradicted", unverified: "claim-unverified" }[c.status];
  const statusWord = { supported: "Supported", contradicted: "Contradicted", unverified: "Unverified, TK" }[c.status];
  return (
    <li className="border-b border-rule/60 py-3 last:border-b-0">
      <div className="flex items-start gap-2.5">
        <span
          className={`mt-0.5 shrink-0 rounded-[2px] px-1.5 py-px font-display text-[12px] font-black tracking-[0.1em] uppercase ${
            c.kind === "fact" ? "bg-ink text-console" : "border border-ink-2 text-ink-2"
          }`}
        >
          {c.kind === "fact" ? "Fact" : "Opinion"}
        </span>
        <div className="min-w-0 flex-1">
          <p className="text-[16px] leading-snug text-ink">
            <span className={statusCls}>{c.text}</span>
          </p>
          <p className="mt-1 flex flex-wrap items-center gap-x-2 text-[13px] text-ink-2">
            <span className="font-display font-bold tracking-[0.06em] text-ink uppercase">{statusWord}</span>
            {c.speaker && <span>said by {c.speaker}</span>}
          </p>
          {links.length > 0 && (
            <div className="mt-2 flex flex-col gap-1.5">
              {links.map((l) => {
                const s = d.sources.find((x) => x.id === l.source_id);
                if (!s) return null;
                const key = l.source_id + l.relation;
                return (
                  <div key={key}>
                    <SourceChip s={s} rel={l.relation} onJump={onJump} open={openTip === key} onToggle={() => setOpenTip(openTip === key ? null : key)} />
                    {s.excerpt && (s.kind !== "tip" || openTip === key) && (
                      <p className="mt-1 pl-1 text-[15px] leading-snug text-ink-2 italic">&ldquo;{s.excerpt}&rdquo;</p>
                    )}
                    {s.kind === "tip" && openTip === key && !s.excerpt && <p className="mt-1 pl-1 text-[15px] text-ink-2">Tip text unavailable. Ref {s.ref}</p>}
                  </div>
                );
              })}
            </div>
          )}
          {!links.length && <p className="mt-1 text-[13px] text-ink-3">No source linked yet.</p>}
        </div>
      </div>
    </li>
  );
}

/* ---------------- interview ---------------- */

function InterviewPane({ d, focus, pending }: { d: SD; focus: { iv: string; turn: number; n: number } | null; pending: Interview | null }) {
  const origin = useOrigin();
  const newest = newestInterview(d);
  const iv = (focus && d.interviews.find((i) => i.id === focus.iv)) || newest;
  const ref = useRef<HTMLOListElement>(null);
  const audio = useRef<HTMLAudioElement>(null);
  const hl = focus && iv && focus.iv === iv.id ? focus.turn : -1;

  useEffect(() => {
    if (!focus || !iv) return;
    ref.current?.querySelector("[data-hl='1']")?.scrollIntoView({ block: "center", behavior: "smooth" });
    const t = iv.transcript?.[focus.turn]?.t_start;
    if (audio.current && t != null) {
      audio.current.currentTime = t;
      audio.current.play().catch(() => {});
    }
  }, [focus, iv]);

  const qrIv = pending ?? (newest && newest.channel === "browser" && !["completed", "failed"].includes(newest.status) ? newest : null);
  const assetAudio = d.assets.find((a) => a.kind === "interview_audio")?.url;
  const src = iv ? mediaUrl(iv.audio_path) || (iv.id === newest?.id ? assetAudio : null) : null;

  return (
    <div className="flex flex-col gap-3">
      {qrIv && (
        <div className="flex items-center gap-4 rounded-[3px] border border-working/60 bg-console p-3">
          <span className="rounded-[2px] bg-white p-1.5">
            <QRCodeSVG value={interviewLink(qrIv, origin)} size={104} fgColor="#07142e" />
          </span>
          <div className="min-w-0">
            <p className="flex items-center gap-2 font-display text-[16px] font-bold tracking-[0.06em] text-ink uppercase">
              <Lamp tally="working" /> Interview waiting: scan to answer
            </p>
            <p className="mt-1 text-[15px] text-ink-2">
              {qrIv.channel} interview, {qrIv.status}. The guest scans this and the AI reporter asks the questions.
            </p>
            <a className="mt-1 block truncate font-mono text-[12px] text-ink underline" href={interviewLink(qrIv, origin)} target="_blank" rel="noreferrer">
              {interviewLink(qrIv, origin)}
            </a>
          </div>
        </div>
      )}
      {!iv && !qrIv && <p className="text-[15px] text-ink-2">No interview on record. Request interview sends the AI reporter to the source.</p>}
      {iv && (
        <>
          <div className="flex items-center gap-2 text-[13px] text-ink-2">
            <span className="font-mono text-ink">{iv.id}</span>
            <span className="font-display font-bold tracking-[0.06em] uppercase">
              {iv.channel}, {iv.status}
            </span>
          </div>
          {src ? <audio ref={audio} controls src={src} className="h-9 w-full" /> : <p className="text-[13px] text-ink-3">No audio recorded for this interview.</p>}
          <ol ref={ref} className="flex flex-col gap-1">
            {(iv.transcript || []).map((t, i) => (
              <li
                key={i}
                data-hl={i === hl ? "1" : "0"}
                onClick={() => {
                  if (audio.current && t.t_start != null) {
                    audio.current.currentTime = t.t_start;
                    audio.current.play().catch(() => {});
                  }
                }}
                className={`grid cursor-pointer grid-cols-[64px_1fr] gap-2 rounded-[2px] px-2 py-1.5 ${i === hl ? "bg-panel outline outline-1 outline-ink-2" : "hover:bg-panel/50"}`}
              >
                <span className="flex flex-col">
                  <span className={`font-display text-[13px] font-bold tracking-[0.08em] uppercase ${t.speaker === "agent" ? "text-ink-2" : "text-ink"}`}>
                    {t.speaker === "agent" ? "HNN" : "Guest"}
                  </span>
                  {t.t_start != null && <span className="font-mono text-[12px] text-ink-3">{fmtSecs(t.t_start)}</span>}
                </span>
                <span className={`text-[15px] leading-snug ${t.speaker === "agent" ? "text-ink-2" : "text-ink"}`}>{t.text}</span>
              </li>
            ))}
            {!(iv.transcript || []).length && <li className="text-[15px] text-ink-2">No transcript yet. Turns appear here as the guest answers.</li>}
          </ol>
        </>
      )}
    </div>
  );
}

/* ---------------- desk ---------------- */

export function Desk({
  story,
  slug,
  refreshKey,
  onChanged,
  onTaken,
}: {
  story: Story | null;
  slug?: string;
  refreshKey: number;
  onChanged: () => void;
  onTaken: (id: string) => void;
}) {
  const id = story?.id ?? null;
  const [d, setD] = useState<SD | null>(null);
  const [err, setErr] = useState("");
  const [tab, setTab] = useState<Tab | null>(null);
  const [mode, setMode] = useState<Mode>(null);
  const [headline, setHeadline] = useState("");
  const [script, setScript] = useState("");
  const [reason, setReason] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [armed, setArmed] = useState(false);
  const [wiping, setWiping] = useState(false);
  const [focus, setFocus] = useState<{ iv: string; turn: number; n: number } | null>(null);
  const [pending, setPending] = useState<Interview | null>(null);
  const disarm = useRef<ReturnType<typeof setTimeout> | null>(null);

  async function load() {
    if (!id) return;
    try {
      const x = await api.getStory(id);
      setD(x);
      setErr("");
    } catch (e) {
      setErr((e as Error).message);
    }
  }
  useEffect(() => {
    if (!id) return;
    let alive = true;
    const run = () =>
      api
        .getStory(id)
        .then((x) => alive && (setD(x), setErr("")))
        .catch((e) => alive && setErr((e as Error).message));
    run();
    const t = setInterval(run, 4000);
    return () => {
      alive = false;
      clearInterval(t);
    };
  }, [id, refreshKey]);
  useEffect(() => () => {
    if (disarm.current) clearTimeout(disarm.current);
  }, []);

  const state = d?.state ?? story?.state;
  const ready = state === "AWAITING_APPROVAL";
  const effTab: Tab = tab ?? (d?.claims.length ? "evidence" : "script");

  async function act(fn: () => Promise<unknown>, ok: string, what: string) {
    setBusy(true);
    try {
      await fn();
      toast.success(ok);
      setMode(null);
      setReason("");
      setNote("");
      await load();
      onChanged();
    } catch (e) {
      toast.error(`${what} failed for ${slug ?? id}: ${(e as Error).message}`);
    } finally {
      setBusy(false);
    }
  }

  async function pressTake() {
    if (!id || !ready || busy) return;
    if (!armed) {
      setArmed(true);
      disarm.current = setTimeout(() => setArmed(false), 5000);
      return;
    }
    if (disarm.current) clearTimeout(disarm.current);
    setArmed(false);
    setBusy(true);
    try {
      await api.approve(id);
      setWiping(true);
      toast.success(`${slug} taken to air. Production started.`);
      onTaken(id);
      onChanged();
    } catch (e) {
      toast.error(`Take failed for ${slug}: ${(e as Error).message}`);
    } finally {
      setBusy(false);
    }
  }

  async function reqInterview() {
    if (!id) return;
    setBusy(true);
    try {
      const iv = await api.requestInterview(id);
      toast.success(`Interview requested for ${slug} (${iv.channel})`);
      setPending(iv);
      setTab("interview");
      load();
    } catch (e) {
      toast.error(`Interview request failed for ${slug}: ${(e as Error).message}`);
    } finally {
      setBusy(false);
    }
  }

  function jump(ivId: string, ts: number) {
    const iv = d?.interviews.find((i) => i.id === ivId);
    setFocus({ iv: ivId, turn: iv && !isNaN(ts) ? turnIndex(iv, ts) : -1, n: Date.now() });
    setTab("interview");
  }

  const notes = d?.editor_notes;
  const noteList: string[] = Array.isArray(notes)
    ? notes.map((n) => (typeof n === "string" ? n : JSON.stringify(n)))
    : notes
      ? [typeof notes === "string" ? notes : JSON.stringify(notes)]
      : [];
  const target = [story?.target_name, story?.target_team].filter(Boolean).join(", ");

  /* ---------- PREVIEW ---------- */
  const preview = (
    <section
      className={`flex min-h-0 min-w-0 flex-col rounded-[3px] border-2 bg-desk transition-colors ${ready ? "border-preview" : "border-preview/35"}`}
      aria-label="Preview monitor"
    >
      <MonitorLabel className="border-b border-rule text-ink">
        <Lamp tally={ready ? "ready" : "idle"} />
        Preview
        {story && (
          <div role="tablist" className="ml-auto flex h-full items-stretch">
            {(["evidence", "script", "interview"] as Tab[]).map((t) => (
              <button
                key={t}
                role="tab"
                aria-selected={effTab === t}
                onClick={() => setTab(t)}
                className={`flex items-center gap-1.5 border-b-2 px-3 text-[13px] tracking-[0.08em] uppercase ${
                  effTab === t ? "border-ink text-ink" : "border-transparent text-ink-3 hover:text-ink-2"
                }`}
              >
                {t}
                {t === "evidence" && d && <span className="font-mono text-[12px] font-normal">{d.claims.length}</span>}
                {t === "interview" && d && d.interviews.length > 0 && <span className="font-mono text-[12px] font-normal">{d.interviews.length}</span>}
              </button>
            ))}
          </div>
        )}
      </MonitorLabel>

      {!story && (
        <div className="glass m-3 flex flex-1 flex-col items-center justify-center gap-2 rounded-[2px] p-6 text-center">
          <span className="font-display text-[26px] font-black tracking-[0.1em] text-ink-3 uppercase">Preview empty</span>
          <span className="max-w-[42ch] text-[15px] text-ink-2">Click any monitor on the wall to load it here. Ready stories load first.</span>
        </div>
      )}

      {story && (
        <div className={`glass m-2 flex min-h-0 flex-1 flex-col overflow-hidden rounded-[2px] ${wiping ? "wipe-out" : ""}`}>
          {/* meta line */}
          <div className="flex shrink-0 flex-wrap items-center gap-x-3 gap-y-1 px-4 pt-3 text-[13px] text-ink-2">
            <span className="font-mono text-[14px] font-semibold text-ink">{slug}</span>
            <span className={`flex items-center gap-1.5 rounded-[2px] bg-black px-1.5 py-px font-display font-bold tracking-[0.08em] text-ink uppercase ${state === "NEEDS_HUMAN" ? "umd-flash" : ""}`}>
              {state && <Lamp tally={TALLY[state]} className="size-2" />}
              {stateLabel(state)}
            </span>
            {target && <span>{target}</span>}
            <span className="font-display font-semibold tracking-[0.06em] uppercase">follow-ups {d?.reinvestigations ?? story.reinvestigations ?? 0} of 2</span>
            {Boolean(story.satire) && <span className="rounded-[2px] bg-white px-1.5 font-display font-black tracking-[0.1em] text-console uppercase">Satire</span>}
            {d?.script_version ? (
              <span className="ml-auto font-mono text-[12px]">
                v{d.script_version}
                {d.approved_version ? ` approved v${d.approved_version}` : ""}
              </span>
            ) : null}
          </div>

          {id && <Procedure id={id} refreshKey={refreshKey} />}

          {/* lower third / edit */}
          {mode === "edit" ? (
            <div className="shrink-0 px-4 pt-2">
              <p className="mb-2 flex items-center gap-2 rounded-[2px] border border-working/70 bg-console px-2.5 py-1.5 text-[14px] text-working">
                <Lamp tally="needs" className="size-2" /> Saving sends this story back to the Editor and clears any approval.
              </p>
              <input
                aria-label="Headline"
                value={headline}
                onChange={(e) => setHeadline(e.target.value)}
                className="w-full rounded-[2px] bg-white px-3 py-2 font-display text-[26px] leading-tight font-bold text-console uppercase outline-none focus-visible:outline-2 focus-visible:outline-working"
              />
            </div>
          ) : (
            <div className="shrink-0 px-4 pt-2">
              <h2 className="bg-white px-3 py-2 font-display text-[clamp(24px,2.1vw,32px)] leading-[1.04] font-bold text-balance text-console uppercase">
                {d?.headline ?? story.headline}
              </h2>
              {d?.angle && <p className="truncate bg-bezel px-3 py-1 text-[15px] text-ink" title={d.angle}>{d.angle}</p>}
            </div>
          )}

          {state === "NEEDS_HUMAN" && mode !== "edit" && (
            <div className="mx-4 mt-2 shrink-0 rounded-[2px] border border-working/70 bg-console px-3 py-2">
              <p className="text-[15px] text-ink">
                <span className="mr-1.5 font-display font-bold tracking-[0.06em] text-working uppercase">The Editor needs you.</span>
                {d?.human_reason || "The Editor could not settle this story after two follow-ups."}
              </p>
              <input
                value={note}
                onChange={(e) => setNote(e.target.value)}
                placeholder="Note for the newsroom (optional), then resolve on the control strip"
                className="mt-2 h-9 w-full rounded-[2px] border border-rule bg-glass px-2.5 text-[15px] text-ink outline-none placeholder:text-ink-3 focus:border-ink-2"
              />
            </div>
          )}
          {state === "KILLED" && d?.kill_reason && (
            <p className="mx-4 mt-2 shrink-0 text-[15px] text-ink-2">
              <span className="mr-1.5 font-display font-bold tracking-[0.06em] text-ink uppercase">Killed.</span>
              {d.kill_reason}
            </p>
          )}

          {/* body */}
          <div className="min-h-0 flex-1 overflow-y-auto px-4 pt-2 pb-3 scroll-thin">
            {err && !d && <p className="text-[15px] text-working">Story feed hiccup ({err}). Retrying every 4 seconds.</p>}
            {!d && !err && (
              <div className="flex flex-col gap-2 pt-2">
                <div className="skel h-4 w-11/12 rounded-[2px]" />
                <div className="skel h-4 w-4/5 rounded-[2px]" />
                <div className="skel h-4 w-3/5 rounded-[2px]" />
              </div>
            )}
            {d && mode === "edit" && (
              <textarea
                aria-label="Script"
                value={script}
                onChange={(e) => setScript(e.target.value)}
                className="h-full min-h-40 w-full resize-none rounded-[2px] border border-rule bg-console p-3 text-[16px] leading-relaxed text-ink outline-none focus:border-ink-2"
              />
            )}
            {d && mode !== "edit" && effTab === "evidence" && (
              <ul>
                {d.claims.map((c) => (
                  <ClaimRow key={c.id} c={c} d={d} onJump={jump} />
                ))}
                {!d.claims.length && (
                  <li className="py-2 text-[15px] text-ink-2">No claims extracted yet. The Editor lists every claim with its sources when it reviews the draft.</li>
                )}
              </ul>
            )}
            {d && mode !== "edit" && effTab === "script" && (
              <div className="flex flex-col gap-3">
                <p className="max-w-[70ch] text-[17px] leading-relaxed whitespace-pre-wrap text-ink">{d.script || "No script yet. The Editor writes it once the evidence holds."}</p>
                {d.summary && <p className="max-w-[70ch] text-[15px] text-ink-2">{d.summary}</p>}
                {noteList.length > 0 && (
                  <div>
                    <h3 className="font-display text-[14px] font-bold tracking-[0.08em] text-ink-2 uppercase">Editor notes</h3>
                    <ul className="mt-1 list-disc space-y-1 pl-5 text-[15px] text-ink">
                      {noteList.map((n, i) => (
                        <li key={i}>{n}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            )}
            {d && mode !== "edit" && effTab === "interview" && <InterviewPane d={d} focus={focus} pending={pending} />}
          </div>

          {/* inline action bars */}
          {mode === "edit" && (
            <div className="flex shrink-0 justify-end gap-2 border-t border-rule px-4 py-2">
              <button className="key h-10 px-4 text-[15px]" onClick={() => setMode(null)}>
                Cancel
              </button>
              <button
                disabled={busy || !headline.trim()}
                className="key key-red h-10 px-5 text-[15px]"
                onClick={() => act(() => api.edit(id!, { headline, script }), `${slug} edited, Editor revalidating`, "Edit")}
              >
                Save edit
              </button>
            </div>
          )}
          {mode === "kill" && (
            <form
              className="flex shrink-0 items-center gap-2 border-t border-onair px-4 py-2"
              onSubmit={(e) => {
                e.preventDefault();
                act(() => api.kill(id!, reason || "Killed by editor"), `${slug} killed`, "Kill");
              }}
            >
              <label htmlFor="kill-reason" className="shrink-0 font-display text-[14px] font-bold tracking-[0.08em] text-onair-hi uppercase">
                Kill {slug}
              </label>
              <input
                id="kill-reason"
                autoFocus
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                placeholder="Reason, e.g. unsupported claim"
                className="h-10 min-w-0 flex-1 rounded-[2px] border border-rule bg-console px-3 text-[15px] text-ink outline-none placeholder:text-ink-3 focus:border-ink-2"
              />
              <button type="button" className="key h-10 px-3 text-[15px]" onClick={() => setMode(null)}>
                Cancel
              </button>
              <button type="submit" disabled={busy} className="key key-red h-10 px-4 text-[15px]">
                Confirm kill
              </button>
            </form>
          )}
        </div>
      )}
    </section>
  );

  /* ---------- CONTROL STRIP ---------- */
  const strip = (
    <section className="flex min-h-0 min-w-0 flex-col rounded-[3px] border border-rule bg-panel/40" aria-label="Control strip">
      <MonitorLabel className="justify-center border-b border-rule text-ink-2">Control</MonitorLabel>
      <div className="flex min-h-0 flex-1 flex-col gap-2 overflow-y-auto p-2.5 scroll-thin">
        <button
          onClick={pressTake}
          disabled={!ready || busy}
          className={`key h-[118px] shrink-0 flex-col gap-0.5 ${ready ? "key-red" : ""} ${armed ? "armed bg-onair-hi" : ""}`}
          aria-label={armed ? "Take to air now" : "Arm take"}
        >
          <span className="font-display text-[clamp(30px,2.6vw,44px)] leading-none font-black tracking-[0.06em]">Take</span>
          <span className="text-center text-[12px] leading-tight font-semibold tracking-[0.06em]">
            {!story ? "No story loaded" : !ready ? "Ready stories only" : armed ? "Armed: press again" : "Press to arm"}
          </span>
        </button>
        <button
          disabled={!story || busy || !EDITABLE(state)}
          onClick={() => {
            if (mode === "edit") return setMode(null);
            setHeadline(d?.headline ?? story?.headline ?? "");
            setScript(d?.script || "");
            setMode("edit");
          }}
          className={`key h-11 shrink-0 text-[17px] ${mode === "edit" ? "border-ink" : ""}`}
        >
          <Pencil size={16} /> Edit
        </button>
        <button
          disabled={!story || busy || state === "KILLED"}
          onClick={() => setMode(mode === "kill" ? null : "kill")}
          className={`key key-red-outline h-11 shrink-0 text-[17px] ${mode === "kill" ? "border-onair-hi" : ""}`}
        >
          <Skull size={16} /> Kill
        </button>

        {story && (
          <div className="mt-1 flex flex-col gap-2 border-t border-rule pt-3">
            {state === "NEEDS_HUMAN" && (
              <>
                <span className="flex items-center justify-center gap-1.5 font-display text-[13px] font-bold tracking-[0.1em] text-working uppercase">
                  <Gavel size={14} /> Resolve
                </span>
                <button disabled={busy} className="key h-10 text-[14px]" onClick={() => act(() => api.resolve(id!, "investigate", note), `${slug} sent back to investigate`, "Resolve")}>
                  Investigate
                </button>
                <button disabled={busy} className="key h-10 text-[14px]" onClick={() => act(() => api.resolve(id!, "draft", note), `${slug} drafted on your call`, "Resolve")}>
                  Draft anyway
                </button>
                <button disabled={busy} className="key key-red-outline h-10 text-[14px]" onClick={() => act(() => api.resolve(id!, "kill", note), `${slug} killed`, "Resolve")}>
                  Kill story
                </button>
              </>
            )}
            {state === "DRAFTED" && (
              <button disabled={busy} className="key h-10 text-[14px]" onClick={() => act(() => api.review(id!), `${slug} sent to the Editor`, "Send to editor")}>
                <Send size={14} /> Send to editor
              </button>
            )}
            {state !== "KILLED" && (
              <button disabled={busy} className="key h-10 text-[14px]" onClick={reqInterview}>
                <Mic size={14} /> Request interview
              </button>
            )}
          </div>
        )}
      </div>
    </section>
  );

  return (
    <>
      {preview}
      {strip}
    </>
  );
}
