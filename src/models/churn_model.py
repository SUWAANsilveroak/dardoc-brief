import numpy as np
import pandas as pd
from sqlalchemy import Engine, text


def _q(engine: Engine, sql: str) -> pd.DataFrame:
    with engine.connect() as conn:
        return pd.read_sql(text(sql), conn)


def get_rfm_data(engine: Engine) -> pd.DataFrame:
    return _q(engine, "SELECT * FROM dardoc_ops.vw_customer_rfm")


def score_rfm(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()

    df['r_score'] = pd.cut(
        df['recency_days'].astype(int),
        bins=[-1, 30, 60, 90, 180, 99999],
        labels=[5, 4, 3, 2, 1],
    ).astype(int)

    df['f_score'] = pd.cut(
        df['bookings_per_month'].astype(float).fillna(0),
        bins=[-0.01, 0.25, 0.5, 1.0, 2.0, 999],
        labels=[1, 2, 3, 4, 5],
    ).astype(int)

    df['m_score'] = pd.cut(
        df['ltv_aed'].astype(float),
        bins=[-1, 300, 1000, 2000, 4000, 999_999],
        labels=[1, 2, 3, 4, 5],
    ).astype(int)

    df['rfm_total'] = df['r_score'] + df['f_score'] + df['m_score']

    conditions = [
        df['rfm_total'] >= 11,
        df['rfm_total'] >= 8,
    ]
    choices = ['Low Risk', 'Medium Risk']
    df['churn_segment'] = np.select(conditions, choices, default='High Risk')

    # Lapsed loyals: high historical frequency but gone silent
    df.loc[(df['r_score'] <= 2) & (df['f_score'] >= 4), 'churn_segment'] = 'High Risk'

    df['monthly_value_aed'] = (
        df['ltv_aed'] / df['active_months'].clip(lower=1)
    ).round(0)

    return df


def churn_summary(df: pd.DataFrame) -> dict:
    high  = df[df['churn_segment'] == 'High Risk']
    med   = df[df['churn_segment'] == 'Medium Risk']
    low   = df[df['churn_segment'] == 'Low Risk']

    return {
        'total_customers':            len(df),
        'high_risk_count':            len(high),
        'medium_risk_count':          len(med),
        'low_risk_count':             len(low),
        'revenue_at_risk_aed':        int(high['ltv_aed'].sum()),
        'monthly_revenue_at_risk_aed': int(high['monthly_value_aed'].sum()),
    }
