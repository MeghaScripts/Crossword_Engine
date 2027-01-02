"""One day's news from the Guardian Open Platform, saved to data/news/DATE.json."""
import json
import logging
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from itertools import zip_longest
from datetime import date, datetime, timezone

from llm import load_env
from engine.util import ROOT, read_json, write_json

API = "https://content.guardianapis.com/search"
SECTIONS = {  # topic: Guardian sections
    "sports": ["sport", "football"],
    "entertainment": ["film", "music", "culture", "tv-and-radio"],
    "current_affairs": ["politics", "business", "technology", "world"],
    "other": ["science", "environment", "lifeandstyle"],
}
PER_TOPIC = {"sports": 12, "entertainment": 12, "current_affairs": 12, "other": 4}
log = logging.getLogger("news")


def _get(params: dict, tries: int = 4) -> list[dict]:
    url = f"{API}?{urllib.parse.urlencode(params)}"
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=60) as response:
                return json.load(response)["response"]["results"]
        except (urllib.error.URLError, TimeoutError, KeyError, ValueError) as error:
            code = getattr(error, "code", None)
            if code in (400, 401, 403) or attempt == tries - 1:
                raise RuntimeError(f"Guardian request failed: {error}") from error
            time.sleep(5 * (attempt + 1))
    raise RuntimeError("no attempts made")


def _fetch_guardian(day: str) -> list[dict]:
    load_env()
    key = os.environ.get("GUARDIAN_API_KEY")
    if not key:
        raise RuntimeError("GUARDIAN_API_KEY is missing (put it in .env)")
    articles = []
    for topic, sections in SECTIONS.items():
        per_section = []
        for section in sections:
            found = []
            for item in _get({"api-key": key, "section": section, "from-date": day,
                              "to-date": day, "page-size": 15,
                              "show-fields": "bodyText", "order-by": "newest"}):
                body = item.get("fields", {}).get("bodyText", "")
                if len(body) >= 400 and item.get("type") == "article":
                    found.append({"title": item["webTitle"], "body": body,
                                  "url": item["webUrl"], "topic": topic,
                                  "published_date": item["webPublicationDate"][:10]})
            per_section.append(found)
            time.sleep(1)  # the free key is rate limited
        # Take one from each section in turn, so no section crowds out another.
        mixed = [a for group in zip_longest(*per_section) for a in group if a]
        articles += mixed[:PER_TOPIC[topic]]
    return articles


PROVIDERS = {"guardian": _fetch_guardian}


def _old_story(url: str, day: str) -> bool:
    """True if the address shows the story first appeared well before `day`.
    The publication date can move when a story is updated. One day either side
    is allowed, because addresses follow the local date of the newsroom."""
    match = re.search(r"/(\d{4})/([a-z]{3})/(\d{2})/", url)
    if not match:
        return False
    try:
        first = datetime.strptime("-".join(match.groups()), "%Y-%b-%d").date()
    except ValueError:
        return False
    return abs((first - date.fromisoformat(day)).days) > 1


def clean(articles: list[dict], day: str) -> list[dict]:
    """Keep only articles from `day`, without duplicate URLs or titles."""
    seen: set[str] = set()
    kept = []
    for article in articles:
        keys = {article["url"], article["title"].strip().lower()}
        if article["published_date"] != day or keys & seen or _old_story(article["url"], day):
            continue
        seen |= keys
        kept.append(article)
    return kept


def get_news(day: str) -> list[dict]:
    date.fromisoformat(day)
    path = ROOT / "data" / "news" / f"{day}.json"
    if path.exists():
        return clean(read_json(path), day)
    if day >= datetime.now(timezone.utc).date().isoformat():
        raise RuntimeError(f"{day} is not over yet; use an earlier date")
    provider = os.environ.get("NEWS_PROVIDER", "guardian")
    articles = clean(PROVIDERS[provider](day), day)
    if len(articles) < 15:
        raise RuntimeError(f"Only {len(articles)} usable articles for {day}")
    for topic in ("sports", "entertainment", "current_affairs"):
        if sum(a["topic"] == topic for a in articles) < 3:
            raise RuntimeError(f"Too little {topic} news for {day}; choose another date")
    write_json(path, articles)
    log.info("%s: saved %d articles", day, len(articles))
    return articles
