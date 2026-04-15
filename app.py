"""
Vercel WSGI entrypoint — MBWW Watch Tracker.
Flask app with a single cron route at /api/cron/scrape.
"""

import logging
import os
import sys
import time

from flask import Flask, request, jsonify

# Make the project root importable
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-8s %(name)s %(message)s",
    stream=sys.stdout,
    force=True,
)
logger = logging.getLogger("cron.scrape")

app = Flask(__name__)

_CRON_SECRET: str = os.environ.get("CRON_SECRET", "")


def _is_authorised(auth_header):
    if not _CRON_SECRET:
        logger.warning("CRON_SECRET is not set — endpoint is unprotected")
        return True
    if not auth_header:
        return False
    parts = auth_header.split(" ", 1)
    return len(parts) == 2 and parts[0] == "Bearer" and parts[1] == _CRON_SECRET


def _run_step(name, fn):
    t0 = time.monotonic()
    try:
        result = fn()
        elapsed = round(time.monotonic() - t0, 2)
        logger.info("Step '%s' completed in %.2fs", name, elapsed)
        if isinstance(result, dict):
            result["elapsed_seconds"] = elapsed
            return result
        return {"success": True, "elapsed_seconds": elapsed}
    except Exception as exc:
        elapsed = round(time.monotonic() - t0, 2)
        logger.error("Step '%s' failed: %s", name, exc, exc_info=True)
        return {"success": False, "error": str(exc), "elapsed_seconds": elapsed}


def _run_pipeline():
    wall_start = time.monotonic()

    from scraper.brands.traska import run as run_traska
    from scraper.brands.farer import run as run_farer
    traska_result = _run_step("scrape:traska", run_traska)
    farer_result  = _run_step("scrape:farer",  run_farer)

    from scraper.reddit_listener import run as run_reddit
    reddit_result = _run_step("reddit", run_reddit)

    from scraper.scoring import run as run_scoring
    scoring_result = _run_step("scoring", run_scoring)

    from scraper.alerts import run as run_alerts
    alerts_result = _run_step("alerts", run_alerts)

    total_elapsed = round(time.monotonic() - wall_start, 2)
    return {
        "ok": True,
        "total_elapsed_seconds": total_elapsed,
        "steps": {
            "scrape_traska": traska_result,
            "scrape_farer":  farer_result,
            "reddit":        reddit_result,
            "scoring":       scoring_result,
            "alerts":        alerts_result,
        },
    }


@app.route("/api/cron/scrape", methods=["GET"])
def scrape():
    auth_header = request.headers.get("Authorization")
    if not _is_authorised(auth_header):
        return jsonify({"ok": False, "error": "Unauthorized"}), 401

    logger.info("Cron invoked — starting pipeline")
    try:
        payload = _run_pipeline()
    except Exception as exc:
        logger.error("Pipeline crashed: %s", exc, exc_info=True)
        payload = {"ok": False, "error": str(exc)}

    return jsonify(payload), 200
