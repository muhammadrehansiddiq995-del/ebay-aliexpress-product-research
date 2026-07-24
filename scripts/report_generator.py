"""Generate Markdown, CSV and JSON opportunity reports.

The Markdown layout follows the exact structure required by the skill spec:
a header block, one detailed section per product (Summary, eBay, AliExpress,
Product Match, Profitability, Risks, Decision) and a ranked comparison table.

Every accepted product carries its evidence – clickable eBay & AliExpress
links, screenshots, research date and match explanation – so the report is
verifiable (skill rules #11-#14).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from utils import ensure_dir, get_logger, save_csv, save_json

logger = get_logger("report")


def _fmt_money(value: Optional[float]) -> str:
    """Format a currency value, or ``Not available`` when missing."""
    return f"${value:,.2f}" if isinstance(value, (int, float)) else "Not available"


def _fmt_pct(value: Optional[float]) -> str:
    return f"{value:.1f}%" if isinstance(value, (int, float)) else "Not available"


def _fmt_num(value: Optional[Any]) -> str:
    if value is None:
        return "Not available"
    return str(value)


def _link(url: Optional[str]) -> str:
    """Render a clickable Markdown link or a clear 'not available' note."""
    return f"[{url}]({url})" if url else "Not available"


class ReportGenerator:
    """Writes the product opportunity report in three formats."""

    def __init__(self, config: Dict[str, Any]) -> None:
        output_cfg = config.get("output", {})
        self.output_dir = Path(output_cfg.get("output_dir", "data/output"))
        self.config = config
        ensure_dir(self.output_dir)

    # ------------------------------------------------------------------
    def generate(
        self,
        products: List[Dict[str, Any]],
        meta: Dict[str, Any],
    ) -> Dict[str, str]:
        """Write markdown, csv and json reports.

        Args:
            products: Ranked list of accepted product opportunity records.
            meta: Report header metadata (dates, marketplace, counts).

        Returns:
            Mapping of format name -> output file path.
        """
        md_path = self.output_dir / "product_report.md"
        csv_path = self.output_dir / "product_report.csv"
        json_path = self.output_dir / "product_report.json"

        md_path.write_text(self._render_markdown(products, meta), encoding="utf-8")
        save_csv(self._flatten_rows(products), csv_path)
        save_json({"meta": meta, "products": products}, json_path)

        logger.info("Reports written to %s", self.output_dir)
        return {
            "markdown": str(md_path),
            "csv": str(csv_path),
            "json": str(json_path),
        }

    # ------------------------------------------------------------------
    def _render_markdown(
        self, products: List[Dict[str, Any]], meta: Dict[str, Any]
    ) -> str:
        lines: List[str] = []
        lines.append("# eBay and AliExpress Product Opportunity Report")
        lines.append("")
        lines.append(f"Research date: {meta.get('research_date', 'Not available')}")
        lines.append(f"eBay marketplace: {meta.get('ebay_marketplace', 'Not available')}")
        lines.append(
            f"AliExpress delivery country: {meta.get('aliexpress_delivery_country', 'Not available')}"
        )
        lines.append(f"Products analysed: {meta.get('products_analysed', 0)}")
        lines.append(f"Products accepted: {meta.get('products_accepted', len(products))}")
        if meta.get("demo"):
            lines.append("")
            lines.append(
                "> **NOTE: This is a DEMO report built from clearly-labelled "
                "sample data. The listings, prices and links are illustrative "
                "and must not be treated as real research.**"
            )
        lines.append("")

        if not products:
            lines.append(
                "_No products met the acceptance criteria. This can happen when "
                "exact matches could not be verified, CAPTCHA blocked data "
                "collection, or all candidates had negative estimated profit._"
            )
            lines.append("")
        else:
            for index, product in enumerate(products, start=1):
                lines.extend(self._render_product(index, product))

        lines.extend(self._render_comparison_table(products))
        lines.append("")
        lines.append("---")
        lines.append(
            "_All fees, taxes and profit figures are **estimates**. Sales and "
            "sell-through figures reflect only publicly visible data at the "
            "research date and may be incomplete._"
        )
        return "\n".join(lines) + "\n"

    # ------------------------------------------------------------------
    def _render_product(self, index: int, p: Dict[str, Any]) -> List[str]:
        ebay = p.get("ebay", {})
        ali = p.get("aliexpress", {})
        match = p.get("match", {})
        profit = p.get("profit", {})
        risk = p.get("risk", {})
        opp = p.get("opportunity", {})

        out: List[str] = []
        out.append(f"## Product {index}")
        out.append("")
        out.append("### Summary")
        out.append("")
        out.append(f"Product: {p.get('product_name', 'Not available')}")
        out.append(f"Category: {p.get('category', 'Not available')}")
        out.append(f"Opportunity score: {_fmt_num(opp.get('total'))} ({opp.get('classification', '')})")
        out.append(f"Recommendation: {p.get('decision', 'Not available')}")
        out.append("")

        out.append("### eBay")
        out.append("")
        out.append(f"Title: {ebay.get('title', 'Not available')}")
        out.append(f"URL: {_link(ebay.get('url'))}")
        out.append(f"Selling price: {_fmt_money(ebay.get('price'))}")
        out.append(f"Shipping: {_fmt_money(ebay.get('shipping_cost'))}")
        out.append(f"Total buyer price: {_fmt_money(ebay.get('total_price'))}")
        out.append(f"Recent sales: {_fmt_num(ebay.get('recent_sold_listings'))}")
        out.append(f"Lifetime sold count: {_fmt_num(ebay.get('number_sold'))}")
        out.append(f"Active listings: {_fmt_num(ebay.get('active_listings'))}")
        out.append(f"Estimated competitors: {_fmt_num(ebay.get('estimated_competitors'))}")
        out.append(
            f"Sell-through rate: {_fmt_pct(ebay.get('sell_through_rate'))} "
            f"({ebay.get('sell_through_class', 'Unknown')})"
        )
        out.append(f"Average sold price: {_fmt_money(ebay.get('average_sold_price'))}")
        out.append(f"Seller rating: {_fmt_num(ebay.get('seller_feedback'))}")
        out.append(f"Delivery estimate: {_fmt_num(ebay.get('delivery_estimate'))}")
        out.append("")

        out.append("### AliExpress")
        out.append("")
        out.append(f"Title: {ali.get('title', 'Not available')}")
        out.append(f"URL: {_link(ali.get('url'))}")
        out.append(f"Choice verified: {'Yes' if ali.get('choice_badge') else 'No'}")
        out.append(f"Selected variant: {_fmt_num(ali.get('selected_variant'))}")
        out.append(f"Product price: {_fmt_money(ali.get('variant_price'))}")
        out.append(f"Shipping: {_fmt_money(ali.get('shipping_cost'))}")
        out.append(f"Landed cost: {_fmt_money(ali.get('landed_cost'))}")
        out.append(f"Units sold: {_fmt_num(ali.get('units_sold'))}")
        out.append(f"Rating: {_fmt_num(ali.get('rating'))}")
        out.append(f"Reviews: {_fmt_num(ali.get('review_count'))}")
        out.append(f"Store rating: {_fmt_num(ali.get('store_rating'))}")
        out.append(f"Delivery estimate: {_fmt_num(ali.get('delivery_estimate'))}")
        out.append("")

        out.append("### Product Match")
        out.append("")
        out.append(f"Match score: {_fmt_num(match.get('match_score'))} ({match.get('classification', '')})")
        out.append(f"Title similarity: {_fmt_num(match.get('title_similarity'))}")
        out.append(
            "Image similarity: "
            + (_fmt_num(match.get("image_similarity")) if match.get("image_compared") else "Not compared")
        )
        out.append(f"Specification similarity: {_fmt_num(match.get('specification_similarity'))}")
        qty = match.get("quantity_score")
        dims = match.get("dimensions_score")
        out.append(f"Quantity match: {_fmt_num(qty) if qty is not None else 'Not declared'}")
        out.append(f"Dimensions match: {_fmt_num(dims) if dims is not None else 'Not declared'}")
        out.append(f"Matched attributes: {', '.join(match.get('matched_attributes', [])) or 'None recorded'}")
        out.append(f"Differences: {', '.join(match.get('differences', [])) or 'None recorded'}")
        out.append(f"Exact same product: {'Yes' if match.get('exact_same_product') else 'No'}")
        out.append("")

        out.append("### Profitability")
        out.append("")
        out.append(f"eBay selling price: {_fmt_money(profit.get('ebay_selling_price'))}")
        out.append(f"AliExpress landed cost: {_fmt_money(profit.get('landed_cost'))}")
        out.append(f"eBay fee estimate: {_fmt_money(profit.get('ebay_fee'))}")
        out.append(f"Advertising allowance: {_fmt_money(profit.get('promoted_listing_cost'))}")
        out.append(f"Return allowance: {_fmt_money(profit.get('return_allowance'))}")
        out.append(f"Miscellaneous costs: {_fmt_money(profit.get('miscellaneous_cost'))}")
        out.append(f"Estimated net profit: {_fmt_money(profit.get('net_profit'))} (estimate)")
        out.append(f"Profit margin: {_fmt_pct(profit.get('profit_margin'))}")
        out.append(f"ROI: {_fmt_pct(profit.get('roi'))}")
        out.append("")

        out.append("### Risks")
        out.append("")
        out.append(f"Trademark risk: {risk.get('trademark_risk', 'Unknown')}")
        out.append(f"Safety risk: {risk.get('safety_risk', 'Unknown')}")
        out.append(f"Return risk: {risk.get('return_risk', 'Unknown')}")
        out.append(f"Shipping risk: {risk.get('shipping_risk', 'Unknown')}")
        concerns = risk.get("flags", []) + risk.get("other_concerns", [])
        out.append(f"Other concerns: {'; '.join(concerns) or 'None recorded'}")
        out.append("")

        out.append("### Decision")
        out.append("")
        out.append(p.get("decision", "Manual Review"))
        out.append("")
        out.append(f"Reason: {p.get('decision_reason', 'Not available')}")
        out.append(f"Suggested selling price: {_fmt_money(p.get('suggested_price'))}")
        out.append("")

        # Evidence block.
        evidence = p.get("evidence", {})
        if evidence:
            out.append("### Evidence")
            out.append("")
            out.append(f"Research date: {evidence.get('research_date', 'Not available')}")
            for key in (
                "ebay_screenshot",
                "aliexpress_screenshot",
                "aliexpress_choice_screenshot",
                "aliexpress_variant_screenshot",
            ):
                if evidence.get(key):
                    out.append(f"{key.replace('_', ' ').title()}: {evidence[key]}")
            out.append("")

        return out

    # ------------------------------------------------------------------
    def _render_comparison_table(self, products: List[Dict[str, Any]]) -> List[str]:
        out: List[str] = []
        out.append("## Comparison Table")
        out.append("")
        out.append(
            "| Rank | Product | eBay Sales | Active Listings | Sell-Through | "
            "eBay Price | AliExpress Cost | Net Profit | Margin | ROI | "
            "Match Score | Opportunity Score |"
        )
        out.append(
            "|------|---------|-----------|-----------------|--------------|"
            "-----------|-----------------|-----------|--------|-----|"
            "-------------|-------------------|"
        )
        for rank, p in enumerate(products, start=1):
            ebay = p.get("ebay", {})
            ali = p.get("aliexpress", {})
            match = p.get("match", {})
            profit = p.get("profit", {})
            opp = p.get("opportunity", {})
            out.append(
                "| {rank} | {name} | {sales} | {active} | {st} | {price} | "
                "{cost} | {net} | {margin} | {roi} | {ms} | {os} |".format(
                    rank=rank,
                    name=(p.get("product_name") or "")[:40],
                    sales=_fmt_num(ebay.get("recent_sold_listings")),
                    active=_fmt_num(ebay.get("active_listings")),
                    st=_fmt_pct(ebay.get("sell_through_rate")),
                    price=_fmt_money(ebay.get("price")),
                    cost=_fmt_money(ali.get("landed_cost")),
                    net=_fmt_money(profit.get("net_profit")),
                    margin=_fmt_pct(profit.get("profit_margin")),
                    roi=_fmt_pct(profit.get("roi")),
                    ms=_fmt_num(match.get("match_score")),
                    os=_fmt_num(opp.get("total")),
                )
            )
        out.append("")
        return out

    # ------------------------------------------------------------------
    def _flatten_rows(self, products: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        for rank, p in enumerate(products, start=1):
            ebay = p.get("ebay", {})
            ali = p.get("aliexpress", {})
            match = p.get("match", {})
            profit = p.get("profit", {})
            opp = p.get("opportunity", {})
            risk = p.get("risk", {})
            rows.append(
                {
                    "rank": rank,
                    "product_name": p.get("product_name"),
                    "category": p.get("category"),
                    "decision": p.get("decision"),
                    "ebay_title": ebay.get("title"),
                    "ebay_url": ebay.get("url"),
                    "ebay_price": ebay.get("price"),
                    "ebay_recent_sales": ebay.get("recent_sold_listings"),
                    "ebay_active_listings": ebay.get("active_listings"),
                    "ebay_sell_through_rate": ebay.get("sell_through_rate"),
                    "aliexpress_title": ali.get("title"),
                    "aliexpress_url": ali.get("url"),
                    "aliexpress_choice": ali.get("choice_badge"),
                    "aliexpress_variant": ali.get("selected_variant"),
                    "aliexpress_price": ali.get("variant_price"),
                    "aliexpress_landed_cost": ali.get("landed_cost"),
                    "match_score": match.get("match_score"),
                    "net_profit_estimate": profit.get("net_profit"),
                    "profit_margin": profit.get("profit_margin"),
                    "roi": profit.get("roi"),
                    "opportunity_score": opp.get("total"),
                    "trademark_risk": risk.get("trademark_risk"),
                    "safety_risk": risk.get("safety_risk"),
                    "return_risk": risk.get("return_risk"),
                    "shipping_risk": risk.get("shipping_risk"),
                    "suggested_price": p.get("suggested_price"),
                }
            )
        return rows
