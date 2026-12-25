-- Evidence for the 3 consecutive days: rows per source for each day with a successful run.
SELECT process_date, count(*) AS runs, max(finished_at) AS last_finished, max(leads) AS leads,
       max(bookings) AS bookings, max(video_events) AS video_events,
       max(spend_rows) AS spend_rows, max(quarantined) AS quarantined
FROM gold.ops_pipeline_run GROUP BY process_date ORDER BY process_date
