"""
Traska scraper (traskawatches.com — Shopify).

Run standalone:
    python -m scraper.brands.traska

Or import and call run() from the cron orchestrator.
"""

import logging
import os

from ..base_shopify import BrandConfig, ShopifyScraper

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Brand configuration — all values overridable via environment variables
# so no hardcoded production details live in this file.
# ---------------------------------------------------------------------------

BRAND_CONFIG = BrandConfig(
    name="Traska",
    slug="traska",
    website_url=os.getenv("TRASKA_URL", "https://www.traskawatch.com"),
    currency=os.getenv("TRASKA_CURRENCY", "USD"),
    shopify=True,
)


def run() -> dict:
    """
    Entry point called by the cron orchestrator.
    Returns a result dict with scrape statistics.
    """
    logger.info("Traska scraper: starting run")
    scraper = ShopifyScraper(BRAND_CONFIG)
    result = scraper.scrape()
    logger.info("Traska scraper: finished  result=%s", result)
    return result


# ---------------------------------------------------------------------------
# Allow standalone execution for testing:
#   python -m scraper.brands.traska
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
    )
    import json as _json
    print(_json.dumps(run(), indent=2))
