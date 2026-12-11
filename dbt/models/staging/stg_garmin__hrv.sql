-- One row per night (dated by the morning it ends): overnight HRV and Garmin's status for it.
select
    cast(hrvSummary.calendarDate as date)               as day,
    cast(hrvSummary.lastNightAvg as integer)            as hrv_last_night_avg_ms,
    cast(hrvSummary.lastNight5MinHigh as integer)       as hrv_last_night_5min_high_ms,
    cast(hrvSummary.weeklyAvg as integer)               as hrv_weekly_avg_ms,
    lower(hrvSummary.status)                            as hrv_status,
    cast(hrvSummary.baseline.balancedLow as integer)    as hrv_baseline_low_ms,
    cast(hrvSummary.baseline.balancedUpper as integer)  as hrv_baseline_high_ms,
    _loaded_at
from {{ source('raw', 'garmin_hrv') }}
where hrvSummary.calendarDate is not null
