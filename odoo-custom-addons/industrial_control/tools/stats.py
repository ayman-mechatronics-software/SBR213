"""Statistics used for reliability and prediction. Pure Python, no Odoo, no side effect.

numpy, scipy and scikit-learn are not part of a standard Odoo 17 Windows
installation, and the data volumes of one plant do not need them.
"""
from math import erf, exp, gamma, log, sqrt


def normal_cdf(z):
    return 0.5 * (1 + erf(z / sqrt(2)))


# -- reliability -----------------------------------------------------------
def weibull_fit(times, events):
    """Maximum likelihood (beta, eta) with right censoring, or None.

    times : operating hours of each interval; events : True when it ended by a
    failure, False when it was cut (preventive action, or still running).
    """
    data = [(t, e) for t, e in zip(times, events) if t > 0]
    failures = [t for t, e in data if e]
    if len(failures) < 3 or max(failures) == min(failures):
        return None
    scale = max(t for t, _e in data)
    scaled = [t / scale for t, _e in data]
    mean_log = sum(log(t / scale) for t in failures) / len(failures)

    def score(beta):
        powers = [t ** beta for t in scaled]
        return sum(p * log(t) for p, t in zip(powers, scaled)) / sum(powers) - 1 / beta - mean_log

    low, high = 0.05, 30.0
    if score(low) > 0 or score(high) < 0:
        return None
    for _step in range(80):
        middle = (low + high) / 2
        low, high = (middle, high) if score(middle) < 0 else (low, middle)
    beta = (low + high) / 2
    eta = scale * (sum(t ** beta for t in scaled) / len(failures)) ** (1 / beta)
    return beta, eta


def exponential_fit(times, events):
    """Mean time to failure of a constant failure rate, or None."""
    failures = sum(1 for e in events if e)
    return sum(times) / failures if failures else None


def weibull_reliability(t, beta, eta):
    return exp(-((max(t, 0.0) / eta) ** beta))


def weibull_mean(beta, eta):
    return eta * gamma(1 + 1 / beta)


def failure_probability(age, horizon, beta, eta):
    """P(failure within the horizon | survived up to age)."""
    return 1 - exp((max(age, 0.0) / eta) ** beta - ((max(age, 0.0) + horizon) / eta) ** beta)


def log_likelihood(times, events, beta, eta):
    total = 0.0
    for t, event in zip(times, events):
        t = max(t, 1e-6)
        total -= (t / eta) ** beta
        if event:
            total += log(beta / eta) + (beta - 1) * log(t / eta)
    return total


def compare_life_models(times, events, minimum=5):
    """Score each interval with models fitted on the previous intervals only.

    Returns {'weibull', 'exponential', 'scored'} (sums of log-likelihood, higher
    is better) or None when there are too few failures to compare anything.
    """
    scores = {'weibull': 0.0, 'exponential': 0.0, 'scored': 0}
    for index in range(1, len(times)):
        if sum(events[:index]) < minimum:
            continue
        weibull = weibull_fit(times[:index], events[:index])
        mean = exponential_fit(times[:index], events[:index])
        if weibull:
            one = (times[index:index + 1], events[index:index + 1])
            scores['weibull'] += log_likelihood(*one, *weibull)
            scores['exponential'] += log_likelihood(*one, 1.0, mean)
            scores['scored'] += 1
    return scores if scores['scored'] >= 3 else None


def optimal_interval(beta, eta, preventive_cost, failure_cost, steps=400):
    """Age replacement: (interval, cost per hour, cost per hour without prevention).

    None when prevention cannot pay: failures not driven by age (beta <= 1) or a
    failure not dearer than a planned stop.
    """
    if beta <= 1 or failure_cost <= preventive_cost or preventive_cost <= 0:
        return None
    corrective = failure_cost / weibull_mean(beta, eta)
    best, area, width, previous = None, 0.0, 3.0 * eta / steps, 1.0
    for index in range(1, steps + 1):
        t = index * width
        current = weibull_reliability(t, beta, eta)
        area += (previous + current) / 2 * width
        previous = current
        rate = (preventive_cost * current + failure_cost * (1 - current)) / area
        if best is None or rate < best[1]:
            best = (t, rate)
    return (best[0], best[1], corrective) if best[1] < corrective and best[0] < 3.0 * eta * 0.99 else None


def laplace_trend(event_times, end):
    """Laplace test of failure dates over [0, end]: > 1.96 worsening, < -1.96 improving."""
    count = len(event_times)
    return (sum(event_times) / count - end / 2) / (end * sqrt(1 / (12 * count))) if count >= 4 and end > 0 else 0.0


# -- trends and anomalies --------------------------------------------------
def theil_sen(values):
    """Median slope per step: one wrong value does not change it. No significance is implied."""
    slopes = sorted((values[j] - values[i]) / (j - i) for i in range(len(values) - 1) for j in range(i + 1, len(values)))
    middle = len(slopes) // 2
    if not slopes:
        return 0.0
    return slopes[middle] if len(slopes) % 2 else (slopes[middle - 1] + slopes[middle]) / 2


def mann_kendall(values):
    """(z, slope per step): monotonic trend without any normality assumption."""
    n = len(values)
    if n < 8:
        return 0.0, 0.0
    score = 0
    for i in range(n - 1):
        for j in range(i + 1, n):
            difference = values[j] - values[i]
            score += (difference > 0) - (difference < 0)
    ties = {}
    for value in values:
        ties[value] = ties.get(value, 0) + 1
    variance = (n * (n - 1) * (2 * n + 5) - sum(t * (t - 1) * (2 * t + 5) for t in ties.values())) / 18
    z = (score - (score > 0) + (score < 0)) / sqrt(variance) if variance > 0 else 0.0
    return z, theil_sen(values)


def ewma_anomaly(values, baseline=20, smoothing=0.2, width=3.0):
    """EWMA control chart. {'z', 'mean', 'sigma', 'signal'} for the last value, or None.

    The first `baseline` values define the normal behaviour of the machine.
    """
    if len(values) < baseline + 5:
        return None
    reference = values[:baseline]
    mean = sum(reference) / baseline
    sigma = sqrt(sum((v - mean) ** 2 for v in reference) / (baseline - 1))
    if sigma <= 0:
        return None
    level, steps = mean, len(values) - baseline
    for value in values[baseline:]:
        level = smoothing * value + (1 - smoothing) * level
    spread = sigma * sqrt(smoothing / (2 - smoothing) * (1 - (1 - smoothing) ** (2 * steps)))
    z = (level - mean) / spread
    return {'z': z, 'mean': mean, 'sigma': sigma, 'level': level, 'signal': abs(z) > width}


# -- trained model ---------------------------------------------------------
def _solve(matrix, vector):
    """Gaussian elimination with partial pivoting."""
    n = len(vector)
    rows = [list(row) + [value] for row, value in zip(matrix, vector)]
    for column in range(n):
        pivot = max(range(column, n), key=lambda r: abs(rows[r][column]))
        rows[column], rows[pivot] = rows[pivot], rows[column]
        for r in range(column + 1, n):
            factor = rows[r][column] / rows[column][column]
            for c in range(column, n + 1):
                rows[r][c] -= factor * rows[column][c]
    result = [0.0] * n
    for r in range(n - 1, -1, -1):
        result[r] = (rows[r][n] - sum(rows[r][c] * result[c] for c in range(r + 1, n))) / rows[r][r]
    return result


def logistic_fit(rows, labels, ridge=1.0, iterations=25):
    """Ridge logistic regression by Newton's method on standardised features.

    Returns {'mean', 'scale', 'weights'}; weights[0] is the intercept.
    """
    size = len(rows[0])
    mean = [sum(row[k] for row in rows) / len(rows) for k in range(size)]
    scale = [sqrt(sum((row[k] - mean[k]) ** 2 for row in rows) / len(rows)) or 1.0 for k in range(size)]
    design = [[1.0] + [(row[k] - mean[k]) / scale[k] for k in range(size)] for row in rows]
    weights = [0.0] * (size + 1)
    for _step in range(iterations):
        gradient = [0.0] * (size + 1)
        hessian = [[0.0] * (size + 1) for _k in range(size + 1)]
        for x, label in zip(design, labels):
            p = _sigmoid(sum(w * v for w, v in zip(weights, x)))
            for i, left in enumerate(x):
                gradient[i] += (label - p) * left
                for j in range(i + 1):
                    hessian[i][j] += p * (1 - p) * left * x[j]
        for i in range(size + 1):
            if i:
                gradient[i] -= ridge * weights[i]
                hessian[i][i] += ridge
            hessian[i][i] += 1e-9
            for j in range(i):
                hessian[j][i] = hessian[i][j]
        change = _solve(hessian, gradient)
        weights = [w + d for w, d in zip(weights, change)]
        if max(abs(d) for d in change) < 1e-8:
            break
    return {'mean': mean, 'scale': scale, 'weights': weights}


def _sigmoid(value):
    return 1 / (1 + exp(-max(min(value, 35.0), -35.0)))


def logistic_contributions(model, row):
    """Contribution of each feature to the log-odds: makes a prediction explainable."""
    return [w * (v - m) / s for w, v, m, s in zip(model['weights'][1:], row, model['mean'], model['scale'])]


def logistic_predict(model, row):
    return _sigmoid(model['weights'][0] + sum(logistic_contributions(model, row)))


# -- validation metrics ----------------------------------------------------
def brier(probabilities, labels):
    return sum((p - y) ** 2 for p, y in zip(probabilities, labels)) / len(labels)


def log_loss(probabilities, labels):
    clipped = [min(max(p, 1e-6), 1 - 1e-6) for p in probabilities]
    return -sum(log(p) if y else log(1 - p) for p, y in zip(clipped, labels)) / len(labels)


def auc(probabilities, labels):
    """Probability that a failure day gets a higher score than a normal day. 0.5 = chance."""
    order = sorted(range(len(labels)), key=lambda i: probabilities[i])
    ranks, index = [0.0] * len(labels), 0
    while index < len(order):
        end = index
        while end + 1 < len(order) and probabilities[order[end + 1]] == probabilities[order[index]]:
            end += 1
        for position in range(index, end + 1):
            ranks[order[position]] = (index + end) / 2 + 1
        index = end + 1
    positives = sum(labels)
    negatives = len(labels) - positives
    if not positives or not negatives:
        return None
    return (sum(r for r, y in zip(ranks, labels) if y) - positives * (positives + 1) / 2) / (positives * negatives)


def poisson_stock(demand, service=0.95):
    """Smallest stock covering a Poisson demand with the wanted probability."""
    if demand <= 0:
        return 0
    term = cumulated = exp(-demand)
    quantity = 0
    while cumulated < service and quantity < 10000:
        quantity += 1
        term *= demand / quantity
        cumulated += term
    return quantity
