"""
Scoring engine for MBWW Watch Tracker.

Computes three proprietary scores per watch and writes them to watch_scores:

  1. availability_score   (0.0 – 1.0 | NULL)
       in_stock=1.0, low_stock=0.5, pre_order=0.3,
       coming_soon=0.2, sold_out=0.0, unknown=NULL

  2. heat_score_7d / heat_score_30d
       Weighted Reddit mention count over rolling 7-day and 30-day windows.
       Weights: positive=1.0, neutral=0.5, negative=0.2

  3. hype_reality_index   (NULL until enough data)
       Ratio of pre-release Reddit buzz (7 days before watch.created_at)
       to sell-out speed (days from release to first sold_out record).
       High buzz + fast sell-out → high score.
       High buzz + still in stock after 30 days → low score.
       NULL when: no pre-release data OR watch is < 30 days old with no sell-out.

All scores are computed in a single pass using bulk SQL aggregations,
then written to watch_scores in one batch INSERT.

Designed to run after every scrape cycle.
"""

import logging
from datetime import datetime, timezone
from typing import Optional

from .db import get_db

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Availability score map
# ---------------------------------------------------------------------------

AVAILABILITY_SCORE: dict[str, Optional[float]] = {
    "in_stock":    1.0,
    "low_stock":   0.5,
    "pre_order":   0.3,
    "coming_soon": 0.2,
    "sold_out":    0.0,
    "unknown":     None,  # excluded from score; stored as NULL
}

# Sentiment weights for heat scores
SENTIMENT_WEIGHT: dict[str, float] = {
    "positive": 1.0,
    "neutral":  0.5,
    "negative": 0.2,
}

# After this many days since release with no sell-out, treat sell-out speed
# as MAX_DAYS_NO_SELLOUT (dampens the hype_reality_index for slow movers)
MAX_DAYS_NO_SELLOUT: int = 30


# ---------------------------------------------------------------------------
# SQL helpers
# ---------------------------------------------------------------------------

_SQL_LATEST_AVAILABILITY = """
    SELECT DISTINCT ON (watch_id)
        watch_id,
        status
    FROM availability_history
    ORDER BY watch_id, recorded_at DESC
"""

_SQL_HEAT_7D = """
    SELECT
        watch_id,
        COALESCE(SUM(
            CASE sentiment
                WHEN 'positive' THEN 1.0
                WHEN 'neutral'  THEN 0.5
                WHEN 'negative' THEN 0.2
                ELSE 0.0
            END
        ), 0) AS heat
    FROM reddit_mentions
    WHERE created_at >= NOW() - INTERVAL '7 days'
    GROUP BY watch_id
"""

_SQL_HEAT_30D = """
    SELECT
        watch_id,
        COALESCE(SUM(
            CASE sentiment
                WHEN 'positive' THEN 1.0
                WHEN 'neutral'  THEN 0.5
                WHEN 'negative' THEN 0.2
                ELSE 0.0
            END
        ), 0) AS heat
    FROM reddit_mentions
    WHERE created_at >= NOW() - INTERVAL '30 days'
    GROUP BY watch_id
"""

# Pre-release heat: weighted mentions in the 7 days BEFORE each watch's release
_SQL_PRE_RELEASE_HEAT = """
    SELECT
        w.id AS watch_id,
        COALESCE(SUM(
            CASE rm.sentiment
                WHEN 'positive' THEN 1.0
                WHEN 'neutral'  THEN 0.5
                WHEN 'negative' THEN 0.2
                ELSE 0.0
            END
        ), 0) AS pre_heat,
        w.created_at AS released_at
    FROM watches w
    LEFT JOIN reddit_mentions rm
           ON rm.watch_id   = w.id
          AND rm.created_at >= w.created_at - INTERVAL '7 days'
          AND rm.created_at <  w.created_at
    GROUP BY w.id, w.created_at
"""

# Days from release to the FIRST sold_out record after release
_SQL_DAYS_TO_SELLOUT = """
    SELECT
        w.id AS watch_id,
        EXTRACT(EPOCH FROM (MIN(ah.recorded_at) - w.created_at)) / 86400.0
            AS days_to_sellout
    FROM watches w
    JOIN availability_history ah
      ON ah.watch_id    = w.id
     AND ah.status      = 'sold_out'
     AND ah.recorded_at >= w.created_at
    GROUP BY w.id
"""

# All watch IDs (so we cover watches with no mentions / no history yet)
_SQL_ALL_WATCH_IDS = "SELECT id FROM watches"

_SQL_BATCH_INSERT_SCORES = """
    INSERT INTO watch_scores
      (watch_id, availability_score, heat_score_7d, heat_score_30d,
       hype_reality_index, computed_at)
    VALUES %s
"""


# ---------------------------------------------------------------------------
# Core computation
# ---------------------------------------------------------------------------


def _compute_hype_reality(
    pre_heat: float,
    released_at: datetime,
    days_to_sellout: Optional[float],
    now: datetime,
) -> Optional[float]:
    """
    Return the Hype vs Reality Index, or None if there's not enough data.

    Formula:
        index = pre_release_heat / max(days_to_sellout, 0.5)

    - pre_heat == 0 → None  (no pre-release buzz to measure against)
    - watch released < MAX_DAYS_NO_SELLOUT days ago AND no sell-out yet
      → None  (too early to judge)
    - watch released >= MAX_DAYS_NO_SELLOUT days ago AND no sell-out yet
      → treat days_to_sellout = MAX_DAYS_NO_SELLOUT  (slow mover, low score)

    Minimum denominator of 0.5 days prevents division-by-zero for watches
    that sold out within hours of appearing in our DB.
    """
    if pre_heat == 0:
        return None

    if days_to_sellout is None:
        days_since_release = (now - released_at).total_seconds() / 86400
        if days_since_release < MAX_DAYS_NO_SELLOUT:
            return None  # too early — come back next cycle
        days_to_sellout = float(MAX_DAYS_NO_SELLOUT)

    denominator = max(days_to_sellout, 0.5)
    return round(pre_heat / denominator, 3)


def run() -> dict:
    """
    Compute scores for all watches and write to watch_scores.
    Returns a stats dict for the cron orchestrator.
    """
    started_at = datetime.now(timezone.utc)
    logger.info("Scoring engine: starting run")

    stats: dict = {
        "started_at": started_at.isoformat(),
        "watches_scored": 0,
        "watches_with_hype_index": 0,
        "success": False,
        "error": None,
    }

    try:
        with get_db() as conn:
            with conn.cursor() as cur:

                # ---- 1. Fetch all watch IDs ----
                cur.execute(_SQL_ALL_WATCH_IDS)
                all_watch_ids: set[int] = {row[0] for row in cur.fetchall()}

                if not all_watch_ids:
                    logger.warning("No watches in DB — nothing to score")
                    stats["success"] = True
                    stats["finished_at"] = datetime.now(timezone.utc).isoformat()
                    return stats

                # ---- 2. Latest availability status per watch ----
                cur.execute(_SQL_LATEST_AVAILABILITY)
                avail_map: dict[int, Optional[float]] = {}
                for watch_id, status in cur.fetchall():
                    avail_map[watch_id] = AVAILABILITY_SCORE.get(status)

                # ---- 3. Heat scores ----
                cur.execute(_SQL_HEAT_7D)
                heat7_map: dict[int, float] = {
                    row[0]: float(row[1]) for row in cur.fetchall()
                }

                cur.execute(_SQL_HEAT_30D)
                heat30_map: dict[int, float] = {
                    row[0]: float(row[1]) for row in cur.fetchall()
                }

                # ---- 4. Pre-release heat and release timestamps ----
                cur.execute(_SQL_PRE_RELEASE_HEAT)
                pre_heat_map: dict[int, tuple[float, datetime]] = {
                    row[0]: (float(row[1]), row[2])
                    for row in cur.fetchall()
                }  # watch_id → (pre_heat, released_at)

                # ---- 5. Days to first sell-out ----
                cur.execute(_SQL_DAYS_TO_SELLOUT)
                sellout_map: dict[int, float] = {
                    row[0]: float(row[1]) for row in cur.fetchall()
                }

            # ---- 6. Compute scores and build batch payload ----
            now = datetime.now(timezone.utc)
            rows: list[tuple] = []

            for watch_id in sorted(all_watch_ids):
                availability_score = avail_map.get(watch_id)      # None → NULL
                heat_7d  = heat7_map.get(watch_id,  0.0)
                heat_30d = heat30_map.get(watch_id, 0.0)

                pre_heat_data = pre_heat_map.get(watch_id)
                if pre_heat_data:
                    pre_heat, released_at = pre_heat_data
                    days_to_sellout = sellout_map.get(watch_id)
                    hype_reality = _compute_hype_reality(
                        pre_heat, released_at, days_to_sellout, now
                    )
                else:
                    hype_reality = None

                rows.append((
                    watch_id,
                    availability_score,
                    round(heat_7d,  4),
                    round(heat_30d, 4),
                    hype_reality,
                    now,
                ))

                if hype_reality is not None:
                    stats["watches_with_hype_index"] += 1

            # ---- 7. Batch insert into watch_scores ----
            if rows:
                _batch_insert_scores(rows)
                stats["watches_scored"] = len(rows)
                logger.info(
                    "Scoring engine: wrote %d score rows  (%d with hype index)",
                    len(rows),
                    stats["watches_with_hype_index"],
                )

        stats["success"] = True

    except Exception as exc:
        logger.error("Scoring engine failed: %s", exc, exc_info=True)
        stats["error"] = str(exc)
        stats["success"] = False

    stats["finished_at"] = datetime.now(timezone.utc).isoformat()
    return stats


def _batch_insert_scores(rows: list[tuple]) -> None:
    """
    Insert all score rows in a single round-trip using psycopg2's
    execute_values for efficiency.
    """
    from psycopg2.extras import execute_values

    sql = """
        INSERT INTO watch_scores
          (watch_id, availability_score, heat_score_7d, heat_score_30d,
           hype_reality_index, computed_at)
        VALUES %s
    """
    with get_db() as conn:
        with conn.cursor() as cur:
            execute_values(cur, sql, rows, page_size=200)


# ---------------------------------------------------------------------------
# Standalone execution
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import json as _json
    import logging as _logging

    _logging.basicConfig(
        level=_logging.INFO,
        format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
    )
    print(_json.dumps(run(), indent=2, default=str))
