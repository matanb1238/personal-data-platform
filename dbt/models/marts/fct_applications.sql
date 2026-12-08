-- One row per application, as of the latest snapshot it appears in.
with snapshots as (
    select * from {{ ref('stg_tracker__applications') }}
),

latest as (
    select *
    from snapshots
    qualify row_number() over (partition by application_id order by snapshot_date desc) = 1
),

first_seen as (
    select application_id, min(snapshot_date) as first_seen_snapshot
    from snapshots
    group by 1
)

select
    l.application_id,
    l.company,
    l.role,
    l.track,
    l.source,
    l.applied_date,
    l.applied_date_is_approx,
    l.status,
    case
        when l.status = 'target'                           then 'not_applied'
        when l.status in ('rejected', 'closed', 'failed')  then 'closed'
        when l.status = 'offer'                            then 'offer'
        else 'open'
    end                                                    as status_group,
    l.last_update,
    l.snapshot_date - l.applied_date                       as days_since_applied,  -- as of the snapshot
    f.first_seen_snapshot,
    l.snapshot_date                                        as latest_snapshot,
    l.snapshot_date = (select max(snapshot_date) from snapshots) as in_latest_export
from latest l
join first_seen f using (application_id)
