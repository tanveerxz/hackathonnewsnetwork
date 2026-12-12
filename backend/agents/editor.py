"""Editor agent: the gate between reporting and air.

review_story(story_id) -> {'decision': 'draft_ok'|'reinvestigate'|'needs_human', 'reasons': [...], ...}
write_script(story_id, fast=False) -> str

How a review works:
1. Collect the material for the story (tips, interview turns with timestamps, web pages) as numbered items.
2. MODEL_EDITOR extracts claims and says which items support or contradict each one. That is all the model
   decides. It never decides whether to publish.
3. The verdict is computed here, in code, from the evidence graph:
     attributed opinion ("X says ...") + one source  -> supported, publishable
     fact + at least one supporting source, no contradicting source -> supported, publishable
     fact with a contradicting source -> contradicted, BLOCKS
     fact with no source, or only the tip behind it -> unverified, BLOCKS
4. Nothing blocks: write the script, DRAFTED -> AWAITING_APPROVAL, return draft_ok.
   Something blocks: DRAFTED -> INVESTIGATING with a concrete reason and a new follow-up interview whose
   questions target the conflict. After state.MAX_REINVESTIGATIONS refusals: NEEDS_HUMAN.
Every decision is emitted as an `editor.decision` event with evidence ids, not model reasoning.
"""
import json
import os
import re
import time

from backend import config, db, events, graph, llm, research

MAX_REINVESTIGATIONS = 2
# one interview per story by default: after it, open gaps go to the producer, not to another call
MAX_INTERVIEWS = int(config.env("HNN_MAX_INTERVIEWS", "1") or 1)

# ---------------------------------------------------------------- prompts
REVIEW_SYSTEM = """You are the Editor at HNN (Hackathon News Network), a funny but scrupulously fair live \
newsroom covering a hackathon. Right now your job is verification, not writing. You map claims to evidence. \
You do not decide whether the story runs: the newsroom applies its publishing rules to your evidence map.

You get numbered material items (tips, interview turns with timestamps, web pages). Extract the 3 to 8 claims \
the story depends on, the headline claim first.

kind:
- "fact": an assertion about the world that HNN would state in its own voice (numbers, timings, who built \
what, whether something works, firsts and records).
- "opinion": a view, boast, feeling, joke or prediction that HNN would only report as attributed speech. \
Set speaker to the person who said it and phrase the text as "<Speaker> says ...".

Evidence:
- supports: ids of items that directly back the claim. contradicts: ids of items that directly conflict with it.
- Only cite an item that really contains the point. Interviewer questions are context, never evidence.
- When two sources disagree on a factual point (a tip says one thing and the interviewee or a web page says \
another), record ONE fact claim for the disputed assertion as it was originally made, with both supports and \
contradicts filled in. Do not pick a winner. Do not soften a disputed fact into an opinion to get it through, \
and do not leave it out.
- A checkable fact with no item behind it gets empty supports.
- Self-interested numbers need an independent source. Funding, valuation, revenue, user counts, investor names \
and records that only the interviewee (or the tipster) asserts about their own company are NOT supported by \
that person's word: cite their item in neither list, so the claim stays unsupported, and add an attributed \
opinion claim ("<Speaker> says ..."). A web page from a publication or the company's own public site counts \
as a source for these.
- Interview transcripts come from speech recognition and contain misheard names and numbers. When a web item \
gives the correct spelling of a company, person or investor, or a precise figure, write the claim with the \
web item's spelling and figure. If the interviewee's figure or name clearly differs from the web item, record \
the claim as the interviewee stated it with the web item in contradicts.
- If a HUMAN-EDITED DRAFT is included, extract every factual claim the draft makes. Draft claims with nothing \
behind them in the material get empty supports.

Only extract claims the tip, the interview or the draft actually make about the world. A story's angle or headline framing (for example whether it is linked to the hackathon) is not a claim to verify unless a source asserts it. \
Earlier claims: if EARLIER CLAIMS are listed and you are judging the same claim again, reuse its claim_id. \
If an answer in a FOLLOW-UP interview explicitly settles an earlier conflict, keep the earlier claim with its \
contradicts, set superseded to true and resolved_by to the follow-up item ids, and add a new corrected claim \
supported by that answer. Never set superseded without a follow-up answer that settles it.

followup_questions: if any fact is contradicted or unsupported, write 2 to 3 short questions for the interview \
target that would settle exactly those points. Name the conflict plainly and fairly ("Your tip said four hours, \
on our call you said three weeks. Which is it?"). Speakable in one breath. Empty list if nothing is disputed.

note: one short sentence per claim stating what the evidence shows. A verdict, not your thinking.
Never use em dashes."""

REVIEW_HINT = """{"claims": [{"claim_id": "earlier claim id or null", "text": "str", "kind": "fact|opinion",
 "speaker": "name or null", "supports": ["M3"], "contradicts": ["M1"], "superseded": false, "resolved_by": [],
 "note": "str"}], "followup_questions": ["str"]}"""

_S = {"type": "string"}
_SN = {"type": ["string", "null"]}
_SL = {"type": "array", "items": _S}
REVIEW_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["claims", "followup_questions"],
    "properties": {
        "claims": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["claim_id", "text", "kind", "speaker", "supports", "contradicts", "superseded",
                         "resolved_by", "note"],
            "properties": {"claim_id": _SN, "text": _S, "kind": {"type": "string", "enum": ["fact", "opinion"]},
                           "speaker": _SN, "supports": _SL, "contradicts": _SL,
                           "superseded": {"type": "boolean"}, "resolved_by": _SL, "note": _S}}},
        "followup_questions": _SL},
}

SCRIPT_SYSTEM = """You write anchor copy for HNN (Hackathon News Network): a hackathon covered with the \
gravity of a cable evening news bulletin. Dry, quick, funny, and fair to the people in it.

Hard rules:
- Use ONLY the cleared claims you are given. Facts may be stated plainly. Attributed opinions must stay \
attributed ("she says", "according to Ben"). Nothing else may be asserted, implied or embellished: no invented \
numbers, names, outcomes or reactions. Jokes must come from framing and tone, not from new facts.
- Length: 110 to 150 words, a 45 to 60 second read. Short sentences written for the ear. One anchor voice.
- Open with a hook, land one good joke, end with a sign-off line.
- If interviewee lines are provided, include exactly one short direct quote (under 20 words), word for word, \
attributed to the speaker. Return it in "quote" exactly as spoken.
- If the story is marked satire, the first sentence must say it is satire.
- No stage directions, no emoji, no hashtags, no em dashes. Spell out symbols so it can be read aloud.
Also return a kicker (BREAKING, EXCLUSIVE or DEVELOPING) and 3 short ticker lines drawn only from cleared claims."""

SCRIPT_HINT = """{"script": "str", "quote": "verbatim interviewee words or null",
 "kicker": "BREAKING|EXCLUSIVE|DEVELOPING", "ticker": ["str", "str", "str"]}"""

SCRIPT_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["script", "quote", "kicker", "ticker"],
    "properties": {"script": _S, "quote": _SN,
                   "kicker": {"type": "string", "enum": ["BREAKING", "EXCLUSIVE", "DEVELOPING"]}, "ticker": _SL},
}

FAST_SYSTEM = """You write BREAKING NEWS anchor copy for HNN (Hackathon News Network), seconds after a phone \
interview ended. Dry, quick, a little funny, fair.
- 50 to 65 words, about a 25 second read. Start with "Breaking news".
- Everything of substance must be attributed to the interviewee ("she says", "he told HNN"). State nothing as \
established fact except that HNN spoke to them just now.
- Include one short direct quote, word for word, from the interviewee lines.
- No em dashes, no emoji, no stage directions.
Also return up to 2 claims you used, each as an attributed opinion: text "<Speaker> says ...", and item, the \
id of the interviewee line it came from."""

FAST_HINT = """{"script": "str", "quote": "verbatim interviewee words or null",
 "claims": [{"text": "str", "item": "M2"}]}"""


# ---------------------------------------------------------------- helpers
def _mmss(t) -> str | None:
    try:
        t = float(t)
    except (TypeError, ValueError):
        return None
    return f"{int(t // 60):02d}:{int(t % 60):02d}"


def _short(text: str, n: int = 80) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[: n - 3] + "..."


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def _notes(story: dict) -> dict:
    n = story.get("editor_notes")
    return n if isinstance(n, dict) else {}


def _transition(story_id: str, to_state: str, reason: str, data: dict | None = None) -> dict | None:
    try:
        from backend import state
        return state.transition(story_id, to_state, "editor", reason, data)
    except Exception as e:  # noqa: BLE001
        events.emit("system", f"Editor could not move story to {to_state}: {e}", story_id)
        return None


def _material(story: dict) -> list[dict]:
    """Numbered evidence items. Each: {mid, kind, ref, timestamp, t_end, speaker, text, citable, label}."""
    sid = story["id"]
    items: list[dict] = []

    def add(**it):
        it["mid"] = f"M{len(items) + 1}"
        items.append(it)

    seen: set = set()
    for s in db.all("sources", "story_id=? AND kind='tip'", (sid,), "created_at, rowid"):
        tip = db.get("tips", s["ref"]) if s.get("ref") and s["ref"] not in seen else None
        seen.add(s.get("ref"))
        if not tip and s.get("ref") and s.get("excerpt") and not db.get("tips", s["ref"]):
            add(kind="tip", ref=s["ref"], timestamp=None, t_end=None, speaker="anonymous tipster", text=s["excerpt"],
                citable=True, label=f"TIP {s['ref']}")
        if tip:
            who = tip.get("name") or "anonymous"
            org = ", ".join(x for x in (tip.get("team"), tip.get("project")) if x)
            add(kind="tip", ref=tip["id"], timestamp=None, t_end=None, speaker=who, text=tip.get("tip") or "",
                citable=True, label=f"TIP {tip['id']} from {who}{' (' + org + ')' if org else ''}")

    interviews = [iv for iv in db.all("interviews", "story_id=?", (sid,), "created_at, rowid")
                  if isinstance(iv.get("transcript"), list) and iv["transcript"]]
    target = story.get("target_name") or "the interviewee"
    for n, iv in enumerate(interviews):
        tag = "INTERVIEW" if n == 0 else "FOLLOW-UP INTERVIEW"
        for turn in iv["transcript"]:
            text = (turn.get("text") or "").strip() if isinstance(turn, dict) else ""
            if not text:
                continue
            is_guest = turn.get("speaker") == "interviewee"
            at = _mmss(turn.get("t_start"))
            add(kind="interview", ref=iv["id"], timestamp=turn.get("t_start"), t_end=turn.get("t_end"),
                speaker=target if is_guest else "HNN interviewer", text=text, citable=is_guest,
                followup=n > 0, created_at=iv.get("created_at"),
                label=f"{tag} {iv['id']}{' at ' + at if at else ''}, "
                      + (f"{target} (interviewee) says" if is_guest else "HNN interviewer asks (context only)"))

    web_seen: set = set()
    for s in db.all("sources", "story_id=? AND kind='web'", (sid,), "created_at, rowid"):
        if s.get("ref") not in web_seen and s.get("excerpt"):
            web_seen.add(s.get("ref"))
            add(kind="web", ref=s["ref"], timestamp=None, t_end=None, speaker=None, text=s["excerpt"],
                citable=True, label=f"WEB {s['ref']}")
    try:
        for p in research.pages()[:3]:
            if p["url"] not in web_seen:
                add(kind="web", ref=p["url"], timestamp=None, t_end=None, speaker=None,
                    text=(p.get("markdown") or "")[:1500], citable=True,
                    label=f"WEB {p['url']} ({p.get('title') or 'untitled'})")
    except Exception:  # noqa: BLE001
        pass
    return items


def _render(items: list[dict]) -> str:
    return "\n".join(f"[{it['mid']}] {it['label']}: \"{it['text']}\"" for it in items) or "(no material)"


def _source_for(story_id: str, item: dict, cache: dict, async_mirror: bool = False) -> str:
    """Graph source id for a material item. One source per (kind, ref, timestamp) per story."""
    ts = None if item.get("timestamp") is None else str(item["timestamp"])
    key = (item["kind"], item["ref"], ts)
    if not cache:
        for s in db.all("sources", "story_id=?", (story_id,)):
            cache.setdefault((s["kind"], s["ref"], s.get("timestamp")), s["id"])
    if key not in cache:
        cache[key] = graph.add_source(story_id, item["kind"], item["ref"], item.get("timestamp"),
                                      item["text"][:300], speaker=item.get("speaker"), async_mirror=async_mirror)
    return cache[key]


def _cite(item: dict) -> str:
    """Human-readable evidence pointer: 'interview i_ab12 at 00:42', 'tip t_9f', 'web https://...'."""
    at = _mmss(item.get("timestamp"))
    return f"{item['kind']} {item['ref']}" + (f" at {at}" if at else "")


# ---------------------------------------------------------------- rule-based fallback
_DENIALS = ("honestly", "actually", "not true", "not really", "that's not", "that is not", "no,", "last week",
            "weeks", "months", "already running", "already built", "before the hackathon", "before we", "exaggerat",
            "oversold", "waitlist", "wasn't", "isn't", "didn't", "was not", "is not", "did not", "never", "not quite")


def _rule_based(story: dict, items: list[dict], notes: dict) -> dict:
    """No model: same output shape as the model's evidence map, built from simple rules.
    Each tip is a fact claim. An interviewee answer that walks it back contradicts it. Interviewee answers are
    attributed opinions. A follow-up interview recorded after a refusal retires the disputed claim, and only
    the follow-up answer (attributed) can go to air."""
    tips = [it for it in items if it["kind"] == "tip"]
    guest = [it for it in items if it["kind"] == "interview" and it["citable"] and len(it["text"]) > 15]
    last_refusal = notes.get("last_refusal_at") or ""
    followup = [it for it in guest if last_refusal and (it.get("created_at") or "") > last_refusal]
    who = story.get("target_name") or "The interviewee"
    claims, questions = [], []
    for tip in tips:
        denials = [it for it in guest if any(d in it["text"].lower() for d in _DENIALS)]
        text = _short(tip["text"], 200)
        if denials and guest:
            claims.append({"claim_id": None, "text": text, "kind": "fact", "speaker": None,
                           "supports": [tip["mid"]], "contradicts": [d["mid"] for d in denials[:2]],
                           "superseded": bool(followup), "resolved_by": [f["mid"] for f in followup],
                           "note": "The tip and the interview do not agree."})
            questions.append(f"The tip said: \"{_short(tip['text'], 90)}\". On our call you said: "
                             f"\"{_short(denials[0]['text'], 90)}\". Which is right?")
        elif guest:
            claims.append({"claim_id": None, "text": text, "kind": "fact", "speaker": None,
                           "supports": [tip["mid"], guest[0]["mid"]], "contradicts": [], "superseded": False,
                           "resolved_by": [], "note": "Tip stands, the interviewee did not dispute it."})
        else:
            claims.append({"claim_id": None, "text": f"{tip['speaker']} says: {text}", "kind": "opinion",
                           "speaker": tip["speaker"], "supports": [tip["mid"]], "contradicts": [],
                           "superseded": False, "resolved_by": [], "note": "Tipster's own account, attributed."})
    for it in (followup or guest)[:2]:
        claims.append({"claim_id": None, "text": f"{who} says: {_short(it['text'], 200)}", "kind": "opinion",
                       "speaker": who, "supports": [it["mid"]], "contradicts": [], "superseded": False,
                       "resolved_by": [], "note": "On the record, attributed."})
    return {"claims": claims, "followup_questions": questions[:3]}


def _template_script(story: dict, supported: list[dict], lines: list[dict]) -> dict:
    """Script without a model: cleared claims read straight, attributed as logged."""
    body = " ".join(c["text"].rstrip(".") + "." for c in supported[:4])
    # The headline is not read out: it may carry the very claim that was just retired.
    subject = story.get("target_team") or story.get("target_name") or "the hackathon floor"
    return {"script": f"Good evening, this is HNN, with an update on {subject}. "
                      f"Here is what the evidence supports tonight. {body} "
                      "Anything else you may have heard did not survive our editor. Back to the studio.",
            "quote": lines[-1]["text"] if lines else None, "kicker": "DEVELOPING", "ticker": []}


# ---------------------------------------------------------------- review
def review_story(story_id: str, revalidate: bool = False) -> dict:
    """revalidate=True: a human edited the script, verify their text instead of writing a new one."""
    story = db.get("stories", story_id)
    if not story:
        raise ValueError(f"no such story {story_id}")
    if story.get("state") == "INVESTIGATING":  # tolerate being called before the orchestrator moved it
        story = _transition(story_id, "DRAFTED", "Interview material is in, editor is reviewing") or story
    notes = _notes(story)
    items = _material(story)
    by_mid = {it["mid"]: it for it in items}
    earlier = graph.story_evidence(story_id)["claims"]
    human_draft = bool((story.get("script") or "").strip()) and (
        revalidate or notes.get("written_version") != story.get("script_version"))

    user = (f"STORY {story_id}\nHeadline: {story.get('headline')}\nAngle: {story.get('angle')}\n"
            f"Interview target: {story.get('target_name')} ({story.get('target_team')})\n\n"
            f"MATERIAL:\n{_render(items)}\n\n"
            f"EARLIER CLAIMS:\n"
            + (json.dumps([{"claim_id": c["id"], "text": c["text"], "kind": c["kind"], "status": c["status"]}
                           for c in earlier], indent=1) if earlier else "none")
            + (f"\n\nHUMAN-EDITED DRAFT (verify every claim in it):\n{story['script']}" if human_draft else "")
            + "\n\nReturn the evidence map.")
    try:
        out = llm.complete_json(config.MODEL_EDITOR, REVIEW_SYSTEM, user, REVIEW_HINT, schema=REVIEW_SCHEMA,
                                name="editor.review", story_id=story_id, timeout=120, max_tokens=12000,
                                effort=config.env("HNN_EDITOR_EFFORT", "low"))
    except Exception as e:  # noqa: BLE001  model down or no key: conservative rule-based check
        events.emit("system", f"Editor model unavailable, using rule-based verification: {_short(str(e), 100)}",
                    story_id)
        out = _rule_based(story, items, notes)
        rule_based = True
    else:
        rule_based = False

    # ---- write the evidence graph and compute each claim's status in code
    earlier_by_id = {c["id"]: c for c in earlier}
    earlier_by_text = {_norm(c["text"]): c for c in earlier}
    last_refusal = notes.get("last_refusal_at") or ""
    src_cache: dict = {}
    verdicts: list[dict] = []
    for c in out.get("claims") or []:
        text = (c.get("text") or "").strip() if isinstance(c, dict) else ""
        if not text:
            continue
        kind = "opinion" if c.get("kind") == "opinion" else "fact"
        speaker = (c.get("speaker") or "").strip() or None
        sup = [by_mid[m] for m in dict.fromkeys(c.get("supports") or []) if m in by_mid and by_mid[m]["citable"]]
        con = [by_mid[m] for m in dict.fromkeys(c.get("contradicts") or []) if m in by_mid and by_mid[m]["citable"]]
        con = [it for it in con if it not in sup]
        resolved_by = [by_mid[m] for m in c.get("resolved_by") or [] if m in by_mid]
        # a contradiction is only retired by a follow-up interview recorded after the last refusal
        superseded = bool(c.get("superseded")) and bool(last_refusal) and any(
            it["kind"] == "interview" and it["citable"] and (it.get("created_at") or "") > last_refusal
            for it in resolved_by)

        web_only = bool(con) and all(it["kind"] == "web" for it in sup + con)
        if kind == "opinion" and speaker and sup:
            status, blocking, why = "supported", False, "attributed opinion with a source"
        elif web_only:
            # two web pages disagree on a detail nobody told us: leave it out of the script, do not stop the story
            status, blocking, why = "unverified", False, "web sources disagree, left out"
        elif con:
            status, blocking, why = "contradicted", not superseded, "contradicted"
        elif sup and all(it["kind"] == "tip" for it in sup):
            # tips are leads, not evidence: a fact only the tip asserts needs the web or an interview
            status, blocking, why = "unverified", not superseded, "only the tip says so"
        elif sup:
            status, blocking, why = "supported", False, "supported"
        else:
            status, blocking, why = "unverified", not superseded, "no supporting source"
        if superseded:
            why = "retired after follow-up"

        old = earlier_by_id.get(c.get("claim_id") or "") or earlier_by_text.get(_norm(text))
        cid = old["id"] if old else graph.add_claim(story_id, text, kind, speaker)
        linked = []
        for it, rel in [(i, "SUPPORTS") for i in sup] + [(i, "CONTRADICTS") for i in con]:
            src = _source_for(story_id, it, src_cache)
            graph.link(cid, src, rel)
            linked.append({"source_id": src, "relation": rel, "kind": it["kind"], "ref": it["ref"],
                           "timestamp": it.get("timestamp"), "at": _mmss(it.get("timestamp")), "cite": _cite(it),
                           "excerpt": _short(it["text"], 160)})
        graph.set_claim_status(cid, status)
        verdicts.append({"claim_id": cid, "text": text, "kind": kind, "speaker": speaker, "status": status,
                         "blocking": blocking, "why": why, "superseded": superseded,
                         "note": (c.get("note") or "").strip(), "evidence": linked})

    blocking = [v for v in verdicts if v["blocking"]]
    if not verdicts:
        blocking = [{"claim_id": None, "text": "no verifiable claim could be extracted", "status": "unverified",
                     "why": "no supporting source", "evidence": [], "kind": "fact"}]
    reasons = [_reason(v) for v in blocking]
    notes = {**notes, "reviewed_at": db.now(), "claims": verdicts,
             "model": None if rule_based else config.MODEL_EDITOR, "rule_based": rule_based}

    if not blocking:
        return _clear(story, verdicts, notes, human_draft)

    followups = [str(q).strip() for q in out.get("followup_questions") or [] if str(q).strip()][:3]
    if not followups:
        followups = [f"We have conflicting accounts on this: \"{_short(v['text'], 90)}\". What exactly is true?"
                     for v in blocking[:2]]
    reinv = int(story.get("reinvestigations") or 0)
    done_ivs = len(db.all("interviews", "story_id=? AND status='completed'", (story["id"],)))
    if reinv >= MAX_REINVESTIGATIONS or done_ivs >= MAX_INTERVIEWS:
        return _needs_human(story, reasons, blocking, notes, followups)
    return _reinvestigate(story, reasons, blocking, notes, followups, reinv)


def _reason(v: dict) -> str:
    claim = f"claim {v.get('claim_id') or '(none)'} '{_short(v['text'], 70)}'"
    con = [e for e in v.get("evidence") or [] if e["relation"] == "CONTRADICTS"]
    sup = [e for e in v.get("evidence") or [] if e["relation"] == "SUPPORTS"]
    if con:
        s = f"{claim} contradicted by {', '.join(e['cite'] for e in con[:2])}"
        return s + (f" (asserted by {', '.join(e['cite'] for e in sup[:2])})" if sup else "")
    return f"{claim} has no supporting source"


def _evidence_ids(vs: list[dict]) -> dict:
    return {"claim_ids": [v["claim_id"] for v in vs if v.get("claim_id")],
            "source_ids": sorted({e["source_id"] for v in vs for e in v.get("evidence") or []}),
            "evidence": [{"claim_id": v.get("claim_id"), "claim": v["text"], "status": v["status"],
                          "sources": v.get("evidence") or []} for v in vs]}


def _clear(story: dict, verdicts: list[dict], notes: dict, human_draft: bool) -> dict:
    sid = story["id"]
    live = [v for v in verdicts if v["status"] == "supported"]
    facts = sum(1 for v in live if v["kind"] == "fact")
    opinions = len(live) - facts
    n_src = len({e["source_id"] for v in live for e in v["evidence"]})
    notes.update(decision="draft_ok", reasons=[])
    db.update("stories", sid, editor_notes=notes)
    # A human draft is kept only when the model verified it as written. If the check was rule-based, or a
    # claim was retired in this review, the old text may still carry the bad claim: write a fresh script.
    if human_draft and (notes.get("rule_based") or any(v.get("superseded") for v in verdicts)):
        human_draft = False
    if human_draft:  # the producer's edit survives: it was verified, not rewritten
        cur = db.get("stories", sid)
        notes["written_version"] = cur.get("script_version")
        db.update("stories", sid, editor_notes=notes)
        script_note = f"Human edit v{cur.get('script_version')} verified"
    else:
        try:
            write_script(sid)
        except Exception as e:  # noqa: BLE001  verified but unwritten: a human can write or retry
            return _needs_human(story, [f"Claims verified but the script could not be written ({_short(str(e), 90)})"],
                                [], notes)
        cur = db.get("stories", sid)
        notes = _notes(cur)
        script_note = f"Script v{cur.get('script_version')} written"
    retired = sum(1 for v in verdicts if v.get("superseded"))
    summary = (f"Cleared for approval: {facts} supported fact{'s' if facts != 1 else ''} and {opinions} attributed "
               f"opinion{'s' if opinions != 1 else ''} across {n_src} source{'s' if n_src != 1 else ''}"
               + (f", {retired} earlier claim{'s' if retired != 1 else ''} retired after follow-up" if retired else "")
               + f". {script_note}. Waiting for the human."
               + (" (Rule-based check, editor model unavailable.)" if notes.get("rule_based") else ""))
    notes.update(summary=summary)
    db.update("stories", sid, editor_notes=notes)
    events.emit("editor.decision", summary, sid, {"decision": "draft_ok", **_evidence_ids(live),
                                                 "script_version": cur.get("script_version")})
    if cur.get("state") == "DRAFTED":
        _transition(sid, "AWAITING_APPROVAL", "Editor verified every claim, script ready for human approval",
                    {"claim_ids": [v["claim_id"] for v in live]})
    return {"decision": "draft_ok", "reasons": [], "summary": summary, "claims": verdicts}


def _reinvestigate(story: dict, reasons: list[str], blocking: list[dict], notes: dict, followups: list[str],
                   reinv: int) -> dict:
    sid = story["id"]
    who = story.get("target_name") or "the source"
    summary = (f"Refused to publish: {'; '.join(reasons[:2])}"
               + (f" (+{len(reasons) - 2} more)" if len(reasons) > 2 else "")
               + f". Commissioned follow-up interview with {who} "
                 f"(reinvestigation {reinv + 1} of {MAX_REINVESTIGATIONS})."
               + (" (Rule-based check, editor model unavailable.)" if notes.get("rule_based") else ""))
    notes.update(decision="reinvestigate", reasons=reasons, summary=summary, followup_questions=followups,
                 last_refusal_at=db.now())
    db.update("stories", sid, editor_notes=notes, questions=followups)
    ev = _evidence_ids(blocking)
    events.emit("editor.decision", summary, sid, {"decision": "reinvestigate", "reasons": reasons,
                                                 "followup_questions": followups, "reinvestigation": reinv + 1, **ev})
    if db.get("stories", sid).get("state") == "DRAFTED":
        _transition(sid, "INVESTIGATING", f"Editor refused: {reasons[0]}",
                    {"claim_ids": ev["claim_ids"], "source_ids": ev["source_ids"]})
    interview_id = _commission_followup(sid, who, followups, ev)
    return {"decision": "reinvestigate", "reasons": reasons, "summary": summary,
            "followup_questions": followups, "interview_id": interview_id, "claims": notes.get("claims", [])}


def _commission_followup(story_id: str, who: str, questions: list[str], ev: dict) -> str | None:
    """Start the follow-up interview if the interviewer service is there, else leave an open request."""
    interview_id = None
    if os.environ.get("HNN_NO_INTERVIEW") != "1":
        try:
            from backend.interviewer import service
            interview_id = service.start_interview(story_id)
        except Exception as e:  # noqa: BLE001
            print(f"[editor] interviewer unavailable, leaving request open: {e}", flush=True)
    events.emit("interview.requested",
                f"Editor commissioned a follow-up with {who}: {questions[0] if questions else 'clarify the conflict'}",
                story_id, {"requested_by": "editor", "followup": True, "questions": questions,
                           "interview_id": interview_id, "started": bool(interview_id),
                           "claim_ids": ev["claim_ids"], "source_ids": ev["source_ids"]})
    return interview_id


def _needs_human(story: dict, reasons: list[str], blocking: list[dict], notes: dict,
                 followups: list[str] | None = None) -> dict:
    sid = story["id"]
    reinv = int(story.get("reinvestigations") or 0)
    summary = (f"Escalated to a human: {'; '.join(reasons[:2])}"
               + (f" (+{len(reasons) - 2} more)" if len(reasons) > 2 else "")
               + (". Still unresolved after the interview: the producer decides whether to publish with edits, "
                  "call again or kill it." if blocking else ""))
    notes.update(decision="needs_human", reasons=reasons, summary=summary, followup_questions=followups or [])
    db.update("stories", sid, editor_notes=notes)
    ev = _evidence_ids(blocking)
    events.emit("editor.decision", summary, sid, {"decision": "needs_human", "reasons": reasons,
                                                 "reinvestigations": reinv, **ev})
    if db.get("stories", sid).get("state") in ("DRAFTED", "INVESTIGATING"):
        _transition(sid, "NEEDS_HUMAN", summary, {"claim_ids": ev["claim_ids"], "source_ids": ev["source_ids"]})
    return {"decision": "needs_human", "reasons": reasons, "summary": summary, "claims": notes.get("claims", [])}


# ---------------------------------------------------------------- script
def _guest_lines(items: list[dict]) -> list[dict]:
    return [it for it in items if it["kind"] == "interview" and it["citable"]]


def _find_quote(quote: str | None, lines: list[dict]) -> dict | None:
    """Only keep a quote that was really said. Returns {text, interview_id, start, end} or None."""
    q = _norm(quote or "")
    if len(q) < 8:
        return None
    for it in lines:
        if q in _norm(it["text"]):
            return {"text": quote.strip().strip('"'), "interview_id": it["ref"], "start": it.get("timestamp"),
                    "end": it.get("t_end"), "speaker": it.get("speaker")}
    return None


def _save_script(story: dict, script: str, extra: dict) -> str:
    script = llm.scrub(" ".join(script.split()))
    if story.get("satire") and "satir" not in script.lower():
        script = "This next report is satire. " + script
    version = int(story.get("script_version") or 0) + 1
    notes = {**_notes(db.get("stories", story["id"]) or story), **extra, "written_version": version}
    db.update("stories", story["id"], script=script, script_version=version, editor_notes=notes)
    return script


def write_script(story_id: str, fast: bool = False) -> str:
    story = db.get("stories", story_id)
    if not story:
        raise ValueError(f"no such story {story_id}")
    items = _material(story)
    return _write_fast(story, items) if fast else _write_full(story, items)


def _write_full(story: dict, items: list[dict]) -> str:
    sid = story["id"]
    ev = graph.story_evidence(sid)
    supported = [c for c in ev["claims"] if c["status"] == "supported"]
    if not supported:
        raise ValueError("no supported claims: the editor will not write a script from unverified material")
    lines = _guest_lines(items)
    cleared = "\n".join(
        f"- ({'FACT' if c['kind'] == 'fact' else 'OPINION of ' + (c.get('speaker') or 'the speaker') + ', keep attributed'}) "
        f"{c['text']}" for c in supported)
    user = (f"Headline: {story.get('headline')}\nAngle: {story.get('angle')}\n"
            f"Person: {story.get('target_name')} of {story.get('target_team')}\n"
            f"Satire: {'yes, label it in the first sentence' if story.get('satire') else 'no'}\n\n"
            f"CLEARED CLAIMS (the only things you may assert):\n{cleared}\n\n"
            f"INTERVIEWEE LINES (quote one, word for word, only if it does not add an uncleared fact):\n"
            + ("\n".join(f"- {it['speaker']}: \"{it['text']}\"" for it in lines[-14:]) or "none")
            + "\n\nWrite the script.")
    try:
        # the claims are already verified: writing them up is fast-model work
        out = llm.complete_json(config.MODEL_FAST, SCRIPT_SYSTEM, user, SCRIPT_HINT, schema=SCRIPT_SCHEMA,
                                name="editor.script", story_id=sid, timeout=60, max_tokens=4000, effort="low")
        if not (out.get("script") or "").strip():
            raise llm.LLMError("editor returned an empty script")
    except Exception as e:  # noqa: BLE001
        events.emit("system", f"Editor model unavailable, script built from cleared claims: {_short(str(e), 90)}", sid)
        out = _template_script(story, supported, lines)
    script = out["script"].strip()
    quote = _find_quote(out.get("quote"), lines)
    return _save_script(story, script, {
        "quote": quote["text"] if quote else None, "quote_clip": quote,
        "kicker": out.get("kicker") if out.get("kicker") in ("BREAKING", "EXCLUSIVE", "DEVELOPING") else "EXCLUSIVE",
        "ticker": [str(t) for t in (out.get("ticker") or [])][:3],
        "script_claim_ids": [c["id"] for c in supported]})


def _write_fast(story: dict, items: list[dict]) -> str:
    """Breaking news: MODEL_FAST, hard time budget, attributed opinion only. Always returns a script:
    if the model is slow or down, a template built from the interviewee's own words is used."""
    sid = story["id"]
    t0 = time.time()
    lines = _guest_lines(items)
    who = story.get("target_name") or "A founder"
    team = story.get("target_team") or ""
    by_mid = {it["mid"]: it for it in lines}
    script, quote, claims = "", None, []
    if lines:
        user = (f"Interviewee: {who}{' of ' + team if team else ''}\nHeadline so far: {story.get('headline')}\n\n"
                "INTERVIEWEE LINES:\n" + "\n".join(f"[{it['mid']}] \"{it['text']}\"" for it in lines[-10:])
                + "\n\nWrite the breaking script.")
        try:
            out = llm.complete_json(config.MODEL_FAST, FAST_SYSTEM, user, FAST_HINT, name="editor.script_fast",
                                    story_id=sid, timeout=4.2, max_tokens=1200, effort="low", retries=0)
            script = (out.get("script") or "").strip()
            quote = _find_quote(out.get("quote"), lines)
            claims = [c for c in out.get("claims") or [] if isinstance(c, dict) and c.get("text")][:2]
        except Exception as e:  # noqa: BLE001
            print(f"[editor] fast script fell back to template: {e}", flush=True)
    if not script:
        best = max(lines, key=lambda it: min(len(it["text"]), 160)) if lines else None
        said = _short(best["text"], 160) if best else ""
        script = (f"Breaking news from the hackathon floor. HNN has just spoken to {who}"
                  f"{' of ' + team if team else ''}. " + (f"In their own words: \"{said}\" " if said else "")
                  + "HNN has not independently verified any of it, and the editor is on the case. More as we get it.")
        if best:
            quote = _find_quote(said.rstrip("."), lines) or {"text": said, "interview_id": best["ref"],
                                                             "start": best.get("timestamp"),
                                                             "end": best.get("t_end"), "speaker": who}
            claims = [{"text": f"{who} says: {said}", "item": best["mid"]}]
    src_cache: dict = {}
    claim_ids = []
    try:
        for c in claims:
            it = by_mid.get(c.get("item") or "") or (lines[-1] if lines else None)
            cid = graph.add_claim(sid, str(c["text"]), "opinion", who, async_mirror=True)
            if it:
                graph.link(cid, _source_for(sid, it, src_cache, async_mirror=True), "SUPPORTS", async_mirror=True)
                graph.set_claim_status(cid, "supported", async_mirror=True)
            claim_ids.append(cid)
    except Exception as e:  # noqa: BLE001
        print(f"[editor] fast claim logging skipped: {e}", flush=True)
    script = _save_script(story, script, {"quote": quote["text"] if quote else None, "quote_clip": quote,
                                          "kicker": "BREAKING", "decision": "breaking_fast",
                                          "script_claim_ids": claim_ids})
    events.emit("editor.decision",
                f"Breaking script written in {int((time.time() - t0) * 1000)} ms: attributed to {who} only, "
                f"{len(claim_ids)} attributed claim{'s' if len(claim_ids) != 1 else ''} logged, no facts asserted.",
                sid, {"decision": "breaking_fast", "claim_ids": claim_ids, "fast": True})
    return script
