-- 1.2 Cost per booking = total spend / total booked calls, on days that have both kinds of data.
SELECT channel, sum(spend) AS total_spend, sum(bookings) AS total_bookings,
       round(CAST(sum(spend) AS double precision) / nullif(sum(bookings), 0), 2) AS cost_per_booking
FROM gold.mart_channel_daily
WHERE in_cpb_window AND channel <> 'other'
GROUP BY channel
ORDER BY cost_per_booking
