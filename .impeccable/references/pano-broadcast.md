# HNN — Broadcast reference board (PANO)

Research for **HNN (Hackathon News Network)**. Brand: red `#D7182A`, white `#FFFFFF`, navy `#0B1F44`.
Source: PANO inspiration library (`images.vasa.works`). Every image below was opened and looked at before
it was written up — PANO's auto-titles are unreliable (several "news overlay" / "live studio" hits turned
out to be an Apple News ad and an Iron Man VFX still), so nothing here is cited off a search title alone.

**Downloaded images:** `01`–`12` in this folder, numbered in the order they appear below.

---

## Honest scope note — read this first

PANO is a **design** library (brand systems, on-air packages, editorial, UI, type), not a stock-photo
archive of television facilities. Concretely:

- **Section 2 (on-air graphics) is where PANO is genuinely strong.** It holds real broadcast motion-graphics
  specification pages with exact pixel margins, type sizes and animation timings. This is the best material
  on the board and should drive the HNN on-air kit.
- **Section 1 (control rooms) has no literal references.** There are no photographs of monitor walls,
  UMD strips, tally lights or TAKE buttons in the library — I searched gallery, control room, video wall,
  monitor wall, mission control, on-air light, studio set and hardware panel. What follows are the **closest
  craft analogues**: instrument panels, a single-red-key hardware controller, an LED status ramp. They carry
  the right lessons (micro-labelling, one hot colour in a grey field, state-by-colour) but they are
  substitutes, not the real thing. If you want literal gallery photography, that needs a stock source
  (Getty / Unsplash / Shutterstock), not PANO.
- **Section 3 (ops dashboards)** is well covered, though mostly as product UI rather than
  big-screen-projected work; the projection notes are mine, derived from the references.

---

## Palette check (PANO `analyze_palette`)

| Pair | Ratio | Level |
|---|---|---|
| Navy `#0B1F44` on white | **16.23** | AAA |
| Red `#D7182A` on white | **5.18** | AA (normal text), **fails AAA** |

Read: **complementary, duotone, vibrant, high-contrast.** Named: crimson / white / navy.

**What this means for HNN.** Navy-on-white is the workhorse text pair. Red-on-white clears AA but not AAA —
so red is a *signal*, not a body-copy colour. White-on-red is the safe way to use red at small sizes.
Red on navy is near-unreadable (both dark) — never set one on the other without a white keyline between.
This matches how real cable news behaves anyway: red is the alarm, navy is the furniture.

---

## 1 — Control rooms / broadcast galleries

> Substitutes, per the scope note. The craft transfers; the subject matter does not.

### `01-control-panel-micro-labels.jpeg` — Technical Dashboard Interface Design
`https://images.vasa.works/graphics/N68-mK1.jpeg` · PANO id `graphics/N68-mK1`

The single most useful reference on this board for **UMD labels**. A black instrument panel where every
control is ringed by tiny annotations (`CH1/2`, `CH2 SELECTOR`, `RANGE`, `GND MODE`, `VOLTS DECIBELS
0DBM=1MW 600Ω`) — all-caps, monospaced, pure white on black, at roughly 1/20th the size of the numerals
they describe. **Steal:** the extreme type-scale ratio. A UMD label should be *small and quiet*; legibility
comes from contrast and the dead-black field, not from size. Also note the left-hand spec table — label
column / value column separated by hairline rules, labels lowercase grey, values black, left-aligned and
ragged — which is exactly the construction for a source-list or router panel.

### `02-take-button-single-red.jpeg` — Black Hardware Interface (OP-Z)
`https://images.vasa.works/photography/jVmtK_j.jpeg` · PANO id `photography/jVmtK_j`

~60 identical circular keys in a tight grid, all greyscale, stepping from near-black through to white —
and **exactly one red key** (record). **Steal:** this is the TAKE-button rule. In a field of uniform
neutral controls, a single saturated red key reads instantly and needs no label, no glow and no size
increase. If HNN's gallery UI has a TAKE, it should be the only `#D7182A` object on that surface; the moment
a second red control appears, the first one stops meaning anything.

### `03-tally-led-dot-matrix.jpeg` — Digital Counter Display
`https://images.vasa.works/photography/g7CazvJ.jpeg` · PANO id `photography/g7CazvJ`

Dot-matrix LED letterforms in white, under them a horizontal LED ramp running green → amber → red.
**Steal two things.** (a) *Tally as a ramp, not a lamp* — a continuous bar whose colour position encodes
state reads from much further away than a discrete indicator. (b) The dot-matrix glyph construction: the
gaps between dots are what make it legible at distance and out of focus. If HNN wants a tally/status
element, build it as a segmented bar with visible inter-segment gutters rather than a solid fill.

### Also worth a look (not downloaded)

- **Data wall installation silhouette** — `https://images.vasa.works/motion/-CV5i_v.jpg` (`motion/-CV5i_v`).
  A person standing before a wall-sized field of streaming white text on black. Pure scale reference for
  "how big does type need to be on a wall" — the answer is that the *rows* carry the rhythm and individual
  glyphs are allowed to be unreadable. Good mood for an HNN monitor-wall hero.

---

## 2 — Cable-news on-air graphics

> The strong part of the board. These are real broadcast spec pages with real numbers.

### `04-scoreclock-safe-area-spec.jpeg` — Pro League, scoreclock position
`https://images.vasa.works/slide-decks/pro-league-brand-guidelines--slide-57.jpeg` · `slide-decks/pro-league-brand-guidelines--slide-57`

Spec page, upper-left corner bug on a 1920×1080 frame: **60px from the top, 90px from the left.**
The bug itself is a single-row strip of abutting chips — a red accent bar, a 3-letter team code (`STA`),
score digits in red chips, opponent code (`BRU`), then the clock `90:00` in a separate white chip.
**Steal:** (a) the asymmetric margin — more inset from the side than from the top, which is what makes a
corner bug look deliberately placed rather than floated; (b) the chip-abutment construction, where fields
of different data types are separated by colour change and a hairline, never by a gap. For HNN, the
"on air / segment clock" bug should sit at exactly this inset and be built from abutting chips.

### `05-lower-third-anchor-spec.jpeg` — Pro League, player card position
`https://images.vasa.works/slide-decks/pro-league-brand-guidelines--slide-61.jpeg` · `slide-decks/pro-league-brand-guidelines--slide-61`

The mirror spec: **60px from the bottom, 90px from the left** — and the critical sentence, *"the fixed
reference point is the utmost bottom left-hand corner. If the card holds more information it will go up
and to the right."* **Steal that growth rule verbatim.** A lower third anchored bottom-left and growing
up/right never collides with the ticker and never needs a second layout for a long name. The card itself:
crest chip, then jersey number in bold, then name in regular — number and name share one baseline inside a
single navy bar, with no internal padding between the fields beyond a thin rule.

### `06-nameplate-type-and-animation-spec.jpeg` — Bravida nameplate
`https://images.vasa.works/slide-decks/bravida-guidelines--slide-104.jpeg` · `slide-decks/bravida-guidelines--slide-104`

The most complete lower-third spec in the library, and it includes **motion**:

- Name: Inter **Light**, **45px**, brand dark blue, auto leading, left aligned.
- Role/location line: Inter Light, **also 45px**, white, left aligned.
- Placement: left **or** right depending on where the subject sits in frame — four worked variants shown.
- Fallback: when footage is too bright, a white **"textplate"** slides in behind to restore contrast —
  *the plate completes its animation before any text appears.*
- Animation: text enters **line by line**, slide + quick fade. It exits by **fade only, no movement.**

**Steal:** (a) name and role at the *same* size, separated by colour and weight rather than scale — much
calmer than the usual big-name/small-role cliché, and far more legible at distance; (b) the asymmetric
in/out — movement on entry, no movement on exit. That is the single biggest tell of professional broadcast
motion versus amateur. (c) The plate-then-text sequencing.

### `07-fullframe-stat-overlay.jpeg` — Extreme Experiment data overlay
`https://images.vasa.works/graphics/C6W023e.jpeg` · `graphics/C6W023e`

A genuine full-frame broadcast stat card over live footage. Corner indices `01` `02` `03` `04` at all four
corners in tiny white type, a faint crosshair at optical centre, and two enormous cyan numerals (`5405`,
`225`) each with its unit set tight against the final digit (`KM`, `KM/H`) and a **micro all-caps label
beneath** (`AVERAGE DISTANCE`, `AVERAGE SPEED`). The footage is heavily darkened so the graphics carry.
**Steal:** the three-tier stack — *giant figure → unit locked to the digit → tiny caps label below.*
That hierarchy is the whole grammar of a "breaking news" numeric slam. Also steal the corner indices: they
cost nothing and immediately read as instrumented/broadcast rather than decorative.

### `08-live-bug-ao-vivo.jpeg` — "+AO VIVO" live bug
`https://images.vasa.works/graphics/CszrTPW.jpeg` · `graphics/CszrTPW`

An actual broadcast LIVE ident (Portuguese). Heavy condensed white caps on black, two lines, tightly
stacked with near-zero leading, flanked by vertical colour bars in red/blue/yellow that read as a signal
spectrum. **Steal:** the leading. A live bug should set its lines almost touching — the compression *is*
the urgency. And the colour bars sit **behind and outside** the type, never inside it, so the word stays
pure white and maximally legible.

### `09-ticker-type-specimen.jpg` — Stock ticker type system
`https://images.vasa.works/motion/zvzHbSX.jpg` · `motion/zvzHbSX`

A ticker treatment in ABC Diatype + Diatype Mono on near-black. Rows at **240 / 200 / 100 / 50pt**, each
separated by a **full-width hairline rule**, each tagged at its left edge with the point size in ~8pt mono
caps. Tickers are `$META`, `$GOOG`, `$SBUX` — the `$` sigil set in grey, the symbol in white, and **only the
mover is coloured** (magenta), with a small circled arrow at the far right.
**Steal:** (a) the sigil/symbol colour split — prefixes and punctuation drop to grey so the meaningful token
stays white; (b) the hairline rule between every row, full-bleed, which is what makes a ticker read as a
*feed* rather than a list; (c) colour used on exactly one token per row. For HNN substitute `#D7182A` for
the magenta and keep everything else greyscale.

### `10-phone-interview-live-call-card.jpg` — Live call card
`https://images.vasa.works/ad-creatives/linkedin-1508456684-b0281e20.jpg` · `ad-creatives/linkedin-1508456684-b0281e20`

The closest thing PANO has to a phone-interview card, and it is a good one. A white rounded card with a
three-part vertical stack: **(1)** header row — a small filled dot plus `Live call` in bold on the left,
elapsed timer `00:42` right-aligned on the same baseline in grey; **(2)** an audio waveform rendered as
discrete rounded blobs of varying height; **(3)** the quote in regular weight below.
**Steal:** the header row construction — status dot, status word, and a right-aligned running timer sharing
one baseline. That one row is what sells "this is a live phone line." Note the dot is the accent colour and
the timer is *not* — the timer stays neutral so it does not compete. The blob waveform (rounded, discrete,
irregular heights) is also much friendlier at small sizes than a continuous oscilloscope trace.

### Also worth a look (not downloaded)

- **Docusign video grid & composition** — `https://images.vasa.works/slide-decks/docusign-brand-identity-2024--slide-82.jpeg`
  (`slide-decks/docusign-brand-identity-2024--slide-82`). Nested safe areas at **100px** outer margin on all
  four sides, with dedicated horizontal guides for **lower-third placement** and **subtitle placement** set
  **25px** apart near the bottom. If HNN needs one canonical safe-area diagram, redraw this one.
- **University of San Diego lower third / end plate** —
  `https://images.vasa.works/brand-guidelines/university-of-san-diego--page-25.jpeg`
  (`brand-guidelines/university-of-san-diego--page-25`). Navy band, name bold white, role in smaller lighter
  type beneath. Carries a timing rule worth adopting: **a lower third should hold 5–7 seconds** (shorter
  over B-roll).
- **Pro League on-screen score animation** — `https://images.vasa.works/slide-decks/pro-league-brand-guidelines--slide-97.jpeg`.
  Score digits in full-height solid accent blocks flanking team names on a dark bar — a louder alternative
  to the quiet corner bug, for a results slam.
- **"CRISIS CLIMATICA" spread** — `https://images.vasa.works/graphics/LrU9Nbc.jpeg` (`graphics/LrU9Nbc`).
  Scale lesson for a breaking-news slam: ultra-heavy condensed caps, two lines, set so large the letterforms
  bleed off both edges and break across the gutter. Nothing else on the page.
- **Condensed numeral specimen** — `https://images.vasa.works/graphics/Pib_cNB.jpeg` (`graphics/Pib_cNB`).
  Extremely narrow high-contrast numerals — a clock/countdown face that holds a lot of digits in little width.

---

## 3 — Newsroom ops dashboards that project well

### `11-ops-dashboard-dense-table.jpg` — Dark relay monitoring dashboard
`https://images.vasa.works/graphics/9495ec8458124cd1ba12c1b7547fa3d2.jpg` · `graphics/9495ec8458124cd1ba12c1b7547fa3d2`

The best structural model on the board for a newsroom ops wall. Near-black ground, a dense left table
(`Node ID` / `Message Throughput` / `Network Share` / `Finality Time`) with numerals in a monospace-ish face
so **decimal points align down the column**, and a sparse green bar column embedded *inside* the table as an
inline distribution. A right rail carries three stat cards, each **numbered `1` `2` `3` in the corner**, each
with a big figure (`32,343,244`), a label (`Consensus Round`) and a two-line description.
**Steal:** (a) the dense-table / sparse-rail split — detail on the left for people at the desk, three big
numbers on the right for people across the room; (b) tabular figures so columns align; (c) the inline bar
living in a table column rather than in a separate chart; (d) green used *only* in that one column.
**Projection note:** the row height here is tight for a wall — open it up, and drop the table to ~8 rows max.

### `12-kpi-strip-label-value.jpeg` — Dark stock dashboard, KPI strip
`https://images.vasa.works/ui-product/rzPn08-.jpeg` · `ui-product/rzPn08-`

Two patterns worth lifting. **(1)** An inline metric row: `Market value **$25,311.43**` — grey label, white
bold value, *same baseline, single space between them* — repeated three times across one rounded bar.
Enormously more compact than stacked label/value cards and still scannable. **(2)** Below it, a four-column
KPI block (`Mkt Cap` / `EV/Sales` / `P/E Ratio` / `FY Revenue`) where labels sit grey and centred above large
white values, columns divided by **thin vertical rules** rather than gaps or card borders.
**Steal:** the vertical-rule divider — it holds the columns together as one object instead of four floating
cards, which is what you want projected. Accent colour (lime here) appears exactly once, on a single chip.
The chart above is a **1px white line on near-black with a dotted reference baseline** — no fill, no
gradient, no axis box. That is the right chart weight for a wall.

### Also worth a look (not downloaded)

- **"Check Status" giant-numeral screen** — `https://images.vasa.works/graphics/JGBjBZV.jpeg` (`graphics/JGBjBZV`).
  Two numerals at roughly 60% of screen height inside ring gauges, with a micro all-caps label rail pinned
  bottom-left (`PROJECTED OUTPUT 56%` / `NAME A — METABOLIZER`). The best "readable from the back of the
  room" reference here — one number per panel, everything else reduced to a footer rail.
- **Dark admin dashboard** — `https://images.vasa.works/graphics/6c59770329fcfeda3edf65ed64281a6d.png`.
  Conventional 4-up KPI cards: small label top-left, delta chip top-right, large figure, trend sentence,
  muted caption. Solid baseline, but generic — use it for card anatomy, not for character.
- **Orby workflow rail** — `https://images.vasa.works/graphics/04c27bd61e3c30dcace4ea9d52c8c9d5.jpg`.
  Column heads in tiny caps (`RECENT WORKFLOWS` / `LAST RUN` / `RUNS/ERRORS 24H`) and a team list with
  presence dots and `On-call` / `Available in ~3hrs` status. Directly transferable to a "who is on air /
  who is on desk" rail.

---

## Carry-over rules for the HNN build

1. **Red is a signal, not a surface.** One `#D7182A` object per view (`02`). It fails AAA on white (5.18),
   so never set red body copy — white-on-red for small type.
2. **Anchor to a corner, grow inward.** 60px top/bottom, 90px side on a 1920 frame; cards grow up-and-right
   from a fixed bottom-left point (`04`, `05`).
3. **Three-tier numerics.** Giant figure → unit locked to the last digit → micro caps label beneath (`07`).
4. **Move in, fade out.** Entry animates line-by-line with slide + fade; exit fades with no movement (`06`).
5. **Hairlines, not gaps.** Rows in a ticker and columns in a KPI block are divided by 1px rules so the
   group reads as one instrument (`09`, `12`).
6. **Micro-labels everywhere, at a brutal size ratio.** UMD and corner indices at ~1/20th the numeral size,
   all-caps, mono (`01`, `07`).
7. **Tabular figures.** Any column of numbers must align on the decimal (`11`).
