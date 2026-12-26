# Performance and limits

Measured on one Windows 10 PC with Odoo and PostgreSQL on the same machine, cache emptied before each measure. The column for 60 machines was measured again on version 2.1; the one for 6 machines comes from version 2.0.

- **Demonstration plant:** 6 machines, 120 days, about 2 200 OEE records.
- **Large plant:** 60 machines, 28 863 time logs, 19 548 OEE records, 19 440 readings. The data of the demonstration was copied nine times in a transaction that was then cancelled.

| Operation | 6 machines | 60 machines | Queries (60) |
|---|--:|--:|--:|
| Control center, overview | 0.16 s | 0.24 s | 56 |
| Control center, machines | 0.04 s | 0.05 s | 24 |
| Control center, maintenance | 0.14 s | 0.20 s | 96 |
| Control center, production and quality | 0.30 s | 0.79 s | 314 |
| Control center, intelligence | 0.06 s | 0.06 s | 32 |
| Machine page | | 0.09 s | 84 |
| Plant view | 0.04 s | 0.11 s | 88 |
| All alert rules | 0.35 to 0.45 s | 0.44 s | 428 |
| Training of the model | | 1.85 s | 19 |
| Machine health, all machines | | 1.04 s | 563 |
| OEE of the last 7 days, all machines | | 3.23 s | 1 936 |

The copied machines have time logs, OEE records and readings, but not ten times more work orders or alerts. The pages were measured on the server for one user, without the display time of the browser.

## What makes it fast

- Daily results and machine health are stored; screens read them instead of calculating again.
- Figures of all machines come from grouped queries, not one query per machine.
- Indexes on machine and date of time logs, OEE records, readings and work orders.
- The plant view stops reloading when its browser tab is hidden.

## Limits

- Not measured: many users at the same time, several years of history, more than 60 machines.
- On Windows, Odoo runs in a single process with threads. A large site should use Linux with several workers.
- Readings are meant for about one value per minute and per point. Raw signals belong in a historian; old readings have no automatic purge yet.
