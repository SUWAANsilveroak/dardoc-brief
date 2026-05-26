import pandas as pd
from sqlalchemy import Engine, text


def _query(engine: Engine, sql: str) -> pd.DataFrame:
    with engine.connect() as conn:
        return pd.read_sql(text(sql), conn)


def demand_supply_gap(engine: Engine) -> pd.DataFrame:
    return _query(engine, "SELECT * FROM vw_demand_supply_gap ORDER BY emirate, specialization")


def timeslot_performance(engine: Engine) -> pd.DataFrame:
    return _query(engine, "SELECT * FROM vw_timeslot_performance")


def dow_performance(engine: Engine) -> pd.DataFrame:
    return _query(engine, "SELECT * FROM vw_dow_performance ORDER BY dow_num")


def low_util_nurses(engine: Engine) -> pd.DataFrame:
    return _query(engine, "SELECT * FROM vw_low_util_nurses ORDER BY avg_util_pct ASC")


def generate_recommendations(engine: Engine) -> list[str]:
    gap_df = _query(engine, "SELECT * FROM vw_demand_supply_gap")
    low_df = low_util_nurses(engine)

    lines: list[str] = []
    pad = lambda s, n: str(s).ljust(n)  # noqa: E731

    for _, row in gap_df.sort_values(['allocation_status', 'emirate']).iterrows():
        status = row['allocation_status']
        emirate = row['emirate']
        spec    = row['specialization']
        bpn     = row['bookings_per_nurse_pm']
        supply  = int(row['nurse_supply'])

        if status == 'DEFICIT':
            lines.append(
                f"[DEFICIT]   {pad(emirate, 12)} | {pad(spec, 20)} | "
                f"{bpn:.1f} bookings/nurse/month - increase headcount or "
                f"redeploy surplus nurses from same specialization"
            )

        elif status == 'SURPLUS':
            candidates = low_df[
                (low_df['emirate'] == emirate) &
                (low_df['specialization'] == spec)
            ]
            n_cand = len(candidates)
            lines.append(
                f"[SURPLUS]   {pad(emirate, 12)} | {pad(spec, 20)} | "
                f"{bpn:.1f} bookings/nurse/month, {supply} nurses - "
                f"{n_cand} low-util nurses eligible for redeployment"
            )

        elif status == 'NO_DEMAND':
            lines.append(
                f"[NO_DEMAND] {pad(emirate, 12)} | {pad(spec, 20)} | "
                f"{supply} nurses assigned, no matching service type - "
                f"consider adding a dedicated service or cross-training"
            )

        elif status == 'NO_SUPPLY':
            lines.append(
                f"[NO_SUPPLY] {pad(emirate, 12)} | {pad(spec, 20)} | "
                f"demand exists but zero nurses available - urgent hire/deploy"
            )

    return lines
