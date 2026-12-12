# Media notes
- Add `/files/assets/` static mount is already in contract; compose.resolve() maps /files/media and /files/assets URLs to local files.
- Segment fields used by compose: headline, kicker, satire, lower_third, ticker, visual_urls, narration_url, interview_audio_url, interview_clip{start,end}.
- Run prerender: `.venv/Scripts/python.exe -m scripts.prerender` (steps: logo theme images intro fallback; --force to redo).
- tts.narrate returns url=None when FAL fails: web-broadcast should use speechSynthesis.
