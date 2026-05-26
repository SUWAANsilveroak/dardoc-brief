import pandas as pd
from sqlalchemy import Engine, text


def truncate_all(engine: Engine, schema: str = 'dardoc_ops') -> None:
    # PostgreSQL requires all FK-linked tables in a single TRUNCATE statement
    tables = ', '.join(
        f'{schema}.{t}' for t in ['bookings', 'pricing', 'nurses', 'customers', 'services']
    )
    with engine.begin() as conn:
        conn.execute(text(f'TRUNCATE {tables}'))


def load_table(df: pd.DataFrame, table_name: str, engine: Engine, schema: str = 'dardoc_ops') -> int:
    df.to_sql(
        name=table_name,
        con=engine,
        schema=schema,
        if_exists='append',
        index=False,
        method='multi',
        chunksize=500,
    )
    with engine.connect() as conn:
        count = conn.execute(text(f'SELECT COUNT(*) FROM {schema}.{table_name}')).scalar()
    return count
