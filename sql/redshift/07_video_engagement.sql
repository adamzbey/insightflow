-- Wistia: how each video performs, from the daily snapshot.
SELECT m.media_id, m.name, m.channel, m.load_count, m.play_count, m.play_rate, m.hours_watched,
       round(avg(e.percent_viewed), 3) AS avg_percent_viewed, count(DISTINCT e.visitor_key) AS viewers
FROM gold.dim_media m LEFT JOIN gold.fact_media_engagement e ON e.media_id = m.media_id
GROUP BY m.media_id, m.name, m.channel, m.load_count, m.play_count, m.play_rate, m.hours_watched
ORDER BY m.play_count DESC
