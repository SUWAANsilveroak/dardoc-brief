import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parents[1]))

from config.db_config import get_engine
from sqlalchemy import text


def test_connection():
    engine = get_engine()
    with engine.connect() as conn:
        version = conn.execute(text("SELECT version();")).scalar()
        schema = conn.execute(text("SHOW search_path;")).scalar()
        print(f"Connected to: {version}")
        print(f"Active schema: {schema}")


if __name__ == "__main__":
    test_connection()
