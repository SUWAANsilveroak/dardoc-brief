import pandas as pd
from sqlalchemy import Engine, text


def _q(engine: Engine, sql: str) -> pd.DataFrame:
    with engine.connect() as conn:
        return pd.read_sql(text(sql), conn)


def get_attrition_features(engine: Engine) -> pd.DataFrame:
    return _q(engine, "SELECT * FROM dardoc_ops.vw_nurse_attrition_risk")


def score_attrition_risk(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()

    def _risk(row) -> str:
        if row['avg_util_pct'] < 15:
            return 'High'
        if row['avg_util_pct'] < 25 and row['tenure_years'] > 2:
            return 'Medium'
        if row['tenure_years'] < 0.25:
            return 'Medium'
        return 'Low'

    df['attrition_risk'] = df.apply(_risk, axis=1)
    df['departure_probability'] = df['attrition_risk'].map(
        {'High': 0.40, 'Medium': 0.15, 'Low': 0.03}
    )
    df['expected_departures'] = df['departure_probability']
    return df


def supply_projection(df: pd.DataFrame) -> pd.DataFrame:
    records = []
    for (emirate, spec), grp in df.groupby(['emirate', 'specialization']):
        records.append({
            'emirate':                emirate,
            'specialization':         spec,
            'current_nurses':         len(grp),
            'expected_departures_3m': round(grp['expected_departures'].sum(), 1),
            'projected_nurses_3m':    round(len(grp) - grp['expected_departures'].sum(), 1),
            'high_risk_nurses':       int((grp['attrition_risk'] == 'High').sum()),
            'medium_risk_nurses':     int((grp['attrition_risk'] == 'Medium').sum()),
        })
    return pd.DataFrame(records).sort_values(['emirate', 'specialization'])
