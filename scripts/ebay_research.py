"""eBay demand & competition research using public search pages.

Only publicly accessible eBay pages are used – no paid API, no login required
(though an optional manual login can unlock a little more data). Because eBay's
HTML changes frequently, every selector has fallbacks and every field is
optional; missing data is reported as ``None`` rather than invented.

Key public endpoints used:

* Active listings search:   ``https://www.ebay.com/sch/i.html?_nkw=<q>``
* Sold / completed listings: same URL with ``&LH_Sold=1&LH_Complete=1``

Sell-through rate and a sales-to-competition ratio are derived from the counts
returned on those two result pages.
"""

from __future__ import annotations

import urllib.parse
from dataclasses import dataclass, field
from statistics import mean, median
from typing import Any, Dict, List, Optional

from browser_manager import BrowserManager
from utils import get_logger, parse_int, parse_price, slugify

logger = get_logger("ebay")

EBAY_BASE = "https://www.ebay.com"

# Marketplace name -> eBay site domain + siteid style query.
_MARKETPLACE_DOMAINS = {
    "United States": "www.ebay.com",
    "United Kingdom": "www.ebay.co.uk",
    "Germany": "www.ebay.de",
    "Australia": "www.ebay.com.au",
    "Canada": "www.ebay.ca",
}


@dataclass
class EbayListing:
    """A single eBay product observation with all optional public fields."""

    title: str
    item_id: Optional[str] = None
    url: Optional[str] = None
    price: Optional[float] = None
    shipping_cost: Optional[float] = None
    total_price: Optional[float] = None
    number_sold: Optional[int] = None
    seller_feedback: Optional[int] = None
    listing_age: Optional[str] = None
    item_location: Optional[str] = None
    delivery_estimate: Optional[str] = None
    image_url: Optional[str] = None
    condition: Optional[str] = None
    specifications: Dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Return a serialisable dictionary representation."""
        return self.__dict__.copy()


@dataclass
class EbayMarketSnapshot:
    """Aggregate demand & competition metrics for a search query."""

    query: str
    category: str
    active_listings: Optional[int] = None
    recent_sold_listings: Optional[int] = None
    sell_through_rate: Optional[float] = None
    sell_through_class: str = "Unknown"
    sales_to_competition_ratio: Optional[float] = None
    average_sold_price: Optional[float] = None
    median_sold_price: Optional[float] = None
    estimated_competitors: Optional[int] = None
    sample_listings: List[EbayListing] = field(default_factory=list)
    screenshot_active: Optional[str] = None
    screenshot_sold: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        data = self.__dict__.copy()
        data["sample_listings"] = [l.to_dict() for l in self.sample_listings]
        return data


def classify_sell_through(rate: Optional[float]) -> str:
    """Classify a sell-through percentage into a qualitative band."""
    if rate is None:
        return "Unknown"
    if rate >= 80:
        return "Excellent"
    if rate >= 50:
        return "Strong"
    if rate >= 30:
        return "Acceptable"
    return "Weak or highly competitive"


class EbayResearcher:
    """Drives the browser to collect eBay demand & competition data."""

    def __init__(self, browser: BrowserManager, config: Dict[str, Any]) -> None:
        self.browser = browser
        self.config = config
        research = config.get("research", {})
        marketplace = research.get("ebay_marketplace", "United States")
        self.domain = _MARKETPLACE_DOMAINS.get(marketplace, "www.ebay.com")
        self.condition_new = research.get("product_condition", "new") == "new"
        self.min_price = research.get("minimum_ebay_price")
        self.max_price = research.get("maximum_ebay_price")

    # ------------------------------------------------------------------
    # URL builders
    # ------------------------------------------------------------------
    def _search_url(self, query: str, sold: bool = False, page: int = 1) -> str:
        params: Dict[str, Any] = {"_nkw": query, "_ipg": 60, "_pgn": page}
        if self.condition_new:
            params["LH_ItemCondition"] = 1000  # New
        if self.min_price is not None:
            params["_udlo"] = self.min_price
        if self.max_price is not None:
            params["_udhi"] = self.max_price
        if sold:
            params["LH_Sold"] = 1
            params["LH_Complete"] = 1
        query_string = urllib.parse.urlencode(params)
        return f"https://{self.domain}/sch/i.html?{query_string}"

    # ------------------------------------------------------------------
    # Result-count parsing
    # ------------------------------------------------------------------
    def _read_result_count(self) -> Optional[int]:
        """Read the '1,234 results' count shown above eBay search results."""
        selectors = (
            "h1.srp-controls__count-heading",
            ".srp-controls__count-heading",
            ".srp-controls__count",
            "[class*='count-heading']",
        )
        for selector in selectors:
            text = self.browser.text_of(selector)
            if text:
                count = parse_int(text)
                if count is not None:
                    return count
        return None

    # ------------------------------------------------------------------
    # Listing parsing
    # ------------------------------------------------------------------
    def _parse_listing_cards(self, limit: int = 25) -> List[EbayListing]:
        """Parse individual result cards on the current search page."""
        listings: List[EbayListing] = []
        cards = self.browser.query_all("li.s-item, li[class*='s-item']")
        if not cards:
            cards = self.browser.query_all("div.s-item__wrapper")

        for card in cards[: limit + 5]:
            title = self.browser.text_of(".s-item__title", root=card)
            if not title or "Shop on eBay" in title:
                continue
            url = self.browser.attr_of("a.s-item__link", "href", root=card)
            item_id = self._extract_item_id(url)
            price = parse_price(self.browser.text_of(".s-item__price", root=card))
            shipping_text = self.browser.text_of(
                ".s-item__shipping, .s-item__logisticsCost", root=card
            )
            shipping = 0.0 if (shipping_text and "free" in shipping_text.lower()) else parse_price(shipping_text)
            sold_text = self.browser.text_of(
                ".s-item__quantitySold, .s-item__hotness, .NEGATIVE, "
                ".s-item__dynamic", root=card
            )
            number_sold = None
            if sold_text and "sold" in sold_text.lower():
                number_sold = parse_int(sold_text)
            image_url = self.browser.attr_of(".s-item__image-img", "src", root=card)
            location = self.browser.text_of(".s-item__location, .s-item__itemLocation", root=card)
            condition = self.browser.text_of(".SECONDARY_INFO, .s-item__subtitle", root=card)

            total = None
            if price is not None:
                total = round(price + (shipping or 0.0), 2)

            listings.append(
                EbayListing(
                    title=title.strip(),
                    item_id=item_id,
                    url=url.split("?")[0] if url else None,
                    price=price,
                    shipping_cost=shipping,
                    total_price=total,
                    number_sold=number_sold,
                    item_location=location,
                    image_url=image_url,
                    condition=condition,
                )
            )
            if len(listings) >= limit:
                break
        return listings

    @staticmethod
    def _extract_item_id(url: Optional[str]) -> Optional[str]:
        """Extract the numeric item id from an eBay item URL."""
        if not url:
            return None
        import re

        match = re.search(r"/itm/(?:[^/]+/)?(\d{9,})", url)
        if match:
            return match.group(1)
        match = re.search(r"/(\d{11,})", url)
        return match.group(1) if match else None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def research_query(self, query: str, category: str = "General") -> EbayMarketSnapshot:
        """Collect a full demand/competition snapshot for a search query.

        Args:
            query: The keyword search to run on eBay.
            category: Human-readable category label for reporting.

        Returns:
            An :class:`EbayMarketSnapshot` with whatever public data could be
            gathered. Fields that cannot be observed remain ``None``.
        """
        logger.info("eBay research: '%s' (%s)", query, category)
        snapshot = EbayMarketSnapshot(query=query, category=category)
        slug = slugify(query)

        # --- Active listings -------------------------------------------------
        if self.browser.goto(self._search_url(query, sold=False)):
            self.browser.scroll_to_bottom(steps=3)
            snapshot.active_listings = self._read_result_count()
            snapshot.sample_listings = self._parse_listing_cards(limit=20)
            snapshot.screenshot_active = self.browser.take_screenshot(
                f"ebay_active_{slug}"
            )
        else:
            logger.warning("Could not load active listings for '%s'", query)

        # --- Sold / completed listings --------------------------------------
        sold_prices: List[float] = []
        if self.browser.goto(self._search_url(query, sold=True)):
            self.browser.scroll_to_bottom(steps=3)
            snapshot.recent_sold_listings = self._read_result_count()
            sold_cards = self._parse_listing_cards(limit=20)
            sold_prices = [c.price for c in sold_cards if c.price is not None]
            snapshot.screenshot_sold = self.browser.take_screenshot(
                f"ebay_sold_{slug}"
            )
        else:
            logger.warning("Could not load sold listings for '%s'", query)

        # --- Derived metrics -------------------------------------------------
        if sold_prices:
            snapshot.average_sold_price = round(mean(sold_prices), 2)
            snapshot.median_sold_price = round(median(sold_prices), 2)

        snapshot.estimated_competitors = snapshot.active_listings
        self._compute_competition(snapshot)
        return snapshot

    @staticmethod
    def _compute_competition(snapshot: EbayMarketSnapshot) -> None:
        """Populate sell-through rate & sales-to-competition ratio."""
        active = snapshot.active_listings
        sold = snapshot.recent_sold_listings
        if active and sold is not None and active > 0:
            snapshot.sell_through_rate = round(sold / active * 100, 1)
            snapshot.sales_to_competition_ratio = round(sold / active, 3)
        snapshot.sell_through_class = classify_sell_through(snapshot.sell_through_rate)

    def pick_representative_listing(
        self, snapshot: EbayMarketSnapshot
    ) -> Optional[EbayListing]:
        """Choose the best listing to represent a market for sourcing.

        Prefers listings whose price sits inside the configured price band and
        which show a sold count, falling back to the median-priced item.
        """
        candidates = [
            l for l in snapshot.sample_listings if l.price is not None
        ]
        if not candidates:
            return None

        def in_band(listing: EbayListing) -> bool:
            price = listing.price or 0
            if self.min_price is not None and price < self.min_price:
                return False
            if self.max_price is not None and price > self.max_price:
                return False
            return True

        banded = [l for l in candidates if in_band(l)]
        pool = banded or candidates
        # Prefer ones with a visible sold count, then closest to median price.
        target = snapshot.median_sold_price or median(
            [l.price for l in pool if l.price is not None]
        )
        pool.sort(
            key=lambda l: (
                0 if l.number_sold else 1,
                abs((l.price or 0) - (target or 0)),
            )
        )
        return pool[0]
