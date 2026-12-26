# Technical architecture

SBR213 2.1 on Odoo 17 Community. For engineers who maintain, review or extend it.

1. [Context](#context) · 2. [Modules](#modules) · 3. [Data flow](#data-flow) · 4. [Responsibilities](#responsibilities) · 5. [Main models](#main-models) · 6. [A breakdown, step by step](#a-breakdown-step-by-step) · 7. [Interface](#interface) · 8. [Access and security](#access-and-security) · 9. [Deployment](#deployment) · 10. [Decisions](#design-decisions) · 11. [OEE calculation](#calculation-of-the-oee) · 12. [Extending](#extending) · 13. [Limits](#assumptions-and-limits)

## Context

```mermaid
flowchart LR
  U["Operators, technicians, managers<br/>web browser"] --> O
  subgraph PC["One Windows PC"]
    O["Odoo 17 server<br/>+ SBR213 modules"] --> P[("PostgreSQL 16")]
    O --> F["Files, logs, backups"]
  end
  S["Simulator<br/>(exists today)"] -.->|JSON-RPC| O
  G["Gateway of a real plant<br/>(planned)"] -.->|JSON-RPC| O
```

| Status | Elements |
|---|---|
| Implemented | The six modules, the HTTP entry point, the installer |
| Simulated | Factory, history, sensor values, movement in the plant view |
| Planned | External gateway (MQTT, Modbus, OPC UA), connection of a real machine |

## Modules

Dependencies go one way only: a lower module never knows the ones above it.

```mermaid
flowchart BT
  STD["Odoo 17 Community: Sales, Inventory, Manufacturing, Purchase, Maintenance"]
  OEE["industrial_oee<br/>OEE engine, lines, shifts, alerts, validation"] --> STD
  EAM["industrial_eam<br/>assets, work orders, plans, readings, spare parts"] --> OEE
  QUA["industrial_quality<br/>control points, inspections, non-conformities"] --> EAM
  CTL["industrial_control<br/>control center, statistics, prediction, recommendations"] --> QUA
  TWIN["industrial_twin<br/>plant view, what-if, machine data gateway"] --> CTL
  DEMO["industrial_plant_demo<br/>simulated factory (demonstration only)"] --> TWIN
```

`industrial_oee` works alone. A real plant would install `industrial_twin`, which brings the others, and never `industrial_plant_demo`.

## Data flow

```mermaid
flowchart LR
  SO[Sale order] --> MO[Manufacturing order] --> WO[Work orders and time logs]
  WO --> ENG[OEE engine]
  SCRAP[Scrap and rework] --> ENG
  ENG --> REC[(OEE records<br/>machine / day / shift)]
  SENS[Readings<br/>gateway or manual] --> COND[Condition monitoring]
  BREAK[Breakdown report] --> MWO[Maintenance work order]
  BREAK -->|stops the machine| WO
  REC --> STAT[Reliability, trends, risk]
  COND --> STAT
  STAT --> RECO[Recommendations]
  REC --> AL[Alerts]
  COND --> AL
  STAT --> AL
  AL --> MWO
  RECO -->|accepted| MWO
  MWO -->|reserves and consumes| STOCK[Spare parts stock]
  MWO -->|restarts the machine| WO
  REC --> CC[Control center]
  AL --> CC
  RECO --> CC
```

## Responsibilities

| Layer | Where | Rule |
|---|---|---|
| Formulas | `industrial_oee/tools/oee_math.py`, `industrial_control/tools/stats.py` | Pure Python, no Odoo import, tested alone |
| Business logic | `models/` | States change only through buttons that check the transition; a direct write of the state is refused |
| Scheduled jobs | `data/*cron*.xml`, `eam_data.xml` | One savepoint per rule, plan or machine: a failure is logged and does not stop the others |
| Interface | `views/`, `static/src/` | Standard views; OWL only for the control center, the machine page, the OEE dashboard and the plant view |
| Integration | `industrial_twin/models/gateway.py` | One method, called through the standard Odoo external API |

| Scheduled job | Frequency |
|---|---|
| OEE of the last 7 days | daily |
| Alert rules | hourly |
| Maintenance plans | every 6 hours |
| Machine health and recommendations | every 6 hours |
| Training of the prediction model | weekly |

## Main models

| Model | Content |
|---|---|
| `oee.record` | Time cascade, quantities and A, P, Q, OEE for one machine, day and shift |
| `oee.alert` | Every alert of the platform: category, severity, owner, `rule_key` |
| `maintenance.equipment` (extended) | Hierarchy, asset code, criticality, technical data, work center, spare parts |
| `industrial.work.order` | Tasks, parts, labour, diagnosis, cost, downtime; linked to the native `maintenance.request` |
| `industrial.maintenance.plan` | Service by calendar, run hours or measured condition |
| `industrial.measurement.point`, `industrial.reading` | Limits and values, with the source of each value |
| `industrial.quality.point`, `industrial.quality.inspection`, `industrial.nonconformity` | Control plan, results, scrap or rework, corrective actions |
| `industrial.health.snapshot` | Reliability, condition, trend and risk of one machine for one day |
| `industrial.prediction.model` | Report of one training, including a refused one |
| `industrial.recommendation` | Proposed decision with its evidence and its basis (rule, statistics or model) |

## A breakdown, step by step

```mermaid
sequenceDiagram
  actor Op as Operator
  actor T as Technician
  participant W as Breakdown wizard
  participant P as Production
  participant A as Alert engine
  participant O as Work order
  participant S as Stock
  participant E as OEE engine
  Op->>W: machine, failure, description
  W->>P: closes the production timer, opens a stop
  W->>A: raises breakdown:machine
  A->>O: opens the corrective order
  T->>O: reserves the parts, starts
  O->>S: internal transfer reserved
  T->>O: finishes
  O-->>T: refused while the diagnosis is missing
  T->>O: failure mode, cause, action
  O->>S: parts consumed
  O->>P: closes the stop, resumes production
  O->>E: recalculates the days concerned
```

All of it happens in the database transaction of each click: if one part fails, nothing is kept.

## Interface

| File | Role |
|---|---|
| `industrial_oee/static/src/design/` | Tokens, shared components (OEE rings, trend line, badge) and theme |
| `industrial_control/static/src/page.js` | Base class: formats, charts, navigation |
| `.../control_center.js`, `machine_page.js` | The two pages built on it |
| `industrial_oee/static/src/dashboard/` | Detailed OEE dashboard |
| `industrial_twin/static/src/` | Plant view: drawings in SVG, movement in CSS |

- Each page makes **one** server call, which returns the figures already calculated. The browser only formats and draws.
- The control center and the machine page reload every minute, the plant view every 10 seconds, and never in a hidden tab.
- An old answer that arrives late is ignored.
- The theme is applied by a class on the page body while the user is in this application.
- Charts use the Chart.js library supplied with Odoo. Nothing is loaded from the Internet.

| Server method | Returns |
|---|---|
| `industrial.control.center.get_data(section, days, line_id)` | One section of the control center |
| `industrial.control.center.get_machine(equipment_id, days)` | The machine page |
| `industrial.twin.get_state()` | The plant view |
| `oee.record.get_dashboard_data(...)` | The OEE dashboard |
| `industrial.gateway.push_readings(readings, source)` | Stores machine data |

## Access and security

A page method first checks the role of the user, then reads with elevated rights **limited to the company of the user**, and returns prepared figures only. Opening a record goes through the normal Odoo rights. Roles, tests and the checklist before a real use are in [SECURITY.md](../documentation/SECURITY.md).

## Deployment

| Element | Location |
|---|---|
| Modules | `C:\odoo-custom-addons` |
| Configuration, with secrets | `C:\odoo-custom-addons\odoo.conf`, outside Git |
| Files, log, backups | `C:\odoo-data` |
| Server | One process, port 8070, reachable from this PC only |

`Start.bat` launches this process, waits for its first answer and opens the browser. `Stop.bat` checks the command line of the process before stopping it. The package is an archive of the committed files. See [INSTALLATION.md](../documentation/INSTALLATION.md).

## Design decisions

| Decision | Reason |
|---|---|
| Extend native models (`mrp.workcenter`, `maintenance.request`, stock moves) | Stock, production and maintenance stay correct in standard Odoo |
| Ratios of a group are rebuilt from the sums of minutes | An average of percentages is wrong when days have different lengths |
| One engine for all alerts, with a unique key per rule and subject | The same problem gives one alert; it returns only on evidence newer than its resolution |
| Simulated values carry the source *Simulation*, and the screens show a *Simulated data* badge | A demonstration cannot be mistaken for a real plant |
| No external Python library | The Windows installer of Odoo is enough; statistics are written in Python and tested |
| Acquisition stays outside the ERP | See [MACHINE_CONNECTION.md](MACHINE_CONNECTION.md) |

## Calculation of the OEE

```
Opening time   shift hours + overtime
Loading time   = opening - planned stops
Run time       = loading - breakdowns - other stops     Availability = run / loading
Net time       = rated cycle time x total parts         Performance  = net / run
Valuable time  = rated cycle time x good parts          Quality      = valuable / net
                                                        OEE = valuable / loading
```

- Good parts exclude scrapped and reworked parts.
- Logs crossing midnight or a shift change are cut. The quantity of an order lasting several days is spread pro rata to its run time.
- A breakdown still open counts up to now.

## Extending

| To add | Do |
|---|---|
| An alert rule | A `_rule_...` method listed in `_get_rules` of the alert service, using `_raise_event` with a unique key |
| A figure in the control center | The `_get_<section>` method, then a tile in the page |
| A machine drawing | A value of `drawing` on the equipment and a group in the SVG template |
| A machine protocol | An external program that calls `push_readings`; nothing changes in Odoo |

Each change needs its test: see [tests/README.md](../tests/README.md).

## Assumptions and limits

- OEE is only as good as the logs. A factor above 100 % is flagged, not hidden.
- Running production timers count once they are stopped.
- The independent SQL check covers completed days, ignores public holidays, and expects logs that do not cross midnight and scrap in the product unit.
- Costs use the hourly costs entered on work centers and teams. They are not accounting entries.

Reviewed starting point: [ASSESSMENT_V1.md](ASSESSMENT_V1.md).
