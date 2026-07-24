---
name: ebay-aliexpress-product-research
description: >-
  Research profitable dropshipping/arbitrage products by comparing eBay demand
  with AliExpress supply. Finds items with high recent eBay sales, manageable
  competition, a strong sell-through rate, an exact AliExpress Choice match, a
  lower landed cost than the eBay price, positive estimated profit after fees,
  and low legal/trademark/safety/return risk. Use when the user wants product
  research, winning-product discovery, eBay vs AliExpress sourcing, or
  dropshipping opportunity analysis. Uses only free tools and public data.
license: MIT
---

# eBay ⇄ AliExpress Product Research

## Purpose

Find **profitable products** to resell on eBay by sourcing them from
AliExpress. The skill automates the full research loop with a real browser and
free libraries only, then produces an evidence-backed Markdown / CSV / JSON
report ranked by an opportunity score.

A product is a candidate only when it has **all** of:

- High recent sales on eBay
- Low or manageable competition on eBay
- A strong sell-through rate
- An **exact** matching product on AliExpress
- The AliExpress **Choice** badge (verified on the page)
- A lower AliExpress **landed cost** than the eBay selling price
- Positive estimated profit after fees and expenses
- Low legal, trademark, safety and return risk

It works for **any profitable product category**.

## When to use it

Trigger this skill when the user asks to:

- "Find profitable / winning products to sell on eBay from AliExpress"
- "Research eBay vs AliExpress product opportunities"
- "Find low-competition, high-sell-through products with Choice suppliers"
- "Do dropshipping product research" for a category or price band

## Important restriction — free tools only

This skill uses **only free tools, free libraries, browser automation and
publicly accessible information**. It must **not** require paid APIs, paid
scraping/browser services, paid proxies, paid databases or paid third-party
software. Claude Code may use the user's existing subscription, but the skill
itself adds no paid dependency.

## Required input

A YAML config file (copy `config.example.yaml` → `config.yaml`). Key sections:

- `research` — marketplace, delivery country, category, `results_required`,
  price band, `require_choice`, `require_exact_match`, `minimum_net_profit`,
  `minimum_profit_margin`, `sort_by`.
- `costs` — eBay fee %, promoted %, payment/FX %, return rate %, misc cost.
- `browser` — `headless`, `save_screenshots`, `manual_login_allowed`,
  `request_delay_seconds`, `maximum_pages_per_search`.
- `filters` — exclusion toggles for branded/counterfeit/restricted/fragile/
  medical/supplement/weapon/adult/hazardous/copyrighted products.
- `scoring` (optional) — all scoring weights and reference values are tunable.

When `minimum_profit_margin` is `0`, **all** positive-profit products are
included and ranked best-to-worst.

## Research process

1. **eBay demand research** — search each category (or the built-in category
   list for "Any profitable category"). Collect title, item id, URL, price,
   shipping, total price, number sold when visible, recent sold-listing count,
   active-listing count, estimated competitors, average/median sold price,
   seller feedback, location, delivery estimate, images and specifications.
   Prefer **recent** sold data over lifetime totals.
2. **Competition** — `Sell-Through Rate = Recent Sold ÷ Active × 100`
   (Excellent ≥80, Strong 50-79, Acceptable 30-49, Weak <30) and
   `Sales-to-Competition = Recent Sold ÷ Active`.
3. **Title normalisation** — strip promo terms (New, Hot, Best, Sale, Fast/Free
   Shipping, USA Seller, Gift, Latest, Trending…), extract core attributes
   (name, brand, model, material, colour, dimensions, capacity, quantity, pack
   size, connector, voltage, accessories, shape, use), build several AliExpress
   queries.
4. **AliExpress research** — search, require the **Choice** badge when
   configured, open the product, and **select the correct variant** (never the
   cheapest price if it is a smaller size, single unit, replacement, cable-only,
   sample, cheaper colour, or different capacity/model). Collect title, URL,
   Choice status, variant, price, shipping, tax when visible, landed cost, units
   sold, rating, reviews, store rating, delivery, stock, ship-from, specs,
   images.
5. **Exact matching** — score /100: title 20, image 30, spec 25,
   dimensions/quantity 15, model/identifier 10 (90-100 exact, 80-89 highly
   likely, 70-79 manual review, <70 reject). Verify same function, quantity,
   pack size, dimensions, capacity, material, accessories, model and variant.
   Free libs: RapidFuzz/difflib for text; imagehash/Pillow for images.
6. **Profit** — `Landed Cost = price + shipping + tax estimate + FX cost`;
   `Net Profit = eBay price − landed − fees − promoted − payment − return −
   misc`; `Margin = Net ÷ eBay price × 100`; `ROI = Net ÷ Landed × 100`. Label
   every fee as an estimate; never invent missing values.
7. **Opportunity score** /100: demand 25, sell-through 20, competition 15,
   net-profit 20, margin 10, supplier 5, exact-match 5 (85-100 excellent,
   70-84 strong, 55-69 manual review, <55 reject).
8. **Risk filtering** — reject/flag counterfeit, trademark, branded replicas,
   copyrighted characters, medical, supplements, weapons, adult, hazardous,
   high-voltage, unsafe children's, button-battery, non-compliant cosmetics,
   fragile, oversized, unclear certifications, long delivery, poor reviews,
   high-return items.
9. **Browser automation** — Playwright, persistent Chromium profile, manual
   login supported, realistic delays, screenshots, cookie/pagination/lazy-load
   handling, and **safe CAPTCHA handling** (never bypass; ask the human).
10. **Evidence** — save both URLs, research date, eBay + AliExpress + Choice +
    variant screenshots, price/sold evidence, match explanation and warnings.
11. **Output** — `data/output/product_report.{md,csv,json}` plus a ranked
    comparison table.

## Commands

Slash command (in Claude Code):

```text
/ebay-aliexpress-research
```

Terminal:

```bash
python scripts/main.py --config config.yaml           # full research
python scripts/main.py --config config.yaml --demo    # offline sample report
python scripts/main.py --config config.yaml --resume  # continue a session
python scripts/main.py --config config.yaml --fresh   # clear saved state first
```

## Output format

A Markdown report with a header block (research date, marketplace, delivery
country, analysed/accepted counts), one detailed section per product (Summary,
eBay, AliExpress, Product Match, Profitability, Risks, Decision, Evidence) and a
ranked comparison table:

```markdown
| Rank | Product | eBay Sales | Active Listings | Sell-Through | eBay Price | AliExpress Cost | Net Profit | Margin | ROI | Match Score | Opportunity Score |
```

CSV and JSON exports carry the same data for spreadsheets and tooling.

## Verification requirements

- Verify the Choice badge **directly on the AliExpress page**.
- Open and select the **correct variant**; never use a wrong/cheaper variant.
- Compare **landed cost**, not product price alone.
- Prefer **recent** sold data over lifetime totals; use sell-through for
  competition.
- Keep screenshots and both clickable marketplace links as evidence.
- Include the **research date** on every accepted product.

## Safety rules

1. Never claim products are identical based only on titles.
2. Never use an incorrect AliExpress variant price.
3. Verify the Choice badge directly.
4. Compare landed cost instead of product price alone.
5. Prefer recent sales data over lifetime sold count.
6. Use sell-through rate to evaluate competition.
7. Reject products with negative profit.
8. Include all positive-profit products when margin is set to zero.
9. Clearly label estimates.
10. Never invent data.
11. Include the research date.
12. Return fewer products when exact matches cannot be verified.
13. Include clickable links for both marketplaces.
14. Keep screenshots and evidence.
15. Stop and explain when login, CAPTCHA or unavailable data prevents
    verification. Never attempt to bypass CAPTCHA or anti-bot security.

## Error-handling rules

- Missing data → report as "Not available"; never fabricate.
- CAPTCHA / anti-bot wall → pause, screenshot, ask the human to solve it
  manually (headed mode), or skip and report the step as unverifiable
  (headless mode). Never bypass.
- Network / timeout → retry with exponential backoff and safe limits.
- Any per-product exception → log it, save progress, continue with the next.
- Progress is saved after every product; `--resume` continues without repeats.

## Example user prompts

```text
Find 10 profitable products across any category.

Requirements:
- eBay United States
- AliExpress delivery to United States
- Maximum possible eBay sales
- Low competition preferred
- AliExpress Choice only
- Exact matching product
- All positive profit margins
- Sort by opportunity score
```

```text
Find five products between $25 and $60 on eBay.

Requirements:
- At least 100 recent sales where data is available
- Low or medium competition
- AliExpress Choice only
- Minimum estimated net profit of $8
- Exact product match score of at least 90
```

To satisfy the second prompt, set in `config.yaml`:
`results_required: 5`, `minimum_ebay_price: 25`, `maximum_ebay_price: 60`,
`minimum_monthly_sales: 100`, `minimum_net_profit: 8`, `require_choice: true`,
and raise the match acceptance by keeping `require_exact_match: true` (the
report flags anything below 90 for manual review).

## What requires manual action

- **Manual login** (optional): richer eBay/AliExpress data may need you to log
  in once in the browser window; the persistent profile remembers it.
- **CAPTCHA**: solved by the human in the live window — never bypassed.
- **Manual review**: match scores 70-79 and opportunity scores 55-69 are
  surfaced for a human decision rather than auto-accepted.
