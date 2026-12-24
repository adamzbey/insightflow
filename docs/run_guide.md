# Run guide

Everything runs in **AWS CloudShell** (us-east-1), signed in to your account. Wait for SME approval before step 1.

## Before you start
- The Wistia API token, from the project brief.
- An e-mail address for alerts. Optional: a Slack incoming webhook URL (Slack: *Apps → Incoming Webhooks*).
- The code in CloudShell: `git clone <your repo> ~/insightflow`, or upload the zip with *Actions → Upload file* and unzip it.

## Steps
1. **Keys.** `cd ~/insightflow/scripts && bash 01_setup.sh`. Paste the Wistia token and choose a dashboard password. Press Enter for what you do not have yet.
2. **Check Wistia.** `bash 02_check_wistia.sh`. Every line should start with `ok`. A `FAIL` line shows which field names Wistia sent, so the code can be adjusted before anything is loaded.
3. **Deploy.** `bash 03_deploy.sh`. Confirm the two subscription e-mails from AWS.
4. **Send the SMEs the two URLs** it prints, with this request:
   > Please create the Close webhook (object type *lead*, actions *created* and *updated*) and the Calendly webhook (organization scope, events *invitee.created* and *invitee.canceled*) for these URLs, and send me the Close `signature_key` and the Calendly `signing_key` privately.
5. **Add the signing keys** when they arrive: run `bash 01_setup.sh` again. They are picked up within 5 minutes.
   - Until then, webhooks are refused with 401 and both services retry for a limited time.
   - If the SMEs cannot share the keys, run `ALLOW_UNSIGNED=true bash 03_deploy.sh`. The Close organization id is still checked, but anyone who learns the URL could then send fake events.
   - Set `ALLOW_UNSIGNED=true` every time you run step 3 in that case; without it the script goes back to refusing.
6. **Test the lead path.** `bash 04_test_webhook.sh`, then remove the test lead with the command it prints.
7. **First run.** An alarm "no successful daily run" is expected before this step and clears after it. `bash 05_run_pipeline.sh`, about 10 minutes. After this it runs daily at 07:30 New York time.
8. **Metrics.** `bash 06_query_metrics.sh` writes `results/*.csv`. Check for personal data before committing results.
9. **Dashboard.** `bash 07_deploy_dashboard.sh`.
10. **Each day:** `bash 08_check_7_days.sh`. Screenshot the seventh day.
11. **CI/CD.** `GITHUB_REPO=owner/name bash 09_github_cicd.sh`, then add the secret and variable it prints in GitHub.
12. **When finished:** `bash cleanup.sh`, and ask the SMEs to delete the webhooks.

## If something fails
| You see | Do this |
|---|---|
| "daily run FAILED" e-mail | Open Step Functions, find the red step, read its log, fix it, run `05_run_pipeline.sh`. Re-runs never double-count |
| Dead-letter alarm | Look at the enricher's log, fix the cause, then in SQS open the dead-letter queue and choose *Start DLQ redrive* |
| "Webhooks are being refused" alarm | A signing key is missing or wrong: run `01_setup.sh` again |
| "DQ gate" in the Glue log | More than 5% bad rows. Nothing was published. Read `silver/dq_quarantine/` for the reasons |
