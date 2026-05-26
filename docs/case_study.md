# DarDoc Operations Analytics — Case Study

**Engagement type:** Internal analytics build-out for UAE healthtech home-care marketplace
**Period covered:** 12 months synthetic data (May 2025 — Apr 2026)
**Author:** Shubham Damai
**Contact:** damaishubham14@gmail.com · [github.com/SUWAANsilveroak/dardoc-brief](https://github.com/SUWAANsilveroak/dardoc-brief)
**Date:** May 2026

---

## 1. Executive Summary

DarDoc is a UAE-based home healthcare marketplace matching qualified nurses to bookings across Dubai, Abu Dhabi, and Sharjah. This engagement built the operations analytics stack from the ground up — synthetic data generation, ETL, allocation analysis, forecasting, churn modelling, and an executive dashboard — to give the founding team an evidence-based view of marketplace health.

**Headline numbers (12 months):**

| Metric | Value |
|---|---|
| Total bookings processed | 12,282 |
| Completion rate | 68% |
| Cancellation rate | 16% |
| Revenue (completed) | AED 3.31M |
| Active nurses | 200 (169 active in last quarter) |
| Customers | 2,000 |

**Three findings that move the needle:**

1. **One acute supply gap** — Sharjah Physiotherapy is running at 16 bookings/nurse/month against a healthy threshold of 12. A single redeployment from Dubai's Physiotherapy surplus (14 nurses, 4.5 bookings each) closes the gap with zero hiring cost.
2. **AED 153K/month of revenue is at churn risk** — 563 customers (28.4%) score as high-risk on an RFM model; AED 424K of lifetime value sits on that segment.
3. **18 Critical Care nurses have no matching service** — a portfolio gap, not a staffing problem. Launching "Critical Care Home Visit" converts an idle cost centre into a revenue line.

---

## 2. Business Context

DarDoc operates a two-sided marketplace:

- **Supply side:** ~200 nurses across 5 specializations (General Nursing, Critical Care, Pediatric, Elderly Care, Physiotherapy), employed or contracted with documented experience and emirate of residence.
- **Demand side:** ~2,000 customers booking 10 home-visit services (vaccinations, IV therapy, post-surgical care, etc.) across 3 emirates with a Dubai-heavy mix (60% Dubai, 25% Abu Dhabi, 15% Sharjah).
- **Seasonality:** Ramadan (Mar 2026) suppresses non-urgent bookings; winter months (Dec–Feb) peak; summer (Jun–Aug) dips ~3%.

The founding team needed a single operations view that answered four questions:

1. Is the marketplace growing? (revenue, retention)
2. Are we matching supply to demand? (allocation gaps)
3. Where will demand be in 90 days? (forecasting)
4. Who is about to churn, and what is the revenue at stake? (RFM)

---

## 3. Methodology

Six-phase build, each phase delivering a working artifact before the next started.

| Phase | Deliverable | Tech |
|---|---|---|
| 0 | DB connectivity, schema, env scaffolding | PostgreSQL 18.3, SQLAlchemy 2.0 |
| 1 | Synthetic data generation (12,282 bookings) | Faker + NumPy (seed=42) |
| 2 | 8 analytics SQL views + 5 CSV extracts | `CREATE OR REPLACE VIEW` |
| 3 | Allocation rules — 7 demand/supply views, rule engine | SQL + Python |
| 4 | Forecasting (seasonal-linear), Churn (RFM), Supply projection | numpy.polyfit, pandas |
| 5 | CEO dashboard (single-file HTML) + analyst report | Chart.js 4.4 |
| 6 | Case study (this document) | Markdown + HTML |

**Reproducibility:** Every phase is driven by a numbered orchestrator script (`scripts/0N_*.py`) that idempotently builds its SQL views, runs its models, and writes outputs to `data/processed/`. Re-running any phase regenerates artifacts deterministically (seed=42 fixed).

---

## 4. Key Findings

### 4.1 Revenue & demand

- **AED 3.31M completed revenue** over 12 months — Dubai AED 2.03M (61%), Abu Dhabi AED 807K (24%), Sharjah AED 473K (14%).
- **Dec 2025 peak in Dubai: AED 206K** — confirms winter seasonal lift built into the model.
- **Top nurse: Connor West (Critical Care, Dubai) — AED 53K lifetime revenue.** Top-10 nurses concentrate disproportionate revenue; capacity is uneven.

### 4.2 Capacity & allocation

- **Average nurse utilization: 30.4%** against a 35% target. The marketplace has headroom — the problem is matching, not headcount.
- **9 low-utilization nurses (<20%)** across Dubai/Abu Dhabi/Sharjah are the redeployment pool.
- **1 DEFICIT slot identified:** Sharjah Physiotherapy. Threshold: >12 bookings/nurse/month = deficit. Current: 16. Action: redeploy 1 nurse from Dubai Physiotherapy surplus.
- **18 NO_DEMAND nurses:** all Critical Care, all 3 emirates. No service in the catalog maps to this specialization — they currently substitute as General Nursing. Portfolio gap, not staffing gap.
- **Pediatric is severely oversupplied:** 0.4–0.5 bookings/nurse/month. Demand mix gives Pediatric only 2% weight.

### 4.3 Customer retention

- **Customer segments:** 844 repeat customers (avg LTV AED 2,685) | 1,044 occasional | 95 one-time | 17 no-booking.
- **RFM scoring** (recency × frequency × monetary, 1–5 each):
  - Low Risk: 35.7%
  - Medium Risk: 36.0%
  - High Risk: 28.4% (**563 customers, AED 424K LTV, AED 153K/month run-rate**)
- **May-2025 cohort (n=643)** retention stabilises at 35–40% from month 1 onward — typical home-care drop-off, no acute leak.
- **Geographic cancellation gap:** Sharjah 18.1% vs Dubai 15.7% — small but persistent, worth a service-quality audit.

### 4.4 Forecasting & supply

- **Q2 2026 revenue forecast: AED 745K** (3 months) using OLS linear trend + multiplicative seasonal index per calendar month.
- **Summer dip: −2.9%** vs current AED 256K/month run rate — driven by seasonal index, not trend deterioration.
- **Nurse supply projection:** 169 active → ~161 in 3 months. Only 1 high-risk and 25 medium-risk nurses flagged for attrition. Supply is stable; no shock expected through forecast period.

### 4.5 Operational quality

- **Best day of week:** Tuesday (70.4% completion, 4.6% no-show).
- **Worst no-show day:** Wednesday (6.7% no-show).
- **Time slots are essentially equal** on completion (~68%); evening has a marginally higher no-show rate (6.3% vs 5.5%).

---

## 5. Recommendations

Ranked by expected impact, lowest cost first.

| # | Action | Cost | Expected impact |
|---|---|---|---|
| 1 | **Redeploy 1 Physiotherapy nurse Dubai → Sharjah.** Closes the only DEFICIT slot. | Zero hiring spend | Removes a service-quality risk in Sharjah; lifts Sharjah Physio utilisation from oversaturated to balanced. |
| 2 | **Launch "Critical Care Home Visit" service.** 18 nurses sit idle in this specialization. | Marketing + pricing work; no hiring | Converts ~9% of the fleet from substitute-General-Nursing into a premium revenue line. |
| 3 | **Build a high-risk-churn save campaign** targeting the 563 RFM High Risk customers (AED 153K/month run-rate). | Marketing spend | If we save 20% of that cohort, ≈ AED 30K/month preserved. |
| 4 | **Reduce Pediatric headcount or cross-train.** 0.4–0.5 bookings/nurse/month is unsustainable. | Re-skilling spend | Frees capacity for General Nursing peak demand. |
| 5 | **Service-quality audit in Sharjah** to close the 2.4-point cancellation gap vs Dubai. | Ops time | Recovers ~AED 12K/month in cancelled-then-lost bookings. |

---

## 6. Business Impact (annualised, conservative)

| Lever | AED/year |
|---|---|
| New Critical Care service line (18 nurses × ~50% utilization × AED 250/visit × 12 mo) | ~AED 270K |
| Churn save campaign (20% retention of high-risk AED 153K/mo) | ~AED 367K |
| Sharjah service-quality recovery | ~AED 144K |
| **Total upside** | **≈ AED 780K** |

Versus AED 3.31M baseline = ~24% revenue uplift from re-allocation and retention, before any new acquisition spend.

---

## 7. Technical Stack

- **Database:** PostgreSQL 18.3, `dardoc_ops` schema, `search_path`-pinned engine.
- **ORM:** SQLAlchemy 2.0 (`Session`, `select()`, `text()` for raw SQL).
- **Data generation:** Faker + NumPy (deterministic seed=42), UAE-specific constants for emirates, districts, nationalities, Ramadan timing.
- **Analytics:** Pure SQL views (`CREATE OR REPLACE VIEW`); Python orchestrators run via `sql_runner.py` (splits on `;`, skips `--` comments).
- **Forecasting:** numpy.polyfit (degree 1) trend + multiplicative seasonal index per calendar month. No statsmodels/scikit-learn dependency — keeps the install footprint small.
- **Churn:** Rule-based RFM with `pd.cut` binning; lapsed-loyalist override.
- **Dashboards:** Single-file HTML + Chart.js 4.4 via CDN. Zero build step. Open in any browser.
- **Reproducibility:** All artifacts regenerable from `scripts/0N_*.py` orchestrators; data files git-ignored.

**Design principles applied:**
- CEO-tier framing — headline numbers first, takeaway titles, 5–7 KPIs per view
- Single-file HTML dashboard pattern — no build step, opens in any browser, fully portable

---

## 8. Deliverables

| Artifact | Path |
|---|---|
| Schema + tables | `scripts/sql/00_init_schema.sql`, `01_create_tables.sql` |
| Analytics views | `scripts/sql/02_analytics_views.sql` (8 views) |
| Allocation views | `scripts/sql/03_allocation_analysis.sql` (7 views) |
| Forecasting views | `scripts/sql/04_forecasting_views.sql` (3 views) |
| Models | `src/models/demand_forecast.py`, `churn_model.py`, `nurse_supply.py` |
| Allocation recommendations (text) | `data/processed/allocation_recommendations.txt` |
| CSV extracts | `data/processed/*.csv` (12 files) |
| **Analyst report (10 charts)** | `dashboards/dardoc_report.html` |
| **CEO dashboard (7 KPIs + alerts)** | `dashboards/ceo_dashboard.html` |
| Case study (this document) | `docs/case_study.md`, `dashboards/case_study.html` |
| Phase log | `docs/phase_log.md` |

---

## 9. Limitations & next steps

- **Synthetic data:** Findings are illustrative of the analytics stack, not real DarDoc operations. Numbers are deterministic given seed=42.
- **Forecast horizon:** 3 months is the supported range. Beyond that, the linear trend assumption breaks down — would need to add a saturation term or move to Prophet/ETS.
- **No price elasticity modelling yet** — cancellation drivers are treated as exogenous.
- **No geospatial routing** — nurse-to-booking assignment is treated as emirate-level, not address-level.

**Next-quarter roadmap candidates:**

1. Price elasticity on Pediatric services (it's oversupplied; testing −10% pricing could shift demand mix).
2. Daily nurse roster optimisation (currently monthly-aggregate view).
3. NPS / satisfaction overlay on the cancellation analysis.

---

*End of case study.*
