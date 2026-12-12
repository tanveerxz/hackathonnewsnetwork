# HNN build handoff (written 14:05, Sat 12 Dec)

Read this first after a context reset. Freeze 17:30, three timed breaking-news runs 17:30 to 18:15, demo 19:00.
Product, users, principles: PRODUCT.md. Interfaces, schema, events, ownership, CHANGELOG: CONTRACT.md.
Demo script and fallback ladder: scripts/DEMO.md. Pre-stage check: `.venv/Scripts/python.exe scripts/preflight.py`.

## Rules that still bind
- Never read/print `.env` (founder's global rule). Presence only: `.venv/Scripts/python.exe -m backend.config`.
  Permission settings also block Claude from creating/editing `.env*`; the founder edits it.
- No em dashes anywhere. Model IDs only from env (MODEL_EDITOR, MODEL_FAST).
- Never `next build` while `next dev` runs. Never `seed-demo.sh --reset` on the live db (deletes real tips).
- Unlimited token budget ended at 14:00: keep agent use lean, prefer doing small checks inline.
- Git: repo initialised, NO commits yet. Founder never answered whether local checkpoint commits are OK: ask again before committing.

## Running processes (started by the orchestrator)
- Backend: `uvicorn backend.app:app --port 8000 --reload --reload-dir backend --reload-dir media`, launched with
  `PUBLIC_BASE_URL=<tunnel>`; log scripts/.backend.log; must show 3 lines `[app] mounted` (routes_core, interviewer.routes, breaking).
  Restart needed after .env changes (env loads at start). Restart recipe: kill PID on :8000, relaunch as above.
- Web: `npx next dev -p 3000` in web/; log scripts/.web.log. next.config.ts rewrites /api and /files to :8000, devIndicators off.
- Tunnel: cloudflared quick tunnel, URL in scripts/.tunnel.log, currently https://tonight-awards-answers-crm.trycloudflare.com
  (/tip and /qr live for participants). Restarting it CHANGES the URL and breaks printed/shown QR codes.
- TuringDB: Docker (server 6666, UI 8080, bridge 6667). `bash scripts/turingdb-start.sh` (`--reset`, `--stop`). Docker Desktop must run.
- Cold start of everything: `bash scripts/start-all.sh` (restarts tunnel, so new URL).

## Keys (as of 14:05)
- set: ANTHROPIC_API_KEY, MODEL_EDITOR, MODEL_FAST, FIRECRAWL_API_KEY, POLYAI_API_KEY, POLYAI_BASE_URL, POLYAI_CONVERSATIONS_BASE_URL, DEMO_PHONE_NUMBER
- MISSING: FAL_KEY, POLYAI_AUTH_TOKEN, POLYAI_AGENT_ID, EVENT_URL (Twilio optional, skipped)
- Founder is setting up the PolyAI agent in Agent Studio ("My First Agent"); paste-ready config in docs/POLYAI_AGENT_SETUP.md.

## What exists and works (all degrade gracefully without keys)
- backend/: app.py (tips, stories, SSE, static, optional routers), db.py, events.py, state.py (state machine, max 2 reinvestigations,
  NEEDS_HUMAN, 409 on bad moves), orchestrator.py, routes_core.py (mission, reporter/run, approve, kill, edit, resolve, review, broadcast/queue),
  segment.py (Segment JSON; now includes `approved_at` from the event log), graph.py (SQLite always + TuringDB mirror, async_mirror),
  llm.py (structured outputs via output_config.format, no forced tool_choice; degrades on 400), agents/reporter.py, agents/editor.py
  (Fable at effort medium, 120s; rule-based fallback), research.py (Firecrawl one-time scrape, cached), interviewer/ (browser, PolyAI
  code-complete but never run live, Twilio stub), breaking.py (pipeline; wraps orchestrator hooks for breaking=1 stories).
- Tests: backend/tests/test_state.py, test_editor_conflict (8/8 mocked; `--live` uses the key), test_editor_reporter, test_graph,
  test_breaking; scripts/test-pipeline.py --local (0 failures); scripts/test-call-browser.py, test-call-mock.py.
- Breaking news: 3 simulated runs on a scratch server 29.3s / 28.5s / 28.3s. Not yet run on live :8000 or with real LLM/TTS/PolyAI.
  `scripts/timed-breaking-news-run.py --simulate --auto-approve 3`. Dashboard button calls DEMO_PHONE_NUMBER: open product question
  whether to add a phone+name field next to the button (recommended, founder not yet answered).
- media/: fal_util, tts (ElevenLabs turbo v2.5 on fal primary, MiniMax speech-02-turbo secondary, else url None -> browser speech),
  images (FLUX schnell), compose (ffmpeg 1080p30 48k AAC verified). assets/: intro.mp4, outro.mp4, theme.mp3 (ffmpeg synth), logo.svg,
  fallback/fallback_1.json + fallback_2.json (satire, browser speech until FAL_KEY). After FAL_KEY:
  `.venv/Scripts/python.exe -m scripts.prerender images intro fallback` then `--force intro` and `--force fallback`.
  MISSING: anchor.jpg, studio_bg.jpg, fallback/bulletin.mp4, backend/data/media/bulletin.mp4 (QA agent writing scripts/export-bulletin.py).
- Demo data seeded in live db: s_seedconf (conflict demo: tip says 4 hours vs interview says last week), s_seedair (ON_AIR), 5 seed tips,
  plus real participant tips. Test agents completed several extra interviews on s_seedconf and left pending ones: clean before demo
  (targeted deletes, keep real tips). TuringDB graph `hnn` also holds test data (reset + replay: `python -m backend.graph`).

## UI: the Gallery redesign (impeccable skill)
- Founder hated the first UI. Direction chosen on the decision page: "The Gallery" (TV production control room), seed key dcda4a83, code-led
  (no image gen). Direction contract: .impeccable/surfaces/web-app-page-tsx.md. Tokens: web/app/globals.css (console/desk/bezel/panel/rule/
  glass/ink/onair/preview/working, Barlow / Barlow Condensed / JetBrains Mono). Red = human controls + ON AIR only.
- Mission control (web/app/page.tsx, web/components/control/*): status bar, PREVIEW / CONTROL (ARM then TAKE) / PROGRAM, monitor wall, gallery log.
- /broadcast (web/components/broadcast/*): cable-news on-air package. ?demo=1, ?fallback=1, ?story=, ?autoplay=1 (capture), keys Space N F B.
- /interview/[id]: remote-guest page (?stt=0 disables speech recognition). /tip and /qr redone.
- Finish review status:
  - /broadcast: round 2 verdict "fix": the 3 regressions are now FIXED by the builder (anchor meter only in narration, APPROVED from
    seg.approved_at, rundown balanced wrap) and all 5 frames recaptured incl. breaking + satire (also fixed SATIRE/credit overlap).
    Owed: one verdict pass by the same reviewer (cheap) before calling it shipped.
  - interview page: fix #6 resolved, nothing open.
  - mission control + tip + qr: reviewer returned "recapture": mobile.png was invalid (now recaptured at a true 390px via iframe trick,
    .impeccable/review/mobile.png), and wants projector-ready.png with one story in AWAITING_APPROVAL. Then a FULL review round.
    Reviewer already flagged off-contract red: CONTRADICTS chip (Desk.tsx 53-58), breaking timer/step fails (StatusBar.tsx 147, 173-177),
    log tags production.done/breaking.step (gallery.tsx 111), "Production and air" row lamp (MonitorWall.tsx 12), error toast (page.tsx 253).
  - After reviews: spawn impeccable-documenter to write DESIGN.md + .impeccable/design.json (owed for a new world).
- PANO references (from a separate terminal session): .impeccable/references/pano-broadcast.md + 12 images. Strong on on-air graphics
  (lower third growth rule from bottom-left, nameplate in/out motion, ticker rules, live-call card header). Red on white is 5.18:1:
  signal use only, white on red for small type. PANO MCP is connected at user level; this VS Code session needs a window reload to use it.

## In flight at handoff
- Live Editor test (Fable, scratch db test-live.db) running in background: check timing; if slow or rejected (ZDR org), set
  MODEL_EDITOR=claude-opus-5-5 in .env (founder edits) and restart backend.
- Broadcast builder fixing round-2 regressions. QA integration agent (scripts/qa-smoke.py, export-bulletin.py) still running.

## Next steps, in order
1. Read live Editor test result; run Reporter live on real tips (POST /api/reporter/run).
2. FAL_KEY in -> prerender images/intro/fallback, export bulletin MP4 backup.
3. PolyAI: founder fills POLYAI_AUTH_TOKEN + POLYAI_AGENT_ID, configures agent per docs/POLYAI_AGENT_SETUP.md, runs
   scripts/test-call.py then --call (the "real interview" checkpoint).
4. Finish reviews (projector-ready capture, full review, fixes, documenter).
5. Clean demo data, run preflight, three timed breaking runs on live :8000 with real keys, founder approving by hand.

## Update (after compaction)
- Editor on Fable tested live: refuse, refuse, NEEDS_HUMAN works; cleared case works. About 7 to 8s per review warm (23s cold), script 16s. Decision: keep Fable.
- Backend now runs WITHOUT --reload (QA found --reload hangs and serves stale code). Restart it after every backend edit: stop the uvicorn task, rerun `PUBLIC_BASE_URL=<tunnel> .venv/Scripts/python.exe -m uvicorn backend.app:app --host 0.0.0.0 --port 8000 > scripts/.backend.log 2>&1`.
- s_seedconf re-seeded to DRAFTED (`scripts/seed-demo.py`, no --reset). s_seedair ON_AIR.
- Reporter fix: tips belonging to KILLED stories no longer come back as new leads (backend/agents/reporter.py).
- QA fixes landed: ticker only shows APPROVED/PRODUCING/ON_AIR headlines (segment.py); TuringDB mirror replays from SQLite after a health blip (graph.py).
- QA scripts: `scripts/qa-smoke.py` (--read-only, --with-keys, --live-full), `scripts/export-bulletin.py`.
- Run tests with `HNN_DB_PATH=<scratch> HNN_TURINGDB_GRAPH=hnn_test` so they don't pollute the demo graph.
- Open: the model Editor sometimes needs two follow-ups to clear a consistent clarification (acceptable, it errs strict).

## PolyAI (resolved path, ~15:45)
- Plan has no outbound and no phone number; the Conversations API key is refused (401/403 on every host).
- WORKING PATH: PolyAI ADK (`poly`, installed with uv on Python 3.14, founder signed in with `poly login --region studio`).
  Project connected at backend/data/polyai_adk/ws-8aa4f710/AGENT-XOERXY57 (branch hnn-demo exists for `poly call`).
- backend/interviewer/polyai_chat.py relays each interviewee answer to the LIVE agent with `poly chat --environment live
  --channel voice --json` (first turn sends our SIP headers, then --conversation-id). About 2.5 to 3.5 s per turn.
- New interview channel `polyai_chat` (auto when ADK available and no outbound): the browser interview page speaks the
  agent's lines, listens, records the interviewee, and falls back to the built-in reporter if PolyAI errors.
  Disable with HNN_NO_POLYAI_CHAT=1.
- Call-in mode (POLYAI_INBOUND_NUMBER) also built, unused (no number).
- `poly call` (laptop voice) timed out connecting audio on venue WiFi.
- fal: done. Assets rendered (ElevenLabs narration, FLUX, intro/outro, 65 s fallback bulletin).
