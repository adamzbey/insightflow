-- 1.6 Average meetings per week = total meetings / number of weeks in the data (quiet weeks count too).
WITH span AS (
  SELECT (max(week_start) - min(week_start)) / 7 + 1 AS weeks FROM gold.mart_meeting_load_weekly)
SELECT employee_name, sum(meetings) AS total_meetings, max(meetings) AS busiest_week,
       round(CAST(sum(meetings) AS double precision) / max(weeks), 2) AS avg_meetings_per_week
FROM gold.mart_meeting_load_weekly CROSS JOIN span
GROUP BY employee_id, employee_name
ORDER BY avg_meetings_per_week DESC
