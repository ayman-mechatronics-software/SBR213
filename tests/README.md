# Tests and validation

## Automated tests

118 tests, run on a new, **disposable database** that the command creates (about 5 minutes):

```powershell
& "C:\Program Files\Odoo 17.0.20261124\python\python.exe" "C:\Program Files\Odoo 17.0.20261124\server\odoo-bin" -c C:\odoo-custom-addons\odoo.conf -d oee_test -i industrial_plant_demo --without-demo=all --test-tags /industrial_oee,/industrial_eam,/industrial_quality,/industrial_control,/industrial_twin,/industrial_plant_demo --stop-after-init --logfile=
```

Run `Stop.bat` first, or add `--http-port 8175`.

| Module | Tests | Covers |
|---|--:|---|
| `industrial_oee` | 36 | Closed sign-up, formulas, hand-computed day, multi-day orders, overtime, midnight, time zones, alerts, rights, simple scenario |
| `industrial_eam` | 31 | Breakdown to repair, stock reservation and consumption, forbidden transitions, plans, readings, alert rules, scope of each role |
| `industrial_quality` | 10 | Blocking inspection, scrap, rework, corrective actions, capability, drift |
| `industrial_control` | 24 | Machine page, 24-hour timeline, statistics against known results and a simulation, no use of future data, quality gate of the model, recommendations |
| `industrial_twin` | 3 | Gateway: valid, repeated and refused values, rights, machine states |
| `industrial_plant_demo` | 14 | Simulator, stock, OEE against the events, SQL validation, ten-step scenario |

The Odoo log counts a few more "tests" per module: it also counts sub-tests.

## Validation in the interface

*Performance > Validation > Run Validation* recomputes the OEE in SQL, without the engine. Tolerance: 0.1 point.

| Machine | Module OEE | Independent SQL | Odoo native |
|---|--:|--:|--:|
| CNC Turning Center | 88.14 | 88.14 | 96.31 |
| CNC Milling Center | 89.76 | 89.76 | 96.73 |
| Washing Station | 84.06 | 84.06 | 96.36 |
| Hydraulic Press 160T | 88.09 | 88.09 | 96.29 |
| Welding Robot | 87.91 | 87.91 | 95.96 |
| Assembly Station | 82.57 | 82.57 | 96.51 |

60 completed days, 27 October to 25 December 2026. In the simple scenario, the two machines also agree: 75.26 and 76.65.

**How to read the native column.** It is the value that Odoo displays, over the last month. It moves slightly with the moment of the reading. The same formula over the 60 days gives 96.1 to 96.5 %.

| | Odoo Community | SBR213 |
|---|---|---|
| Formula | Productive time / logged time | Availability x performance x quality |
| Rejected parts | Never counted | Counted in quality |
| Slow running | Only the time beyond the expected duration of an order, which Odoo then records as *Reduced Speed* | Compared with the rated cycle time |
| Period | Last month | Any period, by day and shift |

The simulator records all running time as productive, so it does not use the *Reduced Speed* rule of Odoo. If the overruns were classified by this rule, we estimate the native value between 93.1 and 95.9 % over the 60 days. The gap remains: the expected duration includes a margin of 10 % over the rated cycle time, and rejects are not counted.

**Failure backtest: weak.** The same screen predicts each past failure from the mean of the earlier ones. Over 6 predictions the mean error is **86 %** on the plant (16 % in the simple scenario). An average life cannot date a failure. The interval is still useful: 83 % of these failures came after the recommended service, for a target of 70 %. This is also why condition monitoring was added.

## BPMN

```powershell
python bpmn\check_and_render.py
```

Any Python 3 works, including the one supplied with Odoo. It checks connections, gateways, lanes, messages and reachability, then redraws the SVG files. Both files also open in the bpmn.io editor without error or warning. They were not checked against the official OMG schema.
