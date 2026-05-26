import sys
from pathlib import Path
sys.path.append(str(Path(__file__).resolve().parents[1]))

from sqlalchemy import text

from config.db_config import get_engine
from src.data_generation.generators import (
    generate_services,
    generate_pricing,
    generate_nurses,
    generate_customers,
    generate_bookings,
)
from src.data_generation.loader import truncate_all, load_table


def main() -> None:
    engine = get_engine()

    print("Resetting tables...")
    truncate_all(engine)

    print("Generating services ...", end=' ', flush=True)
    services_df = generate_services()
    n = load_table(services_df, 'services', engine)
    print(f"{n} rows")

    print("Generating pricing  ...", end=' ', flush=True)
    pricing_df = generate_pricing(services_df)
    n = load_table(pricing_df, 'pricing', engine)
    print(f"{n} rows")

    print("Generating nurses   ...", end=' ', flush=True)
    nurses_df = generate_nurses(200)
    n = load_table(nurses_df, 'nurses', engine)
    print(f"{n} rows")

    print("Generating customers...", end=' ', flush=True)
    customers_df = generate_customers(2000)
    n = load_table(customers_df, 'customers', engine)
    print(f"{n} rows")

    print("Generating bookings (12 months)...", end=' ', flush=True)
    bookings_df = generate_bookings(customers_df, nurses_df, services_df, pricing_df)
    n = load_table(bookings_df, 'bookings', engine)
    print(f"{n} rows")

    # ── Validation ──────────────────────────────────────────────────────────
    print("\n--- Validation ---")
    with engine.connect() as conn:

        dr = conn.execute(text("""
            SELECT MIN(booking_date), MAX(booking_date), COUNT(*)
            FROM   dardoc_ops.bookings
        """)).fetchone()
        print(f"Date range    : {dr[0]}  to  {dr[1]}")
        print(f"Total bookings: {dr[2]}")

        print("\nStatus distribution:")
        rows = conn.execute(text("""
            SELECT status,
                   COUNT(*)                                                    AS cnt,
                   ROUND(COUNT(*) * 100.0 / SUM(COUNT(*)) OVER (), 1)         AS pct
            FROM   dardoc_ops.bookings
            GROUP  BY status
            ORDER  BY cnt DESC
        """)).fetchall()
        for r in rows:
            print(f"  {r[0]:<12s}  {r[1]:>5}  ({r[2]}%)")

        print("\nRevenue by emirate (completed only):")
        rows = conn.execute(text("""
            SELECT emirate,
                   COUNT(*)                        AS bookings,
                   ROUND(SUM(total_amount_aed))    AS revenue_aed
            FROM   dardoc_ops.bookings
            WHERE  status = 'completed'
            GROUP  BY emirate
            ORDER  BY revenue_aed DESC
        """)).fetchall()
        for r in rows:
            print(f"  {r[0]:<15s}  {r[1]:>5} bookings   AED {r[2]:>10,}")

        print("\nTop 5 services by booking count:")
        rows = conn.execute(text("""
            SELECT s.service_name, COUNT(*) AS cnt
            FROM   dardoc_ops.bookings b
            JOIN   dardoc_ops.services s USING (service_id)
            GROUP  BY s.service_name
            ORDER  BY cnt DESC
            LIMIT  5
        """)).fetchall()
        for r in rows:
            print(f"  {r[0]:<35s}  {r[1]:>5}")


if __name__ == '__main__':
    main()
