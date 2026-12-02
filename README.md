# Federal IT Competitor Map — CAPS edition

A local web app for Consultadd Public Services (CAPS): every federal IT-services
contract of $1M+ since FY2010 (USAspending.gov / FPDS), who holds them, where the
money goes, which firms entered from zero two years ago and how, and whom to call
at each agency. Nothing to install beyond Python 3.8+.

## Run it

```bash
git clone <this repo> && cd federal-it-map
# get the data (choose one):
#   a) download data.json.gz from the shared Drive link into data/   (2 minutes)
#   b) python3 pull.py        # pulls fresh from USAspending: 15–30 min, mostly waiting on their servers
python3 server.py             # opens http://localhost:8765
```

On a Mac you can also double-click `run.command`.

## Tabs

| Tab | What it shows |
|---|---|
| **Competitors** | Register of every company with award positions, single-award value, departments; click a company for its timeline, expiry chart, department × service-area heat map and money committed. "Who wins most often" chart. |
| **Service areas** | Contracts by service area, where the money went, department × service-area cross-table (switch between count / ceiling value / money committed), contracts awarded-by-year ↔ ending-by-year chart, full contract register with CSV export, recompete watch. |
| **Small business** | Set-aside and small-firm-won contracts as cards, filterable by 8(a) / SDVOSB / HUBZone / WOSB. |
| **CAPS competitor map & Strategy** | Small firms whose first $1M+ win fell in a chosen window with nothing before it (GSA Schedule/GWAC awards count as on-ramps, not entry). Top 30 carry a researched journey report (background, website, certifications, previous work, situation at entry, execution, what differs from CAPS, takeaway, sources). Strategy charts: entry route, entry likelihood by department (entries ÷ all awards), entry contract type, service area, department × service-area of entry contracts. |
| **Federal in action** | Contact database: OSDBU / small-business offices, contracting offices, CIO/program offices and SBIR offices per agency, with published emails/phones, engagement mechanisms, relevant vehicles and on-ramp status, priority for CAPS, and source URLs. |

Every table sorts by column and has a filter row (numeric filters accept `>=50M`, `<1B`, `10M-100M`).

## Files

| File | Purpose |
|---|---|
| `pull.py` | Two USAspending download requests (contracts/orders with the $1M floor; ordering vehicles without), waits, downloads, builds `data/data.json`: classification, grouping of multi-award holders by solicitation / PIID series, company-name merging, vehicle money from orders. |
| `server.py` | Tiny local web server: serves `index.html`, `/api/data` (from `data/data.json` or `data/data.json.gz`) and the JSON files in `data/`. |
| `index.html` | The whole UI, single file, D3 from CDN. |
| `data/caps_research.json` | Researched journey reports for the cohort companies. |
| `data/contacts.json` | Agency contact database. |
| `CAPS_competitor_journeys.md` | The journey report as a document. |

`data/*.csv`, `data/data.json` and the zips are git-ignored (300+ MB). `data/data.json.gz` is shared separately.

## Options

```bash
python3 pull.py --min 10000000     # $10M floor instead of $1M
python3 pull.py --min 0            # no floor (~730k rows; slow, very large)
python3 pull.py --build-only       # re-run classification on CSVs already in data/
python3 server.py --port 9000 --no-open
```

## Method notes and limits

* Value means ceiling; "money committed" means obligations as reported by USAspending. Vehicle money is the sum of $1M+ orders under it (a lower bound).
* Service area, renewable/one-time, competition labels and summaries are rule-based (PSC code + description keywords).
* USAspending leaves the set-aside field blank on many vehicle records, so some set-aside vehicles (e.g. VA T4NG2 = SDVOSB, DLA JETS 2.0 = small business) show as "Unrestricted".
* Company research and contacts come from public web sources with URLs; names change often — the `verified` date is on each contact record.
