-- One row per lactate-threshold update per metric (speed, heart_rate, power).
-- Speed is stored by Garmin in tenths of m/s (0.36 = 3.6 m/s); it is converted to pace here.
select
    cast("from" as date)                                as day,
    metric,
    cast(value as double)                               as raw_value,
    case metric
        when 'speed' then round(1000 / (value * 10))    -- s per km
        else round(value)
    end                                                 as value,
    case metric
        when 'speed' then 's_per_km'
        when 'heart_rate' then 'bpm'
        when 'power' then 'w'
    end                                                 as unit,
    _loaded_at
from {{ source('raw', 'garmin_lactate_threshold') }}
