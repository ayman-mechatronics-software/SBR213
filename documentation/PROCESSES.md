# Business processes and modules

| Process | Source | Picture |
|---|---|---|
| A - Order to delivery | [bpmn](../bpmn/A_order_to_delivery.bpmn) | [png](../bpmn/A_order_to_delivery.png) |
| B - Industrial analytics and maintenance decision | [bpmn](../bpmn/B_oee_maintenance_decision.bpmn) | [png](../bpmn/B_oee_maintenance_decision.png) |

**Exchanges.** A sends production events, breakdowns and readings to B. B sends maintenance work orders to A.

## Process A

| Step | Who | In Odoo |
|---|---|---|
| Create and confirm the order | Sales | `sale.order` |
| *Finished goods in stock?* | Sales | Delivery from stock, or a manufacturing order |
| *Raw material available?* | Inventory | Reservation, or purchase |
| Execute work orders, log time and stops | Production | `mrp.workorder`, time logs; *Report a Breakdown* |
| Inspect, *Parts conform?* | Production | `industrial.quality.inspection`; a blocking control prevents closing the order |
| Scrap or rework | Quality manager | `industrial.nonconformity`, `stock.scrap` |
| Close the order and deliver | Production, inventory | `mrp.production`, `stock.picking` |

## Process B

| Step | Who | In Odoo |
|---|---|---|
| Compute OEE, reliability, risk | Automatic, or *Run the OEE Analysis* | `oee.engine`, `industrial.health.snapshot` |
| *Rolling OEE below the threshold?* | Automatic | Alert on the factor that costs the most minutes |
| *Dominant loss?* | Automatic | Quality goes to the process, the rest to maintenance |
| *Preventive service due?* | Automatic | Maintenance plans |
| Breakdown or condition plan | Production, sensors | Work order at once |
| Review recommendations | Managers | Control center; accept or dismiss |
| Plan, *Parts available?* | Maintenance, stores | Reservation of the spare parts, reordering |
| Repair, record the cause, close | Technician | Parts consumed, machine restarted, alert resolved, OEE recalculated |

The BPMN shows the normal flow. Replenishment and the execution of a work order are collapsed sub-processes: their detail is the standard Odoo one.
