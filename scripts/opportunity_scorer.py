"""Overall opportunity scoring (0-100) combining demand, competition & profit.

===============================  =======
Component                        Weight
===============================  =======
Demand score                         25
Sell-through score                   20
Competition score                    15
Net-profit score                     20
Profit-margin score                  10
AliExpress supplier score             5
Exact-match confidence                5
===============================  =======

Weights and normalisation reference values are configurable via
``config['scoring']`` so the scoring stays fully tunable (skill requirement:
"keep all scoring formulas configurable").
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from utils import clamp, get_logger

logger = get_logger("scorer")


@dataclass
class OpportunityScore:
    """Breakdown of an opportunity score with per-component contributions."""

    total: float = 0.0
    classification: str = "Reject"
    demand: float = 0.0
    sell_through: float = 0.0
    competition: float = 0.0
    net_profit: float = 0.0
    profit_margin: float = 0.0
    supplier: float = 0.0
    exact_match: float = 0.0
    components: Dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return self.__dict__.copy()


def classify_opportunity(score: float) -> str:
    """Classify an opportunity score into a qualitative band."""
    if score >= 85:
        return "Excellent opportunity"
    if score >= 70:
        return "Strong opportunity"
    if score >= 55:
        return "Manual review"
    return "Reject"


class OpportunityScorer:
    """Blends market, profit and match signals into one score."""

    def __init__(self, config: Dict[str, Any]) -> None:
        scoring = config.get("scoring", {})
        weights = scoring.get("opportunity_weights", {})
        self.w_demand = float(weights.get("demand", 25))
        self.w_sell_through = float(weights.get("sell_through", 20))
        self.w_competition = float(weights.get("competition", 15))
        self.w_net_profit = float(weights.get("net_profit", 20))
        self.w_margin = float(weights.get("profit_margin", 10))
        self.w_supplier = float(weights.get("supplier", 5))
        self.w_match = float(weights.get("exact_match", 5))

        self.ref_sales = float(scoring.get("demand_reference_sales", 100))
        self.ref_listings = float(scoring.get("competition_reference_listings", 500))
        self.ref_net_profit = float(scoring.get("net_profit_reference", 20))
        self.ref_margin = float(scoring.get("margin_reference_percent", 40))

    def score(
        self,
        recent_sales: Optional[int],
        sell_through_rate: Optional[float],
        active_listings: Optional[int],
        net_profit: Optional[float],
        profit_margin: Optional[float],
        supplier_signal: float,
        match_score: float,
    ) -> OpportunityScore:
        """Compute the weighted opportunity score.

        Args:
            recent_sales: Recent sold-listing count on eBay.
            sell_through_rate: Sell-through percentage (0-100+).
            active_listings: Active competing listings on eBay.
            net_profit: Estimated net profit in currency units.
            profit_margin: Estimated net margin percentage.
            supplier_signal: 0-100 signal blending Ali rating/units/reviews.
            match_score: Product match score (0-100).
        """
        result = OpportunityScore()

        # Demand: scale recent sales against reference, capped at 100.
        demand_raw = clamp((recent_sales or 0) / self.ref_sales * 100)
        result.demand = round(demand_raw, 1)

        # Sell-through: already a percentage; cap at 100.
        result.sell_through = round(clamp(sell_through_rate or 0.0), 1)

        # Competition: fewer active listings -> higher score.
        if active_listings is None:
            comp_raw = 50.0  # unknown -> neutral
        else:
            comp_raw = clamp(100 - (active_listings / self.ref_listings * 100))
        result.competition = round(comp_raw, 1)

        # Net profit: scale against reference.
        if net_profit is None:
            net_raw = 0.0
        else:
            net_raw = clamp(net_profit / self.ref_net_profit * 100)
        result.net_profit = round(net_raw, 1)

        # Margin: scale against reference margin percentage.
        if profit_margin is None:
            margin_raw = 0.0
        else:
            margin_raw = clamp(profit_margin / self.ref_margin * 100)
        result.profit_margin = round(margin_raw, 1)

        # Supplier & match are already 0-100.
        result.supplier = round(clamp(supplier_signal), 1)
        result.exact_match = round(clamp(match_score), 1)

        total = (
            result.demand * self.w_demand
            + result.sell_through * self.w_sell_through
            + result.competition * self.w_competition
            + result.net_profit * self.w_net_profit
            + result.profit_margin * self.w_margin
            + result.supplier * self.w_supplier
            + result.exact_match * self.w_match
        )
        weight_sum = (
            self.w_demand
            + self.w_sell_through
            + self.w_competition
            + self.w_net_profit
            + self.w_margin
            + self.w_supplier
            + self.w_match
        )
        result.total = round(total / weight_sum, 1) if weight_sum else 0.0
        result.classification = classify_opportunity(result.total)
        result.components = {
            "demand": result.demand,
            "sell_through": result.sell_through,
            "competition": result.competition,
            "net_profit": result.net_profit,
            "profit_margin": result.profit_margin,
            "supplier": result.supplier,
            "exact_match": result.exact_match,
        }
        return result

    @staticmethod
    def supplier_signal(
        rating: Optional[float],
        units_sold: Optional[int],
        review_count: Optional[int],
    ) -> float:
        """Blend AliExpress trust signals into a single 0-100 supplier score."""
        parts: List[float] = []
        if rating is not None:
            parts.append(clamp(rating / 5 * 100))
        if units_sold is not None:
            parts.append(clamp(units_sold / 1000 * 100))
        if review_count is not None:
            parts.append(clamp(review_count / 500 * 100))
        if not parts:
            return 50.0
        return round(sum(parts) / len(parts), 1)
