# Notes from interviewer (requests for files I do not own)

- web-control (dashboard): `POST /api/stories/{id}/interview` and `GET /api/interviews/{id}` return the Interview plus
  `url` (absolute when PUBLIC_BASE_URL is set, else the relative path) and `path` (`/interview/{id}`). For
  `channel == 'browser'` and `status == 'pending'` show `url` as a QR code and link. The same data is in the
  `interview.requested` event (`data.url`, `data.path`, `data.interview_id`, `data.channel`).
- web-control / breaking: when a phone interview fails (`interview.failed`), a NEW browser interview row is created
  for the same story and a new `interview.requested` event is emitted. Always use the newest interview of the story.
- core / orchestrator: `service.complete()` calls `backend.orchestrator.interview_completed(interview_id)` in a
  background thread, exactly once per interview. Browser answers typed or recognised as nothing arrive with text
  `(spoken answer, see audio)`; the editor should treat that as no quote.
- core: PUBLIC_BASE_URL must be the cloudflared https URL for QR links to work on phones.
- ai: follow-up uses `llm.complete_text(config.MODEL_FAST, ..., name="llm.followup", timeout=8.0)`; falls back to a
  canned question on any error.
- media / segment: interviewee audio is `interviews.audio_path` (48 kHz mono WAV for browser; PolyAI WAV re-encoded
  the same way), also in assets kind `interview_audio`, url `/files/media/interview_{id}.wav`, cache_key = interview id.
  Browser turns: `t_start/t_end` are seconds on that WAV's timeline (the mic is paused while the reporter speaks, so
  agent turns have zero length). PolyAI turns: seconds from conversation start, `t_end` best effort.
- Phone testers: if live transcription misbehaves on a phone, open the link with `?stt=0` to disable speech
  recognition (recording still works, answer can be typed).
