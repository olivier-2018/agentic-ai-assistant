# Runbooks

Step-by-step instructions for operational tasks, written so they can be followed under pressure. Each runbook says when to use it, what you need, the steps, how to check the result and how to undo it.

Runbooks are written in the milestone that creates the thing they operate. None exist yet.

| Runbook | Use it when | Written in |
| --- | --- | --- |
| `benchmark.md` | Measuring a model's speed and quality on a server | M0 (PR 5) |
| `database-setup.md` | Creating the assistant's database container, accounts and secrets | M1 |
| `deploy.md` | Releasing a new image to staging, then production | M1 |
| `rollback.md` | Returning to the previous image after a bad release | M1 |
| `retention-purge.md` | Checking or running the deletion of expired records; deleting a session or an IP's sessions on request | M1 |
| `assistant-is-slow.md` | Answers start late or stream slowly | M1, extended in M6 |
| `remote-debug.md` | A problem appears only on the server: logs, replay of a recorded session, temporary debug image | M1 |
| `secret-rotation.md` | Replacing the service key or a database password, routinely or after a leak | M1 |
| `model-swap.md` | Changing the model of an assistant | M0b, extended in M5 |
| `reindex.md` | Rebuilding the document index, for example after changing the embedding model | M3 |
| `backup-restore.md` | Backing up and restoring settings, records and the document index within the retention period | M6 |
