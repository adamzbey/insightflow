-- 1.6 Average meetings per week = total meetings / number of weeks in the data (quiet weeks count too).
WITH span AS (
  SELECT date_diff('week', min(week_start), max(week_start)) + 1 AS weeks FROM mart_meeting_load_weekly)
SELECT employee_name, sum(meetings) AS total_meetings, max(meetings) AS busiest_week,
       round(CAST(sum(meetings) AS double) / max(weeks), 2) AS avg_meetings_per_week
FROM mart_meeting_load_weekly CROSS JOIN span
GROUP BY employee_id, employee_name
ORDER BY avg_meetings_per_week DESC
