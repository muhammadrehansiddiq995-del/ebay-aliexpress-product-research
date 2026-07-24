"""Profitability calculations for an eBay ⇄ AliExpress arbitrage opportunity.

All fee percentages come from ``config['costs']`` and every derived figure is
clearly labelled as an *estimate*. The module never invents a price, sale
count, fee or shipping value – if an input is missing the result is ``None``
and flagged, in keeping with skill rules #7, #9 and #10.

Formulas
--------
Landed cost   = product price + AliExpress shipping + tax estimate + FX cost
Net profit    = eBay price − landed cost − eBay fees − promoted-listing cost
                − payment/conversion cost − return allowance − misc expenses
Profit margin = net profit ÷ eBay price × 100
ROI           = net profit ÷ landed cost × 100
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from utils import get_logger

logger = get_logger("profit")


@dataclass
class ProfitBreakdown:
    """A fully itemised, clearly-labelled profit estimate."""

    ebay_selling_price: Optional[float] = None
    landed_cost: Optional[float] = None
    ebay_fee: Optional[float] = None
    promoted_listing_cost: Optional[float] = None
    payment_conversion_cost: Optional[float] = None
    return_allowance: Optional[float] = None
    miscellaneous_cost: Optional[float] = None
    net_profit: Optional[float] = None
    profit_margin: Optional[float] = None
    roi: Optional[float] = None
    is_profitable: bool = False
    notes: List[str] = field(default_factory=list)
    estimated: bool = True  # every figure here is an estimate

    def to_dict(self) -> Dict[str, Any]:
        return self.__dict__.copy()


class ProfitCalculator:
    """Computes an itemised profit breakdown from config-driven fee rates."""

    def __init__(self, config: Dict[str, Any]) -> None:
        costs = config.get("costs", {})
        self.ebay_fee_percent = float(costs.get("ebay_fee_percent", 15))
        self.promoted_percent = float(costs.get("promoted_listing_percent", 3))
        self.payment_percent = float(costs.get("payment_conversion_percent", 2))
        self.return_rate_percent = float(costs.get("expected_return_rate_percent", 5))
        self.misc_cost = float(costs.get("miscellaneous_cost", 1))

    def calculate(
        self,
        ebay_price: Optional[float],
        landed_cost: Optional[float],
    ) -> ProfitBreakdown:
        """Return an itemised profit estimate.

        Args:
            ebay_price: eBay selling price (buyer-facing item price).
            landed_cost: AliExpress landed cost (already includes shipping,
                tax estimate and FX conversion).

        Returns:
            A :class:`ProfitBreakdown`. If either required input is missing the
            breakdown is returned with ``net_profit`` ``None`` and a note.
        """
        breakdown = ProfitBreakdown(
            ebay_selling_price=ebay_price, landed_cost=landed_cost
        )

        if ebay_price is None:
            breakdown.notes.append("Missing eBay price – profit not computed.")
            return breakdown
        if landed_cost is None:
            breakdown.notes.append("Missing AliExpress landed cost – profit not computed.")
            return breakdown

        breakdown.ebay_fee = round(ebay_price * self.ebay_fee_percent / 100, 2)
        breakdown.promoted_listing_cost = round(
            ebay_price * self.promoted_percent / 100, 2
        )
        breakdown.payment_conversion_cost = round(
            ebay_price * self.payment_percent / 100, 2
        )
        breakdown.return_allowance = round(
            ebay_price * self.return_rate_percent / 100, 2
        )
        breakdown.miscellaneous_cost = round(self.misc_cost, 2)

        breakdown.net_profit = round(
            ebay_price
            - landed_cost
            - breakdown.ebay_fee
            - breakdown.promoted_listing_cost
            - breakdown.payment_conversion_cost
            - breakdown.return_allowance
            - breakdown.miscellaneous_cost,
            2,
        )

        breakdown.profit_margin = round(breakdown.net_profit / ebay_price * 100, 1)
        if landed_cost > 0:
            breakdown.roi = round(breakdown.net_profit / landed_cost * 100, 1)
        breakdown.is_profitable = breakdown.net_profit > 0

        breakdown.notes.append(
            "All fees are estimates based on configured percentages; verify "
            "against your actual eBay/AliExpress account before sourcing."
        )
        return breakdown

    def suggested_selling_price(
        self,
        landed_cost: Optional[float],
        target_margin_percent: float = 20.0,
    ) -> Optional[float]:
        """Suggest an eBay price achieving ``target_margin_percent`` net margin.

        Solves ``price`` in::

            net = price - landed - price*(fee+promo+pay+return)/100 - misc
            net = price * target_margin/100

        Returns ``None`` when the landed cost is unknown or the fee structure
        makes the target unreachable.
        """
        if landed_cost is None:
            return None
        variable_rate = (
            self.ebay_fee_percent
            + self.promoted_percent
            + self.payment_percent
            + self.return_rate_percent
        ) / 100
        margin_rate = target_margin_percent / 100
        denominator = 1 - variable_rate - margin_rate
        if denominator <= 0:
            return None
        price = (landed_cost + self.misc_cost) / denominator
        return round(price, 2)
