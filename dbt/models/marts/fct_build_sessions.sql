-- Working sessions on this repo, estimated from commit times (sessionization).
-- Commits less than 2 hours apart belong to one session. A session's hours are first-to-last
-- commit plus 1 hour for the work before its first commit. An estimate, not time tracking.
{% set gap_minutes = 120 %}
{% set lead_minutes = 60 %}
with commits as (
    select commit_sha, authored_at
    from {{ ref('stg_git__commits') }}
),

flagged as (
    select
        *,
        case
            when lag(authored_at) over (order by authored_at) is null then 1
            when authored_at - lag(authored_at) over (order by authored_at)
                 > interval {{ gap_minutes }} minute then 1
            else 0
        end as is_new_session
    from commits
),

numbered as (
    select *, sum(is_new_session) over (order by authored_at rows unbounded preceding) as session_id
    from flagged
)

select
    session_id,
    min(authored_at)                                                       as started_at,
    max(authored_at)                                                       as ended_at,
    cast(min(authored_at) as date)                                         as session_date,
    count(*)                                                               as commits,
    round((epoch(max(authored_at) - min(authored_at)) / 60 + {{ lead_minutes }}) / 60, 1) as est_hours
from numbered
group by session_id
