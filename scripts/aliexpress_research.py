"""AliExpress sourcing research using public product pages.

Responsibilities:

* Search AliExpress for a normalised query.
* Detect the **Choice** badge (required when ``require_choice`` is true).
* Open a product and select the *correct* variant so the price reflects the
  same size / pack / configuration as the eBay listing – never the cheapest
  displayed price (which is often a single unit, a cable-only, a sample, etc.).
* Compute a landed cost (price + shipping + tax estimate + FX conversion).

All data comes from public pages. No paid API is used. When a value cannot be
observed it stays ``None`` and is reported as an estimate or "not visible".
"""

from __future__ import annotations

import urllib.parse
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from browser_manager import BrowserManager
from utils import get_logger, parse_int, parse_price, slugify, token_set_ratio

logger = get_logger("aliexpress")

ALI_BASE = "https://www.aliexpress.com"

# Keywords that flag a variant/listing as a *lesser* configuration – used to
# avoid picking the cheap-but-wrong price.
_LESSER_VARIANT_TERMS = (
    "cable only",
    "cable",
    "sample",
    "replacement",
    "spare",
    "1pc",
    "1 pc",
    "1pcs",
    "single",
    "accessory only",
    "no ",
    "without",
    "cover only",
    "case only",
    "adapter only",
)

# Terms that usually indicate a full/complete product (preferred).
_COMPLETE_VARIANT_TERMS = (
    "set",
    "kit",
    "full",
    "complete",
    "pack",
    "bundle",
    "with",
    "included",
)


@dataclass
class AliVariant:
    """A selectable variant option on an AliExpress product page."""

    label: str
    price: Optional[float] = None
    selected: bool = False


@dataclass
class AliProduct:
    """An AliExpress product observation with landed-cost breakdown."""

    title: str
    url: Optional[str] = None
    choice_badge: bool = False
    selected_variant: Optional[str] = None
    variant_price: Optional[float] = None
    shipping_cost: Optional[float] = None
    tax_estimate: Optional[float] = None
    fx_conversion_cost: Optional[float] = None
    landed_cost: Optional[float] = None
    units_sold: Optional[int] = None
    rating: Optional[float] = None
    review_count: Optional[int] = None
    store_rating: Optional[str] = None
    delivery_estimate: Optional[str] = None
    stock: Optional[str] = None
    ship_from: Optional[str] = None
    image_url: Optional[str] = None
    specifications: Dict[str, str] = field(default_factory=dict)
    variants: List[AliVariant] = field(default_factory=list)
    screenshot_product: Optional[str] = None
    screenshot_choice: Optional[str] = None
    screenshot_variant: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        data = self.__dict__.copy()
        data["variants"] = [v.__dict__ for v in self.variants]
        return data


class AliExpressResearcher:
    """Drives the browser to source matching products on AliExpress."""

    def __init__(self, browser: BrowserManager, config: Dict[str, Any]) -> None:
        self.browser = browser
        self.config = config
        research = config.get("research", {})
        costs = config.get("costs", {})
        self.require_choice = bool(research.get("require_choice", True))
        self.delivery_country = research.get(
            "aliexpress_delivery_country", "United States"
        )
        # FX conversion cost expressed as a % (reuse payment_conversion_percent).
        self.fx_percent = float(costs.get("payment_conversion_percent", 2))
        # Rough import-tax estimate as a % of item price (user-tunable, labelled
        # as an estimate everywhere it is used).
        self.tax_percent = float(costs.get("import_tax_percent", 0))

    # ------------------------------------------------------------------
    # Search
    # ------------------------------------------------------------------
    def _search_url(self, query: str) -> str:
        params = {"SearchText": query}
        return f"{ALI_BASE}/wholesale?{urllib.parse.urlencode(params)}"

    def search_candidates(
        self, query: str, max_results: int = 8
    ) -> List[Dict[str, Any]]:
        """Return lightweight candidate cards from an AliExpress search page.

        Each candidate is a dict with ``title``, ``url``, ``price``,
        ``choice`` and ``image_url`` keys. Choice detection here is a *hint*;
        it is re-verified on the product page before acceptance.
        """
        logger.info("AliExpress search: '%s'", query)
        candidates: List[Dict[str, Any]] = []
        if not self.browser.goto(self._search_url(query)):
            logger.warning("Could not load AliExpress search for '%s'", query)
            return candidates

        self.browser.scroll_to_bottom(steps=5)
        self.browser.take_screenshot(f"ali_search_{slugify(query)}")

        cards = self.browser.query_all(
            "a[class*='search-card'], div[class*='list--gallery'] a, "
            "a.manhattan--container, a[href*='/item/']"
        )
        seen_urls: set[str] = set()
        for card in cards:
            try:
                url = card.get_attribute("href") if hasattr(card, "get_attribute") else None
            except Exception:
                url = None
            if not url or "/item/" not in url:
                continue
            url = url.split("?")[0]
            if not url.startswith("http"):
                url = "https:" + url if url.startswith("//") else ALI_BASE + url
            if url in seen_urls:
                continue
            seen_urls.add(url)

            title = None
            price = None
            choice = False
            image_url = None
            try:
                text = card.inner_text() or ""
                title = text.split("\n")[0].strip() if text else None
                price = parse_price(text)
                choice = "choice" in text.lower()
                img = card.query_selector("img")
                if img:
                    image_url = img.get_attribute("src")
            except Exception:
                pass

            candidates.append(
                {
                    "title": title or query,
                    "url": url,
                    "price": price,
                    "choice": choice,
                    "image_url": image_url,
                }
            )
            if len(candidates) >= max_results:
                break

        logger.info("Found %d AliExpress candidates for '%s'", len(candidates), query)
        return candidates

    # ------------------------------------------------------------------
    # Product page
    # ------------------------------------------------------------------
    def open_product(
        self,
        url: str,
        target_quantity: int = 1,
        reference_title: str = "",
    ) -> Optional[AliProduct]:
        """Open a product page, verify Choice, select the correct variant.

        Args:
            url: AliExpress product URL.
            target_quantity: Desired pack/unit count derived from the eBay item.
            reference_title: eBay-normalised title used to bias variant choice.

        Returns:
            A populated :class:`AliProduct`, or ``None`` if the page could not
            be loaded or (when required) the Choice badge is absent.
        """
        logger.info("Opening AliExpress product: %s", url)
        if not self.browser.goto(url):
            logger.warning("Failed to open product %s", url)
            return None

        self.browser.scroll_to_bottom(steps=4)
        slug = slugify(url.split("/")[-1] or "product")

        product = AliProduct(title="", url=url)
        product.title = self._read_title() or reference_title or "AliExpress product"
        product.choice_badge = self._detect_choice_badge()
        product.screenshot_product = self.browser.take_screenshot(f"ali_product_{slug}")

        if self.require_choice and not product.choice_badge:
            logger.info("Rejecting %s – no Choice badge (required).", url)
            return None
        if product.choice_badge:
            product.screenshot_choice = self.browser.take_screenshot(
                f"ali_choice_{slug}"
            )

        # Variant selection – pick the option matching the target quantity.
        product.variants = self._read_variants()
        chosen = self._select_variant(product.variants, target_quantity, reference_title)
        if chosen:
            product.selected_variant = chosen.label
            product.variant_price = chosen.price
            product.screenshot_variant = self.browser.take_screenshot(
                f"ali_variant_{slug}"
            )

        # Price: prefer the selected-variant price, fall back to page price.
        page_price = self._read_price()
        product.variant_price = product.variant_price or page_price

        product.shipping_cost = self._read_shipping()
        product.units_sold = self._read_units_sold()
        product.rating = self._read_rating()
        product.review_count = self._read_review_count()
        product.store_rating = self._read_store_rating()
        product.delivery_estimate = self._read_delivery()
        product.ship_from = self._read_ship_from()
        product.image_url = self.browser.attr_of(
            "img[class*='magnifier'], img.detail-gallery-image, "
            "div[class*='image-view'] img", "src"
        )
        product.specifications = self._read_specifications()

        self._compute_landed_cost(product)
        return product

    # ------------------------------------------------------------------
    # Field readers (all null-safe)
    # ------------------------------------------------------------------
    def _read_title(self) -> Optional[str]:
        for sel in (
            "h1[data-pl='product-title']",
            "h1.product-title-text",
            "div.title--wrap--UUHae_g h1",
            "h1",
        ):
            text = self.browser.text_of(sel)
            if text:
                return text.strip()
        return None

    def _detect_choice_badge(self) -> bool:
        """Verify the AliExpress Choice badge directly on the page."""
        # Look for explicit Choice badge imagery / text near the title/price.
        selectors = (
            "img[alt*='Choice']",
            "[class*='choice']",
            "img[src*='choice']",
            "span:has-text('Choice')",
        )
        for sel in selectors:
            try:
                el = self.browser.page.query_selector(sel) if self.browser.page else None
                if el and el.is_visible():
                    return True
            except Exception:
                continue
        # Fallback: scan a limited chunk of page text.
        try:
            content = (self.browser.page.content() or "")[:20000].lower() if self.browser.page else ""
        except Exception:
            content = ""
        return "aliexpress choice" in content or ">choice<" in content

    def _read_variants(self) -> List[AliVariant]:
        """Read selectable SKU variant options (labels)."""
        variants: List[AliVariant] = []
        options = self.browser.query_all(
            "div[class*='sku-item'] , div[class*='sku-property'] "
            "div[class*='item'], button[class*='sku']"
        )
        for opt in options:
            try:
                label = (opt.inner_text() or "").strip()
                if not label:
                    title_attr = opt.get_attribute("title")
                    label = title_attr.strip() if title_attr else ""
                if not label:
                    continue
                selected = "selected" in (opt.get_attribute("class") or "").lower()
                variants.append(AliVariant(label=label, selected=selected))
            except Exception:
                continue
        return variants

    def _select_variant(
        self,
        variants: List[AliVariant],
        target_quantity: int,
        reference_title: str,
    ) -> Optional[AliVariant]:
        """Click and return the variant best matching the target configuration.

        The scoring avoids "lesser" variants (single unit, cable-only, sample)
        and prefers ones whose quantity matches ``target_quantity`` and whose
        label aligns with the eBay reference title.
        """
        if not variants:
            return None

        ref = reference_title.lower()

        def score(variant: AliVariant) -> float:
            label = variant.label.lower()
            s = 0.0
            # Penalise obviously lesser configurations.
            if any(term in label for term in _LESSER_VARIANT_TERMS):
                s -= 40
            if any(term in label for term in _COMPLETE_VARIANT_TERMS):
                s += 15
            # Quantity match.
            nums = [int(n) for n in __import__("re").findall(r"\d+", label)]
            if target_quantity in nums:
                s += 40
            elif nums and min(nums, key=lambda n: abs(n - target_quantity)) == target_quantity:
                s += 20
            # Title alignment.
            if ref:
                s += token_set_ratio(label, ref) * 0.3
            return s

        best = max(variants, key=score)
        # Try to actually click it so the displayed price updates.
        try:
            if self.browser.page is not None:
                handle = self.browser.page.query_selector(
                    f"text={best.label[:30]}"
                )
                if handle and handle.is_visible():
                    handle.click(timeout=3000)
                    self.browser.polite_delay(0.5)
                    best.price = self._read_price()
                    best.selected = True
        except Exception as exc:
            logger.debug("Variant click failed: %s", exc)
        return best

    def _read_price(self) -> Optional[float]:
        for sel in (
            "div[class*='price--current'] span",
            "span[class*='product-price-value']",
            "div.product-price-current",
            "div[class*='uniformBanner'] span",
            "span[class*='price']",
        ):
            price = parse_price(self.browser.text_of(sel))
            if price is not None:
                return price
        return None

    def _read_shipping(self) -> Optional[float]:
        text = self.browser.text_of(
            "div[class*='dynamic-shipping'], span[class*='shipping'], "
            "div[class*='delivery'] span"
        )
        if not text:
            return None
        if "free" in text.lower():
            return 0.0
        return parse_price(text)

    def _read_units_sold(self) -> Optional[int]:
        text = self.browser.text_of(
            "span[class*='reviewer--sold'], div[class*='sold'], "
            "span[class*='sold']"
        )
        if text and "sold" in text.lower():
            return parse_int(text)
        return None

    def _read_rating(self) -> Optional[float]:
        text = self.browser.text_of(
            "div[class*='reviewer--rating'], strong[class*='rating'], "
            "span[class*='rating']"
        )
        return parse_price(text) if text else None

    def _read_review_count(self) -> Optional[int]:
        text = self.browser.text_of(
            "a[class*='reviewer--reviews'], span[class*='reviews']"
        )
        return parse_int(text) if text else None

    def _read_store_rating(self) -> Optional[str]:
        return self.browser.text_of(
            "div[class*='store-header'] strong, a[class*='store-detail'] span, "
            "div[class*='positive']"
        )

    def _read_delivery(self) -> Optional[str]:
        return self.browser.text_of(
            "div[class*='delivery-v2'], div[class*='dynamic-shipping'] "
            "span[class*='delivery']"
        )

    def _read_ship_from(self) -> Optional[str]:
        return self.browser.text_of("div[class*='ship-from'] span, div[class*='shipFrom']")

    def _read_specifications(self, limit: int = 40) -> Dict[str, str]:
        """Read the product specifications / attributes table.

        AliExpress renders specs as key/value rows (``.specification--prop``)
        or a plain ``<li>``-style attribute list. Both layouts are handled and
        any that cannot be parsed are simply skipped (never fabricated).
        """
        specs: Dict[str, str] = {}
        rows = self.browser.query_all(
            "div[class*='specification--prop'], div[class*='specification'] li, "
            "ul[class*='specification'] li, div[class*='product-property']"
        )
        for row in rows:
            try:
                key = None
                value = None
                key_el = row.query_selector(
                    "[class*='title'], [class*='name'], .property-title"
                )
                val_el = row.query_selector(
                    "[class*='desc'], [class*='value'], .property-desc"
                )
                if key_el:
                    key = (key_el.inner_text() or "").strip()
                if val_el:
                    value = (val_el.inner_text() or "").strip()
                if not key or not value:
                    # Fallback: "Key: Value" style single cell.
                    text = (row.inner_text() or "").strip()
                    if ":" in text:
                        key, _, value = text.partition(":")
                        key, value = key.strip(), value.strip()
                if key and value:
                    specs[key] = value
                if len(specs) >= limit:
                    break
            except Exception:
                continue
        return specs

    # ------------------------------------------------------------------
    # Landed cost
    # ------------------------------------------------------------------
    def _compute_landed_cost(self, product: AliProduct) -> None:
        """Compute landed cost = price + shipping + tax est + FX conversion."""
        price = product.variant_price
        if price is None:
            product.landed_cost = None
            return
        shipping = product.shipping_cost or 0.0
        subtotal = price + shipping
        product.tax_estimate = round(price * self.tax_percent / 100, 2)
        product.fx_conversion_cost = round(subtotal * self.fx_percent / 100, 2)
        product.landed_cost = round(
            subtotal + product.tax_estimate + product.fx_conversion_cost, 2
        )
