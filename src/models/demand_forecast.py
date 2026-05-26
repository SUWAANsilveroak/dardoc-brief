import numpy as np
import pandas as pd
from sqlalchemy import Engine, text


def _q(engine: Engine, sql: str) -> pd.DataFrame:
    with engine.connect() as conn:
        return pd.read_sql(text(sql), conn)


def get_historical_demand(engine: Engine) -> pd.DataFrame:
    return _q(engine, """
        SELECT month, emirate, total_bookings, revenue_aed
        FROM   dardoc_ops.vw_demand_timeseries
        ORDER  BY month, emirate
    """)


def seasonal_linear_forecast(df: pd.DataFrame, periods: int = 3) -> pd.DataFrame:
    """
    Linear trend (OLS) + multiplicative seasonal index.
    One data point per calendar month per emirate — uses that month's index directly.
    """
    records = []

    for emirate, sub in df.groupby('emirate'):
        sub = sub.sort_values('month').reset_index(drop=True)
        n = len(sub)
        x = np.arange(n, dtype=float)

        b_coef = np.polyfit(x, sub['total_bookings'].values.astype(float), 1)
        r_coef = np.polyfit(x, sub['revenue_aed'].values.astype(float), 1)

        trend_b = np.polyval(b_coef, x)
        trend_r = np.polyval(r_coef, x)

        sub = sub.copy()
        sub['month_num'] = pd.to_datetime(sub['month']).dt.month
        sub['s_b'] = sub['total_bookings'].values / np.maximum(trend_b, 1)
        sub['s_r'] = sub['revenue_aed'].values / np.maximum(trend_r, 1)

        seasonal_b = sub.groupby('month_num')['s_b'].mean()
        seasonal_r = sub.groupby('month_num')['s_r'].mean()

        last_month = pd.to_datetime(sub['month'].iloc[-1])

        for i in range(1, periods + 1):
            future_idx = n - 1 + i
            future_month = last_month + pd.DateOffset(months=i)
            m_num = future_month.month

            tb = np.polyval(b_coef, future_idx)
            tr = np.polyval(r_coef, future_idx)
            sb = seasonal_b.get(m_num, 1.0)
            sr = seasonal_r.get(m_num, 1.0)

            records.append({
                'forecast_month':           future_month.strftime('%Y-%m-%d'),
                'emirate':                  emirate,
                'forecast_bookings':        int(max(0, round(tb * sb))),
                'forecast_revenue_aed':     int(max(0, round(tr * sr))),
                'trend_bookings':           round(tb, 1),
                'seasonal_index_bookings':  round(sb, 3),
                'trend_revenue_aed':        round(tr, 1),
                'seasonal_index_revenue':   round(sr, 3),
            })

    return pd.DataFrame(records)


def run_forecast(engine: Engine, periods: int = 3) -> tuple[pd.DataFrame, pd.DataFrame]:
    hist = get_historical_demand(engine)
    forecast = seasonal_linear_forecast(hist, periods)
    return hist, forecast
