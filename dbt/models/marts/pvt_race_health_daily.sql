-- Health slice for the race site health page (Wix HealthDaily, readable by anyone since Dec 22 at his request).
-- HealthDaily, which only Matan's own member account can read (read = SITE_MEMBER_AUTHOR,
-- every item owned by his member id). The exporter refuses to write if that permission is not set.
-- One row per day from the block start: recovery, sleep, HRV, resting HR, load, and the day's km.
with daily as (
    select * from {{ ref('fct_daily_fitness') }}
    where day >= cast('{{ var("race_block_start") }}' as date) and day <= current_date
),

-- Resting HR from the raw daily stats (no staging model yet). Verify the column names with
-- `DESCRIBE raw.garmin_daily_stats` before the first build.
resting as (
    select
        cast(calendarDate as date)              as day,
        cast(max(restingHeartRate) as integer)  as resting_hr
    from {{ source('raw', 'garmin_daily_stats') }}
    group by 1
)

select
    strftime(d.day, '%Y-%m-%d')                 as wix_id,
    d.day,
    d.run_km,
    r.resting_hr,
    d.hrv_last_night_avg_ms                     as hrv_ms,
    d.hrv_weekly_avg_ms                         as hrv_week_avg_ms,
    d.hrv_status,
    d.sleep_score,
    d.readiness_score,
    d.body_battery_high,
    d.body_battery_low,
    d.acute_load,
    d.chronic_load,
    round(d.acwr, 2)                            as acwr,
    d.vo2max
from daily d
left join resting r on r.day = d.day
