import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parents[1]))

import pandas as pd

from config.db_config import get_engine
from src.etl.sql_runner import run_sql_file
from src.analytics.allocation import (
    demand_supply_gap,
    timeslot_performance,
    dow_performance,
    low_util_nurses,
    generate_recommendations,
)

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
    sql_path = Path(__file__).parent / 'sql' / '03_allocation_analysis.sql'

    print("Building allocation views...")
    n = run_sql_file(engine, sql_path)
    print(f"  {n} statements executed")

    # ── 1. Demand-Supply Gap ─────────────────────────────────────────────────
    section("Demand-Supply Gap (last 3 months avg)")
    gap_df = demand_supply_gap(engine)
    print(gap_df[[
        'emirate', 'specialization', 'avg_monthly_demand',
        'nurse_supply', 'bookings_per_nurse_pm', 'allocation_status'
    ]].to_string(index=False))
    gap_df.to_csv(OUT_DIR / 'demand_supply_gap.csv', index=False)

    status_counts = gap_df['allocation_status'].value_counts()
    print(f"\n  Status summary: {dict(status_counts)}")

    # ── 2. Time-Slot Performance ─────────────────────────────────────────────
    section("Time-Slot Performance")
    ts_df = timeslot_performance(engine)
    print(ts_df[[
        'time_slot', 'total_bookings', 'completed',
        'completion_rate_pct', 'no_show_rate_pct', 'cancellation_rate_pct'
    ]].to_string(index=False))

    # ── 3. Day-of-Week Performance ───────────────────────────────────────────
    section("Day-of-Week Performance")
    dow_df = dow_performance(engine)
    print(dow_df[[
        'day_name', 'total_bookings', 'completion_rate_pct',
        'no_show_rate_pct', 'cancellation_rate_pct'
    ]].to_string(index=False))
    dow_df.to_csv(OUT_DIR / 'dow_performance.csv', index=False)

    # ── 4. Low Utilization Nurses ────────────────────────────────────────────
    section("Low Utilization Nurses (avg < 20%)")
    low_df = low_util_nurses(engine)
    print(f"  Total: {len(low_df)} nurses\n")

    summary = (
        low_df.groupby(['emirate', 'specialization'], as_index=False)
              .agg(nurse_count=('nurse_id', 'count'),
                   avg_util_pct=('avg_util_pct', 'mean'),
                   total_bookings=('total_bookings', 'sum'))
    )
    summary['avg_util_pct'] = summary['avg_util_pct'].round(1)
    print(summary.to_string(index=False))
    low_df.to_csv(OUT_DIR / 'low_util_nurses.csv', index=False)

    # ── 5. Allocation Recommendations ───────────────────────────────────────
    section("Allocation Recommendations")
    recs = generate_recommendations(engine)
    for rec in recs:
        print(f"  {rec}")

    rec_path = OUT_DIR / 'allocation_recommendations.txt'
    with open(rec_path, 'w', encoding='utf-8') as f:
        f.write("DarDoc Nurse Allocation Recommendations\n")
        f.write("Phase 3 Analysis\n")
        f.write("="*80 + "\n\n")
        f.write("FORMAT: [STATUS]  EMIRATE  |  SPECIALIZATION  |  DETAILS\n\n")
        for rec in recs:
            f.write(rec + "\n")

    # ── 6. Quick stats ───────────────────────────────────────────────────────
    section("Summary Statistics")
    total_nurses  = gap_df['nurse_supply'].sum()
    deficit_spots = gap_df.loc[gap_df['allocation_status'] == 'DEFICIT', 'nurse_supply'].sum()
    surplus_nurses = low_df.shape[0]
    no_demand_nurses = gap_df.loc[gap_df['allocation_status'] == 'NO_DEMAND', 'nurse_supply'].sum()

    print(f"  Active nurses in gap model   : {int(total_nurses)}")
    print(f"  Deficit slots (need more)    : {int(gap_df['allocation_status'].eq('DEFICIT').sum())} specialization-emirates")
    print(f"  Surplus low-util nurses      : {surplus_nurses} (avg util < 20%)")
    print(f"  No-demand nurses (idle spec) : {int(no_demand_nurses)}")
    print(f"\n  Best time slot  : {ts_df.loc[ts_df['completion_rate_pct'].idxmax(), 'time_slot']}")
    print(f"  Worst time slot : {ts_df.loc[ts_df['no_show_rate_pct'].idxmax(), 'time_slot']}")
    best_dow  = dow_df.loc[dow_df['completion_rate_pct'].idxmax(), 'day_name'].strip()
    worst_dow = dow_df.loc[dow_df['no_show_rate_pct'].idxmax(), 'day_name'].strip()
    print(f"  Best day        : {best_dow}")
    print(f"  Worst day (no-show): {worst_dow}")

    print(f"\nAll CSVs saved to: {OUT_DIR}")
    print("\nPhase 3 complete.")


if __name__ == '__main__':
    main()
