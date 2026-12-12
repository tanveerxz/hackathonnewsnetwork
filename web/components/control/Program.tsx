"use client";

import { ExternalLink } from "lucide-react";
import type { Story } from "@/lib/types";
import { MonitorLabel, stateLabel } from "./gallery";

export function Program({ story, slug, wipeKey }: { story: Story | null; slug?: string; wipeKey: number }) {
  const seg = story?.segment ?? null;
  const live = Boolean(story);
  const onAir = story?.state === "ON_AIR";
  const satire = Boolean(seg?.satire ?? story?.satire);
  const kicker = seg?.kicker ?? (story?.breaking ? "BREAKING" : "EXCLUSIVE");
  const name = seg?.lower_third?.name || story?.target_name;
  const title = seg?.lower_third?.title || story?.target_team;
  const visual = seg?.visual_urls?.[0];
  const quote = seg?.quote;

  return (
    <section
      className={`flex min-h-0 min-w-0 flex-col rounded-[3px] border-2 bg-desk ${live ? "border-onair" : "border-bezel"}`}
      aria-label="Program monitor"
    >
      <MonitorLabel className="border-b border-rule text-ink">
        Program
        <span
          className={`rounded-[2px] px-2 py-0.5 font-display text-[13px] font-black tracking-[0.12em] ${
            live ? "bg-onair text-white" : "border border-rule text-ink-3"
          }`}
        >
          On air
        </span>
        {slug && <span className="font-mono text-[13px] font-semibold tracking-normal text-ink">{slug}</span>}
        {story && !onAir && <span className="text-[12px] text-working">{stateLabel(story.state)}, segment building</span>}
        <a
          href={story ? `/broadcast?story=${story.id}` : "/broadcast"}
          target="_blank"
          className="ml-auto flex items-center gap-1 text-[13px] text-ink-2 hover:text-ink"
        >
          Open broadcast <ExternalLink size={13} />
        </a>
      </MonitorLabel>

      <div className="flex min-h-0 flex-1 items-center justify-center p-3">
        <div className="relative aspect-video max-h-full w-full max-w-full overflow-hidden rounded-[2px] bg-glass" style={{ containerType: "size" }}>
          {!story && (
            <div className="flex h-full flex-col items-center justify-center gap-2 text-center">
              <span className="font-display text-[28px] font-black tracking-[0.1em] text-ink-3 uppercase">No program</span>
              <span className="max-w-[40ch] text-[15px] text-ink-2">Nothing is on air. Arm and take a ready story from preview.</span>
            </div>
          )}
          {story && (
            <div key={`${story.id}-${wipeKey}`} className={`absolute inset-0 ${wipeKey ? "wipe-in" : ""}`}>
              {visual ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={visual} alt="" className="absolute inset-0 h-full w-full object-cover opacity-70" />
              ) : (
                <div className="absolute inset-0 bg-[radial-gradient(120%_90%_at_75%_20%,#13294f_0%,#07142e_55%,#02060f_100%)]" />
              )}

              {/* station bug */}
              <div className="absolute top-[5%] left-[4%] flex items-stretch">
                <span className="bg-onair px-2 py-0.5 font-display text-[clamp(14px,4.5cqh,26px)] leading-none font-black text-white">HNN</span>
                <span className="flex items-center bg-black/80 px-2 font-display text-[clamp(11px,3cqh,16px)] font-bold tracking-[0.12em] text-white">
                  {onAir ? "LIVE" : "NEXT"}
                </span>
              </div>
              {satire && (
                <div className="absolute top-[5%] right-[4%] bg-white px-2 py-0.5 font-display text-[clamp(12px,3.6cqh,20px)] font-black tracking-[0.12em] text-console">
                  SATIRE
                </div>
              )}

              {quote && !visual && (
                <blockquote className="absolute top-[20%] right-[6%] left-[6%] font-display text-[clamp(18px,8cqh,48px)] leading-[1.05] font-semibold text-white">
                  &ldquo;{quote}&rdquo;
                </blockquote>
              )}

              {/* lower third */}
              <div className="absolute right-[4%] bottom-[15%] left-[4%]">
                <div className="flex items-stretch">
                  <span className="flex shrink-0 items-center bg-onair px-2.5 font-display text-[clamp(12px,3.6cqh,20px)] font-black tracking-[0.1em] text-white">
                    {kicker}
                  </span>
                  <span className="min-w-0 flex-1 bg-white px-3 py-1.5 font-display text-[clamp(16px,6cqh,36px)] leading-[1.02] font-bold text-console uppercase">
                    {seg?.headline || story.headline}
                  </span>
                </div>
                {(name || title) && (
                  <div className="inline-flex items-baseline gap-2 bg-bezel px-3 py-1 text-[clamp(12px,3.4cqh,19px)] text-white">
                    <span className="font-display font-bold tracking-wide uppercase">{name}</span>
                    {title && <span className="text-ink-2">{title}</span>}
                  </div>
                )}
              </div>

              {/* ticker */}
              <div className="absolute right-0 bottom-0 left-0 flex h-[10%] items-center overflow-hidden bg-black/90">
                <span className="flex h-full shrink-0 items-center bg-onair px-2 font-display text-[clamp(11px,3.4cqh,18px)] font-black tracking-[0.1em] text-white">
                  HNN
                </span>
                <span className="truncate px-3 font-display text-[clamp(11px,3.6cqh,19px)] font-semibold tracking-wide text-white uppercase">
                  {(seg?.ticker?.length ? seg.ticker : ["Got a story? Scan the QR code and tip the newsroom"]).join("   /   ")}
                </span>
              </div>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
