"""
Farer scraper (farer.co.uk — Shopify).

Run standalone:
    python -m scraper.brands.farer

Or import and call run() from the cron orchestrator.
"""

import logging
import os

from ..base_shopify import BrandConfig, ShopifyScraper

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Brand configuration — all values overridable via environment variables.
# Farer is UK-based, so currency defaults to GBP.
# ---------------------------------------------------------------------------

BRAND_CONFIG = BrandConfig(
    name="Farer",
    slug="farer",
    website_url=os.getenv("FARER_URL", "https://farer.co.uk"),
    currency=os.getenv("FARER_CURRENCY", "GBP"),
    shopify=True,
)


def run() -> dict:
    """
    Entry point called by the cron orchestrator.
    Returns a result dict with scrape statistics.
    """
    logger.info("Farer scraper: starting run")
    scraper = ShopifyScraper(BRAND_CONFIG)
    result = scraper.scrape()
    logger.info("Farer scraper: finished  result=%s", result)
    return result


# ---------------------------------------------------------------------------
# Allow standalone execution for testing:
#   python -m scraper.brands.farer
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
    )
    import json as _json
    print(_json.dumps(run(), indent=2))
