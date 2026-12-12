"""One-time web research via Firecrawl (plain httpx). Each URL is scraped at most once, ever:
results (including failures) are cached in backend/data/research_cache.json. No key: graceful no-op.

run_research(extra_urls=None) -> list of cached pages {url, title, markdown, ok, source_id}
pages()                       -> successful cached pages
snippets(max_pages, max_chars)-> short text block for prompts
"""
import json
import re
import threading
import time

import httpx

from backend import config, db, events

CACHE_PATH = config.DATA_DIR / "research_cache.json"
SCRAPE_URL = "https://api.firecrawl.dev/v2/scrape"
MAX_MARKDOWN = 12000
_lock = threading.Lock()
_URL_RE = re.compile(r"https?://[^\s<>\"')\]]+")


def _load() -> dict:
    try:
        return json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(cache: dict) -> None:
    CACHE_PATH.write_text(json.dumps(cache, indent=1), encoding="utf-8")


def urls_in(text: str) -> list[str]:
    return [u.rstrip(".,;:!?") for u in _URL_RE.findall(text or "")]


def tip_urls() -> list[str]:
    out: list[str] = []
    for t in db.all("tips", order="created_at"):
        for u in urls_in(f"{t.get('tip') or ''} {t.get('project') or ''}"):
            if u not in out:
                out.append(u)
    return out


def scrape(url: str) -> dict | None:
    """Scrape one URL once. Returns the cached page dict, or None when there is no key and no cache."""
    with _lock:
        cache = _load()
        if url in cache:
            return cache[url]
        if not config.FIRECRAWL_API_KEY:
            return None
        t0 = time.time()
        page = {"url": url, "title": "", "markdown": "", "ok": False, "source_id": None, "scraped_at": db.now()}
        try:
            r = httpx.post(SCRAPE_URL, headers={"Authorization": f"Bearer {config.FIRECRAWL_API_KEY}"},
                           json={"url": url, "formats": ["markdown"], "onlyMainContent": True}, timeout=45)
            r.raise_for_status()
            data = (r.json() or {}).get("data") or {}
            title = (data.get("metadata") or {}).get("title") or ""
            if isinstance(title, list):
                title = title[0] if title else ""
            md = (data.get("markdown") or "").replace("\u2014", ", ")
            page.update(title=str(title), markdown=md[:MAX_MARKDOWN], ok=bool(md.strip()))
        except Exception as e:  # noqa: BLE001  never re-scrape, never crash the newsroom
            page["error"] = f"{type(e).__name__}: {e}"[:200]
        events.latency("firecrawl.scrape", (time.time() - t0) * 1000, ok=page["ok"])
        if page["ok"]:
            try:
                from backend import graph
                page["source_id"] = graph.add_source(None, "web", url, None, page["markdown"][:300],
                                                     async_mirror=True)
            except Exception:  # noqa: BLE001
                pass
            events.emit("system", f"Research: scraped {page['title'] or url} ({len(page['markdown'])} chars)",
                        data={"url": url, "source_id": page["source_id"]})
        else:
            events.emit("system", f"Research: could not scrape {url}", data={"url": url})
        cache[url] = page
        _save(cache)
        return page


def run_research(extra_urls: list[str] | None = None, max_new: int = 4) -> list[dict]:
    """Scrape config.EVENT_URL, URLs found in tips and extra_urls. Cached URLs cost nothing."""
    urls: list[str] = []
    for u in [config.EVENT_URL, *(extra_urls or []), *tip_urls()]:
        if u and u not in urls:
            urls.append(u)
    cache = _load()
    new = 0
    for u in urls:
        if u not in cache:
            if not config.FIRECRAWL_API_KEY or new >= max_new:
                continue
            new += 1
        scrape(u)
    return pages()


def pages() -> list[dict]:
    return [p for k, p in _load().items() if not k.startswith("search::") and isinstance(p, dict) and p.get("ok")]


def snippets(max_pages: int = 3, max_chars: int = 1500) -> str:
    out = []
    for p in pages()[:max_pages]:
        out.append(f"WEB {p['url']} ({p.get('title') or 'untitled'}):\n{(p.get('markdown') or '')[:max_chars]}")
    return "\n\n".join(out)


# ---------- per-story investigation: search the web and the news for the claim ----------
SEARCH_URL = "https://api.firecrawl.dev/v2/search"


_STOP = {"a", "an", "the", "of", "to", "in", "on", "at", "for", "and", "or", "is", "its", "it", "by", "with", "as",
         "reportedly", "says", "claims", "claim", "breaking", "details", "thin", "just", "now", "after", "from"}


_Q_SYSTEM = ("You plan a newsroom's web search to fact-check a tip. Name the subject the tip is about (the company, "
             "product, event or person whose coverage would confirm or refute it), never the tipster's own team "
             "unless the tip is about that team. Write one precise search query (3 to 8 words, the subject in "
             "double quotes, plus the key fact: funding, valuation, launch, venue, date). must_mention is the single "
             "distinctive word every relevant result must contain (for example Conduct, Legora, or a venue name).")
_Q_HINT = '{"subject": "str", "query": "str", "must_mention": "str"}'
_Q_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["subject", "query", "must_mention"],
             "properties": {"subject": {"type": "string"}, "query": {"type": "string"},
                            "must_mention": {"type": "string"}}}


def _plan(story: dict) -> tuple[str, str] | None:
    """Ask the fast model what the tip is about and what to search. None on failure (heuristic takes over)."""
    from backend import llm
    tips = [db.get("tips", r["ref"]) for r in db.all("sources", "story_id=? AND kind='tip'", (story["id"],))]
    tip_text = "\n".join(f"- {t.get('name')} ({t.get('team') or 'no team'}): {t.get('tip')}" for t in tips if t)
    user = f"Headline: {story.get('headline')}\nSummary: {story.get('summary')}\nTips:\n{tip_text}"
    try:
        out = llm.complete_json(config.MODEL_FAST, _Q_SYSTEM, user, _Q_HINT, schema=_Q_SCHEMA, name="research.plan",
                                story_id=story["id"], timeout=20, max_tokens=400, effort="low")
        q, must = (out.get("query") or "").strip(), (out.get("must_mention") or "").strip()
        return (q, must) if q else None
    except Exception as e:  # noqa: BLE001
        print(f"[research] query planning failed, using headline words: {e}", flush=True)
        return None


def _query(story: dict) -> tuple[str, str]:
    """(search query, company name that every result must mention). The company is quoted so we get THEIR
    coverage, not the topic in general."""
    team = (story.get("target_team") or "").strip()
    head = re.sub(r"[^\w\s$.%-]", " ", story.get("headline") or "")
    team_words = {w.lower() for w in team.split()}
    words = [w for w in head.split() if w.lower() not in _STOP and w.lower() not in team_words]
    if team:
        key = sorted(words, key=len, reverse=True)[:1]  # the strongest keyword: Unicorn, Funding, Record...
        return f'"{team}" ' + " ".join(key), team
    return " ".join(words[:6]), ""


def _mentions(text: str, company: str) -> bool:
    """Result mentions the company: its most distinctive word (Conduct for "Conduct AI") must appear."""
    if not company:
        return True
    generic = {"ai", "labs", "lab", "inc", "ltd", "team", "the", "app", "io", "hq"}
    key = [w for w in re.findall(r"\w+", company.lower()) if w not in generic] or [company.lower()]
    return key[0] in (text or "").lower()


def search(query: str, limit: int = 4, story_id: str | None = None) -> list[dict]:
    """Firecrawl web + news search with page markdown. Cached by query, never raises."""
    key = f"search::{query}::{limit}"
    with _lock:
        cache = _load()
        if key in cache:
            return cache[key]
    if not config.FIRECRAWL_API_KEY:
        return []
    t0, results = time.time(), []
    try:
        r = httpx.post(SEARCH_URL, headers={"Authorization": f"Bearer {config.FIRECRAWL_API_KEY}"},
                       json={"query": query, "limit": limit, "sources": ["web", "news"],
                             "scrapeOptions": {"formats": ["markdown"], "onlyMainContent": True}}, timeout=60)
        r.raise_for_status()
        data = (r.json() or {}).get("data") or {}
        rows = data if isinstance(data, list) else [*(data.get("news") or []), *(data.get("web") or [])]
        seen = set()
        for x in rows:
            url = x.get("url") or (x.get("metadata") or {}).get("sourceURL")
            if not url or url in seen:
                continue
            seen.add(url)
            title = x.get("title") or (x.get("metadata") or {}).get("title") or ""
            desc = x.get("description") or x.get("snippet") or ""
            md = (x.get("markdown") or "").replace("\u2014", ", ")
            results.append({"url": url, "title": str(title)[:200], "date": x.get("date") or "",
                            "text": (f"{title}. {desc}\n{md}").strip()[:1500]})
        ok = True
    except Exception as e:  # noqa: BLE001
        print(f"[research] search failed for {query!r}: {e}", flush=True)
        ok = False
    events.latency("firecrawl.search", (time.time() - t0) * 1000, story_id, ok=ok)
    if ok:
        with _lock:
            cache = _load()
            cache[key] = results
            _save(cache)
    return results


def investigate_story(story_id: str) -> int:
    """Search the web and news for a story's claim and attach the hits as WEB sources the Editor can cite.
    Runs once per story. Returns how many sources were added."""
    story = db.get("stories", story_id)
    if not story:
        return 0
    have = db.all("sources", "story_id=? AND kind='web'", (story_id,))
    if have:
        return len(have)
    q, company = _plan(story) or _query(story)
    if not q:
        return 0
    hits = [h for h in search(q, story_id=story_id) if _mentions(h["title"] + " " + h["text"], company)]
    if not hits and company:  # nothing for company plus keyword: their coverage in general
        q = f'"{company}"'
        hits = [h for h in search(q, story_id=story_id) if _mentions(h["title"] + " " + h["text"], company)]
    from backend import graph
    added = 0
    for h in hits[:4]:
        try:
            graph.add_source(story_id, "web", h["url"], None, h["text"], async_mirror=True)
            added += 1
        except Exception as e:  # noqa: BLE001
            print(f"[research] could not store {h['url']}: {e}", flush=True)
    titles = "; ".join(h["title"] or h["url"] for h in hits[:3])
    events.emit("research.done",
                f"Research: searched the web for {q!r}, {added} result{'s' if added != 1 else ''}"
                + (f": {titles}" if titles else ", nothing found. The claim rests on the tip alone"),
                story_id, {"query": q, "results": [{"url": h["url"], "title": h["title"]} for h in hits[:4]]})
    if added:
        _send_to_editor(story_id, added)
    return added


def _send_to_editor(story_id: str, added: int) -> None:
    """Web evidence found for a fresh lead: hand it to the Editor now instead of waiting for an interview.
    The Editor clears it, refuses it, or commissions an interview, exactly as after a call."""
    from backend import orchestrator, state
    story = db.get("stories", story_id) or {}
    try:
        if story.get("state") == state.DISCOVERED:
            state.transition(story_id, state.INVESTIGATING, "system", f"Web research found {added} sources")
            story = db.get("stories", story_id) or {}
        if story.get("state") == state.INVESTIGATING and not db.all(
                "interviews", "story_id=? AND status IN ('pending','calling','in_progress')", (story_id,)):
            state.transition(story_id, state.DRAFTED, "system", "Web research complete, sending to the Editor")
            orchestrator.run_editor(story_id, "research")
    except Exception as e:  # noqa: BLE001
        print(f"[research] could not hand {story_id} to the Editor: {e}", flush=True)


def investigate_async(story_id: str) -> None:
    threading.Thread(target=lambda: investigate_story(story_id), daemon=True).start()
