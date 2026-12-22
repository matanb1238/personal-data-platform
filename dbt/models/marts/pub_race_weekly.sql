-- Public slice of fct_weekly_training for the race site: the ONLY model whose rows leave this machine.
-- Contract: race-site/wix/collections.md. Weekly totals only, from the block start to the current week.
-- No heart rate, no per-run rows, nothing joined in from other sources.
select
    strftime(week_start, '%Y-%m-%d')            as wix_id,
    week_start,
    cast(runs as integer)                       as runs,
    cast(distance_km as double)                 as distance_km,
    cast(duration_min as double)                as duration_min,
    cast(longest_run_km as double)              as longest_run_km,  -- null in weeks without runs
    pace_min_km
from {{ ref('fct_weekly_training') }}
where week_start >= cast('{{ var("race_block_start") }}' as date)
