import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parents[1]))

import pandas as pd

from config.db_config import get_engine
from src.etl.sql_runner import run_sql_file
from src.models.demand_forecast import run_forecast
from src.models.churn_model import get_rfm_data, score_rfm, churn_summary
from src.models.nurse_supply import get_attrition_features, score_attrition_risk, supply_projection

OUT_DIR = Path(__file__).resolve().parents[1] / 'data' / 'processed'
pd.set_option('display.width', 130)
pd.set_option('display.max_columns', 20)
pd.set_option('display.float_format', '{:,.1f}'.format)


def section(title: str) -> None:
    print(f"\n{'='*65}")
    print(f"  {title}")
    print('='*65)


def main() -> None:
    engine = get_engine()
    sql_path = Path(__file__).parent / 'sql' / '04_forecasting_views.sql'

    print("Building forecasting views...")
    n = run_sql_file(engine, sql_path)
    print(f"  {n} statements executed")

    # ── 1. Demand Forecast ───────────────────────────────────────────────────
    section("Demand Forecast — Next 3 Months (May / Jun / Jul 2026)")
    hist_df, fcast_df = run_forecast(engine, periods=3)

    print(fcast_df[[
        'forecast_month', 'emirate', 'forecast_bookings',
        'forecast_revenue_aed', 'seasonal_index_bookings'
    ]].to_string(index=False))

    totals = (
        fcast_df.groupby('forecast_month')
                .agg(bookings=('forecast_bookings', 'sum'),
                     revenue=('forecast_revenue_aed', 'sum'))
                .reset_index()
    )
    print(f"\n  Monthly totals (all emirates):")
    for _, r in totals.iterrows():
        print(f"    {r['forecast_month']}: {r['bookings']:,} bookings | AED {r['revenue']:,.0f}")

    total_3m_rev = int(totals['revenue'].sum())
    total_3m_bk  = int(totals['bookings'].sum())
    print(f"\n  3-month total: {total_3m_bk:,} bookings | AED {total_3m_rev:,.0f}")

    fcast_df.to_csv(OUT_DIR / 'demand_forecast.csv',  index=False)
    hist_df.to_csv( OUT_DIR / 'demand_history.csv',   index=False)

    # ── 2. Customer Churn ────────────────────────────────────────────────────
    section("Customer Churn Risk — RFM Scoring")
    rfm_df    = get_rfm_data(engine)
    scored_df = score_rfm(rfm_df)
    summary   = churn_summary(scored_df)

    print(f"  Customers scored        : {summary['total_customers']:,}")
    print(f"  High risk               : {summary['high_risk_count']:,}")
    print(f"  Medium risk             : {summary['medium_risk_count']:,}")
    print(f"  Low risk (loyal)        : {summary['low_risk_count']:,}")
    print(f"  Revenue at risk (LTV)   : AED {summary['revenue_at_risk_aed']:,.0f}")
    print(f"  Monthly revenue at risk : AED {summary['monthly_revenue_at_risk_aed']:,.0f}/month")

    seg_counts = scored_df['churn_segment'].value_counts()
    print(f"\n  Segments:")
    for seg, cnt in seg_counts.items():
        pct = cnt / len(scored_df) * 100
        print(f"    {seg:<20}: {cnt:>4} ({pct:.1f}%)")

    # Top 10 highest-value high-risk customers
    hr_top = (
        scored_df[scored_df['churn_segment'] == 'High Risk']
        .sort_values('ltv_aed', ascending=False)
        .head(10)[['full_name', 'emirate', 'age_group', 'ltv_aed', 'recency_days', 'rfm_total']]
    )
    print(f"\n  Top 10 high-risk by LTV:")
    print(hr_top.to_string(index=False))

    scored_df.to_csv(OUT_DIR / 'customer_churn_scores.csv', index=False)

    # ── 3. Nurse Attrition ───────────────────────────────────────────────────
    section("Nurse Attrition Risk & 3-Month Supply Projection")
    nurse_df = get_attrition_features(engine)
    risk_df  = score_attrition_risk(nurse_df)

    risk_counts = risk_df['attrition_risk'].value_counts()
    total_exp_loss = risk_df['expected_departures'].sum()

    print(f"  Active nurses scored             : {len(risk_df)}")
    print(f"  High risk  (40% leave in 3m)     : {risk_counts.get('High',   0)}")
    print(f"  Medium risk (15% leave in 3m)    : {risk_counts.get('Medium', 0)}")
    print(f"  Low risk   (3% leave in 3m)      : {risk_counts.get('Low',    0)}")
    print(f"  Expected departures in 3 months  : {total_exp_loss:.0f} nurses")

    proj_df = supply_projection(risk_df)
    emirate_proj = (
        proj_df.groupby('emirate')
               .agg(current=('current_nurses', 'sum'),
                    projected=('projected_nurses_3m', 'sum'),
                    high_risk=('high_risk_nurses', 'sum'))
               .reset_index()
    )
    print(f"\n  Supply projection by emirate (3 months):")
    print(emirate_proj.to_string(index=False))

    risk_df.to_csv( OUT_DIR / 'nurse_attrition_risk.csv',    index=False)
    proj_df.to_csv( OUT_DIR / 'nurse_supply_projection.csv', index=False)

    # ── 4. CEO Summary ───────────────────────────────────────────────────────
    section("CEO Summary")
    current_monthly_rev = hist_df.groupby('month')['revenue_aed'].sum().iloc[-1]
    forecast_monthly_avg = total_3m_rev / 3

    print(f"  REVENUE FORECAST (3 months)    : AED {total_3m_rev:,.0f}")
    print(f"  Current monthly run rate       : AED {current_monthly_rev:,.0f}")
    print(f"  Forecast monthly avg           : AED {forecast_monthly_avg:,.0f}")
    growth_pct = (forecast_monthly_avg - current_monthly_rev) / current_monthly_rev * 100
    print(f"  Month-over-month change        : {growth_pct:+.1f}%")
    print()
    print(f"  CHURN REVENUE AT RISK          : AED {summary['revenue_at_risk_aed']:,.0f} lifetime")
    print(f"                                   AED {summary['monthly_revenue_at_risk_aed']:,.0f}/month")
    print(f"  HIGH RISK CUSTOMERS            : {summary['high_risk_count']} of {summary['total_customers']} ({summary['high_risk_count']/summary['total_customers']*100:.1f}%)")
    print()
    print(f"  NURSE SUPPLY                   : {len(risk_df)} active today")
    print(f"  Expected in 3 months           : ~{int(round(len(risk_df) - total_exp_loss))}")
    print(f"  High-risk of leaving           : {risk_counts.get('High', 0)} nurses")

    print(f"\nAll CSVs saved to: {OUT_DIR}")
    print("\nPhase 4 complete.")


if __name__ == '__main__':
    main()
