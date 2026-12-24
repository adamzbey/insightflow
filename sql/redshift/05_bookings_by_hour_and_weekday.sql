-- 1.5 When people book, in New York time.
SELECT booking_weekday, booking_hour, channel, count(*) AS bookings
FROM gold.fact_booking
WHERE is_campaign AND NOT is_reschedule
GROUP BY booking_weekday, booking_hour, channel
ORDER BY bookings DESC, booking_weekday, booking_hour, channel
