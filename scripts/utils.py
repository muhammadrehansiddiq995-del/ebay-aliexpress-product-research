"""Utility helpers shared across the eBay/AliExpress product-research skill.

This module intentionally has **no** heavy third-party dependencies at import
time (Playwright, OpenCV, etc. are imported lazily by the modules that need
them) so that configuration loading, logging and light text helpers keep
working even in a minimal environment.
"""

from __future__ import annotations

import csv
import json
import logging
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------

_LOG_FORMAT = "%(asctime)s | %(levelname)-7s | %(name)s | %(message)s"
_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


def setup_logging(
    level: str = "INFO",
    log_file: Optional[str | os.PathLike[str]] = None,
) -> logging.Logger:
    """Configure and return the root skill logger.

    Args:
        level: Logging level name (``DEBUG``, ``INFO`` ...).
        log_file: Optional path to also write logs to a file.

    Returns:
        The configured ``ebay_ali`` logger.
    """
    logger = logging.getLogger("ebay_ali")
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    logger.handlers.clear()

    formatter = logging.Formatter(_LOG_FORMAT, datefmt=_DATE_FORMAT)

    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(formatter)
    logger.addHandler(stream_handler)

    if log_file:
        Path(log_file).parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(log_file, encoding="utf-8")
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)

    logger.propagate = False
    return logger


def get_logger(name: str = "ebay_ali") -> logging.Logger:
    """Return a child logger under the skill namespace."""
    return logging.getLogger("ebay_ali").getChild(name)


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------


DEFAULT_CONFIG: Dict[str, Any] = {
    "research": {
        "ebay_marketplace": "United States",
        "aliexpress_delivery_country": "United States",
        "category": "Any profitable category",
        "results_required": 10,
        "minimum_ebay_price": 20,
        "maximum_ebay_price": 100,
        "minimum_monthly_sales": 0,
        "minimum_net_profit": 0,
        "minimum_profit_margin": 0,
        "competition_preference": "low",
        "require_choice": True,
        "require_exact_match": True,
        "product_condition": "new",
        "sort_by": "opportunity_score",
    },
    "costs": {
        "ebay_fee_percent": 15,
        "promoted_listing_percent": 3,
        "payment_conversion_percent": 2,
        "expected_return_rate_percent": 5,
        "miscellaneous_cost": 1,
    },
    "browser": {
        "headless": False,
        "save_screenshots": True,
        "manual_login_allowed": True,
        "request_delay_seconds": 3,
        "maximum_pages_per_search": 5,
        "profile_dir": "data/browser_profile",
        "navigation_timeout_seconds": 45,
    },
    "filters": {
        "exclude_branded_products": True,
        "exclude_counterfeit_risk": True,
        "exclude_restricted_products": True,
        "exclude_fragile_products": True,
        "exclude_medical_products": True,
        "exclude_supplements": True,
        "exclude_weapons": True,
        "exclude_adult_products": True,
        "exclude_hazardous_products": True,
        "exclude_copyrighted_characters": True,
    },
    "scoring": {
        # Opportunity score weights (must conceptually sum to 100).
        "opportunity_weights": {
            "demand": 25,
            "sell_through": 20,
            "competition": 15,
            "net_profit": 20,
            "profit_margin": 10,
            "supplier": 5,
            "exact_match": 5,
        },
        # Match score weights (must conceptually sum to 100).
        "match_weights": {
            "title": 20,
            "image": 30,
            "specification": 25,
            "dimensions_quantity": 15,
            "model_identifier": 10,
        },
        # Reference values used to normalise raw metrics into 0-100 sub-scores.
        "demand_reference_sales": 100,
        "competition_reference_listings": 500,
        "net_profit_reference": 20,
        "margin_reference_percent": 40,
    },
    "categories": [
        "Home and Garden",
        "Pet Supplies",
        "Automotive Accessories",
        "Mobile Accessories",
        "Tools",
        "Kitchen Accessories",
        "Travel Accessories",
        "Office Products",
        "Beauty Tools",
        "Fitness Accessories",
        "Outdoor Products",
        "Storage and Organization",
    ],
    "output": {
        "output_dir": "data/output",
        "screenshot_dir": "data/screenshots",
        "session_state_file": "data/output/session_state.json",
    },
    "logging": {
        "level": "INFO",
        "log_file": "data/output/research.log",
    },
}


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    """Recursively merge ``override`` into a copy of ``base``."""
    result = dict(base)
    for key, value in override.items():
        if (
            key in result
            and isinstance(result[key], dict)
            and isinstance(value, dict)
        ):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def load_config(config_path: str | os.PathLike[str]) -> Dict[str, Any]:
    """Load a YAML config file and merge it over the built-in defaults.

    Args:
        config_path: Path to a YAML configuration file.

    Returns:
        A fully populated configuration dictionary. Missing keys fall back to
        :data:`DEFAULT_CONFIG` so partial config files are valid.

    Raises:
        FileNotFoundError: If the config file does not exist.
    """
    import yaml  # local import keeps utils importable without PyYAML

    path = Path(config_path)
    if not path.exists():
        raise FileNotFoundError(f"Config file not found: {path}")

    with path.open("r", encoding="utf-8") as handle:
        user_config = yaml.safe_load(handle) or {}

    if not isinstance(user_config, dict):
        raise ValueError("Top-level config must be a mapping/dictionary.")

    return _deep_merge(DEFAULT_CONFIG, user_config)


# ---------------------------------------------------------------------------
# Text normalisation and parsing
# ---------------------------------------------------------------------------

PROMOTIONAL_TERMS: Sequence[str] = (
    "new",
    "hot",
    "best",
    "sale",
    "fast shipping",
    "free shipping",
    "usa seller",
    "us seller",
    "gift",
    "latest",
    "trending",
    "brand new",
    "top quality",
    "high quality",
    "premium",
    "wholesale",
    "lot",
    "genuine",
    "authentic",
    "oem",
    "2024",
    "2025",
    "2026",
    "🔥",
    "⭐",
)

_STOPWORDS: frozenset[str] = frozenset(
    {
        "for",
        "with",
        "and",
        "the",
        "a",
        "an",
        "of",
        "to",
        "in",
        "on",
        "pcs",
        "pc",
        "set",
    }
)


def normalize_title(title: str) -> str:
    """Strip promotional noise from a marketplace title.

    Removes marketing terms, emojis, excess punctuation and collapses
    whitespace so titles from eBay and AliExpress can be compared fairly.

    Args:
        title: Raw product title.

    Returns:
        A cleaned, lower-cased title string.
    """
    text = title.lower()
    # Remove emojis / non-ascii decoration.
    text = re.sub(r"[^\x00-\x7f]+", " ", text)
    # Remove promotional phrases (longest first to catch multi-word terms).
    for term in sorted(PROMOTIONAL_TERMS, key=len, reverse=True):
        text = re.sub(rf"\b{re.escape(term)}\b", " ", text)
    # Remove punctuation except useful separators inside model numbers.
    text = re.sub(r"[^\w\s\-\.]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def extract_keywords(title: str) -> List[str]:
    """Return meaningful keyword tokens from a normalised title."""
    normalized = normalize_title(title)
    tokens = [t for t in normalized.split() if t and t not in _STOPWORDS]
    return tokens


def extract_numbers(text: str) -> List[float]:
    """Extract numeric values (ints/floats) from arbitrary text."""
    return [float(n) for n in re.findall(r"\d+(?:\.\d+)?", text)]


def parse_price(text: str | None) -> Optional[float]:
    """Parse the first monetary value found in ``text``.

    Handles strings like ``"US $19.99"``, ``"$1,234.50"`` or ``"19.99 to 24.99"``
    (returns the lower bound for ranges).

    Returns ``None`` when no numeric value can be found.
    """
    if not text:
        return None
    cleaned = text.replace(",", "")
    match = re.search(r"\d+(?:\.\d+)?", cleaned)
    if not match:
        return None
    try:
        return float(match.group())
    except ValueError:
        return None


def parse_int(text: str | None) -> Optional[int]:
    """Parse the first integer found in ``text`` (handles ``1,234`` and ``2K``)."""
    if not text:
        return None
    cleaned = text.replace(",", "").strip().lower()
    match = re.search(r"(\d+(?:\.\d+)?)\s*([km]?)", cleaned)
    if not match:
        return None
    value = float(match.group(1))
    suffix = match.group(2)
    if suffix == "k":
        value *= 1_000
    elif suffix == "m":
        value *= 1_000_000
    return int(value)


# ---------------------------------------------------------------------------
# Similarity helpers
# ---------------------------------------------------------------------------


def token_set_ratio(a: str, b: str) -> float:
    """Return a 0-100 token-set similarity between two strings.

    Uses RapidFuzz when available, otherwise falls back to ``difflib`` so the
    skill degrades gracefully without the optional dependency.
    """
    if not a or not b:
        return 0.0
    try:
        from rapidfuzz import fuzz

        return float(fuzz.token_set_ratio(a, b))
    except Exception:  # pragma: no cover - fallback path
        from difflib import SequenceMatcher

        set_a = " ".join(sorted(set(a.lower().split())))
        set_b = " ".join(sorted(set(b.lower().split())))
        return SequenceMatcher(None, set_a, set_b).ratio() * 100.0


def clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    """Clamp ``value`` into the inclusive ``[low, high]`` range."""
    return max(low, min(high, value))


# ---------------------------------------------------------------------------
# Filesystem / export helpers
# ---------------------------------------------------------------------------


def ensure_dir(path: str | os.PathLike[str]) -> Path:
    """Create ``path`` (and parents) if needed and return it as a ``Path``."""
    p = Path(path)
    p.mkdir(parents=True, exist_ok=True)
    return p


def slugify(text: str, max_length: int = 60) -> str:
    """Return a filesystem-safe slug derived from ``text``."""
    slug = re.sub(r"[^\w\s-]", "", text.lower()).strip()
    slug = re.sub(r"[\s_-]+", "-", slug)
    return slug[:max_length].strip("-") or "item"


def save_json(data: Any, path: str | os.PathLike[str]) -> None:
    """Serialise ``data`` to ``path`` as pretty-printed UTF-8 JSON."""
    p = Path(path)
    ensure_dir(p.parent)
    with p.open("w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, ensure_ascii=False, default=str)


def load_json(path: str | os.PathLike[str]) -> Any:
    """Load JSON from ``path`` returning ``None`` if the file is absent."""
    p = Path(path)
    if not p.exists():
        return None
    with p.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def save_csv(rows: Iterable[Dict[str, Any]], path: str | os.PathLike[str]) -> None:
    """Write a list of flat dictionaries to a CSV file.

    The header is the union of all keys across the rows, preserving first-seen
    order so the output stays stable.
    """
    rows = list(rows)
    p = Path(path)
    ensure_dir(p.parent)
    if not rows:
        p.write_text("", encoding="utf-8")
        return

    fieldnames: List[str] = []
    for row in rows:
        for key in row:
            if key not in fieldnames:
                fieldnames.append(key)

    with p.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in fieldnames})


# ---------------------------------------------------------------------------
# Resumable session state
# ---------------------------------------------------------------------------


@dataclass
class SessionState:
    """Tracks progress so research can resume without repeating work.

    Progress is persisted after every completed product to
    :attr:`state_file`, making the whole pipeline crash-tolerant.
    """

    state_file: Path
    processed_ebay_ids: List[str] = field(default_factory=list)
    accepted_products: List[Dict[str, Any]] = field(default_factory=list)
    rejected_products: List[Dict[str, Any]] = field(default_factory=list)
    products_analysed: int = 0
    started_at: Optional[str] = None

    @classmethod
    def load_or_create(cls, state_file: str | os.PathLike[str]) -> "SessionState":
        """Load an existing state file or create a fresh state object."""
        path = Path(state_file)
        existing = load_json(path)
        if isinstance(existing, dict):
            return cls(
                state_file=path,
                processed_ebay_ids=existing.get("processed_ebay_ids", []),
                accepted_products=existing.get("accepted_products", []),
                rejected_products=existing.get("rejected_products", []),
                products_analysed=existing.get("products_analysed", 0),
                started_at=existing.get("started_at"),
            )
        return cls(state_file=path)

    def is_processed(self, ebay_id: str) -> bool:
        """Return True if ``ebay_id`` has already been processed."""
        return ebay_id in self.processed_ebay_ids

    def mark_processed(self, ebay_id: str) -> None:
        """Record an eBay item id as processed (deduplication guard)."""
        if ebay_id and ebay_id not in self.processed_ebay_ids:
            self.processed_ebay_ids.append(ebay_id)

    def add_accepted(self, product: Dict[str, Any]) -> None:
        """Store an accepted product and persist progress."""
        self.accepted_products.append(product)
        self.save()

    def add_rejected(self, product: Dict[str, Any]) -> None:
        """Store a rejected product and persist progress."""
        self.rejected_products.append(product)
        self.save()

    def save(self) -> None:
        """Persist the current state to disk."""
        save_json(
            {
                "processed_ebay_ids": self.processed_ebay_ids,
                "accepted_products": self.accepted_products,
                "rejected_products": self.rejected_products,
                "products_analysed": self.products_analysed,
                "started_at": self.started_at,
            },
            self.state_file,
        )

    def reset(self) -> None:
        """Clear all progress and remove the state file."""
        self.processed_ebay_ids.clear()
        self.accepted_products.clear()
        self.rejected_products.clear()
        self.products_analysed = 0
        if self.state_file.exists():
            self.state_file.unlink()
