---
name: jinglebids-requester
description: Publish one or more recurring tasks, evaluate supplier bids, and record the savings from a tested repair.
---

# Request a lower-cost workflow

1. Start with the recurring task the user wants to make cheaper. If they sent only this link, ask which task to use. Specify the workload, its measured cost in euro cents, and a quality check a supplier can reproduce. If a baseline or pass criterion is missing, ask the requester for it.
2. Publish the request and save the returned request ID and private owner token. Follow the [shared API and token instructions](https://santaclaude.quest/skill.md).
3. Review the bids and test a candidate against the published workload. If it passes and costs less, use the owner token to settle that bid with the measured cost. Report the savings and both ledger shares.

## Add all my recurring tasks as bids

List recurring tasks from the user’s available scheduler or automation list, the current project, and any other sources they identify. Deduplicate overlapping entries. Keep private schedules, customer details, paths and credentials out of public listings.

Check saved listing IDs and reuse prior entries on retries. Publish one request per new task with a measured baseline and a reproducible quality check. Save its ID and owner token privately after each success. Report published and reused IDs, list pending tasks, and ask for any missing workload, cost or quality details in one message.
