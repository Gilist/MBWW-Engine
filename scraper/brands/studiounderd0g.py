"""
Studio Underd0g scraper (studiounderd0g.com — Shopify).

Run standalone:
    python -m scraper.brands.studiounderd0g

Or import and call run() from the cron orchestrator.
"""

import logging
import os

from ..base_shopify import BrandConfig, ShopifyScraper

logger = logging.getLogger(__name__)

BRAND_CONFIG = BrandConfig(
    name="Studio Underd0g",
    slug="studiounderd0g",
    website_url=os.getenv("STUDIOUNDERD0G_URL", "https://studiounderd0g.com"),
    currency=os.getenv("STUDIOUNDERD0G_CURRENCY", "GBP"),
    shopify=True,
)


def run() -> dict:
    """Entry point called by the cron orchestrator."""
    logger.info("Studio Underd0g scraper: starting run")
    result = ShopifyScraper(BRAND_CONFIG).scrape()
    logger.info("Studio Underd0g scraper: finished  result=%s", result)
    return result


if __name__ == "__main__":
    import json as _json
    import logging as lg
    lg.basicConfig(level=lg.INFO, format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s")
    print(_json.dumps(run(), indent=2))
