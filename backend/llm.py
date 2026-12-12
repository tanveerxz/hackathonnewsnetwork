"""Thin Anthropic wrapper. Two functions: complete_json and complete_text.

Model ids come from config (MODEL_EDITOR, MODEL_FAST), never hardcoded here.
JSON reliability: current models reject forced tool_choice, so we ask for structured output
(output_config.format with a JSON schema when the caller passes one), always state the shape in the prompt,
parse leniently and retry once on bad JSON. If the API rejects an optional parameter (400) we degrade to a
plainer request and remember which shape worked for that model.
Every call logs latency via events.latency(). Output strings are scrubbed of em dashes.
"""
import json
import re
import threading
import time

from backend import config, events

_client = None
_client_lock = threading.Lock()
_variant_ok: dict[str, int] = {}  # model -> index of the first request shape the API accepted

FALLBACK_BETA = "server-side-fallback-2026-07-01"


class LLMError(Exception):
    pass


def available() -> bool:
    return bool(config.ANTHROPIC_API_KEY)


def client():
    global _client
    with _client_lock:
        if _client is None:
            import anthropic
            if not config.ANTHROPIC_API_KEY:
                raise LLMError("ANTHROPIC_API_KEY is not set")
            _client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
        return _client


def scrub(obj):
    """Replace em and en dashes in every string of a JSON-like value. House rule: no em dashes on air."""
    if isinstance(obj, str):
        s = re.sub(r"\s*\u2014\s*", ", ", obj)
        s = re.sub(r"\s+\u2013\s+", ", ", s)
        return s.replace("\u2013", "-")
    if isinstance(obj, list):
        return [scrub(x) for x in obj]
    if isinstance(obj, dict):
        return {k: scrub(v) for k, v in obj.items()}
    return obj


def parse_json(text: str) -> dict:
    """Lenient: strips code fences and anything around the outermost object."""
    t = (text or "").strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t).strip()
    try:
        out = json.loads(t)
    except ValueError:
        a, b = t.find("{"), t.rfind("}")
        if a < 0 or b <= a:
            raise
        out = json.loads(t[a:b + 1])
    if not isinstance(out, dict):
        raise ValueError("model returned JSON that is not an object")
    return out


def _variants(effort: str | None, schema: dict | None) -> list[dict]:
    """Request shapes from richest to plainest. Refusal fallbacks are on by default (beta endpoint)."""
    oc: dict = {}
    if effort:
        oc["effort"] = effort
    if schema:
        oc["format"] = {"type": "json_schema", "schema": schema}
    out = [{"beta": True, "output_config": oc}]
    if schema:
        out.append({"beta": True, "output_config": {k: v for k, v in oc.items() if k != "format"}})
    out.append({"beta": False, "output_config": {k: v for k, v in oc.items() if k != "format"}})
    out.append({"beta": False, "output_config": {}})
    return out


_no_think_off: dict[str, bool] = {}


def _call(model: str, system: str, user: str, *, effort, schema, max_tokens: int, deadline: float,
          retries: int) -> str:
    import anthropic
    variants = _variants(effort, schema)
    key = f"{model}|{bool(schema)}"
    i = min(_variant_ok.get(key, 0), len(variants) - 1)
    last: Exception | None = None
    while i < len(variants):
        v = variants[i]
        remaining = deadline - time.time()
        if remaining <= 0.3:
            raise LLMError("LLM call ran out of time")
        c = client().with_options(timeout=remaining, max_retries=retries)
        kwargs: dict = dict(model=model, max_tokens=max_tokens, system=system,
                            messages=[{"role": "user", "content": user}])
        if v["output_config"]:
            kwargs["output_config"] = v["output_config"]
        # short, latency-bound calls on Sonnet 5.5: skip thinking (disabled is a 400 there; between_tools is the off switch)
        think_off = effort == "low" and "sonnet-5-5" in model and not _no_think_off.get(model)
        if think_off:
            kwargs["thinking"] = {"type": "between_tools"}
        try:
            if v["beta"]:
                resp = c.beta.messages.create(betas=[FALLBACK_BETA], fallbacks="default", **kwargs)
            else:
                resp = c.messages.create(**kwargs)
        except (anthropic.BadRequestError, anthropic.NotFoundError, anthropic.PermissionDeniedError,
                anthropic.UnprocessableEntityError, TypeError) as e:
            if think_off:
                _no_think_off[model] = True  # thinking switch rejected: retry this shape with default thinking
                continue
            last = e  # an optional parameter was rejected: try the next, plainer shape
            i += 1
            continue
        except anthropic.APITimeoutError as e:
            raise LLMError(f"LLM timed out: {e}") from e
        except anthropic.APIError as e:
            raise LLMError(f"LLM API error: {type(e).__name__}: {e}") from e
        _variant_ok[key] = i
        if resp.stop_reason == "refusal":
            raise LLMError("model declined the request")
        text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
        if not text.strip():
            raise LLMError(f"model returned no text (stop_reason {resp.stop_reason})")
        return text
    raise LLMError(f"LLM request rejected: {last}")


def complete_json(model: str, system: str, user: str, schema_hint: str, *, schema: dict | None = None,
                  name: str = "llm.json", story_id: str | None = None, timeout: float = 60.0,
                  max_tokens: int = 8000, effort: str | None = None, retries: int = 1) -> dict:
    """One JSON object back. schema_hint is a human-readable description of the shape (always sent).
    schema (optional JSON schema) switches on structured outputs. timeout is the total budget in seconds.
    Retries once on unparseable JSON. Raises LLMError on failure."""
    sys_full = (f"{system}\n\nReply with a single JSON object and nothing else: no prose, no code fences. "
                f"Shape:\n{schema_hint}\nNever use em dashes in any string.")
    t0 = time.time()
    deadline = t0 + timeout
    err: Exception | None = None
    for attempt in range(2):
        try:
            u = user if attempt == 0 else (user + "\n\nYour previous reply was not valid JSON. "
                                           "Reply again with only the JSON object.")
            text = _call(model, sys_full, u, effort=effort, schema=schema, max_tokens=max_tokens,
                         deadline=deadline, retries=retries)
            out = scrub(parse_json(text))
            events.latency(name, (time.time() - t0) * 1000, story_id)
            return out
        except ValueError as e:  # bad JSON: one more go
            err = e
        except LLMError as e:
            err = e
            break
    events.latency(name, (time.time() - t0) * 1000, story_id, ok=False)
    raise LLMError(f"{name} failed: {err}")


def complete_text(model: str, system: str, user: str, *, name: str = "llm.text", story_id: str | None = None,
                  timeout: float = 30.0, max_tokens: int = 4000, effort: str | None = None,
                  retries: int = 1) -> str:
    """Plain text back, em dashes scrubbed. Raises LLMError on failure."""
    t0 = time.time()
    try:
        text = _call(model, system + "\nNever use em dashes.", user, effort=effort, schema=None,
                     max_tokens=max_tokens, deadline=t0 + timeout, retries=retries)
    except LLMError:
        events.latency(name, (time.time() - t0) * 1000, story_id, ok=False)
        raise
    events.latency(name, (time.time() - t0) * 1000, story_id)
    return scrub(text).strip()
