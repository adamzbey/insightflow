-- Do people who watch more become leads and book more? Only viewers whose email Wistia knows.
SELECT CASE WHEN best_percent_viewed < 0.25 THEN '1: under 25%' WHEN best_percent_viewed < 0.5 THEN '2: 25-50%'
            WHEN best_percent_viewed < 0.75 THEN '3: 50-75%' ELSE '4: over 75%' END AS watched,
       count(*) AS viewers,
       round(100.0 * count(lead_created_at) / count(*), 1) AS pct_became_lead,
       round(100.0 * count(first_booked_at) / count(*), 1) AS pct_booked
FROM gold.mart_lead_journey WHERE best_percent_viewed IS NOT NULL
GROUP BY 1 ORDER BY 1
