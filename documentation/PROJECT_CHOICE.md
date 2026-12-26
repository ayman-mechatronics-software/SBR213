# Project choice

Scores from 1 (weak) to 5 (strong). They are an engineering judgement, not a measurement.

| Criterion | Maintenance & OEE | Reorder optimizer | Quality & scrap | Supplier score | Sales forecast |
|---|:-:|:-:|:-:|:-:|:-:|
| Industrial relevance | 5 | 4 | 4 | 4 | 3 |
| Engineering value (mechatronics) | 5 | 3 | 4 | 2 | 2 |
| Python and algorithms | 4 | 4 | 3 | 3 | 5 |
| Odoo integration depth | 5 | 4 | 4 | 3 | 3 |
| Data available in Odoo | 4 | 4 | 3 | 4 | 5 |
| Verifiable results | 5 | 4 | 4 | 4 | 3 |
| Demonstration impact | 5 | 3 | 4 | 3 | 3 |
| Ease of implementation | 3 | 4 | 4 | 4 | 4 |
| **Total / 40** | **36** | **30** | **30** | **27** | **28** |

**Choice: Preventive Maintenance & OEE.** It connects machine behaviour to the ERP, covers quality through the Q factor, and its results can be checked by hand. It also answers a real gap: the native Community OEE is a ratio of times that never counts rejects and sees slow running only beyond the expected duration of an order, and Community does not link work centers to maintenance equipment.

A forecast on 5 to 10 records, as the assignment specifies, would have had little statistical meaning. The professor's `sales_prediction` example is therefore not reused; the assignment allows a free choice.

## From module to platform

Version 2 extends the same subject instead of adding unrelated ones. A module was added only when the OEE needed it to lead to an action:

| Question raised by the OEE | Answer |
|---|---|
| The machine stops too often. Who repairs it, with which parts? | Assets and maintenance |
| Too many parts are rejected. Why? | Quality |
| What should be done first? | Control center and recommendations |
| What is happening now? | Plant view and readings |

The core required by the assignment stays in `industrial_oee`, which can be installed and presented alone.
