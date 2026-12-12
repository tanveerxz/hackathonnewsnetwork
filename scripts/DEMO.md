# HNN demo runbook, 19:00 (rehearse 18:15 to 19:00)

All commands from the repo root in Git Bash. `PY=.venv/Scripts/python.exe`

## A. Screens, clicks, keys
Display: Win+P, **Duplicate**. The projector shows exactly what the laptop shows. Switch with Alt+Tab.
- **Window 1 (Chrome): `localhost:3000/broadcast`**. SPACE = go live (also pause), F = fullscreen, N = next story.
- **Window 2 (Chrome), tabs in this order, Ctrl+1/2/3:**
  1. `localhost:3000/` mission control. 2. `<tunnel>/qr`. 3. `localhost:8080` TuringDB, graph `hnn`, query pre-run:
  `MATCH (src:Source)-[ev]->(c:Claim {status: "contradicted"})-[about:ABOUT]->(s:Story {id: "s_seedconf"}) RETURN src, ev, c, about, s`
- **Window 3: Git Bash**, with the browser-interview command from section D already typed, not run.
- Mission control: click a monitor on the wall to load it in Preview (tabs Evidence, Script, Interview).
  **TAKE** = press to arm, press again within 5 s. **Breaking news** = press, then **Confirm breaking** within 4 s.
  Other keys: Send to editor (DRAFTED), Request interview, Edit, Kill, Resolve (Investigate, Draft anyway, Kill story).
- The Breaking button calls `DEMO_PHONE_NUMBER`. It must be the consenting judge's number (you edit `.env`).
  Ask the judge before 18:45, on the record, and ask them to answer on speaker.

## B. Pre-demo checklist
1. 18:15 `bash scripts/start-all.sh` (TuringDB, tunnel, backend, web). New tunnel URL each run: reload `/qr` after.
2. Clear test data, **only before real tips matter** (it deletes every tip): `bash scripts/seed-demo.sh --reset`
   Later, to re-arm only the conflict story (keeps tips): `bash scripts/seed-demo.sh`
3. Clean graph: `bash scripts/turingdb-start.sh --reset` then `$PY -m backend.graph` (replays SQLite).
4. Put `/qr` on the projector while people sit down. You need at least one real tip from the room.
5. Prepare the TAKE story: click a real tip's monitor, Request interview, answer on your own phone.
   If it lands in NEEDS_HUMAN, press Draft anyway. Leave it AWAITING_APPROVAL, do not take it.
6. Dry run the breaking path (writes one BREAKING story, Kill it after):
   `$PY scripts/timed-breaking-news-run.py --simulate --auto-approve 3`. Write the total here: ____ s.
   Real call test to your own phone: `$PY scripts/test-call.py --call`
7. Check that Window 1 cuts to BREAKING while it sits behind Window 2. If it does not, press N on stage.
8. Backups: `$PY -m scripts.prerender` (needs FAL_KEY) then `$PY scripts/export-bulletin.py`.
9. 18:50 `$PY scripts/preflight.py`. Fix reds. Ambers: s_seedconf must be DRAFTED, one story ready for TAKE.
10. 18:55 Window 1: SPACE, F. Volume up. Phone on Do Not Disturb. Close everything else.

## C. The 3 minute pitch
| Time | Do | Say | Scores |
|---|---|---|---|
| 0:00 | Window 1 already live and fullscreen | "This is HNN, the Hackathon News Network. That bulletin was researched, interviewed and narrated by agents. I only did one thing: I said yes." | Broadcast 25% |
| 0:15 | Alt+Tab to mission control | "This is the control room. Agents take tips, rank stories, call founders and check every claim. Top left is my objective. Every decision they make logs here, live." | AI-native ops |
| 0:30 | Point at the newest tip in the log (bottom right). Ctrl+2 for the QR, Ctrl+1 back | "These tips came from this room, tonight, through that QR. The Reporter turned them into leads. The Pager Pigeon lead is seed data, I planted it to show you the next part." | Real tips 10% |
| 0:45 | Click the Pager Pigeon monitor. Click **Send to editor**. Evidence tab | "A tip says they built it in 4 hours. The founder says on the record they started last week. Watch the Editor: it refuses to publish and commissions a follow-up interview. I did not ask it to." | Feedback loop 20% |
| 1:00 | Ctrl+3, TuringDB | "The evidence graph, in TuringDB. One claim, two sources. One supports, one contradicts. That edge is why the story is blocked." Ctrl+1 | Sponsors 5% |
| 1:10 | Click the ready story. **TAKE, TAKE** | "This one passed. Every claim has a source. It still does not air until I press TAKE." | Human control 15% |
| 1:20 | **Breaking news, Confirm breaking**. Clock starts | "Now live. [Judge] agreed to be called. An AI reporter is ringing their phone. Clock is running, target two minutes to air." Then be quiet and let the room hear the call | AI interview 25% |
| 2:10 | Script appears in Preview. Read it. **TAKE, TAKE** | "Transcript, script, attributed opinion only. I read it. I approve it." | Human control |
| 2:30 | Alt+Tab to Window 1 (N if it has not cut) | "On air. [read the clock]. Call to broadcast, one human decision." | Broadcast |
| 2:50 | Stay on the broadcast | "Agents did the work. Nothing aired without me. That is AI-native operations: they run the newsroom, I stay the editor." | Theme |

Running long: drop the 1:00 TuringDB beat. Call still ringing at 1:50: go to ladder step 1.

## D. Fallback ladder (do the action, say the line, keep going)
1. **No answer.** Window 3, run: `curl -s -X POST localhost:8000/api/breaking/start -H "Content-Type: application/json" -d '{"channel":"browser","name":"Volunteer"}'`
   Click the new BREAKING monitor, Interview tab, QR. Volunteer scans, or open the link on the laptop and they speak
   into it. Kill the first run's story. "No answer, that is live TV. Same AI reporter, in the browser. Who wants to be on the news?"
2. **Outbound call fails.** The run creates a browser interview by itself. Interview tab, QR, same as 1.
   "The phone line failed, so the newsroom fell back to a browser interview on its own."
   Phone speech recognition misbehaves: add `?stt=0` to the link and type the answer.
3. **TTS slow.** Do nothing. After 10 s the bulletin uses browser speech. "fal narration timed out, so this segment is read by the browser voice. The script is the one I approved."
4. **TuringDB down** (lamp shows Graph sqlite). Stay in mission control, Evidence tab. "The visualiser is down. Same evidence, from the SQLite copy every write goes to first."
5. **Tunnel down.** Join the laptop to your phone hotspot, `bash scripts/start-all.sh`, reload `/qr`.
   No time: open `localhost:3000/tip` on the laptop, a volunteer types. "The venue wifi beat us, so tips come in on this laptop."
6. **Everything fails.** `localhost:3000/broadcast?fallback=1`, SPACE. It shows a PRE-RECORDED BULLETIN badge.
   "The live system is down. This is a pre-recorded bulletin, labelled satire, made by the same pipeline earlier today."
7. **No web server at all.** `start backend/data/media/bulletin.mp4` (also `assets/fallback/bulletin.mp4`). Same honest line.
Never use `/broadcast?demo=1` in front of judges unless you say it is a mock rundown.

## E. Judge questions
- **Hallucinated claims?** The Editor extracts every factual claim and links it to sources: a tip, a web page, or a
  transcript timestamp. A contradicted or unsupported claim blocks the story and triggers a follow-up interview,
  twice at most, then it escalates to me. Quotes are checked verbatim against the transcript. Breaking news airs
  attributed opinion only.
- **What does the human control?** The objective, and every exit: TAKE, Edit, Kill, Resolve. Nothing reaches air
  without TAKE. My edit cancels the approval and the Editor revalidates. I can pull a story off air.
- **Why AI-native operations?** The agents run the whole operation: intake, ranking, calls, verification, production.
  The human is the editor in chief, not the operator. Every agent decision is logged with its evidence.
- **Latency?** Budget in seconds: call 8, interview 30, transcript 7, script 5, approval 5, narration 10, compose 8.
  Under 120 in total, on the on-screen clock. Narration is prewarmed while I read the script. Rehearsal: ____ s.
- **Real vs simulated?** Real: tips from the room, the AI interview (PolyAI call or browser), transcript, claim
  checking, the Editor's decisions, fal narration, my approval. Seed data: the Pager Pigeon and Meeting Assassin
  stories and five seed tips, synthetic, there so the conflict loop is visible in 30 seconds. The anchor is a
  generated, fictional face. Fallback segments are labelled satire and pre-recorded.
- **Sponsors?** PolyAI places the call. fal makes narration and visuals. TuringDB holds the evidence graph. Firecrawl
  researches the event page.
