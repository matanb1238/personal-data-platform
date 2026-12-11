-- One row per day: hill score and its two parts.
select
    cast(calendarDate as date)                          as day,
    cast(overallScore as integer)                       as hill_score,
    cast(strengthScore as integer)                      as hill_strength_score,
    cast(enduranceScore as integer)                     as hill_endurance_score,
    _loaded_at
from {{ source('raw', 'garmin_hill_score') }}
