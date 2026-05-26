import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parents[1]))

from sqlalchemy import text
from config.db_config import get_engine


def main():
    engine = get_engine()
    sql = Path(__file__).parent / 'sql' / '01_create_tables.sql'
    statements = sql.read_text(encoding='utf-8')

    with engine.begin() as conn:
        for stmt in statements.split(';'):
            # strip whitespace and comment-only blocks
            clean = '\n'.join(
                line for line in stmt.splitlines()
                if line.strip() and not line.strip().startswith('--')
            ).strip()
            if clean:
                conn.execute(text(clean))

    with engine.connect() as conn:
        tables = conn.execute(text("""
            SELECT table_name
            FROM   information_schema.tables
            WHERE  table_schema = 'dardoc_ops'
            ORDER  BY table_name
        """)).fetchall()
        print("Tables in dardoc_ops:")
        for t in tables:
            print(f"  {t[0]}")


if __name__ == '__main__':
    main()
