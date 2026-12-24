-- How many people each system shares with the others, matched on e-mail. Many video viewers are anonymous, so their
-- match rate is low by nature; the unmatched ones still count in mart_channel_daily.
SELECT source, people, with_email, matched, pct_matched
FROM gold.mart_match_rate ORDER BY source
