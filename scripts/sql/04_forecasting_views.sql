SET search_path TO dardoc_ops;

-- 1. Monthly demand time series (clean aggregate for forecasting)
CREATE OR REPLACE VIEW vw_demand_timeseries AS
SELECT
    DATE_TRUNC('month', booking_date)::DATE                                    AS month,
    emirate,
    COUNT(*)                                                                    AS total_bookings,
    COUNT(*) FILTER (WHERE status NOT IN ('cancelled', 'pending'))              AS active_bookings,
    COALESCE(SUM(total_amount_aed) FILTER (WHERE status = 'completed'), 0)     AS revenue_aed
FROM   bookings
GROUP  BY 1, 2
ORDER  BY 1, 2;

-- 2. Customer RFM features for churn scoring
--    ref_date = max booking date in dataset (avoids CURRENT_DATE skew)
CREATE OR REPLACE VIEW vw_customer_rfm AS
WITH ref AS (
    SELECT MAX(booking_date) AS ref_date FROM bookings
),
activity AS (
    SELECT
        customer_id,
        MAX(booking_date)                                                            AS last_booking_date,
        COUNT(*) FILTER (WHERE status = 'completed')                                AS completed_bookings,
        COUNT(*)                                                                     AS total_bookings,
        COALESCE(SUM(total_amount_aed) FILTER (WHERE status = 'completed'), 0)      AS ltv_aed,
        COUNT(DISTINCT DATE_TRUNC('month', booking_date))                           AS active_months,
        COUNT(*) FILTER (WHERE status IN ('cancelled', 'no_show'))                  AS bad_bookings
    FROM   bookings
    GROUP  BY customer_id
),
last_status AS (
    SELECT DISTINCT ON (customer_id)
        customer_id,
        status AS last_booking_status
    FROM   bookings
    ORDER  BY customer_id, booking_date DESC
)
SELECT
    a.customer_id,
    c.full_name,
    c.emirate,
    c.age_group,
    a.last_booking_date,
    (r.ref_date - a.last_booking_date)                                              AS recency_days,
    a.completed_bookings,
    a.total_bookings,
    a.ltv_aed,
    a.active_months,
    ROUND(a.completed_bookings::NUMERIC / NULLIF(a.active_months, 0), 2)            AS bookings_per_month,
    a.bad_bookings,
    ROUND(a.bad_bookings::NUMERIC / NULLIF(a.total_bookings, 0) * 100, 1)           AS bad_booking_pct,
    ls.last_booking_status
FROM   activity a
JOIN   customers   c  USING (customer_id)
JOIN   last_status ls USING (customer_id)
CROSS  JOIN ref r;

-- 3. Nurse attrition risk features
--    avg_util_pct drives risk score — tenure_years and years_exp are secondary signals
CREATE OR REPLACE VIEW vw_nurse_attrition_risk AS
WITH util AS (
    SELECT
        nurse_id,
        ROUND(AVG(utilization_pct), 1)     AS avg_util_pct,
        COUNT(activity_month)              AS months_active,
        COALESCE(SUM(bookings_in_month), 0) AS total_bookings
    FROM   vw_nurse_monthly_utilization
    GROUP  BY nurse_id
)
SELECT
    n.nurse_id,
    n.full_name,
    n.emirate,
    n.specialization,
    n.years_exp,
    ROUND(
        EXTRACT(EPOCH FROM (NOW() - n.joined_date::TIMESTAMPTZ)) / 86400 / 365.25
    , 1)                                   AS tenure_years,
    COALESCE(u.avg_util_pct,    0)         AS avg_util_pct,
    COALESCE(u.total_bookings,  0)         AS total_bookings,
    COALESCE(u.months_active,   0)         AS months_active
FROM   nurses n
LEFT   JOIN util u USING (nurse_id)
WHERE  n.status = 'active';
