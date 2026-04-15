"""
Shared Shopify scraping logic for all brand scrapers.

Fetches /products.json (with pagination), parses products, and upserts
into watches / price_history / availability_history.

Falls back to Playwright if /products.json returns 404 (JS-gated stores).

All configuration is pulled from environment variables; no hardcoded values.
"""

import html
import json
import logging
import os
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from html.parser import HTMLParser
from typing import Optional

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .db import get_db

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Config from environment
# ---------------------------------------------------------------------------

LOW_STOCK_THRESHOLD: int = int(os.getenv("LOW_STOCK_THRESHOLD", "10"))
MIN_WATCH_PRICE: float = float(os.getenv("MIN_WATCH_PRICE", "108"))
REQUEST_TIMEOUT: int = int(os.getenv("REQUEST_TIMEOUT", "30"))
USER_AGENT: str = os.getenv(
    "SCRAPER_USER_AGENT",
    "MBWW-WatchTracker/1.0 (+https://microbrandwatchworld.com)",
)

# ---------------------------------------------------------------------------
# Tag → category slug mapping
# ---------------------------------------------------------------------------

TAG_CATEGORY_MAP: dict[str, str] = {
    # dive
    "dive": "dive",
    "diver": "dive",
    "diving": "dive",
    "dive watch": "dive",
    "divers": "dive",
    # pilot
    "pilot": "pilot",
    "aviation": "pilot",
    "aviator": "pilot",
    "pilots": "pilot",
    "flight": "pilot",
    # field
    "field": "field",
    "military": "field",
    "tool watch": "field",
    # racing
    "racing": "racing",
    "motorsport": "racing",
    "sport": "sport",
    "sports": "sport",
    # dress
    "dress": "dress",
    "formal": "dress",
    "elegant": "dress",
    # gmt
    "gmt": "gmt",
    "dual-time": "gmt",
    "dual time": "gmt",
    "world time": "gmt",
    # classic
    "classic": "classic",
    "heritage": "classic",
    "vintage": "classic",
    # chronograph
    "chronograph": "chronograph",
    "chrono": "chronograph",
    "stopwatch": "chronograph",
}

# Keywords that indicate a limited edition watch (checked in tags and title)
LIMITED_KEYWORDS: frozenset[str] = frozenset(
    {
        "limited",
        "limited edition",
        "le",
        "ltd",
        "special edition",
        "numbered",
        "numbered edition",
        "exclusive",
        "collector",
    }
)


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------


@dataclass
class BrandConfig:
    name: str
    slug: str
    website_url: str  # base URL, no trailing slash
    currency: str     # ISO 4217, e.g. "USD" or "GBP"
    shopify: bool = True


@dataclass
class ParsedWatch:
    name: str
    slug: str
    sku: Optional[str]
    price: float
    currency: str
    status: str              # matches availability_status enum
    units_available: Optional[int]
    image_url: Optional[str]
    category_slug: Optional[str]
    is_limited: bool
    description: Optional[str]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


class _HTMLStripper(HTMLParser):
    """Minimal HTML stripper — removes tags, unescapes entities."""

    def __init__(self) -> None:
        super().__init__()
        self._parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self._parts.append(data)

    def get_text(self) -> str:
        return " ".join(self._parts).strip()


def _strip_html(raw: str) -> str:
    raw = html.unescape(raw)
    stripper = _HTMLStripper()
    stripper.feed(raw)
    return stripper.get_text()


def _build_session() -> requests.Session:
    """Return a requests.Session with retry logic for 5xx errors."""
    session = requests.Session()
    retry = Retry(
        total=3,
        backoff_factor=2,
        status_forcelist=[500, 502, 503, 504],
        allowed_methods=["GET"],
        raise_on_status=False,
    )
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    session.headers.update({"User-Agent": USER_AGENT})
    return session


def _determine_availability(
    variants: list[dict],
    tags: list[str],
) -> tuple[str, Optional[int]]:
    """
    Derive (status, total_units_available) from Shopify variant data.

    Priority:
      1. Tag-based overrides: pre-order / coming-soon take precedence
      2. If any variant is available:
           total_units <= LOW_STOCK_THRESHOLD → low_stock
           otherwise → in_stock
      3. All unavailable → sold_out
    """
    lower_tags = {t.lower().strip() for t in tags}

    if lower_tags & {"pre-order", "preorder", "pre_order"}:
        return "pre_order", None
    if lower_tags & {"coming-soon", "coming soon", "comingsoon", "coming_soon"}:
        return "coming_soon", None

    total_units: Optional[int] = None
    any_available = False

    for variant in variants:
        if variant.get("available"):
            any_available = True
        qty = variant.get("inventory_quantity")
        if qty is not None:
            total_units = (total_units or 0) + max(int(qty), 0)

    if not any_available:
        return "sold_out", (0 if total_units is not None else None)

    if total_units is not None and total_units <= LOW_STOCK_THRESHOLD:
        return "low_stock", total_units

    return "in_stock", total_units


def _map_category(tags: list[str]) -> Optional[str]:
    """Return our category slug for the first matching Shopify tag, or None."""
    for tag in tags:
        slug = TAG_CATEGORY_MAP.get(tag.lower().strip())
        if slug:
            return slug
    return None


def _is_limited(tags: list[str], title: str) -> bool:
    lower_tags = {t.lower().strip() for t in tags}
    lower_title = title.lower()
    return bool(
        LIMITED_KEYWORDS & lower_tags
        or any(kw in lower_title for kw in LIMITED_KEYWORDS)
    )


def _parse_product(product: dict, currency: str) -> ParsedWatch:
    """Convert a raw Shopify product dict to a ParsedWatch."""
    variants: list[dict] = product.get("variants") or []
    raw_tags = product.get("tags") or ""
    if isinstance(raw_tags, list):
        tags: list[str] = [t.strip() for t in raw_tags if t.strip()]
    else:
        tags = [t.strip() for t in raw_tags.split(",") if t.strip()]
    images: list[dict] = product.get("images") or []

    # Use the minimum listed price across variants
    prices = [float(v["price"]) for v in variants if v.get("price")]
    price = min(prices) if prices else 0.0

    # SKU from first variant (empty string → None)
    sku: Optional[str] = None
    if variants:
        raw_sku = variants[0].get("sku") or ""
        sku = raw_sku.strip() or None

    image_url: Optional[str] = images[0]["src"] if images else None
    status, units = _determine_availability(variants, tags)
    category_slug = _map_category(tags)
    limited = _is_limited(tags, product.get("title") or "")

    raw_body = product.get("body_html") or ""
    description: Optional[str] = _strip_html(raw_body)[:1000] if raw_body else None

    return ParsedWatch(
        name=product["title"],
        slug=product["handle"],
        sku=sku,
        price=price,
        currency=currency,
        status=status,
        units_available=units,
        image_url=image_url,
        category_slug=category_slug,
        is_limited=limited,
        description=description,
    )


# ---------------------------------------------------------------------------
# Main scraper class
# ---------------------------------------------------------------------------


class ShopifyScraper:
    """
    Generic Shopify scraper.  Instantiate with a BrandConfig, then call .scrape().
    """

    def __init__(self, config: BrandConfig) -> None:
        self.config = config
        self.session = _build_session()

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------

    def scrape(self) -> dict:
        """
        Full scrape cycle for one brand.
        Returns a result dict suitable for logging / the cron orchestrator.
        """
        started_at = datetime.now(timezone.utc)
        logger.info(
            "Scrape started: %s  url=%s", self.config.name, self.config.website_url
        )

        try:
            raw_products = self._fetch_all_products()
        except Exception as exc:
            logger.error(
                "Fetch failed for %s: %s", self.config.name, exc, exc_info=True
            )
            return {
                "brand": self.config.slug,
                "started_at": started_at.isoformat(),
                "success": False,
                "error": str(exc),
                "products_fetched": 0,
                "watches_upserted": 0,
                "errors": 0,
            }

        logger.info(
            "Fetched %d raw products for %s", len(raw_products), self.config.name
        )

        brand_id = self._upsert_brand()
        category_map = self._load_category_map()

        upserted = 0
        skipped = 0
        errors = 0
        for product in raw_products:
            try:
                parsed = _parse_product(product, self.config.currency)
            except Exception as exc:
                errors += 1
                logger.warning(
                    "Error processing product '%s' (%s): %s",
                    product.get("title", "<unknown>"),
                    self.config.name,
                    exc,
                    exc_info=True,
                )
                continue

            if parsed.price < MIN_WATCH_PRICE:
                skipped += 1
                logger.debug(
                    "Skipping low-price product '%s' (%.2f < %.2f) (%s)",
                    parsed.name, parsed.price, MIN_WATCH_PRICE, self.config.name,
                )
                continue

            try:
                self._upsert_watch(brand_id, category_map, parsed)
                upserted += 1
            except Exception as exc:
                errors += 1
                logger.warning(
                    "Error upserting watch '%s' (%s): %s",
                    parsed.name,
                    self.config.name,
                    exc,
                    exc_info=True,
                )

        result = {
            "brand": self.config.slug,
            "started_at": started_at.isoformat(),
            "finished_at": datetime.now(timezone.utc).isoformat(),
            "success": True,
            "products_fetched": len(raw_products),
            "watches_upserted": upserted,
            "skipped_below_min_price": skipped,
            "errors": errors,
        }
        logger.info(
            "Scrape complete: %s  upserted=%d  errors=%d",
            self.config.name,
            upserted,
            errors,
        )
        return result

    # ------------------------------------------------------------------
    # HTTP fetching
    # ------------------------------------------------------------------

    def _fetch_all_products(self) -> list[dict]:
        """
        Paginate through /products.json (max 250 per page).
        Falls back to Playwright if the endpoint returns 404.
        """
        base_url = self.config.website_url.rstrip("/")
        all_products: list[dict] = []
        page = 1

        while True:
            url = f"{base_url}/products.json?limit=250&page={page}"
            resp = self._get_with_backoff(url)

            if resp is None:
                raise ConnectionError(
                    f"All retries exhausted for {url}. Check connectivity or rate limits."
                )

            if resp.status_code == 404:
                logger.warning(
                    "/products.json returned 404 for %s — attempting Playwright fallback",
                    self.config.name,
                )
                return self._fetch_via_playwright(base_url)

            if resp.status_code != 200:
                raise ConnectionError(
                    f"Unexpected HTTP {resp.status_code} from {url}"
                )

            try:
                data: dict = resp.json()
            except ValueError as exc:
                raise ValueError(
                    f"Invalid JSON from {url}: {exc}"
                ) from exc

            products: list[dict] = data.get("products") or []
            if not products:
                break  # empty page → we're done

            all_products.extend(products)

            if len(products) < 250:
                break  # partial page → final page

            page += 1

        return all_products

    def _get_with_backoff(
        self,
        url: str,
        max_attempts: int = 4,
    ) -> Optional[requests.Response]:
        """
        GET with exponential back-off.
        Retries on: Timeout, ConnectionError, HTTP 429.
        Returns None if all attempts are exhausted.
        """
        for attempt in range(1, max_attempts + 1):
            try:
                resp = self.session.get(url, timeout=REQUEST_TIMEOUT)
            except requests.Timeout:
                wait = 2 ** attempt
                logger.warning(
                    "Timeout on %s (attempt %d/%d), retrying in %ds",
                    url, attempt, max_attempts, wait,
                )
                time.sleep(wait)
                continue
            except requests.ConnectionError as exc:
                wait = 2 ** attempt
                logger.warning(
                    "Connection error on %s (attempt %d/%d): %s, retrying in %ds",
                    url, attempt, max_attempts, exc, wait,
                )
                time.sleep(wait)
                continue

            if resp.status_code == 429:
                retry_after = int(resp.headers.get("Retry-After", 2 ** attempt))
                logger.warning(
                    "Rate-limited by %s — waiting %ds (attempt %d/%d)",
                    url, retry_after, attempt, max_attempts,
                )
                time.sleep(retry_after)
                continue

            return resp

        logger.error("All %d attempts failed for %s", max_attempts, url)
        return None

    def _fetch_via_playwright(self, base_url: str) -> list[dict]:
        """
        Playwright fallback: launch headless Chromium to load /products.json.
        Used when the endpoint is behind a Cloudflare JS challenge or similar gate.
        Requires: pip install playwright && playwright install chromium
        """
        try:
            from playwright.sync_api import sync_playwright  # lazy import
        except ImportError as exc:
            raise ImportError(
                "Playwright is not installed. "
                "Run: pip install playwright && playwright install chromium"
            ) from exc

        url = f"{base_url}/products.json?limit=250"
        logger.info("Playwright fallback: loading %s", url)

        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            try:
                page = browser.new_page(user_agent=USER_AGENT)
                page.goto(url, timeout=60_000, wait_until="networkidle")
                content = page.content()
            finally:
                browser.close()

        # Browsers wrap JSON in an HTML shell; extract the raw text from <pre>
        match = re.search(r"<pre[^>]*>(.*?)</pre>", content, re.DOTALL)
        raw_text = html.unescape(match.group(1)) if match else content

        try:
            data = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            raise ValueError(
                f"Playwright fallback: could not parse JSON from {url}: {exc}"
            ) from exc

        return data.get("products") or []

    # ------------------------------------------------------------------
    # Database operations
    # ------------------------------------------------------------------

    def _upsert_brand(self) -> int:
        """Ensure the brand row exists; return its id."""
        sql = """
            INSERT INTO brands (name, slug, website_url, shopify, active)
            VALUES (%s, %s, %s, %s, TRUE)
            ON CONFLICT (slug) DO UPDATE
              SET name        = EXCLUDED.name,
                  website_url = EXCLUDED.website_url,
                  shopify     = EXCLUDED.shopify
            RETURNING id
        """
        with get_db() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    sql,
                    (
                        self.config.name,
                        self.config.slug,
                        self.config.website_url,
                        self.config.shopify,
                    ),
                )
                row = cur.fetchone()
                return row[0]

    def _load_category_map(self) -> dict[str, int]:
        """Return {slug: id} for all rows in watch_categories."""
        with get_db() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT slug, id FROM watch_categories")
                return {row[0]: row[1] for row in cur.fetchall()}

    def _upsert_watch(
        self,
        brand_id: int,
        category_map: dict[str, int],
        parsed: ParsedWatch,
    ) -> None:
        """
        1. Upsert the watch row.
        2. Append to price_history  — only when price or currency changed.
        3. Append to availability_history — only when status or units changed.

        This keeps the history tables lean while still capturing every real change.
        """
        category_id: Optional[int] = (
            category_map.get(parsed.category_slug) if parsed.category_slug else None
        )

        with get_db() as conn:
            with conn.cursor() as cur:
                # --- watch upsert ---
                cur.execute(
                    """
                    INSERT INTO watches
                      (brand_id, name, slug, sku, category_id,
                       description, image_url, is_limited)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (brand_id, slug) DO UPDATE
                      SET name        = EXCLUDED.name,
                          sku         = COALESCE(EXCLUDED.sku, watches.sku),
                          category_id = COALESCE(EXCLUDED.category_id, watches.category_id),
                          description = EXCLUDED.description,
                          image_url   = EXCLUDED.image_url,
                          is_limited  = EXCLUDED.is_limited
                    RETURNING id
                    """,
                    (
                        brand_id,
                        parsed.name,
                        parsed.slug,
                        parsed.sku,
                        category_id,
                        parsed.description,
                        parsed.image_url,
                        parsed.is_limited,
                    ),
                )
                watch_id: int = cur.fetchone()[0]

                # --- price_history: append only on change ---
                cur.execute(
                    """
                    SELECT price, currency FROM price_history
                    WHERE watch_id = %s
                    ORDER BY recorded_at DESC
                    LIMIT 1
                    """,
                    (watch_id,),
                )
                last_price = cur.fetchone()
                price_changed = (
                    last_price is None
                    or float(last_price[0]) != parsed.price
                    or last_price[1] != parsed.currency
                )
                if price_changed:
                    cur.execute(
                        """
                        INSERT INTO price_history (watch_id, price, currency)
                        VALUES (%s, %s, %s)
                        """,
                        (watch_id, parsed.price, parsed.currency),
                    )

                # --- availability_history: append only on change ---
                cur.execute(
                    """
                    SELECT status, units_available FROM availability_history
                    WHERE watch_id = %s
                    ORDER BY recorded_at DESC
                    LIMIT 1
                    """,
                    (watch_id,),
                )
                last_avail = cur.fetchone()
                avail_changed = (
                    last_avail is None
                    or last_avail[0] != parsed.status
                    or last_avail[1] != parsed.units_available
                )
                if avail_changed:
                    cur.execute(
                        """
                        INSERT INTO availability_history
                          (watch_id, status, units_available)
                        VALUES (%s, %s, %s)
                        """,
                        (watch_id, parsed.status, parsed.units_available),
                    )
