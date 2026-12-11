-- One row per day: the morning readiness score (the reading taken at wake-up).
-- Garmin also logs realtime updates through the day; if a day has no wake-up reading,
-- its earliest reading is used instead.
with readings as (
    select
        cast(calendarDate as date)                          as day,
        cast(timestampLocal as timestamp)                   as measured_at_local,
        inputContext                                        as input_context,
        cast(score as integer)                              as readiness_score,
        level                                               as readiness_level,
        cast(sleepScore as integer)                         as sleep_score,
        cast(recoveryTime as integer)                       as recovery_time_min,
        cast(hrvWeeklyAverage as integer)                   as hrv_weekly_avg_ms,
        cast(acuteLoad as integer)                          as acute_load,
        cast(sleepScoreFactorPercent as integer)            as sleep_factor_pct,
        cast(recoveryTimeFactorPercent as integer)          as recovery_factor_pct,
        cast(hrvFactorPercent as integer)                   as hrv_factor_pct,
        cast(acwrFactorPercent as integer)                  as acwr_factor_pct,
        cast(stressHistoryFactorPercent as integer)         as stress_history_factor_pct,
        cast(sleepHistoryFactorPercent as integer)          as sleep_history_factor_pct,
        _loaded_at
    from {{ source('raw', 'garmin_training_readiness') }}
)

select * exclude (input_context)
from readings
qualify row_number() over (
    partition by day
    order by (input_context = 'AFTER_WAKEUP_RESET') desc, measured_at_local
) = 1
