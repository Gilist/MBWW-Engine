"""
Autodromo scraper (autodromo.com — Shopify).

Run standalone:
    python -m scraper.brands.autodromo

Or import and call run() from the cron orchestrator.
"""

import logging
import os

from ..base_shopify import BrandConfig, ShopifyScraper

logger = logging.getLogger(__name__)

BRAND_CONFIG = BrandConfig(
    name="Autodromo",
    slug="autodromo",
    website_url=os.getenv("AUTODROMO_URL", "https://autodromo.com"),
    currency=os.getenv("AUTODROMO_CURRENCY", "USD"),
    shopify=True,
)


def run() -> dict:
    """Entry point called by the cron orchestrator."""
    logger.info("Autodromo scraper: starting run")
    result = ShopifyScraper(BRAND_CONFIG).scrape()
    logger.info("Autodromo scraper: finished  result=%s", result)
    return result


if __name__ == "__main__":
    import json as _json
    import logging as lg
    lg.basicConfig(level=lg.INFO, format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s")
    print(_json.dumps(run(), indent=2))
