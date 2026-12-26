"""Pure industrial-engineering formulas. No Odoo dependency, no side effect."""
from math import exp, log


def ratios(loading, run, ideal, valuable):
    """Return A, P, Q and OEE in percent from durations expressed in minutes.

    loading  : opening time - planned stops
    run      : loading - downtime
    ideal    : rated cycle time x total quantity
    valuable : rated cycle time x good quantity

    Values above 100 % are deliberately not capped: they reveal a wrong rated
    cycle time or missing time logs, which must be fixed and not hidden.
    """
    def percent(part, whole):
        return 100.0 * part / whole if whole > 0 else 0.0

    availability = percent(run, loading)
    performance = percent(ideal, run)
    quality = percent(valuable, ideal)
    return {
        'availability': availability,
        'performance': performance,
        'quality': quality,
        'oee': availability * performance * quality / 10000.0,
    }


def mean_time(total_hours, failures):
    """MTBF (from operating hours) or MTTR (from repair hours); 0 if no failure."""
    return total_hours / failures if failures else 0.0


def reliability(hours, mtbf):
    """R(t) = exp(-t / MTBF), constant failure rate."""
    return exp(-hours / mtbf) if mtbf > 0 else 0.0


def preventive_interval(mtbf, target_percent):
    """Operating hours after which R(t) falls to the target: T = -MTBF.ln(R*)."""
    if mtbf <= 0 or not 0 < target_percent < 100:
        return 0.0
    return -mtbf * log(target_percent / 100.0)


def dominant_loss(loading, run, ideal, valuable):
    """Name of the OEE factor that costs the most minutes."""
    losses = {
        'availability': loading - run,
        'performance': run - ideal,
        'quality': ideal - valuable,
    }
    return max(losses, key=losses.get)


def pareto(values):
    """[{name, minutes, share, cumulated}] in descending order from {name: value}."""
    total, cumulated, result = sum(values.values()), 0.0, []
    for name, value in sorted(values.items(), key=lambda item: -item[1]):
        share = 100.0 * value / total if total else 0.0
        cumulated += share
        result.append({'name': name, 'minutes': value, 'share': share, 'cumulated': cumulated})
    return result
