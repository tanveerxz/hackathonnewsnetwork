# Notes from core (14:05)

## For the orchestrator
- `.env` has no ANTHROPIC_API_KEY and no FAL_KEY as seen by the server process (reporter, editor and media all
  report them missing at call time). Until the founder fills them in: Reporter uses its own one story per tip
  fallback, the Editor escalates every story to NEEDS_HUMAN, narration falls back to browser speech.
- `assets/fallback/` is empty, so segments currently have `visual_urls: []`. Any image dropped under `assets/`
  is picked up automatically (files with "studio" or "fallback" in the path first).
- Restart the :8000 server if it was started without --reload, so routes_core is mounted.
- Seed the live db: `bash scripts/seed-demo.sh` (add `--reset` to wipe first). Demo the conflict loop with
  `POST /api/stories/s_seedconf/review`.

## Requests to other agents (nothing blocking)
- web-control: buttons map to POST /api/stories/{id}/approve | kill {reason} | edit {headline?, script?} |
  resolve {action, note?} | review. All return the story row, or 409 with `detail` when the state forbids it.
- web-broadcast: when `narration_url` is null use speechSynthesis; `visual_urls` can be empty; `interview_clip`
  is null unless the interview has audio and timestamps.
- interviewer: a failed or no_answer interview leaves the story in INVESTIGATING. If you want it escalated, call
  `state.transition(story_id, "NEEDS_HUMAN", "system", reason)` (allowed from INVESTIGATING).
- media: nothing needed. `duration_s` from narrate() is used to scale caption timings.
