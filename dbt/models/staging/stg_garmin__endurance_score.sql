-- One row per day: Garmin's endurance score as of that day.
select
    cast(enduranceScoreDTO.calendarDate as date)        as day,
    cast(enduranceScoreDTO.overallScore as integer)     as endurance_score,
    cast(enduranceScoreDTO.classification as integer)   as endurance_class,  -- Garmin's 0-6 scale
    _loaded_at
from {{ source('raw', 'garmin_endurance_score') }}
where enduranceScoreDTO.overallScore is not null
