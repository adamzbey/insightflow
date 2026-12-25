# Run guide

Everything runs in **AWS CloudShell** (us-east-1), signed in to your account. The design was approved on 24 December 2026.

## Before you start
- The Wistia API token, from the project brief.
- An e-mail address for alerts. Optional: a Slack incoming webhook URL (Slack: *Apps → Incoming Webhooks*).
- The code in CloudShell: `git clone <your repo> ~/insightflow`, or upload the zip with *Actions → Upload file* and unzip it.

## Steps
1. **Token and passwords.** `cd ~/insightflow/scripts && bash 01_setup.sh`. Paste the Wistia token and choose a dashboard password. Press Enter to skip Slack.
2. **Check Wistia.** `bash 02_check_wistia.sh`. Every line should start with `ok`. A `FAIL` line shows which field names Wistia sent, so the code can be adjusted before anything is loaded.
3. **Deploy.** `bash 03_deploy.sh`. It builds everything, then creates the Redshift tables. Confirm the two subscription e-mails from AWS.
4. **Send the SMEs the two URLs** it prints, with this request:
   > Please create the Close webhook (object type *lead*, actions *created* and *updated*) and the Calendly webhook (organization scope, event *invitee.created*; *invitee.canceled* too if possible) for these URLs. Please also confirm the Calendly event type ids and the Wistia media ids.

   Share the URLs only with them: no signing keys are given, so anyone with a URL could send events.
5. **Test the lead path.** `bash 04_test_webhook.sh`, then remove the test lead with the command it prints.
6. **First run.** An alarm "no successful daily run" is expected before this step and clears after it. `bash 05_run_pipeline.sh`, about 10 minutes. After this it runs daily at 07:00 New York time.
7. **Metrics.** `bash 06_query_metrics.sh` writes `results/*.csv`. Check for personal data before committing results.
8. **Dashboard.** `bash 07_deploy_dashboard.sh`.
9. **Each day:** `bash 08_check_run_days.sh`. Screenshot the third day.
10. **CI/CD.** `GITHUB_REPO=owner/name bash 09_github_cicd.sh`, then add the two secrets and the variable it prints in GitHub.
11. **When finished:** `bash cleanup.sh`, and ask the SMEs to delete the webhooks.

## If something fails
| You see | Do this |
|---|---|
| "daily run FAILED" e-mail | Open Step Functions, find the red step, read its log, fix it, run `05_run_pipeline.sh`. Re-runs never double-count |
| Dead-letter alarm | The alarm names the queue. Read that function's log, fix the cause, then `bash replay_dead_letters.sh close`, `calendly` or `lead` |
| `WebhookErrorAlarm` | API Gateway could not put webhooks on a queue. Senders keep retrying for a while; run `03_deploy.sh` again to restore the setup |
| Files in `raw/rejected/` | Each one says why the event was not accepted. A change in the format sent by Close or Calendly shows up here |
| "DQ gate" in the Glue log | More than 5% bad rows. Nothing was loaded. Read `silver/dq_quarantine/` for the reasons |
