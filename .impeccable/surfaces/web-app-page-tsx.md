---
version: 1
slug: "web-app-page-tsx"
primary_target: "web/app/page.tsx"
related_targets: ["web/app/tip/page.tsx","web/app/qr/page.tsx","web/app/broadcast/page.tsx","web/app/interview/[id]/page.tsx"]
---

# Surface brief: HNN gallery (mission control, tip, qr, broadcast)

Scope: web/app/page.tsx (mission control, Operate), web/app/tip (Operate, mobile), web/app/qr, web/app/broadcast (the PROGRAM output). Mode: Operate. Projected for judges in a bright event hall; founder drives on a laptop.
Job: in 5 seconds a judge sees agents working and the human deciding. Human controls are the only red besides the ON AIR tally.
Constraints: keep every fetch, SSE, API call and behaviour; no em dashes; satire labelled; readable from the back of the room.

## Direction contract

THESIS: Mission control is a live TV production gallery. Agents feed sources onto a monitor wall; the human cuts the story in PREVIEW to PROGRAM with a physical-feeling TAKE. Refuses the kanban-of-cards dashboard.

OWN-WORLD: Deep navy console (#07142E ground, #0B1F44 bezels, #13294F panel), monitors as black-glass rectangles with 2px bezels and an under-monitor display (UMD) strip carrying slug HNN-### and state. Tally language: red #D7182A = on air and human controls only; green #19C37D = preview ready; amber #F2A900 = agent working or needs human; grey = idle. Barlow Condensed caps for labels and UMDs, Barlow for reading, JetBrains Mono only for timecodes and ids. Claim status as line form: solid underline supported, red wavy strike contradicted, dashed TK unverified.

STORY: Judges see the wall moving by itself, a story arrive in PREVIEW with its evidence, and the founder press TAKE to put it on air.

FIRST VIEWPORT: Top status bar 56px: HNN bug, objective, timecode clock, system tallies. Row one, 55% height: PREVIEW monitor (left 42%), TAKE / EDIT / KILL control strip (center 12%), PROGRAM monitor (right 46%) with red ON AIR tally. Row two: monitor wall by state (left 74%), gallery log with timecodes (right 26%). BREAKING button lives in the status bar as a guarded red bus button with the production clock.

FORM: Broadcast production gallery, position 1 on my ordered list (the pick). Seed key dcda4a83.

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
