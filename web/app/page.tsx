"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Toaster, toast } from "sonner";
import * as api from "@/lib/api";
import type { HNNEvent, PublicConfig, Story } from "@/lib/types";
import { parseTs, slugMap, useOrigin } from "@/components/control/gallery";
import { BreakingStrip, StatusBar, type BreakingRun } from "@/components/control/StatusBar";
import { Desk } from "@/components/control/Desk";
import { Program } from "@/components/control/Program";
import { MonitorWall } from "@/components/control/MonitorWall";
import { GalleryLog } from "@/components/control/GalleryLog";

const BOARD_EVENTS = /^(story\.|editor\.|interview\.|production\.|claim\.|evidence\.|breaking\.|tip\.|reporter\.)/;

const byCreated = (a: Story, b: Story) => (parseTs(a.created_at) || 0) - (parseTs(b.created_at) || 0);

function defaultPreview(stories: Story[]): string | null {
  const of = (st: string) => stories.filter((s) => s.state === st).sort(byCreated);
  const ready = of("AWAITING_APPROVAL");
  if (ready.length) return ready[0].id;
  const needs = of("NEEDS_HUMAN");
  if (needs.length) return needs[0].id;
  const drafted = of("DRAFTED");
  if (drafted.length) return drafted[drafted.length - 1].id;
  const inv = of("INVESTIGATING");
  if (inv.length) return inv[inv.length - 1].id;
  const disc = of("DISCOVERED");
  return disc.length ? disc[disc.length - 1].id : null;
}

export default function MissionControl() {
  const [stories, setStories] = useState<Story[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [events, setEvents] = useState<HNNEvent[]>([]);
  const [cfg, setCfg] = useState<PublicConfig>({});
  const [objective, setObjective] = useState("");
  const [objDirty, setObjDirty] = useState(false);
  const [pinned, setPinned] = useState<string | null>(null);
  const [sseOk, setSseOk] = useState(false);
  const [now, setNow] = useState(0);
  const [bn, setBn] = useState<BreakingRun | null>(null);
  const [tick, setTick] = useState(0);
  const [takenId, setTakenId] = useState<string | null>(null);
  const [wipeKey, setWipeKey] = useState(0);
  const origin = useOrigin();

  const bnRef = useRef(bn);
  const previewRef = useRef<string | null>(null);
  const lastId = useRef(0);
  const refreshTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const statesSeen = useRef<Record<string, string>>({});
  useEffect(() => {
    bnRef.current = bn;
  }, [bn]);

  const loadStories = useCallback(async () => {
    try {
      const list = await api.getStories();
      setStories(list);
      setLoaded(true);
      // finish the breaking timer when its story goes on air
      const b = bnRef.current;
      if (b && !b.done && b.storyId && list.find((x) => x.id === b.storyId)?.state === "ON_AIR") {
        setBn({ ...b, done: true, total: Date.now() - b.start });
      }
    } catch {
      /* keep old */
    }
  }, []);
  const scheduleRefresh = useCallback(() => {
    if (refreshTimer.current) return;
    refreshTimer.current = setTimeout(() => {
      refreshTimer.current = null;
      loadStories();
    }, 250);
  }, [loadStories]);

  const onEvent = useCallback(
    (e: HNNEvent) => {
      if (e.id != null && e.id <= lastId.current && e.id !== 0) return;
      if (e.id) lastId.current = Math.max(lastId.current, e.id);
      setEvents((prev) => [e, ...prev].slice(0, 300));
      if (BOARD_EVENTS.test(e.type)) scheduleRefresh();
      if (e.story_id && e.story_id === previewRef.current && e.type !== "latency") setTick((t) => t + 1);
      if (e.type === "breaking.step" && bnRef.current && !bnRef.current.done) {
        const d = (e.data || {}) as Record<string, unknown>;
        const name = String(d.step ?? d.name ?? e.summary);
        let ms: number | undefined;
        if (typeof d.ms === "number") ms = d.ms;
        else if (typeof d.end_ms === "number" && typeof d.start_ms === "number") ms = d.end_ms - d.start_ms;
        else if (typeof d.latency_ms === "number") ms = d.latency_ms;
        const total = typeof d.total_ms === "number" ? d.total_ms : undefined;
        const fin = total != null || d.final === true || /^(done|complete|on_air)$/i.test(name) || d.status === "done";
        setBn((b) =>
          b
            ? {
                ...b,
                steps: [...b.steps, { step: name, ms, ok: d.ok === undefined ? true : Boolean(d.ok), note: typeof d.note === "string" ? d.note : undefined }],
                done: fin ? true : b.done,
                total: fin ? (total ?? Date.now() - b.start) : b.total,
              }
            : b,
        );
      }
    },
    [scheduleRefresh],
  );
  const onEventRef = useRef(onEvent);
  useEffect(() => {
    onEventRef.current = onEvent;
  }, [onEvent]);

  // init + polling fallback for stories
  useEffect(() => {
    const t0 = setTimeout(loadStories, 0);
    api.getConfig().then(setCfg).catch(() => toast.error("Could not reach the newsroom backend on port 8000. Is uvicorn running?"));
    api
      .getRecentEvents(60)
      .then((evs) => {
        const sorted = [...evs].sort((a, b) => b.id - a.id);
        lastId.current = Math.max(0, ...sorted.map((x) => x.id));
        setEvents(sorted);
      })
      .catch(() => {});
    const t1 = setInterval(loadStories, 5000);
    const t2 = setInterval(() => setNow(Date.now()), 100);
    return () => {
      clearTimeout(t0);
      clearInterval(t1);
      clearInterval(t2);
    };
  }, [loadStories]);

  // SSE direct to the backend, polling fallback
  useEffect(() => {
    let es: EventSource | null = null;
    let poll: ReturnType<typeof setInterval> | null = null;
    function startPoll() {
      if (poll) return;
      poll = setInterval(async () => {
        try {
          const evs = await api.getRecentEvents(50);
          [...evs].sort((a, b) => a.id - b.id).forEach((e) => onEventRef.current(e));
        } catch {}
      }, 2000);
    }
    // ?nosse=1 forces polling (headless capture cannot settle with an open stream)
    if (new URLSearchParams(window.location.search).has("nosse")) {
      startPoll();
      return () => {
        if (poll) clearInterval(poll);
      };
    }
    try {
      es = new EventSource(`${api.API_URL}/api/events`);
      es.onopen = () => {
        setSseOk(true);
        if (poll) {
          clearInterval(poll);
          poll = null;
        }
      };
      es.onmessage = (m) => {
        try {
          onEventRef.current(JSON.parse(m.data));
        } catch {}
      };
      es.onerror = () => {
        setSseOk(false);
        startPoll();
      };
    } catch {
      startPoll();
    }
    return () => {
      es?.close();
      if (poll) clearInterval(poll);
    };
  }, []);

  // toasts for stories reaching a human decision point
  useEffect(() => {
    for (const s of stories) {
      const prev = statesSeen.current[s.id];
      if (prev && prev !== s.state && s.state === "NEEDS_HUMAN") toast.warning(`Needs a human: ${s.headline}`);
      if (prev && prev !== s.state && s.state === "AWAITING_APPROVAL") toast.info(`Ready for take: ${s.headline}`);
      statesSeen.current[s.id] = s.state;
    }
  }, [stories]);

  const slugs = useMemo(() => slugMap(stories), [stories]);
  const previewId = pinned && stories.some((s) => s.id === pinned) ? pinned : defaultPreview(stories);
  useEffect(() => {
    previewRef.current = previewId;
  }, [previewId]);
  const previewStory = stories.find((s) => s.id === previewId) ?? null;

  const programStory = useMemo(() => {
    const cands = stories.filter(
      (s) => s.state === "ON_AIR" || (s.id === takenId && ["APPROVED", "PRODUCING"].includes(s.state)),
    );
    cands.sort((a, b) => (parseTs(b.updated_at) || 0) - (parseTs(a.updated_at) || 0));
    return cands[0] ?? null;
  }, [stories, takenId]);

  async function run(fn: () => Promise<unknown>, ok: string, what: string) {
    try {
      await fn();
      toast.success(ok);
      scheduleRefresh();
    } catch (e) {
      toast.error(`${what} failed: ${(e as Error).message}`);
    }
  }

  async function startBreaking(who: { name?: string; phone?: string } = {}) {
    setBn({ start: Date.now(), steps: [], done: false });
    try {
      const r = await api.startBreaking(who);
      setBn((b) => (b ? { ...b, storyId: r.story_id } : b));
      toast.success("Breaking news run started");
      scheduleRefresh();
    } catch (e) {
      toast.error(`Breaking news failed to start: ${(e as Error).message}`);
      setBn(null);
    }
  }

  function onTaken(id: string) {
    setTakenId(id);
    setWipeKey((k) => k + 1);
    // let the wipe play, then hand preview back to the next ready story
    setTimeout(() => setPinned((p) => (p === id ? null : p)), 900);
  }

  const shownObjective = objDirty ? objective : cfg.mission_objective ?? "";
  const tipUrl = origin && origin !== "http://localhost:3000" ? `${origin}/tip` : cfg.tip_url || (origin ? `${origin}/tip` : "");
  const bnElapsed = bn ? (bn.done ? (bn.total ?? now - bn.start) : Math.max(0, now - bn.start)) : 0;

  return (
    <div className="flex h-dvh flex-col overflow-hidden bg-console text-ink max-lg:h-auto max-lg:min-h-dvh max-lg:overflow-visible">
      <Toaster
        position="top-center"
        offset={68}
        toastOptions={{
          unstyled: true,
          classNames: {
            toast:
              "flex w-[420px] items-start gap-2.5 rounded-[3px] border border-rule bg-panel px-4 py-3 text-[15px] text-ink shadow-[0_8px_24px_rgba(0,0,0,0.55)]",
            title: "leading-snug",
            icon: "mt-0.5",
            error: "border-onair-hi",
            warning: "border-working",
            success: "border-preview",
          },
        }}
      />
      <StatusBar
        objective={shownObjective}
        objDirty={objDirty}
        onObjective={(v) => {
          setObjective(v);
          setObjDirty(true);
        }}
        onSetMission={() =>
          run(
            async () => {
              await api.setMission(shownObjective);
              setObjDirty(false);
              setCfg((c) => ({ ...c, mission_objective: shownObjective }));
            },
            "Objective set, Reporter running",
            "Setting the objective",
          )
        }
        onRunReporter={() => run(() => api.runReporter(), "Reporter running over all tips", "Reporter run")}
        sseOk={sseOk}
        graph={cfg.graph_backend}
        bn={bn}
        bnElapsed={bnElapsed}
        onBreaking={startBreaking}
      />
      {bn && <BreakingStrip bn={bn} onDismiss={() => setBn(null)} />}

      <main className="grid min-h-0 flex-1 grid-rows-[minmax(0,55fr)_minmax(0,45fr)] gap-2 p-2 max-lg:grid-rows-none">
        <div className="grid min-h-0 grid-cols-[minmax(0,42fr)_minmax(0,12fr)_minmax(0,46fr)] gap-2 max-lg:grid-cols-1">
          <Desk
            key={previewId ?? "none"}
            story={previewStory}
            slug={previewId ? slugs[previewId] : undefined}
            refreshKey={tick}
            onChanged={loadStories}
            onTaken={onTaken}
          />
          <Program story={programStory} slug={programStory ? slugs[programStory.id] : undefined} wipeKey={wipeKey} />
        </div>
        <div className="grid min-h-0 grid-cols-[minmax(0,74fr)_minmax(0,26fr)] gap-2 max-lg:grid-cols-1">
          <MonitorWall
            stories={stories}
            slugs={slugs}
            loaded={loaded}
            previewId={previewId}
            programId={programStory?.id ?? null}
            onSelect={setPinned}
          />
          <GalleryLog events={events} slugs={slugs} sseOk={sseOk} tipUrl={tipUrl} onSelect={setPinned} />
        </div>
      </main>
    </div>
  );
}
