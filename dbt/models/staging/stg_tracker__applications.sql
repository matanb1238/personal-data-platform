-- One row per application per daily snapshot (grain: application_id, snapshot_date).
-- Raw keeps every value as the export's string; the "unknown" markers become NULL here.
select
    trim(id)                                                     as application_id,  -- text: some ids are like x2
    nullif(trim(company), '')                                    as company,
    nullif(trim(role), '')                                       as role,
    case when trim(track) in ('', '?') then null else trim(track) end   as track,
    case when trim(source) in ('', '—', '-') then null else trim(source) end as source,
    try_cast(replace(trim(applied_date), '~', '') as date)       as applied_date,
    starts_with(trim(applied_date), '~')                         as applied_date_is_approx,
    try_cast(replace(trim(last_update), '~', '') as date)        as last_update,
    lower(trim(status))                                          as status,
    nullif(trim(notes), '')                                      as notes,
    dt                                                           as snapshot_date,
    _loaded_at
from {{ source('raw', 'tracker_applications') }}
