-- 1.4 Bookings by channel and UTM campaign. Spend is supplied per channel, not per campaign, so cost stays in query 02.
SELECT channel, utm_source, utm_campaign, count(*) AS bookings,
       round(100.0 * count(*) / sum(count(*)) OVER (PARTITION BY channel), 1) AS pct_of_channel
FROM gold.fact_booking
WHERE is_campaign AND NOT is_reschedule
GROUP BY channel, utm_source, utm_campaign
ORDER BY bookings DESC, channel, utm_campaign
