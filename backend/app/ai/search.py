"""Web search + page reading for the agent. Results outside TRUSTED_DOMAINS are discarded."""
from __future__ import annotations

import time
from html.parser import HTMLParser
from urllib.parse import urlparse

import httpx

from ..config import get_settings
from .guardrails import TRUSTED_DOMAINS, is_trusted

_cache: dict[str, tuple[float, object]] = {}
CACHE_TTL = 600


def _cached(key: str, fn):
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < CACHE_TTL:
        return hit[1]
    val = fn()
    _cache[key] = (time.monotonic(), val)
    if len(_cache) > 500:
        for k in list(_cache)[:100]:
            _cache.pop(k, None)
    return val


def web_search(query: str, max_results: int = 5) -> list[dict]:
    s = get_settings()
    prov = s.search_provider.lower()
    if prov in ("", "none"):
        return []

    def run() -> list[dict]:
        out: list[dict] = []
        try:
            if prov == "tavily":
                r = httpx.post("https://api.tavily.com/search", timeout=8, json={
                    "api_key": s.search_api_key, "query": query, "max_results": 8,
                    "include_domains": list(TRUSTED_DOMAINS)})
                r.raise_for_status()
                out = [{"title": i.get("title"), "url": i.get("url"), "snippet": i.get("content", "")[:500]} for i in r.json().get("results", [])]
            elif prov == "brave":
                r = httpx.get("https://api.search.brave.com/res/v1/web/search", timeout=8,
                              params={"q": query, "count": 15}, headers={"X-Subscription-Token": s.search_api_key})
                r.raise_for_status()
                out = [{"title": i.get("title"), "url": i.get("url"), "snippet": i.get("description", "")[:500]}
                       for i in r.json().get("web", {}).get("results", [])]
            elif prov == "searxng":
                r = httpx.get(s.searxng_url.rstrip("/") + "/search", timeout=8, params={"q": query, "format": "json"})
                r.raise_for_status()
                out = [{"title": i.get("title"), "url": i.get("url"), "snippet": i.get("content", "")[:500]} for i in r.json().get("results", [])]
        except httpx.HTTPError:
            return []
        return [o for o in out if o.get("url") and is_trusted(o["url"])][:max_results]

    return _cached(f"s:{prov}:{query}", run)


class _Text(HTMLParser):
    SKIP = {"script", "style", "nav", "footer", "header", "noscript", "svg", "form"}

    def __init__(self):
        super().__init__()
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self._skip += 1

    def handle_endtag(self, tag):
        if tag in self.SKIP and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip and data.strip():
            self.parts.append(data.strip())


def fetch_page(url: str, max_chars: int = 6000) -> dict:
    if not is_trusted(url):
        return {"url": url, "error": "untrusted domain"}

    def run():
        try:
            with httpx.Client(timeout=8, follow_redirects=True, headers={"User-Agent": "SafeSideBot/1.0 (health education)"}) as c:
                r = c.get(url)
                if not is_trusted(str(r.url)):
                    return {"url": url, "error": "redirected to untrusted domain"}
                r.raise_for_status()
                body = r.text[:400_000]
        except httpx.HTTPError as e:
            return {"url": url, "error": str(e)[:200]}
        p = _Text()
        p.feed(body)
        text = " ".join(p.parts)
        return {"url": str(url), "host": urlparse(url).netloc, "text": text[:max_chars]}

    return _cached(f"f:{url}", run)
