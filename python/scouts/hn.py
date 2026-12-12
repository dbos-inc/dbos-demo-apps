"""Search Hacker News through its public Algolia API."""

import html
import re
from datetime import datetime
from typing import Optional, TypedDict

import httpx
from dbos import DBOS

SEARCH_URL = "https://hn.algolia.com/api/v1/search"
TIMEOUT_SECONDS = 20
# Newer stories with fewer points get another chance while they are in the search window
MIN_POINTS = 5
RESULTS_PER_SEARCH = 100


class Story(TypedDict):
    id: str
    title: str
    url: Optional[str]  # None for text posts
    points: int
    comments: int
    posted_at: datetime


@DBOS.step(retries_allowed=True)
def search_stories(queries: list[str], since: datetime) -> list[Story]:
    """Find stories posted after a given time that match any of these queries, most popular first."""
    found: dict[str, Story] = {}
    for query in queries:
        hits = _search(
            {
                "query": query,
                "tags": "story",
                "numericFilters": f"created_at_i>{int(since.timestamp())},points>={MIN_POINTS}",
                "hitsPerPage": RESULTS_PER_SEARCH,
                "typoTolerance": "false",
            }
        )
        for hit in hits:
            found[hit["objectID"]] = Story(
                id=hit["objectID"],
                title=hit["title"],
                url=hit.get("url"),
                points=hit["points"] or 0,
                comments=hit["num_comments"] or 0,
                posted_at=datetime.fromisoformat(hit["created_at"]),
            )
    return sorted(found.values(), key=lambda s: -s["points"])


@DBOS.step(retries_allowed=True)
def read_comments(story_id: str) -> list[str]:
    """Read a story's top comments as plain text."""
    hits = _search({"tags": f"comment,story_{story_id}", "hitsPerPage": 20})
    return [_plain_text(hit.get("comment_text") or "")[:800] for hit in hits]


def _search(params: dict) -> list[dict]:
    response = httpx.get(SEARCH_URL, params=params, timeout=TIMEOUT_SECONDS)
    response.raise_for_status()
    return response.json()["hits"]


def _plain_text(comment_html: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", " ", comment_html)).strip()
