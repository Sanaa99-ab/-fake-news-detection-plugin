import json
import logging
import re
from typing import List, Optional
from urllib.parse import urlencode, urlparse
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .config import THE_NEWS_API_TOKEN, THE_NEWS_API_ENDPOINT, THE_NEWS_API_LIMIT, THE_NEWS_API_LANGUAGE

logger = logging.getLogger("fake-news-news")

_WORD_RE = re.compile(r"[\u0600-\u06FF0-9A-Za-z]+")


def _domain(url: str | None) -> Optional[str]:
    if not url:
        return None
    try:
        host = urlparse(url).netloc.lower()
        if host.startswith("www."):
            host = host[4:]
        return host or None
    except Exception:
        return None


def _shorten_query(title: str, max_words: int = 8) -> str:
    words = _WORD_RE.findall(title or "")
    if not words:
        return ""
    return " ".join(words[:max_words])


def suggest_news_links(title: str | None, current_url: str | None, count: int | None = None) -> List[str]:
    if not THE_NEWS_API_TOKEN:
        logger.info("[NEWS] skipped: missing THE_NEWS_API_TOKEN")
        return []
    if not title:
        logger.info("[NEWS] skipped: empty title")
        return []

    limit = count or THE_NEWS_API_LIMIT
    current_domain = _domain(current_url)

    headers = {
        "Accept": "application/json",
        "User-Agent": "fake-news-gateway/0.1",
    }

    def _fetch(params: dict) -> list:
        safe_params = dict(params)
        if "api_token" in safe_params:
            safe_params["api_token"] = "***"
        url = f"{THE_NEWS_API_ENDPOINT}?{urlencode(params)}"
        log_url = f"{THE_NEWS_API_ENDPOINT}?{urlencode(safe_params)}"
        logger.info("[NEWS] request url=%s", log_url)

        try:
            req = Request(url, headers=headers)
            with urlopen(req, timeout=6) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except HTTPError as e:
            body = ""
            try:
                body = e.read().decode("utf-8")
            except Exception:
                body = "<unreadable>"
            logger.info("[NEWS] request failed: HTTP %s body=%s", e.code, body)
            return []
        except URLError as e:
            logger.info("[NEWS] request failed: URL error: %s", e)
            return []
        except Exception as e:
            logger.info("[NEWS] request failed: %s", e)
            return []

        if isinstance(data, dict):
            return data.get("data") or data.get("articles") or []
        return []

    base_params = {
        "api_token": THE_NEWS_API_TOKEN,
        "search": title.strip(),
        "limit": max(1, min(10, limit * 2)),
        "language": THE_NEWS_API_LANGUAGE or "en",
        "order_by_match_score": "desc",
    }

    items = _fetch(base_params)
    if not items:
        short = _shorten_query(title, max_words=8)
        if short and short != base_params["search"]:
            retry_params = dict(base_params)
            retry_params["search"] = short
            items = _fetch(retry_params)
        if not items and short:
            retry_params = dict(base_params)
            retry_params.pop("search", None)
            retry_params["title"] = short
            retry_params["title_strict"] = "false"
            items = _fetch(retry_params)
        if not items and base_params.get("language"):
            retry_params = dict(base_params)
            retry_params.pop("language", None)
            items = _fetch(retry_params)
    results: List[str] = []
    seen = set()

    for item in items:
        u = item.get("url")
        if not isinstance(u, str):
            continue
        u = u.strip()
        if not u:
            continue
        dom = _domain(u)
        if current_domain and dom == current_domain:
            continue
        if u in seen:
            continue
        seen.add(u)
        results.append(u)
        if len(results) >= limit:
            break

    logger.info("[NEWS] results count=%d", len(results))
    return results
