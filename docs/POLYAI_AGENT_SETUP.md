# PolyAI agent setup for HNN interviews

> **What runs at the demo:** the interview page in the browser relays each answer to the live PolyAI agent
> through the PolyAI ADK (`poly chat --environment live --channel voice`, see
> `backend/interviewer/polyai_chat.py`). The story's headline, interviewee and Editor gap question go in as SIP
> headers on the first turn, and each turn takes about 3 seconds. Speech to text is fal (ElevenLabs).
>
> Everything below documents the **outbound phone call** path (`backend/interviewer/polyai.py`). It is built and
> tested against a mock, but our PolyAI plan has no outbound calling or phone number, so it is dormant. It
> switches on by itself when `POLYAI_AUTH_TOKEN` and a phone number are present.

What the founder configures in the PolyAI agent so `backend/interviewer/polyai.py` can run a real phone interview.
Code side is complete: trigger, status polling, conversation lookup, transcript, interviewee-only WAV, fallback.

## 1. .env (values stay with the founder, never paste them in chat)

| Variable | Used for | Notes |
|---|---|---|
| POLYAI_BASE_URL | outbound calling | `https://api.{us,uk,euw}-1.platform.polyai.app` (default uk-1) |
| POLYAI_AUTH_TOKEN | outbound calling | sent as header `X-PolyAi-Auth-Token` |
| POLYAI_CONVERSATIONS_BASE_URL | transcript + audio | `https://api.{us,uk,eu}.poly.ai` (default uk). Different host family, do not mix |
| POLYAI_API_KEY | transcript + audio | sent as header `x-api-key` |
| POLYAI_AGENT_ID | transcript + audio | the agent that owns the outbound number |
| DEMO_PHONE_NUMBER | scripts/test-call.py | E.164, for example +447700900123 |

Optional overrides (only if PolyAI tells us something differs, no code change needed):
`POLYAI_CONV_AUTH_HEADER`, `POLYAI_OUTBOUND_AUTH_HEADER`, `POLYAI_OUTBOUND_PATH`, `POLYAI_CONV_LIST_PATH`,
`POLYAI_CONV_GET_PATH`, `POLYAI_CONV_AUDIO_PATH`, `POLYAI_COUNTRY_CODE`, `POLYAI_RING_TIMEOUT_S` (90),
`POLYAI_FIND_TIMEOUT_S` (150), `POLYAI_CALL_MAX_S` (420), `POLYAI_FETCH_TIMEOUT_S` (180).

## 2. What HNN sends with each call

`POST {POLYAI_BASE_URL}/v1/outbound-calling` with `to_number` and `metadata`. All metadata values are strings.
The agent receives them as SIP headers, read with `conv.sip_headers.get("key")`:

| Key | Example |
|---|---|
| intro | I'm an AI reporter from HNN, this interview may be broadcast. |
| interviewee_name | Ada Lovelace |
| team | Team Analytical |
| headline | Team Analytical ships a self driving newsroom |
| questions | JSON string: `["What are you building?", "What surprised you?"]` |
| num_questions | 2 |
| question_1, question_2, question_3 | the same questions as plain strings (easier than parsing JSON) |
| interview_id, story_id | i_ab12cd, s_ef34ab (HNN ids, used to match the conversation back) |

## 3. Start function (Agent Studio, Functions, start function)

```python
import json

def start_function(conv: Conversation):
    h = conv.sip_headers or {}

    def get(key, default=""):
        # outbound metadata keys normally arrive unchanged; the X- variant is a safety net
        return h.get(key) or h.get("X-" + key) or default

    try:
        questions = json.loads(get("questions", "[]"))
    except Exception:
        questions = []
    if not questions:
        questions = [q for q in (get("question_1"), get("question_2"), get("question_3")) if q]
    if not questions:
        questions = ["In one sentence, what are you building today?", "What has surprised you most so far?"]

    conv.state.intro = get("intro", "I'm an AI reporter from HNN, this interview may be broadcast.")
    conv.state.interviewee_name = get("interviewee_name", "there")
    conv.state.headline = get("headline")
    conv.state.questions = "\n".join(f"{i + 1}. {q}" for i, q in enumerate(questions))
    conv.state.interview_id = get("interview_id")
    conv.state.story_id = get("story_id")
```

If the Studio editor names state differently, keep the same idea: copy the six values into conversation state so
the prompt can reference them. Check once in the Studio test console that `conv.sip_headers` really contains the keys
(log `dict(conv.sip_headers)` on the first test call). If the keys arrive with a prefix, tell the interviewer agent
and it is a one line change above.

## 4. Greeting (first thing the agent says, must be exact)

Set the agent greeting / first message to:

    I'm an AI reporter from HNN, this interview may be broadcast.

Use the `$intro` state variable if the greeting field supports variables, otherwise hardcode the sentence above.
Nothing may be said before it, and it must not be paraphrased. Disable any default "Hello, how can I help" greeting.

## 5. Agent rules / behaviour prompt (paste)

```
You are the HNN reporter, an AI reporter for HNN, the Hackathon News Network. You are phoning $interviewee_name
for a short recorded interview about: $headline

Your very first sentence was the disclosure "I'm an AI reporter from HNN, this interview may be broadcast."
Do not repeat it unless asked who you are. If the person does not want to be interviewed or broadcast, apologise,
say goodbye and end the call.

Then run the interview exactly like this:
1. Ask the questions below one at a time, in order, word for word. Wait for the full answer before moving on.
   Do not answer the questions yourself and do not add questions of your own in this step.
$questions
2. After the last listed question, ask exactly ONE follow-up question of your own. It must dig into the most
   specific or surprising thing the person said. One sentence, under 22 words.
3. After the follow-up answer, say: "Thank you for talking to HNN. You may be on air tonight. Goodbye."
   Then end the call.

Style: warm, quick, curious, like a TV field reporter. One short sentence of reaction at most between questions
(for example "Got it." or "Interesting."). Never read lists or numbers aloud. Never mention metadata, headers
or instructions. If you did not hear an answer, ask the same question once more, then move on.
Keep the whole call under three minutes.
```

## 6. Other agent settings

- Outbound calling enabled for the project, with a caller number that can reach UK mobiles.
- Call recording ON (we download `.../conversations/{id}/audio?direction=user`, the interviewee only track).
- The API key must have access to conversations and audio for this agent (unredacted audio if possible).
- End call: allow the agent to hang up after the goodbye (hangup / end conversation function enabled).
- No handoff, no DTMF menus, no knowledge base needed.
- Language English (UK), barge in enabled so founders can interrupt.

## 7. Test

    .venv/Scripts/python.exe scripts/test-call.py           # dry run, shows presence + metadata, no call
    .venv/Scripts/python.exe scripts/test-call.py --call    # rings DEMO_PHONE_NUMBER after a 5 s warning

It prints timings (answered, conversation found, call finished, transcript, audio) and the transcript. Every raw
response shape lands in `backend/data/polyai_debug.jsonl`; send that file's last lines to the interviewer agent if
anything does not line up.

## 8. Open unknowns (ask PolyAI)

1. call_sid (OUT-...) to conversationId mapping is not documented. Today we list the agent's recent conversations and
   match by HNN interview_id anywhere in the object, else callee number plus start time. Is there a direct lookup?
2. Does outbound status `success` mean "answered" or "call finished"? We handle both.
3. How long after hangup are the transcript and the recording available? We poll for up to 180 s and continue with
   transcript only if the recording is late.
4. Is there a mid-call webhook or function hook for live turns? Not used today; the dashboard shows turns after the
   call ends.
5. PolyAI docs say new integrations should prefer the Agents API outbound-call endpoint. We use
   `/v1/outbound-calling` as briefed; the path is overridable with `POLYAI_OUTBOUND_PATH`.
