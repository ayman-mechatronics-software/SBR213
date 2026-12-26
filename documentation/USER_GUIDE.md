# User guide

For the people who use SBR213 every day. Installation is described in [INSTALLATION.md](INSTALLATION.md).

- [Find your way](#find-your-way)
- [Control center](#control-center)
- [Machine page](#machine-page)
- [Plant view](#plant-view)
- [Operator: report a breakdown or a stop](#operator)
- [Technician: carry out a work order](#technician)
- [Maintenance manager](#maintenance-manager)
- [Quality](#quality)
- [Production manager: OEE](#production-manager)
- [Administrator: set up a plant](#administrator)
- [Vocabulary](#vocabulary)

## Find your way

Open <http://localhost:8070>, sign in, and choose **SBR213** in the applications menu.

| Menu | For what |
|---|---|
| Control Center | See the situation and decide |
| Plant View | See which machine runs, stops or degrades |
| Equipment | Machine register, criticality, documents |
| Alerts | Everything that needs attention, with one owner |
| Maintenance | Breakdowns, work orders, plans, readings |
| Spare Parts | Stock of parts and use |
| Quality | Inspections, non-conformities |
| Performance | OEE, losses, stops, validation |
| Intelligence | Machine health, recommendations, prediction |
| Configuration | Lines, shifts, limits, reasons |

You see only the menus of your role. A violet **Simulated data** badge means that the factory is a demonstration.

## Control center

![Control center](../screenshots/01_control_center.png)

Five sections: *Overview*, *Machines*, *Maintenance*, *Production & Quality*, *Intelligence*. Choose the line and the period at the top right. The page refreshes every minute.

- **Rings:** availability, performance and quality. The number in the middle is the OEE.
- **Tiles:** click one to open the list behind the figure.
- **Machines, last 24 hours:** each band shows when the machine ran or stopped. Move the mouse over it to read the time and the reason. Click to open the machine page.
- **Charts:** click a point or a bar to open its records. The last point is the current day, still incomplete.

## Machine page

![Machine page](../screenshots/02_machine_page.png)

One page for one machine: state, OEE, risk, reliability, last 24 hours, losses, measurements with their limits, work orders, plans and parts. *Report a breakdown* starts from here. *Full record* opens the complete equipment form.

**Failure risk** combines the probability of failure and the criticality of the machine. It also rises when a measurement is out of limits, which is why a machine can show a high risk with a small probability.

## Plant view

![Plant view](../screenshots/03_plant_view.png)

The lines in the order of the material flow. A machine moves when its production time is being recorded; its light is green when it runs, amber during a repair and red when it is down. Click a machine to see its details.

**What if?** estimates the OEE if part of a loss disappeared. It is a calculation: nothing is written.

## Operator

**The machine breaks down**

1. *Maintenance > Report a Breakdown*, or the red button of the machine page.
2. Choose the machine and what you see, describe it, and tick *Safety Risk* if someone could be hurt.
3. *Report Breakdown*. The production timer stops, maintenance is warned and a work order opens.

**The machine stops for another reason** (setup, missing material): *Performance > Declare a Machine Stop*.

## Technician

![Work order](../screenshots/05_work_order.png)

Your orders are in *Maintenance > Work Orders*.

1. Tab **Spare Parts**: *Add Parts of this Machine*, then *Reserve Parts*.
2. **Start Work**.
3. Tab **Work**: tick the checklist.
4. Tab **Diagnosis**: failure mode, root cause, action taken. A repair cannot be closed without them.
5. Tab **Labour and Cost**: add the hours.
6. **Finish and Restart Machine**: the parts leave the stock, production resumes, and the OEE is calculated again.

If a part is missing, use *Put on Hold* and give the reason.

## Maintenance manager

- **Plan:** *Maintenance > Maintenance Plans*. A service is triggered by a date, by running hours or by a measured condition.
- **Decide:** *Intelligence > Recommendations*. Each one shows the data used, the reason, the action and its expected effect. Accept it to open the work order, or dismiss it with a note.
- **Judge the prediction:** *Intelligence > Prediction Models* shows how each method performed on days it had never seen. When the trained model is not clearly better, it is refused and the life statistics of the machine are used.

## Quality

1. An inspection opens for the manufacturing orders that a control point covers. When its control point blocks the order, the order cannot be closed until the result is recorded.
2. Enter the measures or the result.
3. A failed inspection opens a non-conformity: choose scrap or rework, find the cause, define the corrective action.

Scrapped and reworked parts lower the quality factor of the OEE.

## Production manager

*Performance > Dashboard* shows the OEE, where the time goes and the main losses.

| Factor | Falls when | First thing to check |
|---|---|---|
| Availability | The machine is stopped | The loss Pareto |
| Performance | It runs slower than its rated cycle | The rated cycle time, then micro-stops |
| Quality | Parts are scrapped or reworked | *Quality > Non-conformities* |

The OEE is calculated every night. *Run the OEE Analysis* does it now. *Validation* compares it with an independent SQL calculation.

## Administrator

On your own database, install *SBR213 Plant View*, never *SBR213 Demonstration Plant*. Then, in this order:

1. *Configuration*: create the lines and the shifts.
2. Work centers: line, working hours, hourly cost, OEE target.
3. Operations: the rated cycle time. **The OEE is only as good as this value.**
4. *Configuration > Stop Reasons*: mark the breakdowns and the planned stops.
5. *Equipment*: one per machine, linked to its work center. Set the criticality, the parts, the position on the line and the drawing.
6. *Maintenance > Measurement Points*: the warning and critical limits.
7. *Settings > Users*: one role per person. See [SECURITY.md](SECURITY.md).

Do the [checklist before a real use](SECURITY.md#before-a-real-use).

## Vocabulary

| Term | Meaning |
|---|---|
| OEE (TRS in French) | Availability x performance x quality |
| MTBF | Mean running time between two failures |
| MTTR | Mean time to repair |
| Criticality A, B, C | Effect of a failure on safety, production, quality and cost |
| Condition | Measured value as a share of its critical limit |
| Non-conformity | Parts that do not meet the requirement |
