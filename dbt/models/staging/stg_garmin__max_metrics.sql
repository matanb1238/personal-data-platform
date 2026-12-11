-- One row per VO2max measurement (Garmin only measures on some days, e.g. after outdoor runs).
select
    cast(generic.calendarDate as date)                  as day,
    cast(generic.vo2MaxPreciseValue as double)          as vo2max,
    lower(generic.sport)                                as sport,
    _loaded_at
from {{ source('raw', 'garmin_max_metrics') }}
where generic.vo2MaxPreciseValue is not null
