-- One row per day: Garmin's training status and load balance as of that day.
-- The raw maps are keyed by device id, so they are read through JSON with a wildcard
-- ($.*) to stay independent of which watch recorded them.
with src as (
    select
        dt                                                              as day,
        json_extract(to_json(mostRecentTrainingStatus.latestTrainingStatusData), '$.*')[1]    as status,
        json_extract(to_json(mostRecentTrainingLoadBalance.metricsTrainingLoadBalanceDTOMap), '$.*')[1] as balance,
        mostRecentVO2Max.generic                                        as vo2,
        _loaded_at
    from {{ source('raw', 'garmin_training_status') }}
)

select
    day,
    -- e.g. MAINTAINING_2 -> maintaining (the suffix is only a text variant)
    lower(regexp_replace(status ->> 'trainingStatusFeedbackPhrase', '_\d+$', '')) as training_status,
    cast(status -> 'acuteTrainingLoadDTO' ->> 'dailyTrainingLoadAcute' as integer)   as acute_load,
    cast(status -> 'acuteTrainingLoadDTO' ->> 'dailyTrainingLoadChronic' as integer) as chronic_load,
    cast(status -> 'acuteTrainingLoadDTO' ->> 'dailyAcuteChronicWorkloadRatio' as double) as acwr,
    lower(status -> 'acuteTrainingLoadDTO' ->> 'acwrStatus')                         as acwr_status,
    round(cast(balance ->> 'monthlyLoadAerobicLow' as double))                      as monthly_load_aerobic_low,
    round(cast(balance ->> 'monthlyLoadAerobicHigh' as double))                     as monthly_load_aerobic_high,
    round(cast(balance ->> 'monthlyLoadAnaerobic' as double))                       as monthly_load_anaerobic,
    lower(regexp_replace(balance ->> 'trainingBalanceFeedbackPhrase', '_\d+$', '')) as load_balance,
    cast(vo2.vo2MaxPreciseValue as double)                                          as vo2max_latest,
    _loaded_at
from src
where status is not null
