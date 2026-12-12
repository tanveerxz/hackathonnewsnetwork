# HNN: Hackathon News Network

An autonomous newsroom that investigates, interviews and broadcasts, while a human keeps editorial control.

Built at Orchestra (Stacksquare) at Entrepreneurs First, London, 12 December 2026.

## How a story moves

1. **Tip in.** Anyone scans the QR and sends a tip from their phone. They watch it move through the newsroom live.
2. **Reporter** (Claude) turns tips into ranked stories with a headline, an angle and the one question that matters.
3. **Web research** (Firecrawl search) finds independent coverage of the subject, not the tipster's word.
4. **Editor fact check** (Claude) maps every claim to evidence. Publishing rules are applied in code, not by the model:
   - a fact needs a source that is not the tip itself
   - a founder's own funding, valuation or user numbers count only as "founder says"
   - web spellings and figures beat speech recognition
   - anything contradicted blocks the story
5. **Interview, only when needed.** If a gap remains, the tipster gets a button for one question, asked live by a PolyAI voice agent in the browser (about 30 seconds).
6. **Editor verdict.** One interview per story. Anything still open goes to the producer, never to another call.
7. **The human.** The producer presses TAKE or KILL in the control room. Nothing airs without that press.
8. **Broadcast.** fal builds narration (ElevenLabs) and visuals (FLUX) in about 10 seconds. The segment plays on a rolling news channel.

Claims, sources and evidence links are mirrored into a TuringDB graph.

## Stack

- **Backend:** FastAPI, SQLite, Server-Sent Events, background threads
- **Web:** Next.js 16 (control room, tip line, interview page, broadcast)
- **Anthropic:** Claude for the Reporter, Editor and research planning
- **PolyAI:** voice interviewer via the ADK
- **fal:** TTS, speech to text and images
- **Firecrawl:** web and news search
- **TuringDB:** the evidence graph

## Run it

```bash
cp env.example .env           # add your own keys
python -m venv .venv && .venv/Scripts/pip install -r backend/requirements.txt
.venv/Scripts/python -m uvicorn backend.app:app --port 8000
cd web && npm install && npm run dev   # http://localhost:3000
```

Routes:

| Route | What it is |
|---|---|
| `/` | Control room |
| `/tip` | Tip line |
| `/qr` | QR code for the tip line |
| `/broadcast` | Broadcast channel |
| `/interview/<id>` | Interview page |

`python scripts/preflight.py` checks keys, services and demo state.
