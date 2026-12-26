# Compliance report

Audit of 26 December 2026, version 2.1.1. Odoo 17.0 Community (build 20261124), Python 3.12, PostgreSQL 16, Windows 10.

## Requirements of the assignment

| Requirement | Implementation | Evidence | Status |
|---|---|---|---|
| Two connected BPMN 2.0 processes, with data exchanges | [Processes A and B](PROCESSES.md) | Structure checked by script, opened in bpmn.io without warning | Verified |
| At least one decision gateway | 3 in A, 4 in B | Same | Verified |
| Odoo 17 CE on Windows, on-premise | Port 8070, `C:\odoo-custom-addons`, `C:\odoo-data` | Server started, screens opened | Verified |
| Sales and Inventory, others as needed | Plus Manufacturing, Purchase, Maintenance | Installed by the modules | Verified |
| 2-3 products, 1-2 partners, 5-10 records | 3 products, 2 customers, 10 sale orders in both scenarios. The complete plant adds 6 spare parts and 1 supplier | Counted in the database | Verified |
| Custom module: manifest, init, models, XML views, menus | `industrial_oee`, extended by five modules | Installed on a new database | Verified |
| Core algorithm in Python | `oee_math.py`, `oee_engine.py` | 36 tests | Verified |
| Started from the interface, results in Odoo views | *Run the OEE Analysis*, *Run Validation*, wizards | Played in a browser, no console error | Verified |
| Accuracy checked on historical data | [Validation](../tests/README.md) | Deviation 0.0000 on 6 machines | Verified |
| GitHub repository: module, BPMN, concise README | This repository | Cloned and installed in new folders | Verified |
| Video, 5 to 10 minutes, with voice | Separate deliverable. The same scenario can be played live: [demonstration](DEMONSTRATION.md) | Not published here | **In preparation** |

The assignment asks for no PDF report or screenshots. The [report and presentation](../academic) and the pictures are therefore complements, not required deliverables.

## Quality gates

| Gate | Result | Remaining |
|---|---|---|
| 1. Academic compliance | Passed, except the video | Video |
| 2. Functional completeness | Passed: breakdown to restart played in the interface | MQTT and Modbus are documented, not implemented |
| 3. Industrial correctness | Passed: OEE equal to SQL and to the simulated events | Data is simulated; prediction is weak and says so |
| 4. Integration | Passed: stock, production and maintenance updated by the same flow | No physical machine |
| 5. Security | Passed: 23 access attempts behaved as designed | No external penetration test; demonstration settings |
| 6. Tests on a clean database | Passed: 118 tests, 0 failure | One operating system only |
| 7. Interface | Passed: main screens and complete scenario replayed on version 2.1, control center on a phone width | English, Edge, light mode only |
| 8. Documentation | Passed | - |
| 9. Reproducibility | Passed: package installed, updated, started and stopped in new folders; backup restored with identical counts | Fresh Windows installation not tested |
| 10. Delivery | **Incomplete** | Video |

## What is real and what is simulated

| Shown in the demonstration | Status |
|---|---|
| Sales, stock, manufacturing, purchase and maintenance documents | Real Odoo records, created by script for a fictitious company |
| OEE, losses, MTBF, MTTR, costs, alerts, work orders | Implemented: calculated by the modules from these records |
| Validation by independent SQL | Implemented, run live |
| Failure prediction | Implemented. The trained model is refused on this data; life statistics are used |
| Sensor values and history of the machines | **Simulated**, with a badge on the screens |
| Movement in the plant view | **Illustration** of the state recorded in Odoo |
| MQTT, Modbus, OPC UA, physical machine | **Not implemented**: architecture described only |

## Other checks of the audit

- **Upgrade from version 1**, on a copy: same 40 OEE records, same minutes, same alerts; validation still passed.
- **Speed** with 60 machines: every page under 1 second on the server. See [PERFORMANCE.md](PERFORMANCE.md).
- **Installation package**: built from the committed files only; it contains no configuration, password or backup.
- **Secrets**: `odoo.conf` is ignored, and its passwords appear in no file and nowhere in the Git history.
- **Personal data**: none in the files. Git commits show the GitHub account name and its anonymous address.
