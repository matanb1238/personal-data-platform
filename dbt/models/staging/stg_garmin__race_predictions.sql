-- One row per day: predicted race times, in seconds.
select
    cast(calendarDate as date)                          as day,
    cast(time5K as integer)                             as pred_5k_s,
    cast(time10K as integer)                            as pred_10k_s,
    cast(timeHalfMarathon as integer)                   as pred_half_s,
    cast(timeMarathon as integer)                       as pred_marathon_s,
    _loaded_at
from {{ source('raw', 'garmin_race_predictions') }}
