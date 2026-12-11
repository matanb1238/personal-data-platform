-- One row per day from the first fitness reading to today: readiness, recovery and fitness
-- in one place, with the day's training (running km) and sleep beside them.
-- Values Garmin only updates now and then (VO2max, lactate threshold) are carried forward:
-- each day shows the latest known value, so "VO2max on 12-10" means "as known on 12-10".
with readiness as (select * from {{ ref('stg_garmin__training_readiness') }}),
hrv        as (select * from {{ ref('stg_garmin__hrv') }}),
battery    as (select * from {{ ref('stg_garmin__body_battery') }}),
status     as (select * from {{ ref('stg_garmin__training_status') }}),
vo2        as (select day, max(vo2max) as vo2max from {{ ref('stg_garmin__max_metrics') }} group by day),
endurance  as (select * from {{ ref('stg_garmin__endurance_score') }}),
hills      as (select * from {{ ref('stg_garmin__hill_score') }}),
races      as (select * from {{ ref('stg_garmin__race_predictions') }}),
lactate    as (
    select
        day,
        max(case when metric = 'speed' then value end)      as lt_pace_s_per_km,
        max(case when metric = 'heart_rate' then value end) as lt_hr
    from {{ ref('stg_garmin__lactate_threshold') }}
    group by day
),
runs as (
    select activity_date as day, round(sum(distance_km), 2) as run_km
    from {{ ref('stg_garmin__activities') }}
    where activity_type = 'running'
    group by 1
),

spine as (
    select cast(range as date) as day
    from range(
        (select least(min(day), (select min(day) from hrv)) from readiness),
        current_date + interval 1 day,
        interval 1 day
    )
),

joined as (
    select
        s.day,
        r.readiness_score,
        r.readiness_level,
        r.sleep_score,
        r.recovery_time_min,
        h.hrv_last_night_avg_ms,
        h.hrv_weekly_avg_ms,
        h.hrv_status,
        b.body_battery_high,
        b.body_battery_low,
        b.body_battery_charged,
        b.body_battery_drained,
        st.training_status,
        st.acute_load,
        st.chronic_load,
        st.acwr,
        st.load_balance,
        e.endurance_score,
        hl.hill_score,
        rc.pred_5k_s,
        rc.pred_10k_s,
        rc.pred_half_s,
        rc.pred_marathon_s,
        coalesce(v.vo2max, st.vo2max_latest)               as vo2max_measured,
        l.lt_pace_s_per_km                                 as lt_pace_measured,
        l.lt_hr                                            as lt_hr_measured,
        coalesce(rn.run_km, 0)                             as run_km
    from spine s
    left join readiness r  on r.day  = s.day
    left join hrv h        on h.day  = s.day
    left join battery b    on b.day  = s.day
    left join status st    on st.day = s.day
    left join vo2 v        on v.day  = s.day
    left join endurance e  on e.day  = s.day
    left join hills hl     on hl.day = s.day
    left join races rc     on rc.day = s.day
    left join lactate l    on l.day  = s.day
    left join runs rn      on rn.day = s.day
)

select
    * exclude (vo2max_measured, lt_pace_measured, lt_hr_measured),
    last_value(vo2max_measured ignore nulls)   over w  as vo2max,
    last_value(lt_pace_measured ignore nulls)  over w  as lt_pace_s_per_km,
    last_value(lt_hr_measured ignore nulls)    over w  as lt_hr
from joined
window w as (order by day rows between unbounded preceding and current row)
