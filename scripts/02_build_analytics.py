import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parents[1]))

import pandas as pd

from config.db_config import get_engine
from src.etl.sql_runner import run_sql_file
from src.analytics.metrics import (
    revenue_by_month,
    nurse_performance,
    nurse_utilization_summary,
    cancellation_rate_by_emirate,
    cancellation_top_reasons,
    customer_segments,
    cohort_retention_pivot,
    service_demand_latest,
)

OUT_DIR = Path(__file__).resolve().parents[1] / 'data' / 'processed'
OUT_DIR.mkdir(parents=True, exist_ok=True)

pd.set_option('display.width', 120)
pd.set_option('display.max_columns', 20)
pd.set_option('display.float_format', '{:,.1f}'.format)


def section(title: str) -> None:
    print(f"\n{'='*60}")
    print(f"  {title}")
    print('='*60)


def main() -> None:
    engine = get_engine()
    sql_path = Path(__file__).parent / 'sql' / '02_analytics_views.sql'

    print("Building analytics views...")
    n = run_sql_file(engine, sql_path)
    print(f"  {n} statements executed — views ready")

    # ── 1. Monthly Revenue ───────────────────────────────────────────────────
    section("Monthly Revenue (top 10 month-emirate rows by revenue)")
    rev_df = revenue_by_month(engine)
    top_rev = (
        rev_df.groupby(['revenue_month', 'emirate'], as_index=False)
              .agg(total_bookings=('total_bookings', 'sum'),
                   completed_bookings=('completed_bookings', 'sum'),
                   revenue_aed=('revenue_aed', 'sum'))
              .sort_values('revenue_aed', ascending=False)
              .head(10)
    )
    top_rev['revenue_aed'] = top_rev['revenue_aed'].map('{:,.0f}'.format)
    print(top_rev.to_string(index=False))
    rev_df.to_csv(OUT_DIR / 'monthly_revenue.csv', index=False)

    # ── 2. Nurse Performance ─────────────────────────────────────────────────
    section("Top 10 Nurses by Revenue (active nurses only)")
    np_df = nurse_performance(engine)
    top_nurses = np_df.head(10)[[
        'full_name', 'emirate', 'specialization',
        'completed_bookings', 'total_revenue_aed', 'fulfillment_rate_pct'
    ]]
    top_nurses = top_nurses.copy()
    top_nurses['total_revenue_aed'] = top_nurses['total_revenue_aed'].map('{:,.0f}'.format)
    print(top_nurses.to_string(index=False))
    np_df.to_csv(OUT_DIR / 'nurse_performance.csv', index=False)

    # ── 3. Nurse Utilization ─────────────────────────────────────────────────
    section("Top 10 Nurses by Average Utilization %")
    util_df = nurse_utilization_summary(engine)
    print(util_df.head(10)[[
        'full_name', 'emirate', 'months_active',
        'avg_utilization_pct', 'total_actual_hours', 'total_bookings'
    ]].to_string(index=False))
    print(f"\n  Overall avg utilization : {util_df['avg_utilization_pct'].mean():.1f}%")
    print(f"  Nurses > 80% util       : {(util_df['avg_utilization_pct'] > 80).sum()}")
    print(f"  Nurses < 20% util       : {(util_df['avg_utilization_pct'] < 20).sum()}")
    util_df.to_csv(OUT_DIR / 'nurse_utilization.csv', index=False)

    # ── 4. Cancellation Rate ─────────────────────────────────────────────────
    section("Cancellation Rate by Emirate")
    cr_df = cancellation_rate_by_emirate(engine)
    print(cr_df.to_string(index=False))

    section("Top Cancellation Reasons")
    reason_df = cancellation_top_reasons(engine)
    print(reason_df.to_string(index=False))
    reason_df.to_csv(OUT_DIR / 'cancellation_reasons.csv', index=False)

    # ── 5. Customer Segments ─────────────────────────────────────────────────
    section("Customer Segments")
    seg_df = customer_segments(engine)
    print(seg_df.to_string(index=False))
    seg_df.to_csv(OUT_DIR / 'customer_segments.csv', index=False)

    # ── 6. Cohort Retention ──────────────────────────────────────────────────
    section("Cohort Retention (months 0-6, active customer counts)")
    coh_df = cohort_retention_pivot(engine, max_months=6)
    m_cols = [c for c in coh_df.columns if not c.endswith('_pct')]
    print(coh_df[m_cols].to_string(index=False))
    coh_df.to_csv(OUT_DIR / 'cohort_retention.csv', index=False)

    # ── 7. Service Demand ────────────────────────────────────────────────────
    section("Top 10 Service-Emirate Pairs by Revenue (all-time)")
    svc_df = service_demand_latest(engine)
    top_svc = svc_df.head(10).copy()
    top_svc['revenue_aed'] = top_svc['revenue_aed'].map('{:,.0f}'.format)
    print(top_svc.to_string(index=False))
    svc_df.to_csv(OUT_DIR / 'service_demand.csv', index=False)

    print(f"\nAll CSVs saved to: {OUT_DIR}")
    print("\nPhase 2 complete.")


if __name__ == '__main__':
    main()
