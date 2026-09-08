"""Command-line entry point for the eBay ⇄ AliExpress product-research skill.

Pipeline per candidate market:

1.  eBay research   → demand, competition, sell-through, representative listing.
2.  Title normalise → generate AliExpress search queries.
3.  AliExpress      → find Choice products, select correct variant, landed cost.
4.  Match           → title + image + spec score (reject < 70 / manual 70-79).
5.  Profit          → itemised, clearly-labelled net-profit estimate.
6.  Risk            → legal / trademark / safety / return filtering.
7.  Opportunity     → weighted 0-100 score, used for ranking.

Progress is saved after **every** product (resumable), duplicates are skipped,
and results are exported to Markdown, CSV and JSON.

Usage::

    python scripts/main.py --config config.yaml
    python scripts/main.py --config config.yaml --demo      # offline sample
    python scripts/main.py --config config.yaml --resume    # continue session
"""

from __future__ import annotations

import argparse
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

# Allow running both as "python scripts/main.py" and "python -m main".
sys.path.insert(0, str(Path(__file__).resolve().parent))

from aliexpress_research import AliExpressResearcher  # noqa: E402
from browser_manager import BrowserManager  # noqa: E402
from ebay_research import EbayResearcher, EbayListing  # noqa: E402
from opportunity_scorer import OpportunityScorer  # noqa: E402
from product_matcher import ProductMatcher, extract_quantity  # noqa: E402
from profit_calculator import ProfitCalculator  # noqa: E402
from report_generator import ReportGenerator  # noqa: E402
from risk_filter import RiskFilter  # noqa: E402
from utils import (  # noqa: E402
    SessionState,
    get_logger,
    load_config,
    normalize_title,
    setup_logging,
)

logger = get_logger("main")


# ---------------------------------------------------------------------------
# Query generation
# ---------------------------------------------------------------------------


def build_category_queries(config: Dict[str, Any]) -> List[str]:
    """Return the list of eBay search seeds to iterate over.

    When the user asks for "Any profitable category" the built-in category list
    is used; otherwise the single requested category drives the search.
    """
    research = config.get("research", {})
    category = str(research.get("category", "")).strip().lower()
    if not category or category in {"any", "any profitable category", "all"}:
        return list(config.get("categories", []))
    return [research.get("category")]


def normalized_queries(title: str) -> List[str]:
    """Produce several AliExpress search queries from an eBay title."""
    normalized = normalize_title(title)
    tokens = normalized.split()
    queries = [normalized]
    if len(tokens) > 6:
        queries.append(" ".join(tokens[:6]))
    if len(tokens) > 3:
        queries.append(" ".join(tokens[:3]))
    # Deduplicate while preserving order.
    seen: set[str] = set()
    unique: List[str] = []
    for q in queries:
        q = q.strip()
        if q and q not in seen:
            seen.add(q)
            unique.append(q)
    return unique


# ---------------------------------------------------------------------------
# Orchestrator
# ---------------------------------------------------------------------------


class ResearchOrchestrator:
    """Coordinates every stage of the research pipeline."""

    def __init__(self, config: Dict[str, Any]) -> None:
        self.config = config
        self.research_cfg = config.get("research", {})
        self.results_required = int(self.research_cfg.get("results_required", 10))
        self.min_net_profit = float(self.research_cfg.get("minimum_net_profit", 0) or 0)
        self.min_margin = float(self.research_cfg.get("minimum_profit_margin", 0) or 0)
        self.require_exact = bool(self.research_cfg.get("require_exact_match", True))
        self.min_sales = int(self.research_cfg.get("minimum_monthly_sales", 0) or 0)
        self.min_sell_through = float(
            self.research_cfg.get("minimum_sell_through_rate", 0) or 0
        )

        state_file = config.get("output", {}).get(
            "session_state_file", "data/output/session_state.json"
        )
        self.state = SessionState.load_or_create(state_file)
        if not self.state.started_at:
            self.state.started_at = datetime.utcnow().isoformat()

        self.matcher = ProductMatcher(config)
        self.profit_calc = ProfitCalculator(config)
        self.scorer = OpportunityScorer(config)
        self.risk_filter = RiskFilter(config)
        self.reporter = ReportGenerator(config)

    # ------------------------------------------------------------------
    def run(self) -> List[Dict[str, Any]]:
        """Execute the full pipeline and write reports; return accepted list."""
        queries = build_category_queries(self.config)
        logger.info("Categories/queries to search: %s", queries)

        with BrowserManager(self.config) as browser:
            browser.pause_for_login("eBay / AliExpress")
            ebay = EbayResearcher(browser, self.config)
            ali = AliExpressResearcher(browser, self.config)

            for category in queries:
                if len(self.state.accepted_products) >= self.results_required:
                    logger.info("Reached required result count; stopping.")
                    break
                self._process_category(category, ebay, ali, browser)

        return self._finalize()

    # ------------------------------------------------------------------
    def _process_category(
        self,
        category: str,
        ebay: EbayResearcher,
        ali: AliExpressResearcher,
        browser: BrowserManager,
    ) -> None:
        """Research one category seed and evaluate its candidate products."""
        try:
            snapshot = ebay.research_query(category, category=category)
        except Exception as exc:  # keep the pipeline alive
            logger.exception("eBay research failed for '%s': %s", category, exc)
            return

        # Evaluate several representative listings from this market.
        candidates = [l for l in snapshot.sample_listings if l.price is not None]
        candidates.sort(key=lambda l: (0 if l.number_sold else 1))
        for listing in candidates[:5]:
            if len(self.state.accepted_products) >= self.results_required:
                return
            if not listing.item_id or self.state.is_processed(listing.item_id):
                continue
            self.state.mark_processed(listing.item_id)
            self.state.products_analysed += 1
            try:
                record = self._evaluate_listing(listing, snapshot, ali)
            except Exception as exc:
                logger.exception("Evaluation error for %s: %s", listing.title, exc)
                continue
            if record is None:
                continue
            if record.get("accepted"):
                self.state.add_accepted(record)
                logger.info(
                    "ACCEPTED: %s (opp %.1f)",
                    record.get("product_name"),
                    record.get("opportunity", {}).get("total", 0),
                )
            else:
                self.state.add_rejected(record)

    # ------------------------------------------------------------------
    def _evaluate_listing(
        self,
        listing: EbayListing,
        snapshot: Any,
        ali: AliExpressResearcher,
    ) -> Optional[Dict[str, Any]]:
        """Run one eBay listing through the full evaluation pipeline."""
        # Early demand gate: reject the whole market if recent sales are known
        # and fall below the configured minimum.
        recent = snapshot.recent_sold_listings
        if self.min_sales and recent is not None and recent < self.min_sales:
            logger.info(
                "Rejecting '%s': recent sales %s below minimum %s",
                listing.title[:50], recent, self.min_sales,
            )
            return self._build_record(
                listing, snapshot, None, None, None, None, None,
                accepted=False,
                reason=(
                    f"Recent sales ({recent}) below minimum ({self.min_sales})."
                ),
            )

        # Sell-through gate: skip markets below the configured sell-through rate
        # when it can be measured (needs both active and recent-sold counts).
        st = snapshot.sell_through_rate
        if self.min_sell_through and st is not None and st < self.min_sell_through:
            logger.info(
                "Rejecting '%s': sell-through %.1f%% below minimum %.1f%%",
                listing.title[:50], st, self.min_sell_through,
            )
            return self._build_record(
                listing, snapshot, None, None, None, None, None,
                accepted=False,
                reason=(
                    f"Sell-through {st:.1f}% below minimum "
                    f"{self.min_sell_through:.1f}%."
                ),
            )

        ebay_quantity = extract_quantity(listing.title)
        target_qty = ebay_quantity or 1

        # --- Find & match an AliExpress product -----------------------------
        best_ali = None
        best_match = None
        for query in normalized_queries(listing.title):
            candidates = ali.search_candidates(query, max_results=5)
            for cand in candidates:
                if ali.require_choice and not cand.get("choice"):
                    continue
                product = ali.open_product(
                    cand["url"],
                    target_quantity=target_qty,
                    reference_title=listing.title,
                )
                if product is None:
                    continue
                match = self.matcher.match(
                    ebay_title=listing.title,
                    ebay_specs=listing.specifications,
                    ebay_image=listing.image_url,
                    ali_title=product.title,
                    ali_specs=product.specifications,
                    ali_image=product.image_url,
                    ebay_quantity=ebay_quantity,
                )
                if best_match is None or match.match_score > best_match.match_score:
                    best_ali, best_match = product, match
                if match.match_score >= 90:
                    break
            if best_match and best_match.match_score >= 90:
                break

        if best_ali is None or best_match is None:
            logger.info("No AliExpress match for '%s'", listing.title[:60])
            return self._build_record(
                listing, snapshot, None, None, None, None, None,
                accepted=False, reason="No AliExpress Choice product matched.",
            )

        # Reject sub-threshold matches when exact match is required.
        if self.require_exact and best_match.match_score < 80:
            return self._build_record(
                listing, snapshot, best_ali, best_match, None, None, None,
                accepted=False,
                reason=f"Match score {best_match.match_score} below acceptance.",
            )

        # --- Profit ----------------------------------------------------------
        profit = self.profit_calc.calculate(listing.price, best_ali.landed_cost)

        # --- Risk ------------------------------------------------------------
        risk = self.risk_filter.assess(
            title=f"{listing.title} {best_ali.title}",
            specifications={**listing.specifications, **best_ali.specifications},
            delivery_estimate=best_ali.delivery_estimate,
            rating=best_ali.rating,
        )

        # --- Opportunity -----------------------------------------------------
        supplier = self.scorer.supplier_signal(
            best_ali.rating, best_ali.units_sold, best_ali.review_count
        )
        opportunity = self.scorer.score(
            recent_sales=snapshot.recent_sold_listings,
            sell_through_rate=snapshot.sell_through_rate,
            active_listings=snapshot.active_listings,
            net_profit=profit.net_profit,
            profit_margin=profit.profit_margin,
            supplier_signal=supplier,
            match_score=best_match.match_score,
        )

        accepted, reason = self._decide(profit, risk, best_match, opportunity)
        return self._build_record(
            listing, snapshot, best_ali, best_match, profit, risk, opportunity,
            accepted=accepted, reason=reason,
        )

    # ------------------------------------------------------------------
    def _decide(
        self,
        profit: Any,
        risk: Any,
        match: Any,
        opportunity: Any,
    ) -> tuple[bool, str]:
        """Apply acceptance rules and return ``(accepted, reason)``."""
        if risk.rejected:
            return False, "Rejected by risk filter: " + "; ".join(risk.reasons)
        if profit.net_profit is None:
            return False, "Profit could not be estimated (missing price data)."
        if profit.net_profit <= 0:
            return False, "Negative or zero estimated net profit."
        if self.min_net_profit and profit.net_profit < self.min_net_profit:
            return False, (
                f"Net profit ${profit.net_profit} below minimum "
                f"${self.min_net_profit}."
            )
        # Margin rule: when min_margin == 0, accept all positive-profit items.
        if self.min_margin and (profit.profit_margin or 0) < self.min_margin:
            return False, (
                f"Margin {profit.profit_margin}% below minimum {self.min_margin}%."
            )
        if self.require_exact and match.match_score < 80:
            return False, f"Match score {match.match_score} below acceptance."
        if opportunity.total < 55:
            return False, f"Opportunity score {opportunity.total} below 55."
        return True, "Meets profit, match and risk criteria."

    # ------------------------------------------------------------------
    def _build_record(
        self,
        listing: EbayListing,
        snapshot: Any,
        ali: Any,
        match: Any,
        profit: Any,
        risk: Any,
        opportunity: Any,
        accepted: bool,
        reason: str,
    ) -> Dict[str, Any]:
        """Assemble a full serialisable product record."""
        decision = "Recommended" if accepted else "Rejected"
        if not accepted and match and 70 <= getattr(match, "match_score", 0) < 80:
            decision = "Manual Review"

        suggested = None
        if ali is not None:
            suggested = self.profit_calc.suggested_selling_price(ali.landed_cost)

        ebay_block = {
            "title": listing.title,
            "url": listing.url,
            "item_id": listing.item_id,
            "price": listing.price,
            "shipping_cost": listing.shipping_cost,
            "total_price": listing.total_price,
            "number_sold": listing.number_sold,
            "recent_sold_listings": snapshot.recent_sold_listings,
            "active_listings": snapshot.active_listings,
            "estimated_competitors": snapshot.estimated_competitors,
            "sell_through_rate": snapshot.sell_through_rate,
            "sell_through_class": snapshot.sell_through_class,
            "average_sold_price": snapshot.average_sold_price,
            "seller_feedback": listing.seller_feedback,
            "delivery_estimate": listing.delivery_estimate,
        }

        record: Dict[str, Any] = {
            "product_name": normalize_title(listing.title)[:80] or listing.title,
            "category": snapshot.category,
            "accepted": accepted,
            "decision": decision,
            "decision_reason": reason,
            "suggested_price": suggested,
            "ebay": ebay_block,
            "aliexpress": ali.to_dict() if ali else {},
            "match": match.to_dict() if match else {},
            "profit": profit.to_dict() if profit else {},
            "risk": risk.to_dict() if risk else {},
            "opportunity": opportunity.to_dict() if opportunity else {},
            "evidence": {
                "research_date": date.today().isoformat(),
                "ebay_url": listing.url,
                "aliexpress_url": ali.url if ali else None,
                "ebay_screenshot": snapshot.screenshot_active,
                "ebay_sold_screenshot": snapshot.screenshot_sold,
                "aliexpress_screenshot": ali.screenshot_product if ali else None,
                "aliexpress_choice_screenshot": ali.screenshot_choice if ali else None,
                "aliexpress_variant_screenshot": ali.screenshot_variant if ali else None,
            },
        }
        return record

    # ------------------------------------------------------------------
    def _finalize(self) -> List[Dict[str, Any]]:
        """Rank accepted products, write reports and return the ranked list."""
        accepted = list(self.state.accepted_products)
        accepted.sort(
            key=lambda r: r.get("opportunity", {}).get("total", 0), reverse=True
        )
        accepted = accepted[: self.results_required]

        meta = {
            "research_date": date.today().isoformat(),
            "ebay_marketplace": self.research_cfg.get("ebay_marketplace"),
            "aliexpress_delivery_country": self.research_cfg.get(
                "aliexpress_delivery_country"
            ),
            "products_analysed": self.state.products_analysed,
            "products_accepted": len(accepted),
        }
        paths = self.reporter.generate(accepted, meta)
        logger.info("Report files: %s", paths)
        self.state.save()
        return accepted


# ---------------------------------------------------------------------------
# Demo mode (offline, clearly-labelled sample data)
# ---------------------------------------------------------------------------


def run_demo(config: Dict[str, Any]) -> None:
    """Generate a sample report from clearly-labelled demo data (no network)."""
    from demo_data import build_demo_products  # local import; optional module

    reporter = ReportGenerator(config)
    products = build_demo_products()
    meta = {
        "research_date": date.today().isoformat(),
        "ebay_marketplace": config.get("research", {}).get("ebay_marketplace"),
        "aliexpress_delivery_country": config.get("research", {}).get(
            "aliexpress_delivery_country"
        ),
        "products_analysed": len(products),
        "products_accepted": len(products),
        "demo": True,
    }
    paths = reporter.generate(products, meta)
    logger.info("DEMO reports written: %s", paths)
    print("\nDemo report generated (clearly labelled sample data):")
    for name, path in paths.items():
        print(f"  {name}: {path}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        description="Research profitable products by comparing eBay & AliExpress.",
    )
    parser.add_argument(
        "--config", required=True, help="Path to the YAML configuration file."
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Generate a sample report from labelled demo data (no browsing).",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Resume a previous session instead of starting fresh.",
    )
    parser.add_argument(
        "--fresh",
        action="store_true",
        help="Clear any saved session state before running.",
    )
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    """Program entry point. Returns a process exit code."""
    args = parse_args(argv)
    try:
        config = load_config(args.config)
    except (FileNotFoundError, ValueError) as exc:
        print(f"Config error: {exc}", file=sys.stderr)
        return 2

    log_cfg = config.get("logging", {})
    setup_logging(log_cfg.get("level", "INFO"), log_cfg.get("log_file"))
    logger.info("Starting eBay/AliExpress product research.")

    if args.demo:
        run_demo(config)
        return 0

    orchestrator = ResearchOrchestrator(config)
    if args.resume:
        logger.info(
            "Resuming previous session: %d already accepted, %d processed.",
            len(orchestrator.state.accepted_products),
            len(orchestrator.state.processed_ebay_ids),
        )
    else:
        # Default is a fresh run; --resume is required to continue prior state.
        if orchestrator.state.processed_ebay_ids or orchestrator.state.accepted_products:
            logger.info("Clearing prior session state (pass --resume to continue it).")
        orchestrator.state.reset()
        orchestrator.state.started_at = datetime.utcnow().isoformat()
    if args.fresh:
        orchestrator.state.reset()
        logger.info("Session state cleared (--fresh).")

    try:
        accepted = orchestrator.run()
    except KeyboardInterrupt:
        logger.warning("Interrupted by user. Progress has been saved; use --resume.")
        return 130
    except RuntimeError as exc:
        logger.error("%s", exc)
        return 1

    print(f"\nDone. Accepted {len(accepted)} product(s).")
    print("Reports: data/output/product_report.{md,csv,json}")
    if not accepted:
        print(
            "\nNo products were accepted. Common causes: CAPTCHA blocked data, "
            "no verifiable Choice matches, or all candidates unprofitable. "
            "Review data/output/research.log and the screenshots folder."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
