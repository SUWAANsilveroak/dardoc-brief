# DarDoc Operations Optimization

Portfolio project simulating nurse allocation, demand forecasting, and customer retention for a UAE healthtech marketplace.

## Setup
1. Install Python 3.11+, PostgreSQL 15+
2. Create database: `psql -U postgres -c "CREATE DATABASE dardoc;"`
3. Copy `.env.example` to `.env` and fill in credentials
4. `python -m venv venv && venv\Scripts\Activate.ps1`
5. `pip install -r requirements.txt`
6. `psql -U postgres -d dardoc -f scripts\sql\00_init_schema.sql`
7. `python scripts\00_test_connection.py`

## Project Phases
- Phase 0: Project setup
- Phase 1: Synthetic data generation
- Phase 2: ETL & analytics SQL
- Phase 3: Optimization rules
- Phase 4: Forecasting & churn models
- Phase 5: Dashboards
- Phase 6: Case study deliverable
