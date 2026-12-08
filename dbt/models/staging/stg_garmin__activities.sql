-- One row per Garmin activity: renamed, typed, rounded. No filtering here.
select
    activityId                                           as activity_id,
    activityName                                         as activity_name,
    activityType.typeKey                                 as activity_type,
    startTimeLocal                                       as started_at_local,
    startTimeGMT                                         as started_at_utc,
    cast(startTimeLocal as date)                         as activity_date,
    round(distance / 1000, 3)                            as distance_km,
    round(duration, 1)                                   as duration_s,
    round(movingDuration, 1)                             as moving_duration_s,
    case when distance > 0
         then round(duration / (distance / 1000), 1) end as pace_s_per_km,
    cast(averageHR as integer)                           as avg_hr,
    cast(maxHR as integer)                               as max_hr,
    cast(round(calories) as integer)                     as calories,
    round(elevationGain, 1)                              as elevation_gain_m,
    round(averageRunningCadenceInStepsPerMinute, 1)      as avg_cadence_spm,
    round(aerobicTrainingEffect, 1)                      as aerobic_training_effect,  -- raw is float noise like 3.5999999
    cast(vO2MaxValue as integer)                         as vo2max,
    dt                                                   as landed_dt,
    _loaded_at
from {{ source('raw', 'garmin_activities') }}
