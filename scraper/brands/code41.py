"""
Code41 scraper (code41.ch — Shopify).

Run standalone:
    python -m scraper.brands.code41

Or import and call run() from the cron orchestrator.
"""

import logging
import os

from ..base_shopify import BrandConfig, ShopifyScraper

logger = logging.getLogger(__name__)

BRAND_CONFIG = BrandConfig(
    name="Code41",
    slug="code41",
    website_url=os.getenv("CODE41_URL", "https://code41.ch"),
    currency=os.getenv("CODE41_CURRENCY", "CHF"),
    shopify=True,
)


def run() -> dict:
    """Entry point called by the cron orchestrator."""
    logger.info("Code41 scraper: starting run")
    result = ShopifyScraper(BRAND_CONFIG).scrape()
    logger.info("Code41 scraper: finished  result=%s", result)
    return result


if __name__ == "__main__":
    import json as _json
    import logging as lg
    lg.basicConfig(level=lg.INFO, format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s")
    print(_json.dumps(run(), indent=2))
