# Connecting machines

**No physical machine is connected in this project.** The gateway was tested with the supplied simulator only.

## Options compared

| Protocol | Strength | Weakness here | Decision |
|---|---|---|---|
| HTTP API (Odoo JSON-RPC) | Native in Odoo: users, rights, API keys and transactions | Not made for thousands of values per second | **Implemented** as the only entry point |
| MQTT | Light, made for many sensors and unstable networks | Needs a broker and a permanent client; an Odoo worker is not suited to hold it | Recommended between machines and an external gateway |
| Modbus TCP | Present on most PLCs | Polling, no authentication or encryption | External gateway only, on the machine network |
| WebSockets | Instant display | One more connection to maintain per screen, for states that change every few minutes | Not used: the plant view reloads every 10 seconds |

Not evaluated in detail: OPC UA, which would be a strong choice for recent PLCs.

## Target architecture

```mermaid
flowchart LR
  PLC[PLC or sensor] -->|Modbus TCP, OPC UA| GW[External gateway<br/>filter, average, buffer]
  S[IoT sensor] -->|MQTT over TLS| BR[Broker] --> GW
  GW -->|HTTPS, API key| ODOO[industrial.gateway.push_readings]
  SIM[machine_simulator.py] -.->|today: simulation| ODOO
```

Only the dotted link exists today. The gateway should send averages (for example one per minute) and not raw signals: an ERP database is not a historian.

## Contract of the entry point

`industrial.gateway.push_readings(readings, source)`

- `readings`: at most 500 items `{"code": "TRN-01-1", "value": 3.2, "date": "2026-12-26 14:00:00"}`; the date is in UTC and optional.
- `source`: `gateway` or `simulation`.
- Answer: `{"accepted": 1, "duplicates": 0, "rejected": []}`. Each value is judged alone.
- Sending the same point and date twice is harmless, so a gateway can retry after a network failure.

## Try it

The demonstration user *demo.gateway* has no password. An administrator sets one, signs in as this user and creates a key in *My Profile > Account Security > New API Key*. Then:

```powershell
$env:ODOO_API_KEY = Read-Host 'API key'
python odoo-custom-addons\industrial_twin\simulator\machine_simulator.py --db smart_factory --login demo.gateway --point TRN-01-1 --start 3 --end 6.2
```

Without a key, an administrator can use *Configuration > Simulate Sensor Values*.
