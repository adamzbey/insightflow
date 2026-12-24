-- Close: leads per owner, and how many went on to book.
SELECT l.lead_owner, count(*) AS leads, count(j.first_booked_at) AS booked,
       round(100.0 * count(j.first_booked_at) / count(*), 1) AS pct_booked,
       round(avg(CASE WHEN j.hours_lead_to_booking >= 0 THEN j.hours_lead_to_booking END), 1) AS avg_hours_to_booking
FROM gold.dim_lead l LEFT JOIN gold.mart_lead_journey j ON j.person_key = l.person_key
GROUP BY l.lead_owner ORDER BY leads DESC, l.lead_owner
