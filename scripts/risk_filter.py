"""Legal, trademark, safety and return-risk filtering.

The filter is keyword-driven and conservative: it errs toward *flagging* rather
than silently accepting. Each configurable filter in ``config['filters']`` maps
to a category of risk keywords. A product can be:

* ``rejected`` – a hard block is triggered and the config enables that filter.
* ``flagged``  – a soft concern worth a human's attention (never auto-blocking).

The module returns structured, per-category risk levels so the report can show
Trademark / Safety / Return / Shipping risk explicitly.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence

from utils import get_logger

logger = get_logger("risk")


# ---------------------------------------------------------------------------
# Keyword banks
# ---------------------------------------------------------------------------

BRAND_KEYWORDS: Sequence[str] = (
    "nike", "adidas", "apple", "iphone", "samsung", "gucci", "louis vuitton",
    "chanel", "rolex", "disney", "marvel", "pokemon", "nintendo", "sony",
    "playstation", "xbox", "lego", "gopro", "dyson", "bose", "beats",
    "north face", "supreme", "yeezy", "hermes", "prada", "burberry",
    "ray-ban", "oakley", "under armour", "puma", "fila", "versace",
)

COPYRIGHT_KEYWORDS: Sequence[str] = (
    "mickey", "minnie", "elsa", "frozen", "spiderman", "spider-man", "batman",
    "superman", "hello kitty", "star wars", "harry potter", "minecraft",
    "sonic", "mario", "avengers", "barbie", "peppa", "paw patrol", "bluey",
    "stitch", "winnie the pooh", "naruto", "dragon ball",
)

COUNTERFEIT_KEYWORDS: Sequence[str] = (
    "replica", "copy", "fake", "knockoff", "knock-off", "1:1", "aaa quality",
    "mirror quality", "dupe", "inspired by", "style of",
)

MEDICAL_KEYWORDS: Sequence[str] = (
    "medical", "surgical", "prescription", "syringe", "scalpel", "diagnostic",
    "blood pressure", "glucose", "thermometer medical", "hearing aid",
    "orthopedic", "catheter", "medical grade", "fda", "n95", "ppe",
)

SUPPLEMENT_KEYWORDS: Sequence[str] = (
    "supplement", "vitamin", "protein powder", "capsule", "tablet", "herbal",
    "weight loss pill", "detox", "cbd", "collagen", "probiotic", "melatonin",
    "testosterone", "creatine", "pre-workout",
)

WEAPON_KEYWORDS: Sequence[str] = (
    "knife", "dagger", "sword", "machete", "gun", "pistol", "rifle", "ammo",
    "ammunition", "taser", "stun gun", "brass knuckles", "crossbow",
    "pepper spray", "airsoft", "bb gun", "silencer", "blade", "throwing star",
    "nunchaku", "baton",
)

ADULT_KEYWORDS: Sequence[str] = (
    "adult toy", "sex", "erotic", "lingerie fetish", "bondage", "vibrator",
    "aphrodisiac", "xxx", "18+",
)

HAZARD_KEYWORDS: Sequence[str] = (
    "flammable", "explosive", "corrosive", "toxic", "acid", "pesticide",
    "insecticide", "aerosol", "compressed gas", "butane", "lighter fluid",
    "fireworks", "gunpowder", "mercury", "asbestos", "radioactive",
)

FRAGILE_KEYWORDS: Sequence[str] = (
    "glass", "ceramic", "porcelain", "crystal", "mirror", "vase", "aquarium",
    "light bulb", "wine glass", "china plate",
)

HIGH_VOLTAGE_KEYWORDS: Sequence[str] = (
    "high voltage", "220v", "240v", "mains powered", "transformer",
    "power supply unit", "car battery", "lithium battery pack", "18650",
)

BATTERY_HAZARD_KEYWORDS: Sequence[str] = (
    "button battery", "coin cell", "cr2032", "lr44", "button cell",
)

CHILD_SAFETY_KEYWORDS: Sequence[str] = (
    "baby toy", "infant toy", "pacifier", "teether", "crib", "toddler",
    "small parts", "children under", "kids toy",
)

COSMETIC_KEYWORDS: Sequence[str] = (
    "cosmetic", "makeup", "foundation", "mascara", "lipstick", "skincare",
    "serum", "cream face", "sunscreen", "whitening cream",
)

OVERSIZED_KEYWORDS: Sequence[str] = (
    "furniture", "mattress", "sofa", "wardrobe", "treadmill", "trampoline",
    "kayak", "canoe", "large cabinet", "bookshelf", "dining table",
)


@dataclass
class RiskAssessment:
    """Structured risk output for one product."""

    rejected: bool = False
    reasons: List[str] = field(default_factory=list)
    flags: List[str] = field(default_factory=list)
    trademark_risk: str = "Low"
    safety_risk: str = "Low"
    return_risk: str = "Low"
    shipping_risk: str = "Low"
    other_concerns: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return self.__dict__.copy()


class RiskFilter:
    """Applies keyword-based legal/safety/return risk rules."""

    def __init__(self, config: Dict[str, Any]) -> None:
        self.filters = config.get("filters", {})

    @staticmethod
    def _contains(text: str, keywords: Sequence[str]) -> List[str]:
        """Return the keywords present in ``text`` (case-insensitive)."""
        lowered = text.lower()
        return [kw for kw in keywords if kw in lowered]

    def assess(
        self,
        title: str,
        specifications: Optional[Dict[str, str]] = None,
        delivery_estimate: Optional[str] = None,
        rating: Optional[float] = None,
        extra_text: str = "",
    ) -> RiskAssessment:
        """Assess a product for legal, safety, return and shipping risk.

        Args:
            title: Product title (eBay or AliExpress).
            specifications: Optional specs dict, concatenated into the scan.
            delivery_estimate: Delivery text used to judge shipping risk.
            rating: AliExpress rating used to judge return risk.
            extra_text: Any additional text to include in the scan.

        Returns:
            A :class:`RiskAssessment`.
        """
        assessment = RiskAssessment()
        spec_text = " ".join(f"{k} {v}" for k, v in (specifications or {}).items())
        text = f"{title} {spec_text} {extra_text}"

        # --- Hard / trademark risks -----------------------------------------
        self._apply(
            text, BRAND_KEYWORDS, "exclude_branded_products",
            "Branded product (trademark risk)", assessment, trademark=True,
        )
        self._apply(
            text, COPYRIGHT_KEYWORDS, "exclude_copyrighted_characters",
            "Copyrighted character (IP risk)", assessment, trademark=True,
        )
        self._apply(
            text, COUNTERFEIT_KEYWORDS, "exclude_counterfeit_risk",
            "Counterfeit / replica indicators", assessment, trademark=True,
        )

        # --- Safety / restricted --------------------------------------------
        self._apply(
            text, MEDICAL_KEYWORDS, "exclude_medical_products",
            "Medical product (regulatory risk)", assessment, safety=True,
        )
        self._apply(
            text, SUPPLEMENT_KEYWORDS, "exclude_supplements",
            "Supplement / ingestible (regulatory risk)", assessment, safety=True,
        )
        self._apply(
            text, WEAPON_KEYWORDS, "exclude_weapons",
            "Weapon / restricted item", assessment, safety=True,
        )
        self._apply(
            text, ADULT_KEYWORDS, "exclude_adult_products",
            "Adult product", assessment, safety=True,
        )
        self._apply(
            text, HAZARD_KEYWORDS, "exclude_hazardous_products",
            "Hazardous material", assessment, safety=True,
        )

        # --- Soft safety flags (never hard-block unless configured) ----------
        for keywords, label in (
            (HIGH_VOLTAGE_KEYWORDS, "High-voltage / power electrical"),
            (BATTERY_HAZARD_KEYWORDS, "Button/coin battery hazard"),
            (CHILD_SAFETY_KEYWORDS, "Children's product (safety compliance)"),
            (COSMETIC_KEYWORDS, "Cosmetic (compliance info needed)"),
        ):
            found = self._contains(text, keywords)
            if found:
                assessment.flags.append(f"{label}: {', '.join(found)}")
                assessment.safety_risk = _escalate(assessment.safety_risk, "Medium")

        # --- Fragile / oversized (shipping & return risk) --------------------
        fragile = self._contains(text, FRAGILE_KEYWORDS)
        if fragile:
            assessment.flags.append(f"Fragile materials: {', '.join(fragile)}")
            assessment.return_risk = _escalate(assessment.return_risk, "Medium")
            assessment.shipping_risk = _escalate(assessment.shipping_risk, "Medium")
            if self.filters.get("exclude_fragile_products"):
                assessment.rejected = True
                assessment.reasons.append("Fragile product excluded by filter")

        oversized = self._contains(text, OVERSIZED_KEYWORDS)
        if oversized:
            assessment.flags.append(f"Oversized item: {', '.join(oversized)}")
            assessment.shipping_risk = _escalate(assessment.shipping_risk, "High")

        # --- Delivery-time & rating driven risk ------------------------------
        if delivery_estimate:
            self._assess_delivery(delivery_estimate, assessment)
        if rating is not None and rating < 4.0:
            assessment.return_risk = _escalate(assessment.return_risk, "High")
            assessment.other_concerns.append(
                f"Low supplier rating ({rating}) suggests higher return risk"
            )

        return assessment

    # ------------------------------------------------------------------
    def _apply(
        self,
        text: str,
        keywords: Sequence[str],
        filter_key: str,
        reason: str,
        assessment: RiskAssessment,
        trademark: bool = False,
        safety: bool = False,
    ) -> None:
        """Apply one keyword rule, rejecting or flagging based on config."""
        found = self._contains(text, keywords)
        if not found:
            return
        detail = f"{reason}: {', '.join(found[:5])}"
        if self.filters.get(filter_key, True):
            assessment.rejected = True
            assessment.reasons.append(detail)
        else:
            assessment.flags.append(detail)
        if trademark:
            assessment.trademark_risk = "High"
        if safety:
            assessment.safety_risk = _escalate(assessment.safety_risk, "High")

    @staticmethod
    def _assess_delivery(delivery_estimate: str, assessment: RiskAssessment) -> None:
        """Escalate shipping risk when delivery time is long."""
        import re

        days = [int(n) for n in re.findall(r"\d+", delivery_estimate)]
        if days and max(days) > 30:
            assessment.shipping_risk = _escalate(assessment.shipping_risk, "High")
            assessment.other_concerns.append(
                f"Long delivery estimate: {delivery_estimate}"
            )
        elif days and max(days) > 15:
            assessment.shipping_risk = _escalate(assessment.shipping_risk, "Medium")


_RISK_ORDER = {"Low": 0, "Medium": 1, "High": 2}


def _escalate(current: str, candidate: str) -> str:
    """Return the higher of two risk levels."""
    if _RISK_ORDER.get(candidate, 0) > _RISK_ORDER.get(current, 0):
        return candidate
    return current
