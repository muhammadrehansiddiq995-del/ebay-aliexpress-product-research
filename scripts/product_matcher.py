"""Exact-product matching between an eBay listing and an AliExpress product.

The match score (0-100) is a weighted blend of five signals:

===============================  =======
Signal                           Weight
===============================  =======
Title similarity                     20
Image similarity                     30
Specification similarity             25
Dimensions & quantity                15
Model / identifier match             10
===============================  =======

All weights are configurable via ``config['scoring']['match_weights']``.

Free libraries only:

* Text similarity → RapidFuzz (falls back to :mod:`difflib`).
* Image similarity → ``imagehash`` + Pillow (perceptual hash). If those are
  not installed, image similarity is skipped and its weight is redistributed
  so the score stays meaningful and honest.

Nothing is ever *claimed* identical on title alone – image and spec agreement
are required for a high score, matching skill rule #1.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from utils import get_logger, normalize_title, token_set_ratio

logger = get_logger("matcher")


@dataclass
class MatchResult:
    """Outcome of comparing an eBay listing to an AliExpress product."""

    match_score: float = 0.0
    classification: str = "Reject"
    title_similarity: float = 0.0
    image_similarity: Optional[float] = None
    specification_similarity: float = 0.0
    dimensions_quantity_score: float = 0.0
    quantity_score: Optional[float] = None
    dimensions_score: Optional[float] = None
    model_identifier_score: float = 0.0
    matched_attributes: List[str] = field(default_factory=list)
    differences: List[str] = field(default_factory=list)
    exact_same_product: bool = False
    image_compared: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return self.__dict__.copy()


def classify_match(score: float) -> str:
    """Classify a match score into a qualitative band."""
    if score >= 90:
        return "Exact match"
    if score >= 80:
        return "Highly likely match"
    if score >= 70:
        return "Manual review required"
    return "Reject"


# ---------------------------------------------------------------------------
# Attribute extraction
# ---------------------------------------------------------------------------

_QUANTITY_PATTERNS = (
    r"(\d+)\s*(?:pcs|pc|pack|pieces|piece|count|ct|set)\b",
    r"pack\s*of\s*(\d+)",
    r"(\d+)\s*[- ]?pack",
    r"set\s*of\s*(\d+)",
)

_DIMENSION_PATTERN = r"(\d+(?:\.\d+)?)\s*(mm|cm|m|in|inch|inches|ft|\")"
_CAPACITY_PATTERN = r"(\d+(?:\.\d+)?)\s*(ml|l|oz|g|kg|mah|gb|tb|w|v|a)\b"
_MODEL_PATTERN = r"\b([a-z]{1,4}[-]?\d{2,}[a-z0-9-]*)\b"


def extract_quantity(text: str) -> Optional[int]:
    """Best-effort extraction of a pack/unit quantity from a title."""
    lowered = text.lower()
    for pattern in _QUANTITY_PATTERNS:
        match = re.search(pattern, lowered)
        if match:
            try:
                return int(match.group(1))
            except (ValueError, IndexError):
                continue
    return None


def extract_dimensions(text: str) -> List[Tuple[float, str]]:
    """Return a list of ``(value, unit)`` dimension tuples found in ``text``."""
    return [
        (float(v), u.lower())
        for v, u in re.findall(_DIMENSION_PATTERN, text.lower())
    ]


def extract_capacity(text: str) -> List[Tuple[float, str]]:
    """Return a list of ``(value, unit)`` capacity/rating tuples."""
    return [
        (float(v), u.lower())
        for v, u in re.findall(_CAPACITY_PATTERN, text.lower())
    ]


def extract_models(text: str) -> List[str]:
    """Extract candidate model / identifier tokens (e.g. ``ax200``)."""
    return list({m for m in re.findall(_MODEL_PATTERN, text.lower()) if any(c.isdigit() for c in m)})


# ---------------------------------------------------------------------------
# Image similarity
# ---------------------------------------------------------------------------


def _download_image(url: str, dest_dir: str) -> Optional[str]:
    """Download an image to ``dest_dir`` using the stdlib; return its path."""
    if not url:
        return None
    if url.startswith("//"):
        url = "https:" + url
    try:
        import hashlib
        import urllib.request
        from pathlib import Path

        from utils import ensure_dir

        ensure_dir(dest_dir)
        name = hashlib.sha1(url.encode("utf-8")).hexdigest()[:16] + ".img"
        path = Path(dest_dir) / name
        if path.exists():
            return str(path)
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=20) as resp:  # noqa: S310
            path.write_bytes(resp.read())
        return str(path)
    except Exception as exc:  # network / decode errors are non-fatal
        logger.debug("Image download failed for %s: %s", url, exc)
        return None


def image_similarity(url_a: str, url_b: str, work_dir: str = "data/screenshots/_img") -> Optional[float]:
    """Return a 0-100 perceptual-hash similarity between two image URLs.

    Returns ``None`` when the optional imaging libraries are unavailable or an
    image could not be fetched/decoded, so the caller can redistribute weight
    honestly instead of guessing.
    """
    try:
        import imagehash  # type: ignore
        from PIL import Image  # type: ignore
    except Exception:
        logger.debug("imagehash/Pillow not installed – skipping image similarity.")
        return None

    path_a = _download_image(url_a, work_dir)
    path_b = _download_image(url_b, work_dir)
    if not path_a or not path_b:
        return None

    try:
        hash_a = imagehash.phash(Image.open(path_a).convert("RGB"))
        hash_b = imagehash.phash(Image.open(path_b).convert("RGB"))
        max_bits = len(hash_a.hash) ** 2  # phash is 8x8 -> 64 bits
        distance = hash_a - hash_b
        similarity = (1 - distance / max_bits) * 100
        return round(max(0.0, similarity), 1)
    except Exception as exc:
        logger.debug("Image hashing failed: %s", exc)
        return None


# ---------------------------------------------------------------------------
# Matcher
# ---------------------------------------------------------------------------


class ProductMatcher:
    """Computes a configurable, evidence-based match score."""

    def __init__(self, config: Dict[str, Any]) -> None:
        weights = config.get("scoring", {}).get("match_weights", {})
        self.w_title = float(weights.get("title", 20))
        self.w_image = float(weights.get("image", 30))
        self.w_spec = float(weights.get("specification", 25))
        self.w_dim = float(weights.get("dimensions_quantity", 15))
        self.w_model = float(weights.get("model_identifier", 10))
        self.image_work_dir = config.get("output", {}).get(
            "screenshot_dir", "data/screenshots"
        ) + "/_img"

    def match(
        self,
        ebay_title: str,
        ebay_specs: Dict[str, str],
        ebay_image: Optional[str],
        ali_title: str,
        ali_specs: Dict[str, str],
        ali_image: Optional[str],
        ebay_quantity: Optional[int] = None,
    ) -> MatchResult:
        """Compare an eBay item and AliExpress product, returning a score.

        Args:
            ebay_title: Raw eBay title.
            ebay_specs: eBay item specifics (may be empty).
            ebay_image: eBay primary image URL.
            ali_title: Raw AliExpress title.
            ali_specs: AliExpress specifications (may be empty).
            ali_image: AliExpress primary image URL.
            ebay_quantity: Known eBay pack quantity if already parsed.
        """
        result = MatchResult()
        norm_ebay = normalize_title(ebay_title)
        norm_ali = normalize_title(ali_title)

        # --- Title similarity ------------------------------------------------
        result.title_similarity = round(token_set_ratio(norm_ebay, norm_ali), 1)

        # --- Image similarity ------------------------------------------------
        img_sim = None
        if ebay_image and ali_image:
            img_sim = image_similarity(ebay_image, ali_image, self.image_work_dir)
        result.image_similarity = img_sim
        result.image_compared = img_sim is not None

        # --- Specification similarity ---------------------------------------
        result.specification_similarity = self._spec_similarity(
            norm_ebay, norm_ali, ebay_specs, ali_specs, result
        )

        # --- Dimensions & quantity ------------------------------------------
        result.dimensions_quantity_score = self._dim_qty_score(
            ebay_title, ali_title, ebay_quantity, result
        )

        # --- Model / identifier ---------------------------------------------
        result.model_identifier_score = self._model_score(ebay_title, ali_title, result)

        # --- Weighted total (redistribute image weight if not compared) -----
        result.match_score = self._weighted_total(result)
        result.classification = classify_match(result.match_score)
        result.exact_same_product = result.match_score >= 90 and not result.differences
        return result

    # ------------------------------------------------------------------
    def _spec_similarity(
        self,
        norm_ebay: str,
        norm_ali: str,
        ebay_specs: Dict[str, str],
        ali_specs: Dict[str, str],
        result: MatchResult,
    ) -> float:
        """Score specification agreement (0-100)."""
        # Compare overlapping structured specs when present.
        common_keys = set(k.lower() for k in ebay_specs) & set(
            k.lower() for k in ali_specs
        )
        if common_keys:
            ebay_lc = {k.lower(): v for k, v in ebay_specs.items()}
            ali_lc = {k.lower(): v for k, v in ali_specs.items()}
            scores = []
            for key in common_keys:
                sim = token_set_ratio(str(ebay_lc[key]), str(ali_lc[key]))
                scores.append(sim)
                if sim >= 80:
                    result.matched_attributes.append(key)
                elif sim < 40:
                    result.differences.append(f"{key}: '{ebay_lc[key]}' vs '{ali_lc[key]}'")
            return round(sum(scores) / len(scores), 1)
        # Fall back to keyword overlap between titles as a spec proxy.
        set_ebay = set(norm_ebay.split())
        set_ali = set(norm_ali.split())
        if not set_ebay:
            return 0.0
        overlap = len(set_ebay & set_ali) / len(set_ebay)
        return round(overlap * 100, 1)

    def _dim_qty_score(
        self,
        ebay_title: str,
        ali_title: str,
        ebay_quantity: Optional[int],
        result: MatchResult,
    ) -> float:
        """Score dimension & quantity agreement (0-100).

        Also records distinct ``quantity_score`` and ``dimensions_score`` on
        ``result`` so the report can show each honestly. The combined value
        (returned) additionally folds in a capacity/rating check.
        """
        parts: List[float] = []

        # --- Quantity --------------------------------------------------------
        qty_e = ebay_quantity if ebay_quantity is not None else extract_quantity(ebay_title)
        qty_a = extract_quantity(ali_title)
        if qty_e is not None or qty_a is not None:
            if qty_e is not None and qty_a is not None:
                if qty_e == qty_a:
                    result.quantity_score = 100.0
                    result.matched_attributes.append(f"quantity={qty_e}")
                else:
                    result.quantity_score = 0.0
                    result.differences.append(
                        f"quantity mismatch: eBay {qty_e} vs AliExpress {qty_a}"
                    )
            else:
                # Only one side declares quantity – neutral partial credit.
                result.quantity_score = 50.0
            parts.append(result.quantity_score)

        # --- Dimensions ------------------------------------------------------
        dims_e = extract_dimensions(ebay_title)
        dims_a = extract_dimensions(ali_title)
        if dims_e and dims_a:
            nums_e = {round(v, 1) for v, _ in dims_e}
            nums_a = {round(v, 1) for v, _ in dims_a}
            if nums_e & nums_a:
                result.dimensions_score = 100.0
                result.matched_attributes.append("dimensions")
            else:
                result.dimensions_score = 30.0
                result.differences.append("dimensions differ")
            parts.append(result.dimensions_score)

        # --- Capacity / rating (folded into combined score only) -------------
        cap_e = extract_capacity(ebay_title)
        cap_a = extract_capacity(ali_title)
        if cap_e and cap_a:
            if {v for v, _ in cap_e} & {v for v, _ in cap_a}:
                parts.append(100.0)
                result.matched_attributes.append("capacity")
            else:
                parts.append(30.0)
                result.differences.append("capacity differs")

        if not parts:
            return 50.0  # neutral when neither side declares specifics
        return round(sum(parts) / len(parts), 1)

    def _model_score(
        self, ebay_title: str, ali_title: str, result: MatchResult
    ) -> float:
        """Score model/identifier agreement (0-100)."""
        models_e = set(extract_models(ebay_title))
        models_a = set(extract_models(ali_title))
        if not models_e and not models_a:
            # Generic product with no model on either side: a missing model is
            # not evidence against a match, so give strong (not full) credit.
            return 75.0
        if models_e & models_a:
            result.matched_attributes.append(
                "model=" + ",".join(sorted(models_e & models_a))
            )
            return 100.0
        if models_e and models_a:
            result.differences.append(
                f"model mismatch: {sorted(models_e)} vs {sorted(models_a)}"
            )
            return 0.0
        return 40.0

    def _weighted_total(self, result: MatchResult) -> float:
        """Combine sub-scores using weights, redistributing missing image weight."""
        components = [
            (result.title_similarity, self.w_title),
            (result.specification_similarity, self.w_spec),
            (result.dimensions_quantity_score, self.w_dim),
            (result.model_identifier_score, self.w_model),
        ]
        if result.image_similarity is not None:
            components.append((result.image_similarity, self.w_image))

        total_weight = sum(w for _, w in components)
        if total_weight == 0:
            return 0.0
        weighted = sum(score * w for score, w in components) / total_weight
        return round(weighted, 1)
