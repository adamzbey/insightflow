-- Evidence for the 7 consecutive days: one line per successful daily run.
SELECT process_date, count(*) AS runs, max(finished_at) AS last_finished, max(leads) AS leads,
       max(bookings) AS bookings, max(video_events) AS video_events, max(quarantined) AS quarantined
FROM ops_pipeline_run GROUP BY process_date ORDER BY process_date
