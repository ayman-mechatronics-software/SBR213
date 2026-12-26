# Changelog

## 2.1.1 - 2026-12-26 - Final Corrected Version

Security and documentation. Formulas, workflows and screens are unchanged.

**Security**

- Visitors can no longer create an account by default. An update closes this once; the administrator can open it again.
- `ChangeDatabasePassword.bat` changes a PostgreSQL password, updates `odoo.conf` when Odoo uses the account, and puts everything back if a check fails.
- `scripts/protect_config.ps1` limits `odoo.conf` to you and the administrators. The installer warns when the file is open to others.
- Default credentials: complete list, risks, and mandatory change step by step.
- `odoo.conf.example` closes the database manager, as the installer already does.

**Documentation**

- The native OEE of Odoo is described exactly: a ratio of times over the last month, which never counts rejects and sees slow running only beyond the expected duration of an order. The earlier texts, and the help of the column *Odoo Native OEE*, said that it ignored slow running.
- Installation from an empty PC: exact Odoo 17 setup, access credentials, configuration. The messages of the installer give the same information.
- Guided demonstration, project report and presentation.
- Texts of the licence (`LICENSE`, `COPYING`). The modules already declared LGPL-3.

## 2.1.0 - 2026-12-26

The platform becomes a product: **SBR213**. Formulas, workflows and prediction thresholds are unchanged, and an update keeps all data.

**Added**

- Name, logo, module icons and a design system shared by all screens.
- Machine page: state, last 24 hours, OEE, risk, condition against its limits, orders, plans and parts.
- Bands showing the last 24 hours of each machine, read from its time logs; charts and tiles that open their records.
- Drawn plant view, with machines that move only when production time is recorded.
- `Install.bat`, `Start.bat`, `Stop.bat` and a package builder.
- User guide, installation guide and brand guide.

**Changed**

- The same author, naming and colours in the six modules.
- The demonstration banner becomes a *Simulated data* badge beside each title.

## 2.0.0 - 2026-12-26

The OEE module becomes a platform of six modules.

**Added**

- `industrial_oee` 17.0.2.0.0: production lines, shifts, a common alert engine (category, severity, owner, no duplicates).
- `industrial_eam`: equipment hierarchy and criticality, work orders, maintenance plans by date, run hours or condition, readings, spare parts linked to stock.
- `industrial_quality`: control points, inspections, non-conformities with scrap or rework, corrective actions.
- `industrial_control`: control center, reliability statistics, failure prediction with a quality gate, explained recommendations.
- `industrial_twin`: plant view, what-if estimate, gateway for machine data, simulator.
- `industrial_plant_demo`: simulated factory of six machines over 120 days.
- Separate roles for production, maintenance, quality, stock, management and gateway.

**Changed**

- A breakdown still open lowers the OEE at once.
- Rework counts in the quality factor.
- The validation screen checks completed days by default: its SQL query ignores work in progress.
- Both BPMN diagrams follow the new workflows.

## 1.0.0 - 2026-12-26

- OEE engine based on work orders, time logs, calendars and scrap orders.
- MTBF, MTTR and reliability-based preventive interval.
- Alerts with dominant loss, linked to maintenance requests in both directions.
- OWL dashboard, daily records with list, graph and pivot views.
- Validation screen: independent SQL verification and failure backtest.
- Demonstration scenario replayed through the standard sale-to-delivery flow.
- 35 automated tests.

Fixed during its final audit:

- A service completed today is now counted the same day in every time zone; the alert no longer comes back.
- Declaring a stop older than 7 days refreshes the OEE of its own day.
- The OEE administrator role no longer includes Sales and Inventory administration.
- The demonstration customers appear in the Customers list.
- The supplied configuration only listens on the local PC.
- The tests also pass on a database that already contains the scenario.
- BPMN labels no longer cross the lines.
