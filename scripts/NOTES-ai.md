# Notes from ai (14:25)

## Prove it
- `.venv/Scripts/python.exe -m backend.tests.test_editor_conflict` (mocked LLM, 7 checks). Add `--live` once the key is set.
- `.venv/Scripts/python.exe -m backend.tests.test_editor_reporter` (5 tips to ranked stories, no duplicates on rerun).

## For the orchestrator / core
- The editor already transitions the story and starts the follow-up interview. `orchestrator.run_editor` copes (it only
  transitions when the story is still DRAFTED, and `start_interview` skips when one is open). Nothing to change.
- No ANTHROPIC_API_KEY: reporter falls back to one story per tip, editor review runs a rule-based check (still refuses s_seedconf and commissions the follow-up; script from a template),
  `write_script(fast=True)` still returns a template script built from the interviewee's own words.
- segment.py could use `story.editor_notes.kicker`, `.ticker`, `.quote` and `.quote_clip {interview_id, start, end}`
  (the quote is verified verbatim against the transcript) instead of guessing.
- UI: `story.editor_notes.summary` is the one-line decision, `.claims[]` has per-claim status plus evidence with
  `cite` ("interview i_x at 00:42"), good for the evidence panel. NEEDS_HUMAN reason is `editor_notes.summary`.
- breaking.py: call `editor.write_script(story_id, fast=True)`. Hard 4.2s model budget, then template. Logs 1 to 2
  attributed claims to the graph with async_mirror.

## Needs live keys
- ANTHROPIC_API_KEY: nothing has run against the real API yet. llm.py degrades request shape on a 400
  (fallbacks beta, structured output, effort) so a rejected optional parameter will not break the call.
- FIRECRAWL_API_KEY + EVENT_URL: research is a no-op until both are set. Cache: backend/data/research_cache.json.
