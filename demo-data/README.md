# Demonstration data

All data is **fictional**. The generators only write events (orders, stops, rejects, sensor values). Every indicator is calculated by the modules.

## Plant scenario (default)

| Assignment | Scenario |
|---|---|
| 2-3 products | Pump Shaft PS-40, Mounting Bracket MB-25, Steel Blank S355 (raw material) |
| 1-2 partners | 2 customers, and 1 supplier for the parts |
| 5-10 historical records | 10 sale orders |

Around them: 2 lines of 3 machines, 3 shifts, 120 days, 122 manufacturing orders, 97 maintenance work orders, 6 spare parts and 8 user accounts without password.

- The factory is simulated by [factory_model.py](../odoo-custom-addons/industrial_plant_demo/tools/factory_model.py). The same seed always gives the same factory.
- Failures follow a wear-out law, and some are preceded by a rising sensor value. This pattern was put in the data on purpose, so finding it proves nothing about a real machine.
- Sensor values carry the source *Simulation*, and the screens show a *Simulated data* badge.
- The starting situation contains problems to solve: a milling spindle and a welding robot that degrade, rising rejects on the robot, a missing belt and an overdue order.
- The history ends when the database is created. Create a new one before a demonstration: see [DEMONSTRATION.md](../documentation/DEMONSTRATION.md).

## Simple scenario

`-Scenario simple` loads version 1: 2 machines, 10 orders over 20 working days, from [orders.csv](../odoo-custom-addons/industrial_oee/demo/orders.csv) and [stops.csv](../odoo-custom-addons/industrial_oee/demo/stops.csv). Each order goes through the standard Odoo steps, from sale to delivery. It is small enough to check by hand.
