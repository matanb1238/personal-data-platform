-- Public slice for the race site: the ONLY model whose rows leave this machine.
-- Contract: race-site/wix/collections.md (v2). Weekly totals only, from var race_history_start (default: all history) to the current week.
-- No heart rate, no per-run rows, nothing about health. Per-run fields are only used to classify runs
-- before they are summed into the week.
with runs as (
    select
        *,
        date_trunc('week', activity_date) as week_start
    from {{ ref('stg_garmin__activities') }}
    where activity_type = 'running'
      and activity_date >= cast('{{ var("race_history_start") }}' as date)
),

ranked as (
    select *, row_number() over (partition by week_start order by distance_km desc) as rank_in_week
    from runs
),

-- long: the week's longest run, from 10 km. quality: avg pace faster than 5:35/km or a hard session
-- by Garmin's aerobic training effect (>= 3.5). Everything else: easy.
classed as (
    select
        *,
        case
            when rank_in_week = 1 and distance_km >= 10 then 'long'
            when pace_s_per_km < 335 or aerobic_training_effect >= 3.5 then 'quality'
            else 'easy'
        end as kind
    from ranked
),

per_week as (
    select
        week_start,
        sum(distance_km) filter (where kind = 'easy')                    as easy_km,
        sum(distance_km) filter (where kind = 'quality')                 as quality_km,
        sum(distance_km) filter (where kind = 'long')                    as long_km,
        sum(duration_s) filter (where kind = 'easy')
            / nullif(sum(distance_km) filter (where kind = 'easy'), 0)   as easy_pace_s
    from classed
    group by 1
),

-- Garmin's predicted half-marathon time, the last value in each week.
predictions as (
    select
        date_trunc('week', day)                as week_start,
        arg_max(pred_half_s, day)              as pred_half_s
    from {{ ref('stg_garmin__race_predictions') }}
    where pred_half_s is not null
    group by 1
)

select
    strftime(f.week_start, '%Y-%m-%d')            as wix_id,
    f.week_start,
    cast(f.runs as integer)                       as runs,
    cast(f.distance_km as double)                 as distance_km,
    cast(f.duration_min as double)                as duration_min,
    cast(f.longest_run_km as double)              as longest_run_km,  -- null in weeks without runs
    f.pace_min_km,
    round(coalesce(p.easy_km, 0), 2)              as easy_km,
    round(coalesce(p.quality_km, 0), 2)           as quality_km,
    round(coalesce(p.long_km, 0), 2)              as long_km,
    case when p.easy_pace_s > 0 then
        printf('%d:%02d', cast(floor(p.easy_pace_s / 60) as integer), cast(round(p.easy_pace_s) % 60 as integer))
    end                                           as easy_pace_min_km,
    cast(pr.pred_half_s as integer)               as pred_half_s
from {{ ref('fct_weekly_training') }} f
left join per_week p on p.week_start = f.week_start
left join predictions pr on pr.week_start = f.week_start
where f.week_start >= cast('{{ var("race_history_start") }}' as date)
