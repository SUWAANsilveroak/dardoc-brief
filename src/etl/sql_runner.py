from pathlib import Path

from sqlalchemy import Engine, text


def run_sql_file(engine: Engine, sql_path: Path) -> int:
    """Execute all non-empty, non-comment statements in a SQL file. Returns statement count."""
    statements = sql_path.read_text(encoding='utf-8')
    count = 0
    with engine.begin() as conn:
        for stmt in statements.split(';'):
            clean = '\n'.join(
                line for line in stmt.splitlines()
                if line.strip() and not line.strip().startswith('--')
            ).strip()
            if clean:
                conn.execute(text(clean))
                count += 1
    return count
