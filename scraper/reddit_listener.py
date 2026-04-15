"""
Reddit mention listener for r/MicrobrandWatches.

Polls recent submissions and comments via Reddit's public JSON API
(no OAuth credentials required — public subreddits only).
Matches text against brand/watch names loaded from the DB, scores sentiment,
and upserts into reddit_mentions.

Privacy constraints (non-negotiable):
  - Author username is NEVER read, stored, or logged.
  - User flair is NEVER read or stored.
  - Deleted posts ([deleted] / [removed]) are silently skipped.

Rate limiting:
  - Stays well within Reddit's anonymous rate limit (~10 req/min headroom).
  - 1-second sleep between paginated requests.

Designed for cron execution (runs, does work, exits).
The poll window is configurable via REDDIT_POLL_HOURS (default: 2).
This means each hourly cron run has a 1-hour overlap buffer, so no
mentions are missed if the previous run took slightly longer than expected.

Required env vars:
  DATABASE_URL          — Supabase PostgreSQL connection string

Optional env vars:
  REDDIT_USER_AGENT     — defaults to a well-formed MBWW UA string
  MBWW_SUBREDDIT        — defaults to MicrobrandWatches
  REDDIT_POLL_HOURS     — hours to look back (default: 2)
  REDDIT_POST_LIMIT     — max posts to fetch per run (default: 100)
  REDDIT_COMMENT_LIMIT  — max comments to fetch per run (default: 500)
  MIN_MATCH_LENGTH      — min chars for a brand/watch name to be matched
                          (prevents single-letter false positives; default: 4)
"""

import logging
import os
import re
import time
from datetime import datetime, timezone
from typing import NamedTuple, Optional

import requests

from .db import get_db

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

SUBREDDIT_NAME: str = os.getenv("MBWW_SUBREDDIT", "MicrobrandWatches")
POLL_HOURS: int = int(os.getenv("REDDIT_POLL_HOURS", "2"))
POST_LIMIT: int = int(os.getenv("REDDIT_POST_LIMIT", "100"))
COMMENT_LIMIT: int = int(os.getenv("REDDIT_COMMENT_LIMIT", "500"))
MIN_MATCH_LENGTH: int = int(os.getenv("MIN_MATCH_LENGTH", "4"))
USER_AGENT: str = os.getenv(
    "REDDIT_USER_AGENT",
    "MBWW-WatchTracker/1.0 (+https://microbrandwatchworld.com)",
)

_SESSION = requests.Session()
_SESSION.headers["User-Agent"] = USER_AGENT


# ---------------------------------------------------------------------------
# Sentiment — keyword-based (v1)
# ---------------------------------------------------------------------------

_POSITIVE_WORDS: frozenset[str] = frozenset(
    {
        "love",
        "great",
        "excellent",
        "beautiful",
        "stunning",
        "perfect",
        "amazing",
        "recommend",
        "quality",
        "worth",
        "gorgeous",
        "impressive",
        "fantastic",
        "superb",
        "incredible",
        "awesome",
        "solid",
        "flawless",
        "happy",
        "satisfied",
        "underrated",
        "gem",
        "grail",
        "pickup",
        "must-have",
        "love it",
        "highly recommend",
        "best",
        "top",
        "favourite",
        "favorite",
    }
)

_NEGATIVE_WORDS: frozenset[str] = frozenset(
    {
        "hate",
        "terrible",
        "awful",
        "poor",
        "disappointed",
        "avoid",
        "overpriced",
        "cheap",
        "bad",
        "worst",
        "ugly",
        "disappointing",
        "waste",
        "regret",
        "flimsy",
        "return",
        "returned",
        "refund",
        "scratch",
        "broke",
        "broken",
        "defective",
        "lume",
        "issue",
        "issues",
        "problem",
        "problems",
        "beware",
        "scam",
        "fake",
        "replica",
        "skip",
        "pass",
        "meh",
    }
)


def _score_sentiment(text: str) -> str:
    lower = text.lower()
    words = set(re.findall(r"[a-z'-]+", lower))
    pos = len(words & _POSITIVE_WORDS)
    neg = len(words & _NEGATIVE_WORDS)
    if pos > neg:
        return "positive"
    if neg > pos:
        return "negative"
    return "neutral"


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------


class WatchRecord(NamedTuple):
    watch_id: int
    match_terms: list[str]


# ---------------------------------------------------------------------------
# DB helpers
# ---------------------------------------------------------------------------


def _load_watch_terms() -> list[WatchRecord]:
    with get_db() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    w.id          AS watch_id,
                    b.name        AS brand_name,
                    b.slug        AS brand_slug,
                    w.name        AS watch_name,
                    w.slug        AS watch_slug
                FROM watches w
                JOIN brands b ON b.id = w.brand_id
                WHERE b.active = TRUE
                ORDER BY w.id
                """
            )
            rows = cur.fetchall()

    records: list[WatchRecord] = []
    for watch_id, brand_name, brand_slug, watch_name, watch_slug in rows:
        terms: list[str] = []
        for raw in (brand_name, brand_slug, watch_name, watch_slug):
            if raw and len(raw) >= MIN_MATCH_LENGTH:
                normalised = raw.replace("-", " ").replace("_", " ").strip()
                if normalised and normalised not in terms:
                    terms.append(normalised)
        if terms:
            records.append(WatchRecord(watch_id=watch_id, match_terms=terms))

    logger.info("Loaded %d watches with match terms from DB", len(records))
    return records


def _build_pattern(records: list[WatchRecord]) -> re.Pattern:
    all_terms: list[str] = []
    seen: set[str] = set()
    for rec in records:
        for term in rec.match_terms:
            key = term.lower()
            if key not in seen:
                seen.add(key)
                all_terms.append(re.escape(term))
    all_terms.sort(key=len, reverse=True)
    pattern_str = r"\b(" + "|".join(all_terms) + r")\b"
    return re.compile(pattern_str, re.IGNORECASE)


def _find_matches(
    text: str,
    pattern: re.Pattern,
    records: list[WatchRecord],
) -> list[int]:
    found_terms = {m.lower() for m in pattern.findall(text)}
    if not found_terms:
        return []

    matched_ids: list[int] = []
    seen_ids: set[int] = set()
    for rec in records:
        if rec.watch_id in seen_ids:
            continue
        for term in rec.match_terms:
            if term.lower() in found_terms:
                matched_ids.append(rec.watch_id)
                seen_ids.add(rec.watch_id)
                break
    return matched_ids


def _upsert_mention(
    watch_id: int,
    post_id: str,
    title: str,
    url: str,
    sentiment: str,
    score: int,
    created_utc: float,
) -> bool:
    created_at = datetime.fromtimestamp(created_utc, tz=timezone.utc)
    with get_db() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO reddit_mentions
                  (watch_id, post_id, title, url, sentiment, score, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (post_id, watch_id) DO NOTHING
                """,
                (watch_id, post_id, title[:500], url, sentiment, score, created_at),
            )
            return cur.rowcount == 1


# ---------------------------------------------------------------------------
# Reddit public JSON API fetcher
# ---------------------------------------------------------------------------


def _fetch_listing(url: str, limit: int, cutoff_ts: float) -> list[dict]:
    """
    Fetch posts or comments from a Reddit public JSON listing endpoint.
    Paginates via 'after' token until we hit the cutoff timestamp or the limit.
    Returns a flat list of item 'data' dicts.
    """
    items: list[dict] = []
    after: Optional[str] = None
    page_size = min(limit, 100)  # Reddit max per request

    while len(items) < limit:
        params: dict = {"limit": page_size, "raw_json": 1}
        if after:
            params["after"] = after

        try:
            resp = _SESSION.get(url, params=params, timeout=15)
            resp.raise_for_status()
            data = resp.json()
        except Exception as exc:
            logger.warning("Reddit fetch failed (%s): %s", url, exc)
            break

        children = data.get("data", {}).get("children", [])
        if not children:
            break

        for child in children:
            item = child.get("data", {})
            created = item.get("created_utc", 0)
            if created < cutoff_ts:
                return items  # older than window — stop paginating
            items.append(item)

        after = data.get("data", {}).get("after")
        if not after or len(items) >= limit:
            break

        time.sleep(1)  # be polite between paginated requests

    return items


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------


def run() -> dict:
    """
    Poll r/MicrobrandWatches for recent submissions and comments,
    match against known brands/watches, and store mentions.

    Returns a stats dict for the cron orchestrator to log.
    """
    started_at = datetime.now(timezone.utc)
    logger.info(
        "Reddit listener: starting poll  subreddit=r/%s  window=%dh",
        SUBREDDIT_NAME,
        POLL_HOURS,
    )

    stats: dict = {
        "started_at": started_at.isoformat(),
        "subreddit": SUBREDDIT_NAME,
        "poll_hours": POLL_HOURS,
        "submissions_checked": 0,
        "comments_checked": 0,
        "mentions_inserted": 0,
        "mentions_skipped_duplicate": 0,
        "success": False,
        "error": None,
    }

    try:
        records = _load_watch_terms()
        if not records:
            logger.warning("No watches found in DB — run scrapers first")
            stats["success"] = True
            stats["finished_at"] = datetime.now(timezone.utc).isoformat()
            return stats

        pattern = _build_pattern(records)
        cutoff_ts = started_at.timestamp() - (POLL_HOURS * 3600)
        base = f"https://www.reddit.com/r/{SUBREDDIT_NAME}"

        # ---- Recent submissions ----
        logger.info("Fetching up to %d recent submissions", POST_LIMIT)
        posts = _fetch_listing(f"{base}/new.json", POST_LIMIT, cutoff_ts)
        for item in posts:
            stats["submissions_checked"] += 1
            title = item.get("title", "") or ""
            selftext = item.get("selftext", "") or ""
            if title in ("[deleted]", "[removed]") or not title:
                continue
            full_text = f"{title} {selftext}"
            matched_ids = _find_matches(full_text, pattern, records)
            if not matched_ids:
                continue
            post_id = f"t3_{item['id']}"
            url = f"https://www.reddit.com{item.get('permalink', '')}"
            sentiment = _score_sentiment(full_text)
            score = int(item.get("score", 0) or 0)
            for watch_id in matched_ids:
                inserted = _upsert_mention(
                    watch_id=watch_id,
                    post_id=post_id,
                    title=title,
                    url=url,
                    sentiment=sentiment,
                    score=score,
                    created_utc=item["created_utc"],
                )
                if inserted:
                    stats["mentions_inserted"] += 1
                else:
                    stats["mentions_skipped_duplicate"] += 1

        # ---- Recent comments ----
        logger.info("Fetching up to %d recent comments", COMMENT_LIMIT)
        comments = _fetch_listing(f"{base}/comments.json", COMMENT_LIMIT, cutoff_ts)
        for item in comments:
            stats["comments_checked"] += 1
            body = item.get("body", "") or ""
            if body in ("[deleted]", "[removed]") or not body.strip():
                continue
            matched_ids = _find_matches(body, pattern, records)
            if not matched_ids:
                continue
            post_id = f"t1_{item['id']}"
            url = f"https://www.reddit.com{item.get('permalink', '')}"
            sentiment = _score_sentiment(body)
            score = int(item.get("score", 0) or 0)
            title_text = body[:497] + "…" if len(body) > 500 else body
            for watch_id in matched_ids:
                inserted = _upsert_mention(
                    watch_id=watch_id,
                    post_id=post_id,
                    title=title_text,
                    url=url,
                    sentiment=sentiment,
                    score=score,
                    created_utc=item["created_utc"],
                )
                if inserted:
                    stats["mentions_inserted"] += 1
                else:
                    stats["mentions_skipped_duplicate"] += 1

        stats["success"] = True

    except Exception as exc:
        logger.error("Reddit listener failed: %s", exc, exc_info=True)
        stats["error"] = str(exc)
        stats["success"] = False

    stats["finished_at"] = datetime.now(timezone.utc).isoformat()
    logger.info(
        "Reddit listener: done  submissions=%d  comments=%d  inserted=%d  dupes=%d",
        stats["submissions_checked"],
        stats["comments_checked"],
        stats["mentions_inserted"],
        stats["mentions_skipped_duplicate"],
    )
    return stats


# ---------------------------------------------------------------------------
# Standalone execution
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import json as _json

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
    )
    print(_json.dumps(run(), indent=2))
