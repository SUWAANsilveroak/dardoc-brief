SET search_path TO dardoc_ops;

-- 1. Monthly revenue: by month / emirate / service / tier
CREATE OR REPLACE VIEW vw_monthly_revenue AS
SELECT
    DATE_TRUNC('month', b.booking_date)::DATE                                AS revenue_month,
    b.emirate,
    s.category,
    s.service_name,
    p.tier,
    COUNT(*)                                                                  AS total_bookings,
    COUNT(*) FILTER (WHERE b.status = 'completed')                            AS completed_bookings,
    COUNT(*) FILTER (WHERE b.status = 'cancelled')                            AS cancelled_bookings,
    COUNT(*) FILTER (WHERE b.status = 'no_show')                              AS no_show_bookings,
    COALESCE(SUM(b.total_amount_aed) FILTER (WHERE b.status = 'completed'), 0) AS revenue_aed
FROM   bookings b
JOIN   services s USING (service_id)
JOIN   pricing  p USING (pricing_id)
GROUP  BY 1, 2, 3, 4, 5;

-- 2. Nurse lifetime performance summary
CREATE OR REPLACE VIEW vw_nurse_performance AS
SELECT
    n.nurse_id,
    n.full_name,
    n.emirate,
    n.specialization,
    n.years_exp,
    n.status                                                                   AS nurse_status,
    COUNT(b.booking_id)                                                        AS total_bookings,
    COUNT(b.booking_id) FILTER (WHERE b.status = 'completed')                  AS completed_bookings,
    COUNT(b.booking_id) FILTER (WHERE b.status = 'cancelled')                  AS cancelled_bookings,
    COUNT(b.booking_id) FILTER (WHERE b.status = 'no_show')                    AS no_show_bookings,
    COALESCE(SUM(b.total_amount_aed) FILTER (WHERE b.status = 'completed'), 0) AS total_revenue_aed,
    ROUND(
        COALESCE(AVG(
            EXTRACT(EPOCH FROM (b.actual_end - b.actual_start)) / 60.0
        ) FILTER (WHERE b.status = 'completed'), 0)
    , 1)                                                                        AS avg_actual_duration_mins,
    ROUND(
        COUNT(b.booking_id) FILTER (WHERE b.status = 'completed')::NUMERIC
        / NULLIF(
            COUNT(b.booking_id) FILTER (WHERE b.status IN ('completed', 'cancelled', 'no_show')), 0
          ) * 100
    , 1)                                                                        AS fulfillment_rate_pct
FROM   nurses n
LEFT JOIN bookings b USING (nurse_id)
GROUP  BY n.nurse_id, n.full_name, n.emirate, n.specialization, n.years_exp, n.status;

-- 3. Nurse monthly utilization
--    utilization_pct = actual_hours_worked / (active_days * 8 assumed capacity) * 100
CREATE OR REPLACE VIEW vw_nurse_monthly_utilization AS
SELECT
    n.nurse_id,
    n.full_name,
    n.emirate,
    n.specialization,
    DATE_TRUNC('month', b.booking_date)::DATE                                  AS activity_month,
    COUNT(b.booking_id)                                                        AS bookings_in_month,
    COUNT(b.booking_id) FILTER (WHERE b.status = 'completed')                  AS completed_in_month,
    ROUND(
        COALESCE(SUM(
            EXTRACT(EPOCH FROM (b.actual_end - b.actual_start)) / 3600.0
        ) FILTER (WHERE b.status = 'completed'), 0)
    , 2)                                                                        AS actual_hours_worked,
    ROUND(
        COALESCE(SUM(
            EXTRACT(EPOCH FROM (b.scheduled_end - b.scheduled_start)) / 3600.0
        ), 0)
    , 2)                                                                        AS scheduled_hours,
    COUNT(DISTINCT b.booking_date)                                             AS active_days,
    ROUND(
        COALESCE(SUM(
            EXTRACT(EPOCH FROM (b.actual_end - b.actual_start)) / 3600.0
        ) FILTER (WHERE b.status = 'completed'), 0)
        / NULLIF(COUNT(DISTINCT b.booking_date) * 8.0, 0) * 100
    , 1)                                                                        AS utilization_pct
FROM   nurses n
JOIN   bookings b USING (nurse_id)
GROUP  BY n.nurse_id, n.full_name, n.emirate, n.specialization,
          DATE_TRUNC('month', b.booking_date)::DATE;

-- 4. Cancellation rate by month / emirate / service
CREATE OR REPLACE VIEW vw_cancellation_rate AS
SELECT
    DATE_TRUNC('month', b.booking_date)::DATE                         AS booking_month,
    b.emirate,
    s.service_name,
    s.category,
    COUNT(*)                                                           AS total_bookings,
    COUNT(*) FILTER (WHERE b.status = 'cancelled')                     AS cancelled_bookings,
    ROUND(
        COUNT(*) FILTER (WHERE b.status = 'cancelled')::NUMERIC
        / NULLIF(COUNT(*), 0) * 100
    , 1)                                                               AS cancellation_rate_pct
FROM   bookings b
JOIN   services s USING (service_id)
GROUP  BY 1, 2, 3, 4;

-- 5. Cancellation reason breakdown
CREATE OR REPLACE VIEW vw_cancellation_reasons AS
SELECT
    DATE_TRUNC('month', b.booking_date)::DATE                          AS cancel_month,
    b.emirate,
    s.service_name,
    b.cancellation_reason,
    COUNT(*)                                                            AS cancelled_count,
    ROUND(
        COUNT(*)::NUMERIC
        / NULLIF(SUM(COUNT(*)) OVER (PARTITION BY DATE_TRUNC('month', b.booking_date)::DATE, b.emirate), 0)
        * 100
    , 1)                                                                AS pct_of_emirate_month
FROM   bookings b
JOIN   services s USING (service_id)
WHERE  b.status = 'cancelled'
GROUP  BY 1, 2, 3, 4;

-- 6. Customer lifetime activity (basis for churn / retention modelling in Phase 4)
CREATE OR REPLACE VIEW vw_customer_activity AS
SELECT
    c.customer_id,
    c.full_name,
    c.emirate,
    c.age_group,
    c.nationality,
    DATE_TRUNC('month', c.signup_date)::DATE                           AS signup_cohort,
    COUNT(b.booking_id)                                                AS total_bookings,
    COUNT(b.booking_id) FILTER (WHERE b.status = 'completed')          AS completed_bookings,
    MIN(b.booking_date)                                                AS first_booking_date,
    MAX(b.booking_date)                                                AS last_booking_date,
    COUNT(DISTINCT DATE_TRUNC('month', b.booking_date))                AS active_months,
    COALESCE(SUM(b.total_amount_aed) FILTER (WHERE b.status = 'completed'), 0) AS lifetime_value_aed
FROM   customers c
LEFT JOIN bookings b USING (customer_id)
GROUP  BY c.customer_id, c.full_name, c.emirate, c.age_group, c.nationality,
          DATE_TRUNC('month', c.signup_date)::DATE;

-- 7. Cohort retention: months_since_first = 0 is acquisition month
CREATE OR REPLACE VIEW vw_cohort_retention AS
WITH first_booking AS (
    SELECT customer_id,
           DATE_TRUNC('month', MIN(booking_date))::DATE AS cohort_month
    FROM   bookings
    WHERE  status IN ('completed', 'confirmed', 'no_show')
    GROUP  BY customer_id
),
monthly_activity AS (
    SELECT DISTINCT
           customer_id,
           DATE_TRUNC('month', booking_date)::DATE AS activity_month
    FROM   bookings
    WHERE  status IN ('completed', 'confirmed', 'no_show')
)
SELECT
    f.cohort_month,
    (
        EXTRACT(YEAR  FROM AGE(ma.activity_month, f.cohort_month)) * 12 +
        EXTRACT(MONTH FROM AGE(ma.activity_month, f.cohort_month))
    )::INT                                         AS months_since_first,
    COUNT(DISTINCT ma.customer_id)                 AS active_customers
FROM   first_booking f
JOIN   monthly_activity ma USING (customer_id)
WHERE  ma.activity_month >= f.cohort_month
GROUP  BY 1, 2
ORDER  BY 1, 2;

-- 8. Service demand trend: monthly volume + revenue per service/emirate
CREATE OR REPLACE VIEW vw_service_demand_trend AS
SELECT
    DATE_TRUNC('month', b.booking_date)::DATE                         AS demand_month,
    s.category,
    s.service_name,
    b.emirate,
    COUNT(*)                                                           AS total_bookings,
    COUNT(*) FILTER (WHERE b.status = 'completed')                     AS completed_bookings,
    ROUND(SUM(b.total_amount_aed) FILTER (WHERE b.status = 'completed'), 2) AS revenue_aed,
    ROUND(AVG(b.total_amount_aed), 2)                                  AS avg_booking_value_aed
FROM   bookings b
JOIN   services s USING (service_id)
GROUP  BY 1, 2, 3, 4;
