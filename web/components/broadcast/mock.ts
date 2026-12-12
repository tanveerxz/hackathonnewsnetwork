import type { Segment } from "@/lib/types";

// Placeholder B-roll for ?demo=1: a night skyline plate, no baked-in text.
function svg(c1: string, c2: string, seed: string) {
  let h = 7;
  for (const ch of seed) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  const rnd = () => ((h = (h * 1103515245 + 12345) >>> 0) / 4294967296);
  let blocks = "";
  let lights = "";
  for (let x = 0; x < 1600; ) {
    const bw = 60 + Math.floor(rnd() * 110);
    const bh = 180 + Math.floor(rnd() * 420);
    blocks += `<rect x="${x}" y="${900 - bh}" width="${bw - 6}" height="${bh}" fill="rgba(2,6,15,0.82)"/>`;
    for (let wy = 900 - bh + 20; wy < 880; wy += 26) {
      for (let wx = x + 10; wx < x + bw - 18; wx += 20) {
        if (rnd() > 0.72) lights += `<rect x="${wx}" y="${wy}" width="8" height="12" fill="rgba(255,226,170,${(0.35 + rnd() * 0.5).toFixed(2)})"/>`;
      }
    }
    x += bw;
  }
  const s = `<svg xmlns="http://www.w3.org/2000/svg" width="1600" height="900"><defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${c1}"/><stop offset="1" stop-color="${c2}"/></linearGradient><radialGradient id="m" cx="0.72" cy="0.22" r="0.5"><stop offset="0" stop-color="rgba(255,255,255,0.22)"/><stop offset="1" stop-color="rgba(255,255,255,0)"/></radialGradient></defs><rect width="1600" height="900" fill="url(#g)"/><rect width="1600" height="900" fill="url(#m)"/>${blocks}${lights}</svg>`;
  return "data:image/svg+xml;utf8," + encodeURIComponent(s);
}

export const MOCK_SEGMENTS: Segment[] = [
  {
    story_id: "demo_1",
    headline: "Team Pixel Pirates Claims Their Demo Is 'Basically Done' Six Hours In",
    kicker: "EXCLUSIVE",
    satire: false,
    lower_third: { name: "Alex Rivera", title: "Lead Engineer, Pixel Pirates" },
    ticker: [
      "Pizza delivery reaches Shoreditch, morale up 40 percent",
      "Wi-Fi holds, for now",
      "Judges spotted near the snack table",
    ],
    duration_s: 30,
    narration_url: null,
    interview_audio_url: null,
    interview_clip: null,
    captions: [
      { t: 0, text: "Good afternoon, I'm your HNN anchor, live from Shoreditch." },
      { t: 4, text: "Our newsroom has learned that Team Pixel Pirates say their demo is basically done." },
      { t: 9, text: "Sources close to the team describe the claim as, quote, optimistic." },
      { t: 14, text: "We spoke to the team lead on the line a moment ago." },
    ],
    visual_urls: [
      svg("#071430", "#2d4f8f", "PIXEL PIRATES"),
      svg("#0a1a3a", "#b4553a", "DEMO DAY"),
      svg("#120814", "#7a1f2a", "SHOREDITCH"),
    ],
    quote: "We are basically done. The demo works about sixty percent of the time, every time.",
  },
  {
    story_id: "demo_2",
    headline: "Local Developer Heroically Fixes Bug He Introduced Himself",
    kicker: "DEVELOPING",
    satire: true,
    lower_third: { name: "HNN Satire Desk", title: "Not real news" },
    ticker: ["Satire: no developers were harmed", "Coffee supplies critically low"],
    duration_s: 15,
    narration_url: null,
    interview_audio_url: null,
    interview_clip: null,
    captions: [
      { t: 0, text: "In a stunning turn of events, a developer has fixed a bug." },
      { t: 4, text: "The bug, we can confirm, was introduced by the same developer, forty minutes earlier." },
    ],
    visual_urls: [svg("#050e22", "#1f3a6b", "BUG FIXED")],
    quote: null,
  },
];

export const BREAKING_MOCK: Segment = {
  ...MOCK_SEGMENTS[1],
  story_id: "demo_breaking",
  kicker: "BREAKING",
  headline: "Breaking: Judges Arrive Early, Teams Panic",
  satire: false,
};
