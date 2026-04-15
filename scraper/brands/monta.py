"""
Monta scraper (montawatches.com — Shopify).

Run standalone:
    python -m scraper.brands.monta

Or import and call run() from the cron orchestrator.
"""

import logging
import os

from ..base_shopify import BrandConfig, ShopifyScraper

logger = logging.getLogger(__name__)

BRAND_CONFIG = BrandConfig(
    name="Monta",
    slug="monta",
    website_url=os.getenv("MONTA_URL", "https://montawatches.com"),
    currency=os.getenv("MONTA_CURRENCY", "USD"),
    shopify=True,
)


def run() -> dict:
    """Entry point called by the cron orchestrator."""
    logger.info("Monta scraper: starting run")
    result = ShopifyScraper(BRAND_CONFIG).scrape()
    logger.info("Monta scraper: finished  result=%s", result)
    return result


if __name__ == "__main__":
    import json as _json
    import logging as lg
    lg.basicConfig(level=lg.INFO, format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s")
    print(_json.dumps(run(), indent=2))
