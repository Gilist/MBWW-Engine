"""
Alert trigger engine for MBWW Watch Tracker.

Runs after every score computation cycle.  For each alert type it:
  1. Detects which watches satisfy the trigger condition.
  2. Finds matching subscribers in user_alerts.
  3. Deduplicates against alert_log (never sends the same alert twice
     within the dedup window).
  4. Sends email via Resend API.
  5. Logs every sent email in alert_log.

Trigger conditions:
  restock    — previous status=sold_out, current=in_stock
  low_stock  — current=low_stock AND previous!=low_stock
  new_release— watch.created_at within last 2 hours
  pre_order  — previous!=pre_order, current=pre_order
  price_drop — latest price < subscriber's price_ceiling
  limited    — watch.is_limited=true AND new_release condition
  heat_spike — heat_score_7d increased >50% vs prior watch_scores row
  digest     — weekly summary (sent on configured day/hour)

Frequency handling (per user_alerts.frequency):
  instant — eligible for all individual trigger alerts.
  daily   — skipped for instant alerts; receives daily digest only.
  weekly  — skipped for instant alerts; receives weekly digest only.

Deduplication windows (checked via alert_log):
  restock / low_stock / pre_order / price_drop / heat_spike — 24 hours
  new_release / limited — 72 hours (a watch is "new" for longer)
  digest — 6 days (prevents double-send if cron drifts slightly)

Required env vars:
  RESEND_API_KEY   — Resend API key
  FROM_EMAIL       — verified sender, e.g. alerts@microbrandwatchworld.com
  DATABASE_URL     — Supabase PostgreSQL connection string

Optional env vars:
  DIGEST_DAY_OF_WEEK — 0=Mon … 6=Sun for weekly digest (default: 0 = Monday)
  DIGEST_HOUR_UTC    — UTC hour to send digest (default: 8)
  SITE_BASE_URL      — included in email footers (default: https://microbrandwatchworld.com)
"""

import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Optional

import resend

from .db import get_db

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

RESEND_API_KEY: str = os.environ.get("RESEND_API_KEY", "")
FROM_EMAIL: str = os.environ.get("FROM_EMAIL", "alerts@microbrandwatchworld.com")
SITE_URL: str = os.environ.get("SITE_BASE_URL", "https://microbrandwatchworld.com")

DIGEST_DAY: int = int(os.getenv("DIGEST_DAY_OF_WEEK", "0"))   # Monday
DIGEST_HOUR: int = int(os.getenv("DIGEST_HOUR_UTC", "8"))

# Deduplication windows by alert type
_DEDUP_HOURS: dict[str, int] = {
    "restock":     24,
    "low_stock":   24,
    "pre_order":   24,
    "price_drop":  24,
    "heat_spike":  24,
    "new_release": 72,
    "limited":     72,
    "digest":      6 * 24,  # 6 days
}


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------

class WatchInfo:
    __slots__ = ("watch_id", "name", "brand_name", "brand_id", "category_id",
                 "image_url", "is_limited", "created_at")

    def __init__(self, row: tuple) -> None:
        (self.watch_id, self.name, self.brand_name, self.brand_id,
         self.category_id, self.image_url, self.is_limited, self.created_at) = row


# ---------------------------------------------------------------------------
# Resend client initialisation
# ---------------------------------------------------------------------------

def _init_resend() -> None:
    if not RESEND_API_KEY:
        raise EnvironmentError(
            "RESEND_API_KEY environment variable is not set."
        )
    resend.api_key = RESEND_API_KEY


# ---------------------------------------------------------------------------
# DB helpers
# ---------------------------------------------------------------------------

def _load_all_watches() -> dict[int, WatchInfo]:
    """Return {watch_id: WatchInfo} for all watches."""
    sql = """
        SELECT w.id, w.name, b.name, b.id, w.category_id,
               w.image_url, w.is_limited, w.created_at
        FROM watches w
        JOIN brands b ON b.id = w.brand_id
        WHERE b.active = TRUE
    """
    with get_db() as conn:
        with conn.cursor() as cur:
            cur.execute(sql)
            return {row[0]: WatchInfo(row) for row in cur.fetchall()}


def _already_sent(
    user_id: str,
    watch_id: Optional[int],
    alert_type: str,
    within_hours: int,
) -> bool:
    """Return True if an identical alert was already logged within the dedup window."""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=within_hours)
    sql = """
        SELECT 1 FROM alert_log
        WHERE user_id    = %s
          AND alert_type = %s
          AND sent_at   >= %s
          AND (watch_id = %s OR (%s IS NULL AND watch_id IS NULL))
        LIMIT 1
    """
    with get_db() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (user_id, alert_type, cutoff, watch_id, watch_id))
            return cur.fetchone() is not None


def _log_alert(
    user_id: str,
    watch_id: Optional[int],
    alert_type: str,
    subject: str,
) -> None:
    sql = """
        INSERT INTO alert_log (user_id, watch_id, alert_type, email_subject)
        VALUES (%s, %s, %s, %s)
    """
    with get_db() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (user_id, watch_id, alert_type, subject))


def _find_subscribers(
    watch_id: int,
    brand_id: int,
    category_id: Optional[int],
    alert_type: str,
    price_ceiling_check: Optional[float] = None,
) -> list[tuple[str, str, Optional[float]]]:
    """
    Return [(user_id, email, price_ceiling)] for active subscribers
    whose alert matches this watch/brand/category and alert_type.

    Frequency filter: only 'instant' users receive individual trigger alerts.
    Daily/weekly users receive digest emails only.
    """
    sql = """
        SELECT u.id, u.email, ua.price_ceiling
        FROM user_alerts ua
        JOIN users u ON u.id = ua.user_id
        WHERE ua.active     = TRUE
          AND ua.alert_type = %s
          AND ua.frequency  = 'instant'
          AND (
              ua.watch_id    = %s
              OR ua.brand_id = %s
              OR (ua.category_id = %s AND %s IS NOT NULL)
          )
    """
    with get_db() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (alert_type, watch_id, brand_id, category_id, category_id))
            rows = cur.fetchall()

    # Apply optional price ceiling filter (for price_drop alerts)
    if price_ceiling_check is not None:
        rows = [r for r in rows if r[2] is None or price_ceiling_check <= float(r[2])]

    return rows


# ---------------------------------------------------------------------------
# Trigger detection
# ---------------------------------------------------------------------------

def _detect_availability_changes() -> dict[str, list[int]]:
    """
    Compare the two most recent availability_history rows per watch.
    Returns {alert_type: [watch_id, ...]} for restock, low_stock, pre_order.
    """
    sql = """
        WITH ranked AS (
            SELECT
                watch_id,
                status,
                ROW_NUMBER() OVER (PARTITION BY watch_id ORDER BY recorded_at DESC) AS rn
            FROM availability_history
        )
        SELECT
            curr.watch_id,
            prev.status AS prev_status,
            curr.status AS curr_status
        FROM ranked curr
        LEFT JOIN ranked prev
               ON prev.watch_id = curr.watch_id AND prev.rn = 2
        WHERE curr.rn = 1
          AND prev.status IS NOT NULL          -- need at least 2 records
          AND curr.status != prev.status       -- only fetch real changes
    """
    triggered: dict[str, list[int]] = {
        "restock":   [],
        "low_stock": [],
        "pre_order": [],
    }
    with get_db() as conn:
        with conn.cursor() as cur:
            cur.execute(sql)
            for watch_id, prev_status, curr_status in cur.fetchall():
                if prev_status == "sold_out" and curr_status == "in_stock":
                    triggered["restock"].append(watch_id)
                if curr_status == "low_stock" and prev_status != "low_stock":
                    triggered["low_stock"].append(watch_id)
                if curr_status == "pre_order" and prev_status != "pre_order":
                    triggered["pre_order"].append(watch_id)
    return triggered


def _detect_new_releases(window_hours: int = 2) -> list[int]:
    """Watches whose created_at falls within the last window_hours."""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=window_hours)
    sql = "SELECT id FROM watches WHERE created_at >= %s"
    with get_db() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (cutoff,))
            return [row[0] for row in cur.fetchall()]


def _detect_price_drops() -> list[tuple[int, float, str]]:
    """
    Find watches where the latest price is lower than the previous price.
    Returns [(watch_id, new_price, currency), ...].
    """
    sql = """
        WITH ranked AS (
            SELECT
                watch_id,
                price,
                currency,
                ROW_NUMBER() OVER (PARTITION BY watch_id ORDER BY recorded_at DESC) AS rn
            FROM price_history
        )
        SELECT curr.watch_id, curr.price, curr.currency
        FROM ranked curr
        JOIN ranked prev ON prev.watch_id = curr.watch_id AND prev.rn = 2
        WHERE curr.rn = 1
          AND curr.price < prev.price
    """
    with get_db() as conn:
        with conn.cursor() as cur:
            cur.execute(sql)
            return [(row[0], float(row[1]), row[2]) for row in cur.fetchall()]


def _detect_heat_spikes() -> list[int]:
    """
    Watches where the latest heat_score_7d increased >50% vs the prior score row.
    """
    sql = """
        WITH ranked AS (
            SELECT
                watch_id,
                heat_score_7d,
                ROW_NUMBER() OVER (PARTITION BY watch_id ORDER BY computed_at DESC) AS rn
            FROM watch_scores
        )
        SELECT curr.watch_id
        FROM ranked curr
        JOIN ranked prev ON prev.watch_id = curr.watch_id AND prev.rn = 2
        WHERE curr.rn = 1
          AND prev.heat_score_7d > 0
          AND curr.heat_score_7d > (prev.heat_score_7d * 1.5)
    """
    with get_db() as conn:
        with conn.cursor() as cur:
            cur.execute(sql)
            return [row[0] for row in cur.fetchall()]


def _is_digest_window(now: datetime) -> bool:
    """Return True if it's the configured digest send window (day + hour match)."""
    return now.weekday() == DIGEST_DAY and now.hour == DIGEST_HOUR


# ---------------------------------------------------------------------------
# Email templates
# ---------------------------------------------------------------------------

def _render_html(subject: str, body_html: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{subject}</title>
</head>
<body style="margin:0;padding:0;background:#f4f3f0;font-family:Georgia,serif;">
<table width="100%" cellpadding="0" cellspacing="0" border="0">
  <tr><td align="center" style="padding:32px 16px;">
    <table width="600" cellpadding="0" cellspacing="0" border="0"
           style="background:#fff;border:1px solid #e0ddd8;border-radius:6px;overflow:hidden;">

      <!-- Header -->
      <tr>
        <td style="background:#0a0a08;padding:0 0 0 0;border-top:3px solid #c9a84c;">
          <table width="100%" cellpadding="0" cellspacing="0" border="0">
            <tr>
              <td style="padding:20px 32px;">
                <span style="font-family:Georgia,serif;font-size:13px;color:#c9a84c;letter-spacing:3px;text-transform:uppercase;">Microbrand Watch World</span>
              </td>
            </tr>
          </table>
        </td>
      </tr>

      <!-- Body -->
      <tr>
        <td style="padding:32px 32px 24px;color:#1a1a1a;font-family:Georgia,serif;font-size:15px;line-height:1.7;">
          {body_html}
        </td>
      </tr>

      <!-- Divider -->
      <tr><td style="padding:0 32px;"><hr style="border:none;border-top:1px solid #e8e6e1;margin:0;"></td></tr>

      <!-- Footer -->
      <tr>
        <td style="padding:18px 32px;font-family:Arial,sans-serif;font-size:12px;color:#999;">
          You&rsquo;re receiving this because you subscribed to watch alerts at
          <a href="{SITE_URL}" style="color:#666;text-decoration:underline;">{SITE_URL}</a>.
        </td>
      </tr>

    </table>
  </td></tr>
</table>
</body>
</html>"""


def _build_email(alert_type: str, watch: WatchInfo, extra: dict) -> tuple[str, str]:
    """Return (subject, html_body) for the given alert type."""
    name = f"{watch.brand_name} {watch.name}"

    BADGE = (
        "display:inline-block;padding:4px 12px;border-radius:3px;"
        "font-family:Arial,sans-serif;font-size:12px;font-weight:bold;"
        "letter-spacing:0.5px;text-transform:uppercase;margin-bottom:16px;"
    )
    CTA = (
        "display:inline-block;margin-top:24px;padding:12px 28px;"
        "background:#c9a84c;color:#0a0a08 !important;text-decoration:none;"
        "font-family:Arial,sans-serif;font-size:13px;font-weight:bold;"
        "letter-spacing:0.5px;border-radius:3px;"
    )
    TITLE = (
        "margin:0 0 12px;font-family:Georgia,serif;font-size:22px;"
        "font-weight:normal;color:#111;line-height:1.3;"
    )
    TEXT = "margin:0 0 10px;font-family:Georgia,serif;font-size:15px;color:#444;line-height:1.7;"

    if alert_type == "restock":
        subject = f"Back in stock: {name}"
        body = f"""
<span style="{BADGE}background:#d4edda;color:#155724;">Back In Stock</span>
<h2 style="{TITLE}">{name}</h2>
<p style="{TEXT}">Great news — <strong>{name}</strong> is back in stock.</p>
<p style="{TEXT}">Quantities may be limited. Act fast.</p>
<a href="{SITE_URL}" style="{CTA}">View on MBWW</a>"""

    elif alert_type == "low_stock":
        subject = f"Low stock warning: {name}"
        body = f"""
<span style="{BADGE}background:#fff3cd;color:#856404;">Low Stock</span>
<h2 style="{TITLE}">{name}</h2>
<p style="{TEXT}"><strong>{name}</strong> is running low. Only a few units remain.</p>
<a href="{SITE_URL}" style="{CTA}">View on MBWW</a>"""

    elif alert_type == "new_release":
        subject = f"New release: {name}"
        body = f"""
<span style="{BADGE}background:#cce5ff;color:#004085;">New Release</span>
<h2 style="{TITLE}">{name}</h2>
<p style="{TEXT}">A new watch has just dropped from {watch.brand_name}: <strong>{watch.name}</strong>.</p>
<a href="{SITE_URL}" style="{CTA}">View on MBWW</a>"""

    elif alert_type == "limited":
        subject = f"Limited edition drop: {name}"
        body = f"""
<span style="{BADGE}background:#fde8c8;color:#7a3b00;">Limited Edition</span>
<h2 style="{TITLE}">{name}</h2>
<p style="{TEXT}"><strong>{name}</strong> is a new limited edition from {watch.brand_name}. These typically sell out fast.</p>
<a href="{SITE_URL}" style="{CTA}">View on MBWW</a>"""

    elif alert_type == "pre_order":
        subject = f"Pre-order now open: {name}"
        body = f"""
<span style="{BADGE}background:#e2d9f3;color:#432874;">Pre-Order Open</span>
<h2 style="{TITLE}">{name}</h2>
<p style="{TEXT}">Pre-orders are now open for <strong>{name}</strong> by {watch.brand_name}.</p>
<a href="{SITE_URL}" style="{CTA}">View on MBWW</a>"""

    elif alert_type == "price_drop":
        price = extra.get("price", "")
        currency = extra.get("currency", "")
        subject = f"Price drop: {name} now {currency} {price}"
        body = f"""
<span style="{BADGE}background:#f8d7da;color:#721c24;">Price Drop</span>
<h2 style="{TITLE}">{name}</h2>
<p style="{TEXT}">The price of <strong>{name}</strong> has dropped to <strong>{currency}&nbsp;{price}</strong>.</p>
<a href="{SITE_URL}" style="{CTA}">View on MBWW</a>"""

    elif alert_type == "heat_spike":
        subject = f"Trending on Reddit: {name}"
        body = f"""
<span style="{BADGE}background:#ffd6d6;color:#8b0000;">Reddit Heat Spike</span>
<h2 style="{TITLE}">{name}</h2>
<p style="{TEXT}"><strong>{name}</strong> is trending on r/MicrobrandWatches — mentions surged 50%+ this week.</p>
<a href="https://reddit.com/r/MicrobrandWatches" style="{CTA}">View on Reddit</a>"""

    else:
        subject = f"MBWW Alert: {name}"
        body = f"<p style='{TEXT}'>An alert was triggered for <strong>{name}</strong>.</p>"

    return subject, _render_html(subject, body)


def _build_digest_email(
    new_releases: list[WatchInfo],
    top_heat: list[tuple[WatchInfo, float]],
) -> tuple[str, str]:
    """Build the weekly digest email."""
    subject = "Your weekly MBWW watch digest"

    releases_html = ""
    if new_releases:
        items = "".join(
            f"<li><strong>{w.brand_name} {w.name}</strong>"
            f"{'&nbsp;<em>(Limited Edition)</em>' if w.is_limited else ''}</li>"
            for w in new_releases[:10]
        )
        releases_html = f"<h3>New This Week</h3><ul>{items}</ul>"
    else:
        releases_html = "<h3>New This Week</h3><p>No new releases this week.</p>"

    heat_html = ""
    if top_heat:
        items = "".join(
            f"<li><strong>{w.brand_name} {w.name}</strong> "
            f"— Heat Score: {score:.1f}</li>"
            for w, score in top_heat[:5]
        )
        heat_html = f"<h3>Community Picks (r/MicrobrandWatches)</h3><ul>{items}</ul>"

    body = f"""
<h2>Your Weekly Watch Digest</h2>
<p>Here&rsquo;s what happened in the microbrand world this week.</p>
{releases_html}
{heat_html}
<a class="cta" href="{SITE_URL}">Visit MBWW</a>"""

    return subject, _render_html(subject, body)


# ---------------------------------------------------------------------------
# Email sending
# ---------------------------------------------------------------------------

def _send_email(to: str, subject: str, html: str) -> bool:
    """
    Send via Resend API.  Returns True on success, False on failure.
    Errors are logged but not re-raised so one bad address doesn't
    block the rest of the send queue.
    """
    try:
        resend.Emails.send({
            "from": FROM_EMAIL,
            "to": [to],
            "subject": subject,
            "html": html,
        })
        return True
    except Exception as exc:
        logger.error("Resend failed  to=%s  subject=%s  error=%s", to, subject, exc)
        return False


# ---------------------------------------------------------------------------
# Per-alert-type dispatch
# ---------------------------------------------------------------------------

def _dispatch(
    alert_type: str,
    watch: WatchInfo,
    extra: dict,
    stats: dict,
) -> None:
    """
    Find subscribers, deduplicate, send, log.
    Called once per (alert_type, watch).
    """
    dedup_hours = _DEDUP_HOURS.get(alert_type, 24)

    subscribers = _find_subscribers(
        watch_id=watch.watch_id,
        brand_id=watch.brand_id,
        category_id=watch.category_id,
        alert_type=alert_type,
        price_ceiling_check=extra.get("price") if alert_type == "price_drop" else None,
    )

    for user_id, email, _price_ceiling in subscribers:
        if _already_sent(user_id, watch.watch_id, alert_type, dedup_hours):
            stats["skipped_duplicate"] += 1
            continue

        subject, html = _build_email(alert_type, watch, extra)
        sent = _send_email(email, subject, html)

        if sent:
            _log_alert(user_id, watch.watch_id, alert_type, subject)
            stats["sent"] += 1
            logger.info(
                "Alert sent  type=%s  watch_id=%d  to=%s",
                alert_type, watch.watch_id, email,
            )
        else:
            stats["send_errors"] += 1


# ---------------------------------------------------------------------------
# Weekly digest dispatch
# ---------------------------------------------------------------------------

def _dispatch_digest(watches: dict[int, WatchInfo], stats: dict) -> None:
    """Send the weekly digest to all digest subscribers (daily + weekly frequency)."""
    # New releases in last 7 days
    cutoff_7d = datetime.now(timezone.utc) - timedelta(days=7)
    new_releases = [
        w for w in watches.values()
        if w.created_at and w.created_at >= cutoff_7d
    ]

    # Top 5 by heat_score_7d
    sql = """
        SELECT DISTINCT ON (watch_id) watch_id, heat_score_7d
        FROM watch_scores
        ORDER BY watch_id, computed_at DESC
    """
    with get_db() as conn:
        with conn.cursor() as cur:
            cur.execute(sql)
            heat_rows = cur.fetchall()

    top_heat: list[tuple[WatchInfo, float]] = sorted(
        [
            (watches[row[0]], float(row[1]))
            for row in heat_rows
            if row[0] in watches and float(row[1]) > 0
        ],
        key=lambda x: x[1],
        reverse=True,
    )[:5]

    # Digest subscribers (instant users excluded — they get individual alerts)
    sql_subs = """
        SELECT DISTINCT u.id, u.email
        FROM user_alerts ua
        JOIN users u ON u.id = ua.user_id
        WHERE ua.active     = TRUE
          AND ua.alert_type = 'digest'
          AND ua.frequency IN ('daily', 'weekly')
    """
    with get_db() as conn:
        with conn.cursor() as cur:
            cur.execute(sql_subs)
            digest_subs = cur.fetchall()

    dedup_hours = _DEDUP_HOURS["digest"]
    subject, html = _build_digest_email(new_releases, top_heat)

    for user_id, email in digest_subs:
        if _already_sent(user_id, None, "digest", dedup_hours):
            stats["skipped_duplicate"] += 1
            continue
        sent = _send_email(email, subject, html)
        if sent:
            _log_alert(user_id, None, "digest", subject)
            stats["sent"] += 1
            logger.info("Digest sent  to=%s", email)
        else:
            stats["send_errors"] += 1


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def run() -> dict:
    """
    Detect all alert conditions, match subscribers, send emails, log results.
    Returns a stats dict for the cron orchestrator.
    """
    started_at = datetime.now(timezone.utc)
    logger.info("Alert engine: starting run")

    stats: dict = {
        "started_at": started_at.isoformat(),
        "sent": 0,
        "skipped_duplicate": 0,
        "send_errors": 0,
        "success": False,
        "error": None,
    }

    try:
        _init_resend()
        watches = _load_all_watches()

        if not watches:
            logger.warning("No watches in DB — nothing to alert on")
            stats["success"] = True
            stats["finished_at"] = datetime.now(timezone.utc).isoformat()
            return stats

        # ---- Availability changes (restock / low_stock / pre_order) ----
        avail_changes = _detect_availability_changes()
        for alert_type, watch_ids in avail_changes.items():
            for watch_id in watch_ids:
                if watch_id not in watches:
                    continue
                watch = watches[watch_id]
                _dispatch(alert_type, watch, {}, stats)

        # ---- New releases (and limited edition sub-type) ----
        new_ids = _detect_new_releases(window_hours=2)
        for watch_id in new_ids:
            if watch_id not in watches:
                continue
            watch = watches[watch_id]
            _dispatch("new_release", watch, {}, stats)
            if watch.is_limited:
                _dispatch("limited", watch, {}, stats)

        # ---- Price drops ----
        price_drops = _detect_price_drops()
        for watch_id, new_price, currency in price_drops:
            if watch_id not in watches:
                continue
            watch = watches[watch_id]
            _dispatch(
                "price_drop",
                watch,
                {"price": f"{new_price:.2f}", "currency": currency},
                stats,
            )

        # ---- Heat spikes ----
        spike_ids = _detect_heat_spikes()
        for watch_id in spike_ids:
            if watch_id not in watches:
                continue
            _dispatch("heat_spike", watches[watch_id], {}, stats)

        # ---- Weekly digest (only if we're in the configured send window) ----
        if _is_digest_window(started_at):
            logger.info("Digest window active — sending weekly digest")
            _dispatch_digest(watches, stats)
        else:
            logger.debug(
                "Digest window inactive  weekday=%d  hour=%d  (configured: day=%d hour=%d)",
                started_at.weekday(), started_at.hour, DIGEST_DAY, DIGEST_HOUR,
            )

        stats["success"] = True

    except Exception as exc:
        logger.error("Alert engine failed: %s", exc, exc_info=True)
        stats["error"] = str(exc)
        stats["success"] = False

    stats["finished_at"] = datetime.now(timezone.utc).isoformat()
    logger.info(
        "Alert engine: done  sent=%d  dupes=%d  errors=%d",
        stats["sent"], stats["skipped_duplicate"], stats["send_errors"],
    )
    return stats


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
