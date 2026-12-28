# Deployment day

The design is approved. The commands are in the [run guide](run_guide.md).

## Have ready
- [x] The approval, in writing: Bansari Modi, 24 December 2026, in the design review tool
- [x] An AWS account you can sign in to as administrator, region us-east-1
- [x] The Wistia token. The one in the brief was refused, so DEA sent a new one. Type it only into script 01
- [x] An e-mail address for alerts, and a password you choose for the dashboard
- [ ] Optional: a Slack incoming webhook URL

## On the day (about an hour)
- [x] Scripts 01 to 03: token and passwords, Wistia check, deploy
- [x] Confirm both AWS subscription e-mails
- [x] Send the two webhook URLs to the SMEs, with the request text from the run guide
- [x] Test the lead path with script 04, then remove the test lead
- [x] Scripts 05 to 07: first run, metrics, dashboard

## The next 3 days
- [x] Run script 08 each morning after 08:00 New York time
- [x] If a day fails, fix it and run script 05 the same day, so the row of days stays unbroken (not needed: no day failed)
- [x] Once, on day 1 or 2, show a real recovery and take screenshots of each step:
  1. In Lambda, open `insightflow-close-receiver`, note its `BUCKET` environment variable, and change it to a bucket name that does not exist. Saving now fails
  2. Run script 04. It stops after a minute because the lead never reaches S3; that is expected. Keep the "remove" command it prints
  3. Wait about 15 minutes: after 5 tries the lead is in the Close dead-letter queue and the alarm e-mail arrives. Script 08 shows the count
  4. Set `BUCKET` back to the value you noted, run `bash replay_dead_letters.sh close`, and check that the file is in S3 and the alert arrives
  5. Remove the test lead. Real leads that came in meanwhile are replayed too, so none is lost
- [x] On day 3, take screenshots: Step Functions history, an alert, every dashboard page, script 08
- [x] Submit the results walkthrough (a video is optional)
- [x] After DEA accepts, run `cleanup.sh`
