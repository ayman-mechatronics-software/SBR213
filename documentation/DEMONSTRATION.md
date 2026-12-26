# Demonstration

A guided tour of SBR213, about 15 minutes. The factory is **simulated**: no physical machine is connected.

## Before

1. Install and start SBR213: [INSTALLATION.md](INSTALLATION.md).
2. Open <http://localhost:8070>, sign in with the [demo credentials](INSTALLATION.md#access-credentials), and choose **SBR213** in the applications menu.

The simulated history ends the day before the installation. For fresh dates, or to start again from the beginning, create another database; the first one is kept:

```powershell
.\Stop.bat
```

```powershell
.\Install.bat -Database smart_demo
```

```powershell
.\Start.bat -Database smart_demo
```

## 1. See the plant

| Do | See |
|---|---|
| *Control Center* | OEE and its three factors, last 24 hours of each machine, alerts, first decisions |
| Click *CNC Milling Center* | Its page: the spindle vibration is above its warning limit |
| *Plant View* | Six machines on two lines. They move only while Odoo records production |

## 2. From breakdown to restart

| Do | See |
|---|---|
| *Configuration > Simulate Sensor Values*: spindle vibration of the *CNC Turning Center*, 6.2, *Send Simulated Values* | An alert opens |
| *Maintenance > Report a Breakdown*: *CNC Turning Center*, *Bearing failure*, a short description, *Report Breakdown* | Production stops and a corrective work order opens |
| *Plant View* | The machine is still, with a red light |
| Open the work order. Tab *Spare Parts*: *Add Parts of this Machine*, then *Reserve Parts* | The parts are reserved in the Odoo stock |
| *Start Work*, then *Finish and Restart Machine* | **Refused**: the diagnosis is missing |
| Tab *Diagnosis*: failure mode, root cause, action taken. Then *Finish and Restart Machine* | *Done*: parts consumed, machine restarted, OEE recalculated |

In the breakdown form, choose the machine itself, not one of its components.

## 3. Check the calculation

| Do | See |
|---|---|
| *Performance > Dashboard* | Where the time goes and the main losses |
| *Performance > Run the OEE Analysis* | The engine runs again on the chosen period |
| *Performance > Validation*, *Run Validation* | The OEE of six machines against an independent SQL calculation: deviation 0.0000 |
| *Intelligence > Prediction Models* | Three methods compared; the trained model is refused, with the reason |

The last column of the validation shows the OEE of Odoo itself: [why it is higher](../tests/README.md#validation-in-the-interface).

## 4. Calculate one OEE by hand

| Step | Calculation | Result |
|---|---|---|
| Loading time | 480 min of shift, no planned stop | 480 min |
| Availability | 432 min running / 480 | 90 % |
| Performance | 389 parts x 1 min rated / 432 | 90.0 % |
| Quality | 381 good / 389 | 97.9 % |
| **OEE** | 381 good x 1 min / 480 | **79.4 %** |

If the 48 minutes of stop are logged and the order stays within its expected duration, Odoo Community shows 90 %. The speed loss and the rejects make the difference.

## 5. The core module alone

`industrial_oee` works without the five others. A small scenario loads it with 3 products, 2 customers and 10 orders:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\create_demo_database.ps1 -Scenario simple -Database oee_simple
```

Run `Stop.bat`, then `.\Start.bat -Database oee_simple`.
