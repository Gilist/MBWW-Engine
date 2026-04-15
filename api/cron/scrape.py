"""
Vercel Cron Job — MBWW Watch Tracker orchestrator (Flask / WSGI).

Runs daily at 08:00 UTC (see vercel.json).  Executes the full pipeline:
  1. Scrape brand websites (Traska + Farer)
  2. Poll Reddit for new mentions
  3. Compute watch scores
  4. Evaluate alert conditions and send emails

Endpoint: GET /api/cron/scrape
Security: validates the Authorization: Bearer <CRON_SECRET> header that
          Vercel injects automatically on every cron invocation.
"""

import json
import logging
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from flask import Flask, request, jsonify

# ---------------------------------------------------------------------------
# Make the project root importable when running inside Vercel's sandbox.
# ---------------------------------------------------------------------------
_HERE = os.path.dirname(os.path.abspath(__file__))       # api/cron/
_ROOT = os.path.abspath(os.path.join(_HERE, "..", "..")) # MBWW-Engine/
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-8s %(name)s %(message)s",
    stream=sys.stdout,
    force=True,
)
logger = logging.getLogger("cron.scrape")

# ---------------------------------------------------------------------------
# Flask app  (Vercel looks for a module-level `app` variable)
# ---------------------------------------------------------------------------
app = Flask(__name__)

_CRON_SECRET: str = os.environ.get("CRON_SECRET", "")


def _is_authorised(auth_header: str | None) -> bool:
    if not _CRON_SECRET:
        logger.warning("CRON_SECRET is not set — endpoint is unprotected")
        return True
    if not auth_header:
        return False
    parts = auth_header.split(" ", 1)
    return len(parts) == 2 and parts[0] == "Bearer" and parts[1] == _CRON_SECRET


def _run_step(name: str, fn) -> dict:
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
        logger.error("Step '%s' failed after %.2fs: %s", name, elapsed, exc, exc_info=True)
        return {"success": False, "error": str(exc), "elapsed_seconds": elapsed}


def _run_pipeline() -> dict:
    import importlib
    from pathlib import Path

    wall_start = time.monotonic()

    _brands_dir = Path(__file__).parent.parent / "scraper" / "brands"
    _brand_steps = []
    for _f in sorted(_brands_dir.glob("*.py")):
        if _f.stem == "__init__":
            continue
        try:
            _mod = importlib.import_module(f"scraper.brands.{_f.stem}")
            _brand_steps.append((f"scrape:{_f.stem}", _mod.run))
        except Exception as exc:
            logger.warning("Could not load brand scraper '%s': %s", _f.stem, exc)

    # Run all brand scrapers concurrently (I/O-bound — safe with threads)
    brand_results: dict = {}
    with ThreadPoolExecutor(max_workers=10) as pool:
        future_to_name = {pool.submit(_run_step, name, fn): name for name, fn in _brand_steps}
        for future in as_completed(future_to_name):
            name = future_to_name[future]
            brand_results[name] = future.result()

    from scraper.reddit_listener import run as run_reddit
    reddit_result = _run_step("reddit", run_reddit)

    from scraper.scoring import run as run_scoring
    scoring_result = _run_step("scoring", run_scoring)

    from scraper.alerts import run as run_alerts
    alerts_result = _run_step("alerts", run_alerts)

    total_elapsed = round(time.monotonic() - wall_start, 2)
    if total_elapsed > 50:
        logger.warning("Pipeline took %.2fs — approaching Vercel 60s timeout.", total_elapsed)

    return {
        "ok": True,
        "total_elapsed_seconds": total_elapsed,
        "steps": {
            **{k.replace(":", "_"): v for k, v in brand_results.items()},
            "reddit":  reddit_result,
            "scoring": scoring_result,
            "alerts":  alerts_result,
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
