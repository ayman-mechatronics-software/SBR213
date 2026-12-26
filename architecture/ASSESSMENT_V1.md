# Technical assessment of version 1

Reviewed version: 1.0.0. The decisions below drive version 2.

| Area | Finding in v1 | Decision for v2 |
|---|---|---|
| Structure | One module holds the engine, alerts and demo data | Six modules with one-way dependencies; demo data isolated |
| OEE granularity | One record per machine and day | Optional shifts: one record per machine, day and shift; production lines |
| Alerts | Limited to two rules; "in progress" does not say who took charge | Generic event engine: category, severity, acknowledgement, owner, database-level duplicate prevention |
| Reappearing alerts | Solved for the OEE and reliability rules only | Every rule carries the date of its evidence; old evidence cannot reopen a resolved alert |
| Running breakdown | A stop counts only once it is closed | An open stop counts up to now |
| Assets | Native equipment card only | Hierarchy, technical data, criticality, lifecycle, documents |
| Maintenance | Native requests: no parts, labour, instructions or cost | Work orders, plans, reservations, costs, root cause |
| Quality | Only scrap quantities | Control points, inspections, non-conformities, corrective actions; rework counts in the Q factor |
| Prediction | One assumption: constant failure rate | Weibull, trend test and a trained model, compared on data they have not seen |
| Scheduled job | One failing machine stops the whole job | Each machine is isolated in a savepoint and errors are logged |
| Performance | The dashboard runs several queries per machine | Grouped queries, daily stored health snapshots, new indexes |
| Roles | User and administrator | One role per job, least privilege |
| Interface | One dashboard | Control center, machine page, plant view |

What was kept: the OEE formulas, their independent SQL validation, weighted ratios, the reliability law and all v1 tests.
