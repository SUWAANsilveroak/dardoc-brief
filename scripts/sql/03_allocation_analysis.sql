SET search_path TO dardoc_ops;

-- 1. Service -> required specialization mapping
CREATE OR REPLACE VIEW vw_svc_spec_map AS
SELECT service_name, required_specialization
FROM (VALUES
    ('Home Nursing - Standard',   'General Nursing'),
    ('Home Nursing - Overnight',  'General Nursing'),
    ('IV Drip Therapy',           'IV Therapy'),
    ('IV Drip Therapy - Premium', 'IV Therapy'),
    ('Blood Test at Home',        'General Nursing'),
    ('Full Lab Panel',            'General Nursing'),
    ('Physiotherapy - Standard',  'Physiotherapy'),
    ('Physiotherapy - Extended',  'Physiotherapy'),
    ('Doctor Home Visit',         'General Nursing'),
    ('Pediatric Nursing',         'Pediatric')
) AS t(service_name, required_specialization);

-- 2. Monthly demand by emirate x required specialization
CREATE OR REPLACE VIEW vw_demand_by_spec AS
SELECT
    DATE_TRUNC('month', b.booking_date)::DATE                                   AS demand_month,
    b.emirate,
    m.required_specialization,
    COUNT(*)                                                                      AS total_bookings,
    COUNT(*) FILTER (WHERE b.status NOT IN ('cancelled', 'pending'))              AS active_bookings,
    COALESCE(SUM(b.total_amount_aed) FILTER (WHERE b.status = 'completed'), 0)   AS revenue_aed
FROM   bookings b
JOIN   services s USING (service_id)
JOIN   vw_svc_spec_map m ON s.service_name = m.service_name
GROUP  BY 1, 2, 3;

-- 3. Active nurse headcount by emirate x specialization
CREATE OR REPLACE VIEW vw_nurse_supply AS
SELECT
    emirate,
    specialization,
    COUNT(*)                                                                       AS nurse_count,
    ROUND(AVG(years_exp), 1)                                                       AS avg_years_exp,
    ROUND(
        AVG(EXTRACT(EPOCH FROM (NOW() - joined_date::TIMESTAMPTZ)) / 86400 / 365.25)
    , 1)                                                                           AS avg_tenure_years
FROM   nurses
WHERE  status = 'active'
GROUP  BY emirate, specialization;

-- 4. Demand vs supply gap (last 3 months of available data)
--    Thresholds: DEFICIT > 12 bookings/nurse/month | SURPLUS < 5
CREATE OR REPLACE VIEW vw_demand_supply_gap AS
WITH last3 AS (
    SELECT (DATE_TRUNC('month', MAX(booking_date)) - INTERVAL '2 months')::DATE AS cutoff
    FROM   bookings
),
recent_demand AS (
    SELECT  d.emirate,
            d.required_specialization,
            ROUND(AVG(d.active_bookings), 1)                    AS avg_monthly_demand,
            ROUND(SUM(d.revenue_aed) / 3.0, 0)                  AS avg_monthly_revenue_aed
    FROM    vw_demand_by_spec d, last3
    WHERE   d.demand_month >= last3.cutoff
    GROUP   BY d.emirate, d.required_specialization
),
supply AS (
    SELECT emirate, specialization, nurse_count, avg_years_exp
    FROM   vw_nurse_supply
)
SELECT
    COALESCE(d.emirate,                 s.emirate)        AS emirate,
    COALESCE(d.required_specialization, s.specialization) AS specialization,
    COALESCE(d.avg_monthly_demand,  0)                    AS avg_monthly_demand,
    COALESCE(d.avg_monthly_revenue_aed, 0)                AS avg_monthly_revenue_aed,
    COALESCE(s.nurse_count,         0)                    AS nurse_supply,
    COALESCE(s.avg_years_exp,       0)                    AS avg_years_exp,
    ROUND(
        COALESCE(d.avg_monthly_demand, 0)
        / NULLIF(COALESCE(s.nurse_count, 0), 0)
    , 1)                                                  AS bookings_per_nurse_pm,
    CASE
        WHEN COALESCE(s.nurse_count,        0) = 0 THEN 'NO_SUPPLY'
        WHEN COALESCE(d.avg_monthly_demand, 0) = 0 THEN 'NO_DEMAND'
        WHEN COALESCE(d.avg_monthly_demand, 0)
             / COALESCE(s.nurse_count, 1)      > 12 THEN 'DEFICIT'
        WHEN COALESCE(d.avg_monthly_demand, 0)
             / COALESCE(s.nurse_count, 1)      < 5  THEN 'SURPLUS'
        ELSE 'BALANCED'
    END                                                   AS allocation_status
FROM   recent_demand d
FULL OUTER JOIN supply s
    ON  d.emirate = s.emirate
    AND d.required_specialization = s.specialization
ORDER  BY emirate, specialization;

-- 5. Time-slot performance: completion / no-show / cancel rates
CREATE OR REPLACE VIEW vw_timeslot_performance AS
SELECT
    CASE
        WHEN EXTRACT(HOUR FROM scheduled_start) BETWEEN 8  AND 11 THEN 'morning (8-12)'
        WHEN EXTRACT(HOUR FROM scheduled_start) BETWEEN 12 AND 16 THEN 'afternoon (12-17)'
        WHEN EXTRACT(HOUR FROM scheduled_start) BETWEEN 17 AND 21 THEN 'evening (17-22)'
        ELSE 'other'
    END                                                                           AS time_slot,
    COUNT(*)                                                                       AS total_bookings,
    COUNT(*) FILTER (WHERE status = 'completed')                                   AS completed,
    COUNT(*) FILTER (WHERE status = 'no_show')                                     AS no_shows,
    COUNT(*) FILTER (WHERE status = 'cancelled')                                    AS cancelled,
    ROUND(COUNT(*) FILTER (WHERE status = 'completed')::NUMERIC / NULLIF(COUNT(*), 0) * 100, 1) AS completion_rate_pct,
    ROUND(COUNT(*) FILTER (WHERE status = 'no_show')::NUMERIC    / NULLIF(COUNT(*), 0) * 100, 1) AS no_show_rate_pct,
    ROUND(COUNT(*) FILTER (WHERE status = 'cancelled')::NUMERIC  / NULLIF(COUNT(*), 0) * 100, 1) AS cancellation_rate_pct
FROM   bookings
GROUP  BY 1
ORDER  BY total_bookings DESC;

-- 6. Day-of-week performance
CREATE OR REPLACE VIEW vw_dow_performance AS
SELECT
    TO_CHAR(booking_date, 'Day')                                                   AS day_name,
    EXTRACT(ISODOW FROM booking_date)::INT                                         AS dow_num,
    COUNT(*)                                                                        AS total_bookings,
    COUNT(*) FILTER (WHERE status = 'completed')                                    AS completed,
    ROUND(COUNT(*) FILTER (WHERE status = 'completed')::NUMERIC / NULLIF(COUNT(*), 0) * 100, 1) AS completion_rate_pct,
    ROUND(COUNT(*) FILTER (WHERE status = 'no_show')::NUMERIC   / NULLIF(COUNT(*), 0) * 100, 1) AS no_show_rate_pct,
    ROUND(COUNT(*) FILTER (WHERE status = 'cancelled')::NUMERIC / NULLIF(COUNT(*), 0) * 100, 1) AS cancellation_rate_pct
FROM   bookings
GROUP  BY 1, 2
ORDER  BY dow_num;

-- 7. Nurses with consistently low utilization (avg < 20% over all active months)
--    Depends on vw_nurse_monthly_utilization from Phase 2
CREATE OR REPLACE VIEW vw_low_util_nurses AS
SELECT
    n.nurse_id,
    n.full_name,
    n.emirate,
    n.specialization,
    n.years_exp,
    COUNT(u.activity_month)              AS months_active,
    ROUND(AVG(u.utilization_pct), 1)     AS avg_util_pct,
    SUM(u.bookings_in_month)             AS total_bookings,
    ROUND(SUM(u.actual_hours_worked), 1) AS total_actual_hours
FROM   nurses n
JOIN   vw_nurse_monthly_utilization u USING (nurse_id)
WHERE  n.status = 'active'
GROUP  BY n.nurse_id, n.full_name, n.emirate, n.specialization, n.years_exp
HAVING AVG(u.utilization_pct) < 20
ORDER  BY avg_util_pct ASC;
