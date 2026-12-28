<p align="center"><img src="brand/logo.png" alt="SBR213, industrial performance for Odoo" width="430"></p>

<p align="center">
<img src="https://img.shields.io/badge/Odoo-17.0%20Community-714B67" alt="Odoo 17.0 Community">
<img src="https://img.shields.io/badge/Python-3.12-3776AB" alt="Python 3.12">
<img src="https://img.shields.io/badge/PostgreSQL-16-4169E1" alt="PostgreSQL 16">
<img src="https://img.shields.io/badge/platform-Windows%2010-0078D4" alt="Windows 10">
<a href="LICENSE"><img src="https://img.shields.io/badge/licence-LGPL--3.0-1b7f4f" alt="Licence LGPL-3.0"></a>
</p>

<p align="center"><b>Version 2.1.1 - Final Corrected Version</b><br>
<a href="https://github.com/ayman-mechatronics-software/SBR213/releases/tag/v2.1.1">Download for Windows</a> · <a href="documentation/INSTALLATION.md">Installation</a> · <a href="documentation/DEMONSTRATION.md">Demonstration</a> · <a href="documentation/USER_GUIDE.md">User guide</a></p>

![Control center](screenshots/01_control_center.png)

> The factory in the pictures is **simulated**. No physical machine is connected, and no result here describes a real plant.

**Contents:** [Overview](#project-overview) · [Objectives](#project-objectives) · [Architecture](#system-architecture) · [Modules](#main-modules) · [Technologies](#technologies-used) · [Installation](#installation-guide) · [Configuration](#configuration) · [Demo credentials](#demo-credentials) · [Demonstration](#demonstration-scenario) · [Testing](#testing-and-validation) · [Screenshots](#screenshots) · [Capabilities and limitations](#current-capabilities-and-limitations) · [Documentation](#documentation) · [License](#license) · [Version](#version-information)

## Project Overview

SBR213 is an industrial software platform: six modules that extend Odoo 17 Community. It measures the performance of each machine, manages its maintenance and quality, watches its condition, and proposes decisions that can be checked, on the same data as sales, stock and production.

**The problem.** The OEE (Overall Equipment Effectiveness) shown by Odoo Community is a ratio of times over the last month: productive time divided by logged time. It never counts rejected parts, and slow running lowers it only when the recorded time of an order exceeds its expected duration. Community also has no link between a work center and the equipment that maintenance looks after, or between a repair, its parts and its cause.

**The answer.** SBR213 calculates **availability x performance x quality** against the rated cycle time, explains the main loss, and follows the repair until the machine restarts. On the demonstration plant Odoo displays about 96 % and SBR213 between 82 and 90 %: [how to read this gap](tests/README.md#validation-in-the-interface).

### University project

SBR213 is a university project in the 5th year of Industrial Engineering and Mechatronics.

| | |
|---|---|
| Module | Methods and Tools for Integrated Engineering (MTIE) |
| Institution | ENSTA, École Nationale Supérieure de Technologie Avancée |

## Project Team

SBR213 is an academic project carried out by a group of four students:

- **Bensaber Ayman**
- **Fouad Izerouken**
- **Ishek Benfiala**
- **Makhlouf Abdelkarim**

## Project Objectives

1. Model two connected business processes in BPMN 2.0, from the order to the delivery and from the data to the maintenance decision.
2. Configure Odoo 17 Community for a manufacturing company.
3. Calculate the complete OEE from standard Odoo records, with verifiable formulas.
4. Turn a loss into an action: alert, work order, spare parts, diagnosis, restart.
5. Validate the results with an independent calculation, and state what is simulated.

## System Architecture

```mermaid
flowchart LR
  U["Operators, technicians, managers<br/>web browser"] --> O["Odoo 17 server<br/>+ six SBR213 modules"]
  O --> P[("PostgreSQL 16")]
  S["Simulator<br/>(exists today)"] -.->|JSON-RPC| O
  G["Gateway of a real plant<br/>(planned)"] -.->|JSON-RPC| O
```

- Formulas and statistics are pure Python, without any Odoo import: they are tested alone.
- Standard Odoo records are extended, not copied, so stock, production and maintenance stay correct.
- Work order states change only through actions that check the transition.
- Dependencies between modules go one way only.

| Process (BPMN 2.0) | Source | Picture |
|---|---|---|
| A - Order to delivery | [bpmn](bpmn/A_order_to_delivery.bpmn) | [png](bpmn/A_order_to_delivery.png) |
| B - Industrial analytics and maintenance decision | [bpmn](bpmn/B_oee_maintenance_decision.bpmn) | [png](bpmn/B_oee_maintenance_decision.png) |

The two processes exchange production events and work orders. Details: [technical architecture](architecture/ARCHITECTURE.md), [processes and screens](documentation/PROCESSES.md).

## Main Modules

| Module | Role |
|---|---|
| `industrial_oee` | **Core**, works alone: OEE engine, losses, reliability, alerts, validation |
| `industrial_eam` | Equipment, work orders, maintenance plans, readings, spare parts |
| `industrial_quality` | Control points, inspections, non-conformities, corrective actions |
| `industrial_control` | Control center, machine page, statistics, prediction, recommendations |
| `industrial_twin` | Plant view, what-if estimate, entry point for machine data |
| `industrial_plant_demo` | Simulated factory, for demonstrations only |

```
odoo-custom-addons/   the six Odoo modules, with their tests
bpmn/                 two BPMN 2.0 processes and their checker
architecture/         technical architecture, machine connection
documentation/        installation, demonstration, user, security and method guides
academic/             project report and presentation
scripts/              installation, start, backup, restore, security, packaging
tests/  demo-data/    test commands and results, simulated factory
brand/  screenshots/  identity and pictures
```

## Technologies Used

| Layer | Technology |
|---|---|
| ERP | Odoo 17.0 Community: Sales, Inventory, Manufacturing, Purchase, Maintenance |
| Logic | Python 3.12, Odoo ORM, SQL. No external Python library |
| Database | PostgreSQL 16 |
| Interface | Odoo views (XML), OWL components (JavaScript), SCSS, SVG, Chart.js supplied with Odoo |
| Processes | BPMN 2.0 |
| Installation | PowerShell and batch scripts for Windows |

## Installation Guide

About 30 minutes on a Windows 10 PC, most of it waiting.

1. Install **Odoo 17** with PostgreSQL: [odoo_setup_17.0.20261124.exe](https://nightly.odoo.com/17.0/nightly/windows/odoo_setup_17.0.20261124.exe) (the tested version). Keep the proposed values.
2. Download `SBR213-2.1.1-windows.zip` from the [release](https://github.com/ayman-mechatronics-software/SBR213/releases/tag/v2.1.1) and extract it, or clone the repository:

   ```powershell
   git clone https://github.com/ayman-mechatronics-software/SBR213.git C:\SBR213
   ```

3. Double-click **Install.bat** and type the PostgreSQL account of Odoo. It creates the simulated factory in 5 to 10 minutes.
4. Double-click **Start.bat**. The browser opens on <http://localhost:8070>.

Every step, with problems and solutions: [installation guide](documentation/INSTALLATION.md).

## Configuration

The installer writes `C:\odoo-custom-addons\odoo.conf`, readable by you and the administrators only. The server listens on port 8070 and accepts connections from this PC only. [odoo.conf.example](odoo-custom-addons/odoo.conf.example) shows the settings without passwords, and the [installation guide](documentation/INSTALLATION.md#configuration) explains them.

To use SBR213 for your own plant, follow the [administrator section](documentation/USER_GUIDE.md#administrator) of the user guide.

## Demo Credentials

For the local demonstration created by the installer:

| Service | Address | User | Password |
|---|---|---|---|
| SBR213 (Odoo), database `smart_factory` | <http://localhost:8070> | `admin` | `admin` |
| PostgreSQL, asked by `Install.bat` | `localhost:5432` | `odoo` | `odoopwd` |

The PostgreSQL values are those proposed by the Odoo setup: use yours if you changed them. Details: [Access Credentials](documentation/INSTALLATION.md#access-credentials). [Changing these passwords](documentation/SECURITY.md#default-credentials-change-them) is mandatory before any real use.

## Demonstration Scenario

From breakdown to restart, in five minutes:

1. *Configuration > Simulate Sensor Values*: set the spindle vibration of the *CNC Turning Center* to 6.2. An alert opens.
2. *Maintenance > Report a Breakdown*: choose this machine and *Bearing failure*. Production stops and a work order opens.
3. In the work order, tab *Spare Parts*: *Add Parts of this Machine*, then *Reserve Parts*. Then *Start Work*.
4. *Finish and Restart Machine*: **refused**, because the diagnosis is missing.
5. Tab *Diagnosis*: enter the cause and the action, then finish. The parts leave the stock, the machine restarts and the OEE is updated.
6. *Performance > Validation*, *Run Validation*: compare the OEE with an independent SQL calculation.

Complete tour, with an OEE calculated by hand: [demonstration](documentation/DEMONSTRATION.md).

## Testing and Validation

- **118 automated tests** pass on new databases: formulas, workflows, rights and a ten-step scenario.
- The OEE equals an **independent SQL calculation** on the six machines, over 60 days (deviation 0.0000).
- Predicting the date of a failure from its average life is weak (mean error 86 %). It is published as it is.

Commands and results: [tests](tests/README.md). Speed with 60 machines: [performance](documentation/PERFORMANCE.md).

## Screenshots

| | |
|---|---|
| **Plant view.** State of every machine | ![Plant view](screenshots/03_plant_view.png) |
| **Machine page.** Reliability, condition against its limits, costs, plans and parts | ![Machine page](screenshots/02_machine_page.png) |
| **OEE dashboard.** Factors, time cascade and losses | ![OEE dashboard](screenshots/04_oee_dashboard.png) |
| **Work order.** Parts, labour and diagnosis | ![Work order](screenshots/05_work_order.png) |
| **Recommendations.** Evidence, reason and expected effect | ![Recommendations](screenshots/08_recommendations.png) |

## Current Capabilities and Limitations

| Implemented and tested | Simulated | Planned, not started |
|---|---|---|
| OEE, losses, MTBF, MTTR, checked against SQL | The factory: machines, orders and 120 days of history | Connection of one real machine |
| Work orders, plans, spare parts linked to stock | All sensor values | MQTT, Modbus or OPC UA gateway |
| Inspections, non-conformities, corrective actions | The movement of the machines in the plant view | Automatic purge of old readings |
| HTTP entry point for machine data, tested with a simulator only | Failure patterns, placed in the data on purpose | French translation |
| Failure prediction with a quality gate. On this data the trained model is **refused** and life statistics are used | | Test on Linux with several users |

- Tested on one Windows 10 PC, with one user at a time, in English and in light mode.
- All data is simulated: the results prove the calculation, not a gain in a real plant.
- The settings suit a demonstration. Read the [checklist](documentation/SECURITY.md#before-a-real-use) before any real use.

## Documentation

| For | Documents |
|---|---|
| First use | [Installation](documentation/INSTALLATION.md) · [Demonstration](documentation/DEMONSTRATION.md) · [User guide](documentation/USER_GUIDE.md) |
| Engineers | [Architecture](architecture/ARCHITECTURE.md) · [Connecting machines](architecture/MACHINE_CONNECTION.md) · [Prediction](documentation/PREDICTION.md) · [Performance](documentation/PERFORMANCE.md) · [Security and backup](documentation/SECURITY.md) |
| Academic | Report: [PDF](academic/SBR213_Academic_Report.pdf), [Word](academic/SBR213_Academic_Report.docx) · Presentation: [PDF](academic/SBR213_Presentation.pdf), [PowerPoint](academic/SBR213_Presentation.pptx) · [Compliance with the assignment](documentation/COMPLIANCE.md) · [Project choice](documentation/PROJECT_CHOICE.md) |
| Reference | [Tests](tests/README.md) · [Demonstration data](demo-data/README.md) · [Changelog](CHANGELOG.md) · [Brand](brand/BRAND.md) |

## License

[LGPL-3.0](LICENSE), which completes the [GPL-3.0](COPYING). Odoo is a trademark of Odoo S.A.; this project is independent of it.

## Version Information

| | |
|---|---|
| Version | **SBR213 2.1.1 - Final Corrected Version** |
| Date | 26 December 2026 |
| Tested with | Odoo 17.0 Community (build 20261124), Python 3.12, PostgreSQL 16, Windows 10 |
| Package | `SBR213-2.1.1-windows.zip`, in the [release v2.1.1](https://github.com/ayman-mechatronics-software/SBR213/releases/tag/v2.1.1) |

Changes of each version: [changelog](CHANGELOG.md).
