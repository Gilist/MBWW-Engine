"""
BOLDR Supply Co. scraper (boldrsupply.co — Shopify).

Run standalone:
    python -m scraper.brands.boldr

Or import and call run() from the cron orchestrator.
"""

import logging
import os

from ..base_shopify import BrandConfig, ShopifyScraper

logger = logging.getLogger(__name__)

BRAND_CONFIG = BrandConfig(
    name="BOLDR Supply Co.",
    slug="boldr",
    website_url=os.getenv("BOLDR_URL", "https://boldrsupply.co"),
    currency=os.getenv("BOLDR_CURRENCY", "USD"),
    shopify=True,
)


def run() -> dict:
    """Entry point called by the cron orchestrator."""
    logger.info("BOLDR scraper: starting run")
    result = ShopifyScraper(BRAND_CONFIG).scrape()
    logger.info("BOLDR scraper: finished  result=%s", result)
    return result


if __name__ == "__main__":
    import json as _json
    import logging as lg
    lg.basicConfig(level=lg.INFO, format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s")
    print(_json.dumps(run(), indent=2))
