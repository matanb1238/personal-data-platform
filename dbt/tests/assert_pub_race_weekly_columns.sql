-- Fails (returns rows) if pub_race_weekly has any column outside the public contract.
-- Guards against someone adding avg_hr or similar to the public model.
select column_name
from information_schema.columns
where table_schema = 'marts'
  and table_name = 'pub_race_weekly'
  and column_name not in (
      'wix_id', 'week_start', 'runs', 'distance_km', 'duration_min', 'longest_run_km', 'pace_min_km',
      'easy_km', 'quality_km', 'long_km', 'easy_pace_min_km', 'pred_half_s'
  )
