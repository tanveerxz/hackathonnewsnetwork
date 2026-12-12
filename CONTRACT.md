# HNN build contract (source of truth for all subagents)

Read this before touching code. If you must change a shared interface, add it here in the same edit
and note it at the bottom under CHANGELOG.

## Hard rules
- Never read, print, cat, grep or copy `.env` or any secret value. Code loads env via `backend/config.py`
  (python-dotenv, repo root `.env`). To check presence only, run `python -m backend.config` (prints set/missing).
- Never break the build. `uvicorn backend.app:app` and `npm run dev` in /web must start after every edit you make.
- No em dashes in UI copy, prompts or generated scripts. Use commas, colons or "to".
- No auth, queues, multi-tenancy, voice cloning. Plain functions over abstractions.
- Model IDs only from env: `config.MODEL_EDITOR`, `config.MODEL_FAST`. Never hardcode a model string elsewhere.
- Log latency of every external call via `events.latency(name, ms, story_id=None)`.
- Only edit files you own (see OWNERSHIP). Need a change in someone else's file? Write it as a note in
  `scripts/NOTES-<yourname>.md` and the orchestrator merges it.

## Run
- Python: repo-root venv `.venv` (uv). Run from repo root: `uvicorn backend.app:app --port 8000 --reload`.
  `backend` and `media` are packages imported as `backend.x` / `media.x`.
- Deps: `backend/requirements.txt`, `media/requirements.txt` (each agent edits only its own).
- Web: `web/` Next.js App Router, port 3000. `next.config` rewrites `/api/:path*` and `/files/:path*` to
  `http://localhost:8000`. Phones reach the laptop via `cloudflared tunnel --url http://localhost:3000` (HTTPS,
  needed for mic). Dashboard SSE connects directly to `http://localhost:8000/api/events` (NEXT_PUBLIC_API_URL).
- TuringDB: port 6666, UI 8080.

## SQLite (backend/data/hnn.db), owned by backend/db.py
All ids are short strings (`t_xxxx`, `s_xxxx`, `i_xxxx`, `c_xxxx`, `src_xxxx`, `a_xxxx`). JSON columns are TEXT.
Times are ISO strings (UTC) unless named `*_ms` / `t_*` (seconds float).

- tips(id, name, team, project, tip, phone, consent INT, created_at)
- stories(id, headline, summary, angle, reason, state, satire INT, reinvestigations INT,
  target_name, target_team, target_phone, questions JSON[str], script TEXT, script_version INT,
  approved_version INT, kill_reason, human_reason, editor_notes JSON, segment JSON, breaking INT,
  created_at, updated_at)
- interviews(id, story_id, channel 'polyai'|'twilio'|'browser', status
  'pending'|'calling'|'in_progress'|'completed'|'failed'|'no_answer', to_number, call_sid, conversation_id,
  questions JSON[str], transcript JSON[Turn], audio_path, error, created_at, completed_at)
  Turn = {speaker: 'agent'|'interviewee', text, t_start: float|null, t_end: float|null}
- claims(id, story_id, text, kind 'fact'|'opinion', speaker, status 'unverified'|'supported'|'contradicted', created_at)
- sources(id, story_id, kind 'interview'|'tip'|'web', ref, timestamp, excerpt, created_at)
  ref = interview id / tip id / URL. timestamp = transcript seconds as string, or null.
- evidence(claim_id, source_id, relation 'SUPPORTS'|'CONTRADICTS')   (SQLite fallback for graph.py)
- events(id INTEGER PK, ts, type, story_id, summary, data JSON)
- assets(id, story_id, kind 'narration'|'image'|'video'|'mp4'|'interview_audio', path, url, provider,
  latency_ms INT, cache_key, created_at)
- breaking_runs(id, story_id, phone, name, started_at, steps JSON {step: {start_ms, end_ms, ok, note}}, total_ms, status)

Helpers in db.py: `new_id(prefix)`, `insert(table, **row)`, `update(table, id, **fields)`, `get(table, id)`,
`all(table, where=None, params=(), order=None)`, `query(sql, params)`. JSON columns: pass python objects,
`db.py` serialises; reads return parsed objects for JSON columns.

## State machine (backend/state.py)
DISCOVERED -> INVESTIGATING -> DRAFTED -> AWAITING_APPROVAL -> APPROVED -> PRODUCING -> ON_AIR
Any non-terminal -> KILLED. DRAFTED -> INVESTIGATING (editor, max 2, then NEEDS_HUMAN).
AWAITING_APPROVAL + human edit -> DRAFTED (approval invalidated, editor revalidates).
NEEDS_HUMAN -> INVESTIGATING | DRAFTED | KILLED (human).
`state.transition(story_id, to_state, actor, reason, data=None)` validates, updates, emits `story.state_changed`.
Raises `state.InvalidTransition`.

## Events (backend/events.py)
`events.emit(type, summary, story_id=None, data=None)` stores + pushes to SSE subscribers.
`events.latency(name, ms, story_id=None, ok=True)` emits `latency`.
Summaries are human-readable decisions and actions, NOT raw model reasoning.
Types: tip.received, story.discovered, story.state_changed, story.edited, reporter.run, interview.requested,
interview.started, interview.turn, interview.completed, interview.failed, editor.decision, claim.added,
evidence.linked, production.started, production.asset, production.done, breaking.step, latency, system.
SSE: `GET /api/events` -> `data: {id, ts, type, story_id, summary, data}\n\n`. `GET /api/events/recent?limit=100`.

## HTTP API (prefix /api)
Core (backend/app.py):
- POST /api/tips {name, team, project, tip, phone?, consent: bool} -> {id}
- GET  /api/tips
- GET  /api/stories -> [Story]   GET /api/stories/{id} -> Story + {claims, sources, evidence, interviews, assets}
- POST /api/mission {objective}            (stores objective, runs Reporter in background)
- POST /api/reporter/run                    (Reporter over all tips)
- POST /api/stories/{id}/approve            (requires AWAITING_APPROVAL; sets approved_version=script_version; starts production)
- POST /api/stories/{id}/kill {reason}
- POST /api/stories/{id}/edit {headline?, script?}  (bumps script_version; AWAITING_APPROVAL -> DRAFTED -> editor revalidates)
- POST /api/stories/{id}/resolve {action: 'investigate'|'draft'|'kill', note?}  (for NEEDS_HUMAN)
- GET  /api/broadcast/queue -> [Segment] for stories ON_AIR or PRODUCING-done, newest first
- GET  /api/config/public -> {tip_url, mission_objective, graph_backend: 'turingdb'|'sqlite'}
- GET  /files/... static: repo `assets/` at /files/assets/, `backend/data/media/` at /files/media/
Interviewer router (backend/interviewer/routes.py, mounted by app.py):
- POST /api/stories/{id}/interview {channel?: 'polyai'|'twilio'|'browser'} -> Interview
- GET  /api/interviews/{id}
- POST /api/interviews/{id}/turn {speaker, text, t_start?, t_end?}     (browser page streams turns)
- POST /api/interviews/{id}/audio multipart file=WAV/WEBM               (browser page, interviewee mic)
- POST /api/interviews/{id}/complete
Breaking router (backend/breaking.py):
- POST /api/breaking/start {phone?, name?, channel?} -> {run_id, story_id}
- GET  /api/breaking/{run_id}

## Segment JSON (what /broadcast plays)
{ story_id, headline, kicker ('BREAKING'|'EXCLUSIVE'|'DEVELOPING'), satire: bool,
  lower_third: {name, title}, ticker: [str], duration_s,
  narration_url, interview_audio_url|null, interview_clip: {start, end}|null,
  captions: [{t: float, text}], visual_urls: [str], quote: str|null }
Missing narration_url -> /broadcast uses browser speechSynthesis on the captions.

## Python interfaces between agents
- backend/llm.py: `complete_json(model, system, user, schema_hint: str) -> dict` (retries once on bad JSON, logs latency)
- backend/agents/reporter.py: `run_reporter(objective: str|None) -> list[story_id]`
- backend/agents/editor.py: `review_story(story_id) -> {'decision': 'draft_ok'|'reinvestigate'|'needs_human', 'reasons': [...]}`
  Writes claims/sources/evidence via graph.py, writes script on story, performs the transition.
  `write_script(story_id, fast=False) -> str` (fast=True for breaking news, MODEL_FAST allowed, attributed opinion only)
- backend/graph.py: `add_claim(story_id, text, kind, speaker) -> claim_id`, `add_source(story_id, kind, ref, timestamp, excerpt) -> source_id`,
  `link(claim_id, source_id, relation)`, `set_claim_status(claim_id, status)`, `story_evidence(story_id) -> {claims, sources, edges}`,
  `upsert_story(story_id, headline, state)`, `upsert_person(name, team)`, `backend_name() -> 'turingdb'|'sqlite'`.
  Always writes SQLite tables; mirrors to TuringDB when available. Never raises on TuringDB failure. `async_mirror=True` param on writes for breaking news.
- backend/interviewer/service.py: `start_interview(story_id, channel=None) -> interview_id` (tries polyai -> twilio -> browser),
  `on_complete(interview_id)` hook calls `orchestrator.interview_completed(interview_id)`.
- backend/orchestrator.py: `tip_received(tip_id)`, `interview_completed(interview_id)`, `story_approved(story_id)`, `story_edited(story_id)`.
- media (python package): `media.tts.narrate(text, cache_key) -> {path, url, latency_ms, provider}`,
  `media.images.visual(prompt, cache_key) -> {path, url, latency_ms}`, `media.compose.segment_mp4(segment, out_path)`,
  `media.compose.bulletin_mp4(segments, out_path)`. Files go under backend/data/media/, url = /files/media/<name>.

## OWNERSHIP
- orchestrator (main session): CONTRACT.md, scripts/start-all*, integration fixes anywhere.
- core: backend/app.py, db.py, events.py, state.py, orchestrator.py, config.py, segment.py, backend/requirements.txt,
  scripts/seed-demo*, scripts/test-pipeline*
- ai: backend/llm.py, backend/agents/*, backend/research.py, backend/tests/test_editor*.py
- graph: backend/graph.py, backend/graph_turingdb.py, scripts/turingdb*
- interviewer: backend/interviewer/*, web/app/interview/[id]/* (after scaffold), scripts/test-call*
- media: media/*, assets/*, media/requirements.txt, scripts/prerender*
- web-control: web/ (scaffold, /tip, /, components except components/broadcast), web/package.json
- web-broadcast: web/app/broadcast/*, web/components/broadcast/*
- breaking (phase 2): backend/breaking.py, scripts/timed-breaking-news-run*

## CHANGELOG
- 13:20 initial contract (orchestrator)
- 13:55 `breaking.step` event data = {run_id, step, ms (duration of this step), ok, note}; final step also carries
  total_ms. Steps: call, interview, transcript, script, approval, tts, compose, on_air. Dashboard timer reads these.
  Shared web types: web/lib/types.ts, API helpers: web/lib/api.ts.
- 13:35 interviewer: Interview JSON from interviewer routes adds `url`, `path` (/interview/{id}), `intro`, `outro`,
  `interviewee_name`, `team`, `headline`. New route `POST /api/interviews/{id}/followup -> {question}`.
  `POST .../turn -> {ok, turn}`, `POST .../audio -> {ok, audio_path, url, asset_id}`. Event `interview.requested`
  data = {interview_id, channel, url, path}. A failed phone interview emits `interview.failed` and creates a new
  browser interview for the same story (new `interview.requested`). `service.fail(interview_id, error, status)`,
  `service.complete(interview_id)` (idempotent, fires `on_complete` once). Assets row for interview audio uses
  cache_key = interview id. See scripts/NOTES-interviewer.md and docs/POLYAI_AGENT_SETUP.md.
- 14:00 core: state/orchestrator/routes/segment landed.
  - state: extra allowed moves INVESTIGATING -> NEEDS_HUMAN, DRAFTED -> NEEDS_HUMAN, ON_AIR -> KILLED (pull off air).
    A third DRAFTED -> INVESTIGATING does not raise: it is rerouted to NEEDS_HUMAN (check the returned row's state).
    NEEDS_HUMAN -> INVESTIGATING resets the reinvestigation counter. -> APPROVED sets approved_version.
    AWAITING_APPROVAL -> DRAFTED clears approved_version. -> KILLED stores kill_reason. Event data:
    {from, to, actor, reason, reinvestigations, max_reinvestigations, rerouted_from?, approval_invalidated?}.
  - New route POST /api/stories/{id}/review (DRAFTED only): run the Editor now. Used for the seeded conflict story.
  - Invalid moves on approve/kill/edit/resolve return 409. Edit is refused in APPROVED, PRODUCING, ON_AIR, KILLED.
  - resolve 'draft' is a human override: NEEDS_HUMAN -> DRAFTED -> AWAITING_APPROVAL without another Editor pass
    (script written via editor.write_script or a safe template if empty). resolve 'investigate' starts an interview.
  - orchestrator extras: run_reporter(objective=None, trigger), run_editor(story_id, trigger), start_interview(story_id, why),
    add_source(...), human_override_draft(story_id, note), background(fn, *args). interview_completed also accepts a
    story still in DISCOVERED. Rule-based fallbacks run when reporter/editor modules are missing or raise
    (events carry data.fallback = true).
  - Segment has extra keys: script, script_version, narration_provider, built_at. /api/broadcast/queue returns ON_AIR
    stories only, ticker recomputed per request. Fallback visuals: any image under assets/ ("studio"/"fallback" first);
    fallback narration for the seed story: an audio file under assets/ with "narration" in its name.
  - config.AUTO_INTERVIEW (env HNN_AUTO_INTERVIEW=1): Reporter output starts interviews automatically. Default off.
  - Seed ids: tips t_seed01..05, stories s_seedconf (DRAFTED, conflicting sources) and s_seedair (ON_AIR).
- 14:25 ai: `llm.complete_json(model, system, user, schema_hint, *, schema=None, name, story_id, timeout, max_tokens, effort, retries)`
  and `llm.complete_text(model, system, user, *, name, ...)` (extra args keyword-only, raise `llm.LLMError`). `llm.available()`.
  `editor.review_story(story_id, revalidate=False)` performs its own transitions (DRAFTED -> AWAITING_APPROVAL | INVESTIGATING |
  NEEDS_HUMAN), sets `stories.questions` to the follow-up questions, calls `interviewer.service.start_interview` and emits
  `interview.requested` (data.followup=true). Result also carries `summary`, `claims`, `followup_questions`, `interview_id`.
  No key or model failure -> rule-based check (still refuses tip vs interview conflicts, data in editor_notes.rule_based). `stories.editor_notes` = {decision, summary, reasons, claims[{claim_id,
  text, kind, status, blocking, evidence[{source_id, relation, cite, at}]}], followup_questions, quote, quote_clip{interview_id,
  start, end}, kicker, ticker[], written_version}. `write_script` bumps `script_version`; `fast=True` never raises (template fallback).
  `reporter.run_reporter` returns only new or not-yet-interviewed story ids. `research.run_research()`, `research.pages()`.
  Env `HNN_NO_INTERVIEW=1` stops the editor placing follow-up calls (tests).
