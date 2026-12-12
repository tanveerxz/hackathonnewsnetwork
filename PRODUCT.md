# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users
- The founder (solo builder) operates mission control on a laptop during a live hackathon demo. The screen is mirrored to a projector, so judges at the back of the room read it at the same time.
- Hackathon participants at Orchestra (Entrepreneurs First, Shoreditch) submit tips from their phones via a QR code, often mid-build, in seconds.
- Founders and judges being interviewed by the AI reporter, by phone call or the browser interview page.
- The demo audience watches /broadcast, the on-air output.

## Product Purpose
HNN (Hackathon News Network) is an autonomous newsroom that investigates, interviews and broadcasts, while a human keeps editorial control. Agents take tips, rank stories, phone founders for interviews, verify every claim against an evidence graph, and produce narrated news segments. The human sets the editorial objective and approves, edits or kills stories. Success at the demo: a judge sees, within seconds, that the agents do the work and the human is in charge.

## Positioning
The editor that refuses to publish. Every factual claim is tied to sources and transcript timestamps, contradictions send a story back for a follow-up interview, and nothing airs without human approval. Hackathon theme: "AI-native operations: your agents do the work while you stay in charge."

## Operating Context
- Live hackathon demo at 19:00, projected. Bright event space.
- Story states: DISCOVERED, INVESTIGATING, DRAFTED, AWAITING_APPROVAL, APPROVED, PRODUCING, ON_AIR, plus KILLED and NEEDS_HUMAN. The Editor may send a story back to INVESTIGATING at most twice.
- A separate breaking-news pipeline targets under 2 minutes from call to air, with per-step timings.
- Sponsors integrated: PolyAI (phone interviews), fal (narration and visuals), TuringDB (evidence graph visualiser), Firecrawl (research).

## Capabilities and Constraints
- Next.js 16 App Router, Tailwind v4, shadcn (base-ui) in web/. FastAPI backend with SSE live feed.
- Live decision feed shows structured decision summaries and evidence references, never raw model reasoning.
- No auth. No em dashes in any copy.
- Satire must be labelled.

## Brand Commitments
- Name: HNN, Hackathon News Network.
- Cable-news identity: bold red #D7182A, white, navy #0B1F44 (user-pinned).
- Tone: funny evening bulletin, but editorially rigorous.

## Evidence on Hand
- Real participant tips arrive live during the event. Demo seed data is synthetic and must be labelled as such if shown as real.
- No testimonials, metrics or press exist; none may be invented.

## Product Principles
- The human is visibly in charge: every decision point is obvious and one tap away.
- Show the agents working: state changes, decisions and evidence are visible as they happen.
- Evidence over assertion: claims always show their sources.
- Readable from the back of the room.
- A working demo beats elegance.
