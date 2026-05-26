import pandas as pd
from sqlalchemy import Engine, text


def _query(engine: Engine, sql: str) -> pd.DataFrame:
    with engine.connect() as conn:
        return pd.read_sql(text(sql), conn)


def revenue_by_month(engine: Engine) -> pd.DataFrame:
    return _query(engine, """
        SELECT revenue_month, emirate, service_name, tier,
               total_bookings, completed_bookings, revenue_aed
        FROM   vw_monthly_revenue
        ORDER  BY revenue_month, emirate, service_name
    """)


def nurse_performance(engine: Engine) -> pd.DataFrame:
    return _query(engine, """
        SELECT full_name, emirate, specialization, years_exp,
               total_bookings, completed_bookings, total_revenue_aed,
               avg_actual_duration_mins, fulfillment_rate_pct
        FROM   vw_nurse_performance
        WHERE  nurse_status = 'active'
        ORDER  BY total_revenue_aed DESC
    """)


def nurse_utilization_summary(engine: Engine) -> pd.DataFrame:
    return _query(engine, """
        SELECT nurse_id, full_name, emirate, specialization,
               COUNT(activity_month)               AS months_active,
               ROUND(AVG(utilization_pct), 1)      AS avg_utilization_pct,
               ROUND(SUM(actual_hours_worked), 1)   AS total_actual_hours,
               SUM(bookings_in_month)               AS total_bookings
        FROM   vw_nurse_monthly_utilization
        GROUP  BY nurse_id, full_name, emirate, specialization
        ORDER  BY avg_utilization_pct DESC
    """)


def cancellation_rate_by_emirate(engine: Engine) -> pd.DataFrame:
    return _query(engine, """
        SELECT emirate,
               SUM(total_bookings)                                   AS total_bookings,
               SUM(cancelled_bookings)                               AS cancelled_bookings,
               ROUND(SUM(cancelled_bookings)::NUMERIC
                     / NULLIF(SUM(total_bookings), 0) * 100, 1)     AS cancellation_rate_pct
        FROM   vw_cancellation_rate
        GROUP  BY emirate
        ORDER  BY cancellation_rate_pct DESC
    """)


def cancellation_top_reasons(engine: Engine) -> pd.DataFrame:
    return _query(engine, """
        SELECT cancellation_reason,
               SUM(cancelled_count)                                  AS total_cancelled,
               ROUND(SUM(cancelled_count)::NUMERIC
                     / (SELECT COUNT(*) FROM bookings WHERE status = 'cancelled') * 100, 1) AS pct_of_all_cancellations
        FROM   vw_cancellation_reasons
        GROUP  BY cancellation_reason
        ORDER  BY total_cancelled DESC
    """)


def customer_segments(engine: Engine) -> pd.DataFrame:
    return _query(engine, """
        SELECT
            CASE
                WHEN total_bookings = 0 THEN 'no_booking'
                WHEN total_bookings = 1 THEN 'one_time'
                WHEN total_bookings <= 5 THEN 'occasional'
                ELSE 'repeat'
            END                           AS segment,
            COUNT(*)                      AS customers,
            ROUND(AVG(lifetime_value_aed), 2) AS avg_ltv_aed,
            ROUND(AVG(total_bookings), 1)  AS avg_bookings
        FROM   vw_customer_activity
        GROUP  BY 1
        ORDER  BY avg_ltv_aed DESC
    """)


def cohort_retention_pivot(engine: Engine, max_months: int = 6) -> pd.DataFrame:
    df = _query(engine, f"""
        SELECT cohort_month, months_since_first, active_customers
        FROM   vw_cohort_retention
        WHERE  months_since_first <= {max_months}
        ORDER  BY cohort_month, months_since_first
    """)
    if df.empty:
        return df
    pivot = df.pivot(index='cohort_month', columns='months_since_first', values='active_customers')
    pivot.columns = [f'm{int(c)}' for c in pivot.columns]
    pivot = pivot.reset_index()
    if 'm0' in pivot.columns:
        for col in [c for c in pivot.columns if c.startswith('m') and c != 'cohort_month']:
            pivot[col + '_pct'] = (pivot[col] / pivot['m0'] * 100).round(1)
    return pivot


def service_demand_latest(engine: Engine) -> pd.DataFrame:
    return _query(engine, """
        SELECT service_name, emirate,
               SUM(total_bookings)    AS total_bookings,
               SUM(completed_bookings) AS completed_bookings,
               SUM(revenue_aed)       AS revenue_aed
        FROM   vw_service_demand_trend
        GROUP  BY service_name, emirate
        ORDER  BY revenue_aed DESC
    """)
