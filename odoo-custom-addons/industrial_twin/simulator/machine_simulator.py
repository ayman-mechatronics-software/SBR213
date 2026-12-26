"""Machine simulator: sends SIMULATED sensor values to Odoo. Python standard library only.

It replaces a real acquisition gateway in demonstrations. Every value is stored
with the source "Simulation". No physical machine is connected.

    set ODOO_API_KEY=<key of the gateway user>
    python machine_simulator.py --db smart_factory --login demo.gateway --point TRN-01-1 --start 3 --end 6.2

The key is read from the environment so that it never appears in a command history.
"""
import argparse
import json
import os
import random
import sys
import time
import urllib.request


def call(url, service, method, *args):
    body = json.dumps({"jsonrpc": "2.0", "method": "call", "id": 1,
                       "params": {"service": service, "method": method, "args": args}}).encode()
    request = urllib.request.Request(url + "/jsonrpc", body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=15) as response:
        answer = json.load(response)
    if "error" in answer:
        raise RuntimeError(answer["error"]["data"]["message"])
    return answer["result"]


def main():
    parser = argparse.ArgumentParser(description="Send simulated machine readings to Odoo.")
    parser.add_argument("--url", default="http://localhost:8070")
    parser.add_argument("--db", required=True)
    parser.add_argument("--login", required=True)
    parser.add_argument("--point", required=True, help="code of the measurement point")
    parser.add_argument("--start", type=float, required=True, help="first value")
    parser.add_argument("--end", type=float, required=True, help="last value")
    parser.add_argument("--count", type=int, default=10)
    parser.add_argument("--interval", type=float, default=3, help="seconds between two values")
    parser.add_argument("--noise", type=float, default=0.1)
    options = parser.parse_args()
    key = os.environ.get("ODOO_API_KEY")
    if not key:
        sys.exit("Set the ODOO_API_KEY environment variable first.")
    uid = call(options.url, "common", "authenticate", options.db, options.login, key, {})
    if not uid:
        sys.exit("Login refused: check the database, the login and the API key.")
    for index in range(options.count):
        share = index / max(options.count - 1, 1)
        value = options.start + (options.end - options.start) * share + random.gauss(0, options.noise)
        reading = {"code": options.point, "value": round(value, 2), "date": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime())}
        result = call(options.url, "object", "execute_kw", options.db, uid, key,
                      "industrial.gateway", "push_readings", [[reading], "simulation"])
        print(f"SIMULATION {reading['date']} {options.point} = {reading['value']}: {result}", flush=True)
        if index < options.count - 1:
            time.sleep(options.interval)


if __name__ == "__main__":
    main()
