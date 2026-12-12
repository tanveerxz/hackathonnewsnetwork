# Notes from breaking (15:10)

## For the orchestrator (action needed)
- RESTART the :8000 backend. The running worker dates from 13:33 and has not reloaded since (the --reload
  watcher looks stuck, probably on open SSE connections), so `/api/breaking/*` returns 404 there. After a restart
  the log must show `[app] mounted backend.breaking`. I did not touch that process. Verified instead on a scratch
  server (port 8011, HNN_DB_PATH=backend/data/test-breaking.db).
- Dry run after the restart (writes one BREAKING story to the live db, kill it afterwards if unwanted):
  `.venv/Scripts/python.exe scripts/timed-breaking-news-run.py --simulate --auto-approve 3`
- PUBLIC_BASE_URL must be the cloudflared https URL, otherwise the interview QR url is a bare path.
- No orchestrator.py change is required. breaking.py wraps three orchestrator functions at import time
  (`install_hooks()`), only for stories with breaking=1, everything else goes to the original function:
  - `interview_completed`: continues the breaking run (transcript, script, AWAITING_APPROVAL), no full Editor review.
  - `story_approved`: narration (10 s hard limit) + cached assets, no image generation, then ON_AIR.
  - `story_edited`: a human edit during approval goes straight back to AWAITING_APPROVAL (no 30 s Editor pass).
  If you prefer explicit code over wrapping, the equivalent change is three lines at the top of each function:
  `if story.get("breaking"): return importlib.import_module("backend.breaking").<_after_interview|_produce|...>`.
- Do not import `story_approved` / `interview_completed` by name (`from backend.orchestrator import x`) anywhere:
  the hooks rely on callers doing `orchestrator.x(...)` at call time (routes_core and interviewer.service do).

## web-control (optional, nothing blocking)
- `POST /api/breaking/start` accepts `{phone?, name?, channel?}` and, when the browser channel is used, also returns
  `interview_id`, `interview_url`, `interview_path`, `channel` so the QR can be shown at once. The `call`
  breaking.step event carries the same in `data.url` / `data.path` / `data.interview_id`.
- `GET /api/breaking/{run_id}` -> `{status: running|awaiting_approval|done|failed|killed, steps: [{step, start_ms,
  end_ms, ms, running, ok, note, budget_ms}], current_step, elapsed_ms, total_ms, within_budget, story_state,
  headline, script, interview: {id, channel, status, url, path, answers, audio}}`. `GET /api/breaking` lists runs.
- The dashboard button sends `{}`: the judge is then called "A judge". Send `name` to put the judge's name in the
  script and lower third.

## ai (optional)
- `editor._write_fast` template cuts the quote at 160 characters with "...", which reads badly aloud. breaking.py
  uses its own whole-sentence template when no model key is set, and the Editor fast path when there is one.

## media (optional)
- `assets/fallback/` has no images, so breaking segments air with `visual_urls: []`. Any studio image dropped
  there is picked up without code changes.

## Behaviour worth knowing
- Narration is prewarmed as soon as the script is written, while the human reads it. Nothing airs before approval.
- A failed or unanswered phone call: the interviewer creates a browser interview, the run follows it and emits a
  system event with the link. The run waits up to 15 minutes for an interview, then marks itself failed.
- Run state lives in `breaking_runs.steps`, so a backend reload mid-run does not lose it: completing the interview
  or approving still continues the run through the hooks.
