-- 1.3 Weekly bookings per source with a running total.
WITH weekly AS (
  SELECT CAST(date_trunc('week', booking_date) AS date) AS week_start, channel, count(*) AS bookings
  FROM gold.fact_booking WHERE is_campaign AND NOT is_reschedule
  GROUP BY 1, 2)
SELECT week_start, channel, bookings,
       sum(bookings) OVER (PARTITION BY channel ORDER BY week_start ROWS UNBOUNDED PRECEDING) AS cumulative_bookings
FROM weekly ORDER BY week_start, channel
