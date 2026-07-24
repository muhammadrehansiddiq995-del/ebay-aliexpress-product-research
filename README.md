# eBay ⇄ AliExpress Product Research

A reusable **Claude Code skill** (and standalone Python tool) that finds
profitable products by comparing **eBay demand** with **AliExpress supply**. It
surfaces items with high recent eBay sales, manageable competition, a strong
sell-through rate, an **exact** AliExpress **Choice** match, a lower landed cost
than the eBay price, positive estimated profit after fees, and low
legal/trademark/safety/return risk — for **any** product category.

> **Free tools only.** No paid APIs, no paid scraping/browser services, no paid
> proxies, no paid databases. Browser automation uses free, open-source
> **Playwright + Chromium**, and only publicly accessible pages are read.

---

## What it does

1. Researches eBay demand & competition (sell-through rate, sales-to-competition).
2. Normalises titles and builds AliExpress search queries.
3. Finds **Choice** products on AliExpress and selects the **correct variant**.
4. Scores an **exact match** (title + image + specs + dimensions + model).
5. Computes an itemised, clearly-labelled **profit estimate** (landed cost,
   fees, margin, ROI).
6. Applies **risk filtering** (trademark, safety, return, shipping).
7. Ranks everything by an **opportunity score** and writes Markdown, CSV & JSON
   reports plus screenshots as evidence.

---

## Installation (Windows PowerShell)

### Option A — one-command installer (recommended)

From the project folder, run:

```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

`install.ps1` does everything for you: finds Python 3.11+, creates the `.venv`,
installs the free dependencies, installs Chromium for Playwright, creates
`config.yaml`, registers the folder as a Claude Code skill (so
`/ebay-aliexpress-research` works), and runs the offline demo to confirm it all
works. Useful switches:

```powershell
.\install.ps1 -RegisterSkill:$false   # don't register as a Claude Code skill
.\install.ps1 -SkipBrowser            # skip Chromium download (use existing browser)
.\install.ps1 -SkipDemo               # skip the final demo run
```

### Option B — manual steps

```powershell
# 1. Clone / open the skill folder, then create a virtual environment
python -m venv .venv
.venv\Scripts\Activate.ps1

# 2. Install Python dependencies (all free)
pip install -r requirements.txt

# 3. Install the Chromium browser used by Playwright (free)
playwright install chromium

# 4. Create your config from the example
copy config.example.yaml config.yaml

# 5. Run
python scripts/main.py --config config.yaml
```

> macOS / Linux users: replace `.venv\Scripts\Activate.ps1` with
> `source .venv/bin/activate` and `copy` with `cp`.

### Python setup

- Requires **Python 3.11 or newer** (`python --version` to check).
- If `python` maps to Python 2, use `py -3.11` (Windows) or `python3`.

### Playwright installation

`playwright install chromium` downloads a self-contained Chromium build. You do
**not** need Chrome installed separately, though the skill can also use Chromium
you already have. No other browser drivers are required.

---

## Browser-profile setup & manual login

The skill launches a **persistent** Chromium profile stored at
`data/browser_profile/` (configurable via `browser.profile_dir`). This means:

- You log in **once**; the session is remembered for future runs.
- Cookies and consent choices persist, reducing repeated popups.

### How to log in manually

1. Keep `browser.headless: false` in `config.yaml` (default) so you can see the
   window.
2. When the run starts it pauses and prints an optional login prompt. Log in to
   eBay and/or AliExpress in the opened window if you want richer data.
3. Press **ENTER** in the terminal to continue. Your login is saved in the
   persistent profile for next time.

Logging in is **optional** — the skill works without it, but some data (e.g.
localized shipping/delivery, certain sold counts) may be richer when logged in.

---

## How to edit configuration

Open `config.yaml` and adjust:

- **`research`** — marketplace, delivery country, category (or `Any profitable
  category`), `results_required`, price band, `require_choice`,
  `require_exact_match`, `minimum_net_profit`, `minimum_profit_margin`.
- **`costs`** — your real eBay fee %, promoted %, payment/FX %, return rate %,
  and misc cost so profit estimates match your account.
- **`browser`** — `headless`, `request_delay_seconds` (be polite), and
  `maximum_pages_per_search`.
- **`filters`** — turn category exclusions on/off.
- **`scoring`** (optional) — every weight and reference value is tunable.

Set `minimum_profit_margin: 0` to include **all** positive-profit products,
ranked best-to-worst.

---

## How to run the skill

```powershell
# Full research run
python scripts/main.py --config config.yaml

# Offline sample report (clearly-labelled demo data, no browsing)
python scripts/main.py --config config.yaml --demo

# Resume a previous (interrupted) session — no duplicate work
python scripts/main.py --config config.yaml --resume

# Clear saved session state and start fresh
python scripts/main.py --config config.yaml --fresh
```

In Claude Code you can also invoke the slash command:

```text
/ebay-aliexpress-research
```

---

## How to review screenshots

Every accepted product saves evidence to `data/screenshots/`:

- `ebay_active_<slug>.png` — eBay active listings
- `ebay_sold_<slug>.png` — eBay sold/completed listings
- `ali_product_<slug>.png` — AliExpress product page
- `ali_choice_<slug>.png` — AliExpress **Choice** badge
- `ali_variant_<slug>.png` — the **selected variant**

Open the folder and cross-check each figure in the report against its
screenshot. Screenshots are named after the product/URL slug so they are easy to
pair with the report rows.

---

## How to understand estimated values

- **Every fee, tax, margin and profit figure is an estimate.** They are derived
  from the percentages you set in `costs:` and are labelled as estimates in the
  report. Verify against your actual eBay and AliExpress account before buying.
- **Landed cost** = AliExpress price + shipping + tax estimate + FX conversion.
  Import tax is `0%` by default — set `import_tax_percent` if it applies to you.
- **Recent sales / sell-through** reflect only what is publicly visible on the
  research date and can undercount real volume.
- **Opportunity & match scores** are heuristics for ranking, not guarantees.
  Anything scored "Manual Review" needs a human decision.

---

## Limitations of eBay and AliExpress public data

- eBay/AliExpress change their HTML frequently; selectors may occasionally miss
  a field. Missing data is reported as **"Not available"**, never invented.
- Exact sold counts, competitor counts and taxes are not always exposed
  publicly; the skill uses recent sold-listing counts and clearly-labelled
  estimates.
- **CAPTCHA / anti-bot** walls can appear. The skill **never** bypasses them —
  it pauses and asks you to solve them (headed mode) or skips and reports the
  step as unverifiable (headless mode).
- Image matching needs a fetchable image from both sides; when unavailable the
  image weight is redistributed and the report says "Not compared".

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| `Playwright is not installed` | `pip install playwright` then `playwright install chromium` |
| `Executable doesn't exist at …` (browser version mismatch) | Re-run `playwright install chromium`, or set `browser.executable_path` in `config.yaml` (or the `CHROMIUM_EXECUTABLE_PATH` env var) to an existing Chrome/Chromium binary |
| Browser doesn't open | Ensure `browser.headless: false`; check the venv is active |
| "ANTI-BOT / CAPTCHA CHALLENGE DETECTED" | Solve it in the window, press ENTER. Increase `request_delay_seconds`, lower `maximum_pages_per_search`, and avoid frequent runs |
| No products accepted | Widen the price band, set `minimum_profit_margin: 0`, or lower `minimum_net_profit`; check `data/output/research.log` and screenshots |
| Image similarity "Not compared" | `pip install Pillow ImageHash` (already in requirements); some images may still be un-fetchable |
| Fuzzy matching seems weak | `pip install rapidfuzz` (falls back to stdlib `difflib` otherwise) |
| Run stopped midway | Re-run with `--resume`; progress is saved after every product |
| Want to reset everything | `--fresh`, or delete `data/output/session_state.json` |

---

## Project structure

```text
ebay-aliexpress-product-research/
├── SKILL.md                 # Claude Code skill definition
├── README.md                # this file
├── requirements.txt         # free dependencies only
├── config.example.yaml      # copy to config.yaml
├── .gitignore
├── scripts/
│   ├── main.py              # CLI orchestrator (resumable)
│   ├── ebay_research.py     # eBay demand & competition
│   ├── aliexpress_research.py # AliExpress Choice + variant sourcing
│   ├── product_matcher.py   # title/image/spec exact matching
│   ├── profit_calculator.py # landed cost, net profit, margin, ROI
│   ├── opportunity_scorer.py# weighted opportunity score
│   ├── risk_filter.py       # legal/safety/return risk filtering
│   ├── browser_manager.py   # Playwright persistent browser + CAPTCHA safety
│   ├── report_generator.py  # Markdown/CSV/JSON reports
│   ├── demo_data.py         # labelled demo data for --demo
│   └── utils.py             # config, logging, parsing, session state
├── templates/
│   └── report_template.md
├── data/
│   ├── input/               # optional input files
│   ├── output/              # reports + session state + log
│   └── screenshots/         # evidence screenshots
└── examples/
    └── example_request.yaml
```

---

## Legal & responsible use

This tool reads only publicly accessible pages, adds polite delays, respects
page limits, and never bypasses CAPTCHA or anti-bot protections. You are
responsible for complying with eBay's and AliExpress's Terms of Service and your
local laws. All profit figures are estimates — do your own due diligence before
purchasing inventory.
