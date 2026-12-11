-- One row per day: energy charged and drained, plus the day's highest and lowest level.
-- bodyBatteryValuesArray holds [timestamp_ms, level] pairs through the day.
with days as (
    select
        cast(date as date)                                  as day,
        cast(charged as integer)                            as body_battery_charged,
        cast(drained as integer)                            as body_battery_drained,
        list_filter(list_transform(bodyBatteryValuesArray, lambda v: v[2]), lambda x: x is not null) as levels,
        _loaded_at
    from {{ source('raw', 'garmin_body_battery') }}
)

select
    day,
    body_battery_charged,
    body_battery_drained,
    cast(list_max(levels) as integer)                       as body_battery_high,
    cast(list_min(levels) as integer)                       as body_battery_low,
    _loaded_at
from days
