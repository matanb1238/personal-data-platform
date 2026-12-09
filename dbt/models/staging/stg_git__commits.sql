-- One row per commit on this repo, in local wall-clock time.
-- read_json types authored_at as TIMESTAMPTZ; timezone() turns it into Israel local time.
select distinct on (sha)
    sha                                                  as commit_sha,
    timezone('Asia/Jerusalem', authored_at)              as authored_at,
    cast(timezone('Asia/Jerusalem', authored_at) as date) as authored_date
from {{ source('raw', 'git_commits') }}
where sha is not null
order by sha, dt desc
