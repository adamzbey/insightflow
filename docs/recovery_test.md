# Recovery test, 26 December 2026 (New York time)

| Time | Event | Source |
|---|---|---|
| 07:47:23 | Close receiver pointed at a bucket that does not exist; test lead lead_TEST1798289245 sent, API answered 200 | CloudShell log |
| 08:02:33 | Lead in the Close dead-letter queue after 5 tries | 08:02:11 showed 0, 08:02:33 showed 1 |
| 08:04:44 | CloudWatch alarm in ALARM | CloudShell log |
| 08:04:52 | Receiver setting restored | CloudShell log |
| 08:05:03 | Replayed test lead saved in S3 | CloudShell log |
| 08:05:46 | Close intake and dead-letter queues empty, the lead in its 10-minute wait | CloudShell check |
| 08:33:00 | One alert e-mail sent ("Not assigned yet", after three owner lookups) | Enricher log |
| 14:13 | Test lead removed, its 4 files deleted | CloudShell log |

The API kept answering 200 throughout, the lead waited in the dead-letter queue, and the replay saved it. Nothing was lost.
