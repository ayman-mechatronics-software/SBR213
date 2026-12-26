"""Random model of a small factory. It produces raw events only, never an indicator.

Every machine is healthy until a degradation starts. Each day of degradation raises
the measured condition, slows the machine and increases rejects and the chance of
a breakdown. A repair or a preventive service restores the machine. The starting
date of a degradation is random, except on the press, where it depends on the hours
run (wear-out). The indicators, trends and predictions shown in Odoo are all
calculated by the platform from these events.
"""
from math import exp
from random import Random

DAY = 1440  # minutes: three shifts of eight hours, seven days a week

# cycle: rated minutes per part; speed: usual share of the rated speed; onset: chance
# per day that a degradation starts; sudden: chance per day of a breakdown without
# warning; repair: median minutes of a repair.
MACHINES = {
    'TRN-01': {'line': 'L1', 'cycle': 8.0, 'speed': 0.95, 'reject': 0.010, 'onset': 0.06, 'sudden': 0.010, 'repair': 110},
    'MIL-01': {'line': 'L1', 'cycle': 8.2, 'speed': 0.96, 'reject': 0.014, 'onset': 0.12, 'sudden': 0.012, 'repair': 150},
    'WSH-01': {'line': 'L1', 'cycle': 7.7, 'speed': 0.95, 'reject': 0.002, 'onset': 0.05, 'sudden': 0.008, 'repair': 60},
    'PRS-01': {'line': 'L2', 'cycle': 5.2, 'speed': 0.95, 'reject': 0.012, 'wear': (3.5, 190.0), 'sudden': 0.008, 'repair': 170},
    'WLD-01': {'line': 'L2', 'cycle': 5.3, 'speed': 0.96, 'reject': 0.013, 'onset': 0.10, 'sudden': 0.012, 'repair': 80},
    'ASM-01': {'line': 'L2', 'cycle': 5.0, 'speed': 0.95, 'reject': 0.004, 'onset': 0.05, 'sudden': 0.010, 'repair': 50},
}
SERVICE_HOURS, SERVICE_MINUTES = 320.0, 60
LIVE_MACHINE, RISK_MACHINE, DRIFT_MACHINE = 'TRN-01', 'MIL-01', 'WLD-01'


def simulate(days, seed=2027):
    """[{machine: {'events': [(start, stop, kind)], 'levels': [...], 'rejects', 'measure'}, 'quantity': {line: n}}] per day.

    kind: run, setup, material, planned, service or breakdown. Minutes are counted
    from midnight. The last days are arranged so that the demonstration starts from
    a known situation: one healthy machine, one degrading, one with rising rejects.
    """
    random = Random(seed)
    state = {code: {'age': 0.0, 'service': random.uniform(0, 250), 'stage': 0} for code in MACHINES}
    history = []
    for index in range(days):
        left = days - index  # 1 = yesterday
        day = {'quantity': {}}
        for code, spec in MACHINES.items():
            day[code] = _simulate_day(random, code, spec, state[code], left)
        for line in ('L1', 'L2'):
            codes = [code for code, spec in MACHINES.items() if spec['line'] == line]
            capacity = min(day[c]['run'] * day[c]['speed'] / MACHINES[c]['cycle'] for c in codes)
            quantity = day['quantity'][line] = int(capacity)
            for code in codes:
                rate = day[code]['reject_rate']
                day[code]['rejects'] = sum(random.random() < rate for _part in range(quantity))
        history.append(day)
    return history


def _simulate_day(random, code, spec, state, left):
    stage_before = state['stage']
    if left <= 4 and code == RISK_MACHINE:
        state['stage'] = 5 - left  # stages 1 to 4 over the last four days
        broken = False
    elif left <= 9 and code == LIVE_MACHINE or left <= 6 and code == RISK_MACHINE:
        state['stage'], broken = 0, False
    else:
        if state['stage']:
            state['stage'] += 1
        elif 'wear' in spec:
            shape, scale = spec['wear']
            if random.random() < 1 - exp((state['age'] / scale) ** shape - ((state['age'] + 21) / scale) ** shape):
                state['stage'] = 1
        elif random.random() < spec['onset']:
            state['stage'] = 1
        broken = random.random() < min(0.22 * state['stage'], 0.95) + spec['sudden']
    stage = state['stage']
    stops = [(0, random.randint(18, 32), 'setup')]
    serviced = state['service'] >= SERVICE_HOURS or (left == 9 and code == LIVE_MACHINE)
    if serviced:
        stops.append((480, 480 + SERVICE_MINUTES, 'service'))
    stops.append((960, 975, 'planned'))
    if random.random() < 0.10:
        start = random.randint(560, 900)
        stops.append((start, start + random.randint(15, 50), 'material'))
    if broken:
        start = random.randint(990, 1200)
        minutes = min(int(spec['repair'] * exp(random.gauss(0, 0.35))), DAY - start - 5)
        stops.append((start, start + minutes, 'breakdown'))
    stops.sort()
    events, cursor = [], 0
    for start, stop, kind in stops:
        start = max(start, cursor)
        if stop <= start:
            continue
        if start > cursor:
            events.append((cursor, start, 'run'))
        events.append((start, stop, kind))
        cursor = stop
    events.append((cursor, DAY, 'run'))
    run = sum(stop - start for start, stop, kind in events if kind == 'run')
    drift = 0.035 if code == DRIFT_MACHINE and left <= 7 else 0.0
    # Share of the critical limit: about 45 % when healthy, 11 points more per day of degradation.
    levels = [min(0.45 + 0.11 * (stage if stage else 0) + random.gauss(0, 0.025), 0.99) for _reading in range(3)]
    result = {
        'events': events, 'run': run, 'stage': stage, 'levels': levels,
        'speed': spec['speed'] - 0.02 * min(stage, 5) + random.gauss(0, 0.008),
        'reject_rate': spec['reject'] + 0.004 * min(stage, 5) + drift,
        'deviation': random.gauss(0, 1) + 0.45 * stage, 'cause': random.random()}
    hours = run / 60
    state['age'] += hours
    state['service'] += hours
    if serviced:
        state.update(service=0.0, age=0.0, stage=0)
        if stage_before and not broken:
            result['service_found_degradation'] = True
    if broken:
        state.update(age=0.0, stage=0)
    return result
