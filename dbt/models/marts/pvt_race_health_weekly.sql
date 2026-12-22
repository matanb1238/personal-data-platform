-- Weekly running physiology for the race site's health page (Wix collection HealthWeekly,
-- readable by anyone since Dec 22, at Matan's request). Heart rate per week, heart rate on easy runs against their pace
-- (same pace at a lower HR = fitter), cadence, and minutes in each HR zone.
-- hrTimeInZone_1..5 come from the raw activities; verify the names with DESCRIBE before the first build.
with runs as (
    select
        a.*,
        date_trunc('week', a.activity_date)     as week_start,
        z.hrTimeInZone_1 as z1_s, z.hrTimeInZone_2 as z2_s, z.hrTimeInZone_3 as z3_s,
        z.hrTimeInZone_4 as z4_s, z.hrTimeInZone_5 as z5_s
    from {{ ref('stg_garmin__activities') }} a
    left join {{ source('raw', 'garmin_activities') }} z on z.activityId = a.activity_id
    where a.activity_type = 'running'
      and a.activity_date >= cast('{{ var("race_history_start") }}' as date)
),

easy as (
    -- the same easy definition as pub_race_weekly: not the week's long run, not quality
    select *
    from (
        select *, row_number() over (partition by week_start order by distance_km desc) as rk from runs
    )
    where not (rk = 1 and distance_km >= 10)
      and not (pace_s_per_km < 335 or coalesce(aerobic_training_effect, 0) >= 3.5)
)

select
    strftime(r.week_start, '%Y-%m-%d')                                          as wix_id,
    r.week_start,
    cast(round(sum(r.avg_hr * r.duration_s) / nullif(sum(r.duration_s), 0)) as integer) as avg_hr,
    cast(round(avg(r.avg_cadence_spm)) as integer)                              as cadence_spm,
    round(sum(r.z1_s) / 60, 1) as z1_min,
    round(sum(r.z2_s) / 60, 1) as z2_min,
    round(sum(r.z3_s) / 60, 1) as z3_min,
    round(sum(r.z4_s) / 60, 1) as z4_min,
    round(sum(r.z5_s) / 60, 1) as z5_min,
    max(e.easy_hr)                                                              as easy_avg_hr,
    max(e.easy_pace_s)                                                          as easy_pace_s
from runs r
left join (
    select
        week_start,
        cast(round(sum(avg_hr * duration_s) / nullif(sum(duration_s), 0)) as integer) as easy_hr,
        cast(round(sum(duration_s) / nullif(sum(distance_km), 0)) as integer)         as easy_pace_s
    from easy group by 1
) e on e.week_start = r.week_start
group by r.week_start
