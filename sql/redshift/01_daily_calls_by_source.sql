-- 1.1 Daily calls booked by source. Rescheduled calls are not counted twice.
SELECT booking_date, channel AS source, count(*) AS bookings
FROM gold.fact_booking
WHERE is_campaign AND NOT is_reschedule
GROUP BY booking_date, channel
ORDER BY booking_date, source
