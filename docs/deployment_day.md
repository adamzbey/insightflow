# Deployment day

Start only after the design is approved. The commands are in the [run guide](run_guide.md).

## Have ready
- [ ] The approval, in writing (a Slack message or the design review tool is fine)
- [ ] An AWS account you can sign in to as administrator, region us-east-1
- [ ] The Wistia token from the brief. Type it only into script 01
- [ ] An e-mail address for alerts, and a password you choose for the dashboard
- [ ] Optional: a Slack incoming webhook URL

## On the day (about an hour)
- [ ] Scripts 01 to 03: keys, Wistia check, deploy
- [ ] Confirm both AWS subscription e-mails
- [ ] Send the two webhook URLs to the SMEs and ask for the signing keys
- [ ] Add the signing keys with script 01, then test with script 04
- [ ] Scripts 05 to 07: first run, metrics, dashboard

## The next 7 days
- [ ] Run script 08 each morning after 08:00 New York time
- [ ] If a day fails, fix it and run script 05 the same day, so the row of days stays unbroken
- [ ] On day 7, take screenshots: Step Functions history, an alert, every dashboard page, script 08
- [ ] Record the video or finish the presentation, submit, then run `cleanup.sh`
