"""Clearly-labelled DEMO data used by ``main.py --demo``.

These records are **illustrative only**. The URLs point to search pages (never
fake item links), prices and counts are invented for demonstration, and every
consumer of this module marks the output as demo/sample data. This lets a user
see the report format without any network access or real research, satisfying
skill rule #10 ("never invent data" in *real* reports) while still providing a
working example.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Dict, List


def _demo_record(
    *,
    name: str,
    category: str,
    ebay_title: str,
    ebay_url: str,
    ebay_price: float,
    shipping: float,
    recent_sales: int,
    active_listings: int,
    avg_sold: float,
    ali_title: str,
    ali_url: str,
    variant: str,
    ali_price: float,
    ali_shipping: float,
    units_sold: int,
    rating: float,
    reviews: int,
    match_score: float,
    net_profit: float,
    margin: float,
    roi: float,
    opp_total: float,
) -> Dict[str, Any]:
    """Assemble one demo product record in the report's expected shape."""
    landed = round(ali_price + ali_shipping + ali_price * 0.02, 2)
    sell_through = round(recent_sales / active_listings * 100, 1) if active_listings else None
    return {
        "product_name": name,
        "category": category,
        "accepted": True,
        "decision": "Recommended",
        "decision_reason": "DEMO: meets profit, match and risk criteria (sample).",
        "suggested_price": round(ebay_price * 1.05, 2),
        "ebay": {
            "title": ebay_title,
            "url": ebay_url,
            "price": ebay_price,
            "shipping_cost": shipping,
            "total_price": round(ebay_price + shipping, 2),
            "number_sold": recent_sales,
            "recent_sold_listings": recent_sales,
            "active_listings": active_listings,
            "estimated_competitors": active_listings,
            "sell_through_rate": sell_through,
            "sell_through_class": (
                "Excellent" if (sell_through or 0) >= 80
                else "Strong" if (sell_through or 0) >= 50
                else "Acceptable"
            ),
            "average_sold_price": avg_sold,
            "seller_feedback": 5000,
            "delivery_estimate": "3-5 business days",
        },
        "aliexpress": {
            "title": ali_title,
            "url": ali_url,
            "choice_badge": True,
            "selected_variant": variant,
            "variant_price": ali_price,
            "shipping_cost": ali_shipping,
            "landed_cost": landed,
            "units_sold": units_sold,
            "rating": rating,
            "review_count": reviews,
            "store_rating": "97.5% positive",
            "delivery_estimate": "10-15 days",
        },
        "match": {
            "match_score": match_score,
            "classification": "Exact match" if match_score >= 90 else "Highly likely match",
            "title_similarity": round(match_score - 5, 1),
            "image_similarity": round(match_score - 2, 1),
            "image_compared": True,
            "specification_similarity": round(match_score - 8, 1),
            "dimensions_quantity_score": 100.0,
            "quantity_score": 100.0,
            "dimensions_score": 100.0,
            "matched_attributes": ["quantity=1", "material", "capacity"],
            "differences": [],
            "exact_same_product": match_score >= 90,
        },
        "profit": {
            "ebay_selling_price": ebay_price,
            "landed_cost": landed,
            "ebay_fee": round(ebay_price * 0.15, 2),
            "promoted_listing_cost": round(ebay_price * 0.03, 2),
            "payment_conversion_cost": round(ebay_price * 0.02, 2),
            "return_allowance": round(ebay_price * 0.05, 2),
            "miscellaneous_cost": 1.0,
            "net_profit": net_profit,
            "profit_margin": margin,
            "roi": roi,
            "is_profitable": True,
            "estimated": True,
        },
        "risk": {
            "rejected": False,
            "reasons": [],
            "flags": [],
            "trademark_risk": "Low",
            "safety_risk": "Low",
            "return_risk": "Low",
            "shipping_risk": "Medium",
            "other_concerns": ["DEMO record – illustrative only"],
        },
        "opportunity": {
            "total": opp_total,
            "classification": (
                "Excellent opportunity" if opp_total >= 85
                else "Strong opportunity" if opp_total >= 70
                else "Manual review"
            ),
        },
        "evidence": {
            "research_date": date.today().isoformat(),
            "ebay_url": ebay_url,
            "aliexpress_url": ali_url,
            "ebay_screenshot": "data/screenshots/demo_ebay.png (not generated in demo)",
            "aliexpress_screenshot": "data/screenshots/demo_ali.png (not generated in demo)",
            "aliexpress_choice_screenshot": "data/screenshots/demo_choice.png (not generated in demo)",
            "aliexpress_variant_screenshot": "data/screenshots/demo_variant.png (not generated in demo)",
        },
    }


def build_demo_products() -> List[Dict[str, Any]]:
    """Return a small ranked list of clearly-labelled demo products."""
    return [
        _demo_record(
            name="stainless steel collapsible pet travel bowl",
            category="Pet Supplies",
            ebay_title="Collapsible Stainless Steel Pet Travel Bowl Dog Cat Water Feeder",
            ebay_url="https://www.ebay.com/sch/i.html?_nkw=collapsible+pet+travel+bowl",
            ebay_price=24.99,
            shipping=0.0,
            recent_sales=180,
            active_listings=210,
            avg_sold=23.5,
            ali_title="Collapsible Stainless Steel Portable Pet Travel Bowl Foldable",
            ali_url="https://www.aliexpress.com/wholesale?SearchText=collapsible+pet+travel+bowl",
            variant="Silver / Large 500ml",
            ali_price=5.20,
            ali_shipping=0.0,
            units_sold=3000,
            rating=4.8,
            reviews=920,
            match_score=93.0,
            net_profit=11.68,
            margin=46.7,
            roi=220.4,
            opp_total=88.5,
        ),
        _demo_record(
            name="magnetic phone mount car dashboard holder",
            category="Mobile Accessories",
            ebay_title="Magnetic Car Phone Mount Dashboard Holder 360 Rotation Universal",
            ebay_url="https://www.ebay.com/sch/i.html?_nkw=magnetic+car+phone+mount",
            ebay_price=18.95,
            shipping=0.0,
            recent_sales=140,
            active_listings=320,
            avg_sold=18.0,
            ali_title="Universal Magnetic Car Phone Holder Dashboard Mount 360 Degree",
            ali_url="https://www.aliexpress.com/wholesale?SearchText=magnetic+car+phone+mount",
            variant="Black / Dashboard mount",
            ali_price=3.10,
            ali_shipping=0.0,
            units_sold=8000,
            rating=4.7,
            reviews=2100,
            match_score=90.0,
            net_profit=7.62,
            margin=40.2,
            roi=240.0,
            opp_total=81.0,
        ),
        _demo_record(
            name="silicone stretch lids reusable food covers set",
            category="Kitchen Accessories",
            ebay_title="Silicone Stretch Lids Set of 6 Reusable Food Bowl Covers BPA Free",
            ebay_url="https://www.ebay.com/sch/i.html?_nkw=silicone+stretch+lids+set+of+6",
            ebay_price=21.50,
            shipping=0.0,
            recent_sales=95,
            active_listings=150,
            avg_sold=20.75,
            ali_title="6PCS Silicone Stretch Lids Reusable Food Wrap Bowl Covers BPA Free",
            ali_url="https://www.aliexpress.com/wholesale?SearchText=silicone+stretch+lids+6pcs",
            variant="6 pcs set / transparent",
            ali_price=4.40,
            ali_shipping=0.0,
            units_sold=5000,
            rating=4.9,
            reviews=1400,
            match_score=95.0,
            net_profit=9.05,
            margin=42.1,
            roi=200.2,
            opp_total=84.0,
        ),
    ]
