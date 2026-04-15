"""
Christopher Ward scraper (christopherward.com — Shopify).

Run standalone:
    python -m scraper.brands.christopher_ward

Or import and call run() from the cron orchestrator.
"""

import logging
import os

from ..base_shopify import BrandConfig, ShopifyScraper

logger = logging.getLogger(__name__)

BRAND_CONFIG = BrandConfig(
    name="Christopher Ward",
    slug="christopher-ward",
    website_url=os.getenv("CHRISTOPHER_WARD_URL", "https://www.christopherward.com"),
    currency=os.getenv("CHRISTOPHER_WARD_CURRENCY", "GBP"),
    shopify=True,
)


def run() -> dict:
    """Entry point called by the cron orchestrator."""
    logger.info("Christopher Ward scraper: starting run")
    result = ShopifyScraper(BRAND_CONFIG).scrape()
    logger.info("Christopher Ward scraper: finished  result=%s", result)
    return result


if __name__ == "__main__":
    import json as _json
    import logging as lg
    lg.basicConfig(level=lg.INFO, format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s")
    print(_json.dumps(run(), indent=2))
