-- One row per ISO week (Monday start) from the first run to the current week, weeks without runs included.
with runs as (
    select * from {{ ref('stg_garmin__activities') }}
    where activity_type = 'running'
),

weeks as (
    select cast(week_start as date) as week_start
    from range(
        (select date_trunc('week', min(activity_date)) from runs),
        date_trunc('week', current_date) + interval 1 week,
        interval 1 week
    ) as t(week_start)
),

per_week as (
    select
        date_trunc('week', activity_date)                       as week_start,
        count(*)                                                as runs,
        sum(distance_km)                                        as distance_km,
        sum(duration_s)                                         as duration_s,
        max(distance_km)                                        as longest_run_km,
        sum(avg_hr * duration_s) / nullif(sum(duration_s), 0)   as avg_hr  -- weighted by time
    from runs
    group by 1
)

select
    w.week_start,
    coalesce(p.runs, 0)                                         as runs,
    round(coalesce(p.distance_km, 0), 2)                        as distance_km,
    round(coalesce(p.duration_s, 0) / 60, 1)                    as duration_min,
    round(p.longest_run_km, 2)                                  as longest_run_km,
    round(p.duration_s / nullif(p.distance_km, 0))              as pace_s_per_km,
    case when p.distance_km > 0 then
        printf('%d:%02d', cast(floor(p.duration_s / p.distance_km / 60) as integer),
                          cast(round(p.duration_s / p.distance_km) % 60 as integer))
    end                                                         as pace_min_km,
    cast(round(p.avg_hr) as integer)                            as avg_hr
from weeks w
left join per_week p on p.week_start = w.week_start
