-- One row per application per daily snapshot (grain: application_id, snapshot_date).
-- Raw keeps every value as the export's string; the "unknown" markers become NULL here.
-- Two export versions are unioned in raw (columns matched by name; see ingestion/tracker.py):
--   v1 (to 2026-12-08): source, applied_date, status, last_update, notes
--   v2 (from 2026-12-09): channel, applied, stage = '**<status> YYYY-MM-DD** free text', next_action
-- Each column below takes whichever version's field the row has.
with src as (
    select
        *,
        trim(coalesce(source, channel))                                   as source_raw,
        trim(coalesce(applied_date, applied))                             as applied_raw,
        regexp_extract(stage, '^\s*\*\*(\w+)\s+(\d{4}-\d{2}-\d{2})\*\*', ['status', 'since']) as stage_parts
    from {{ source('raw', 'tracker_applications') }}
)

select
    trim(id)                                                          as application_id,  -- text: v1 had ids like x2
    nullif(trim(company), '')                                         as company,
    nullif(trim(role), '')                                            as role,
    case when trim(track) in ('', '?') then null else trim(track) end as track,
    case when source_raw in ('', '—', '-') then null else source_raw end as source,
    try_cast(replace(applied_raw, '~', '') as date)                   as applied_date,
    starts_with(applied_raw, '~')                                     as applied_date_is_approx,
    lower(coalesce(nullif(trim(status), ''), nullif(stage_parts.status, ''))) as status,
    try_cast(nullif(stage_parts.since, '') as date)                   as status_since,  -- v2 only
    -- when the row's content last changed: v1 had a column; v2's latest dated event is the status start
    coalesce(try_cast(replace(trim(last_update), '~', '') as date),
             try_cast(nullif(stage_parts.since, '') as date))         as last_update,
    nullif(trim(coalesce(notes, stage)), '')                          as notes,
    nullif(trim(next_action), '')                                     as next_action,       -- v2 only
    dt                                                                as snapshot_date,
    _loaded_at
from src
