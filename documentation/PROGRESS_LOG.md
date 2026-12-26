# Progress log

## Version 1

| Step | Result | Main problem and solution |
|---|---|---|
| Analysis | Requirements extracted, project selected | The supplied sample module applies a fixed 15 % rate: not reused |
| BPMN | Two linked diagrams | A parallel branch could wait forever: replaced by a non-interrupting message event |
| Environment | Odoo 17 on port 8070, default service stopped | - |
| Engine | Daily OEE, reliability, decision rules | Averages of percentages are wrong: group totals rebuilt from durations |
| Integration | Alerts linked to maintenance requests | Access rules hid some services from normal users, which changed their results: controlled `sudo()` and a test |
| Interface | OWL dashboard, wizards, validation | The dashboard could not scroll: style corrected |
| Scenario | 20 days replayed through standard Odoo flows | One threshold was too close to the measured OEE, so the alert was fragile: threshold set to 70 % |
| Weekday check | Same decisions when loaded on each of the 7 weekdays | - |
| Final audit | Every requirement checked again from the source | Seven defects found and corrected: see the [compliance report](COMPLIANCE.md) |
| Setup script | Database created from zero | PowerShell adds a byte order mark to piped text: files are used instead |

## Version 2

| Step | Result | Main problem and solution |
|---|---|---|
| Assessment | Weak points of v1 listed: see [ASSESSMENT_V1.md](../architecture/ASSESSMENT_V1.md) | - |
| Maintenance | Work orders linked to stock and to the machine state | Production interrupted by a breakdown did not resume: its timer now restarts with the machine |
| Quality | Inspections and non-conformities feed the OEE | Defect analysis counted only non-conformities: production scrap is now included, once |
| Prediction | Three methods compared on unseen days | The trained model is refused on the demonstration plant: thresholds kept, result displayed |
| Risk level | Measured condition can raise the level | A degraded machine looked safe because it had been serviced recently |
| Demonstration plant | 120 days simulated and loaded in about 2 to 5 minutes | Loading took over 10 minutes: orders grouped by two days, calendars read once |
| Validation | Independent SQL check on six machines | A difference of 1 point came from the current day, where timers still run: completed days by default |
| Rehearsal | Complete scenario played in the browser | Opening a wizard by its address failed: the script uses the menus |

## Version 2.1

| Step | Result | Main problem and solution |
|---|---|---|
| Identity | Name, logo, icons and one design system | Each screen had its own colours: shared tokens, and a theme limited to this application |
| Machine page | Everything about one machine on one page | Availability had one colour in the gauge and another in the chart: same colour everywhere |
| Plant view | Drawn machines that follow the recorded state | A moving picture could pass for a live measurement: badge and explanation added |
| Installer | Installation, start and stop by double-click | After an error the window closed before the message could be read: exit code corrected |
| Rehearsal | Complete scenario played again on version 2.1 | A page was called "Unnamed" after a sensor simulation: name added |
