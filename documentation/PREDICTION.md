# Failure prediction: method and limits

**Question answered:** what is the probability that this machine breaks down on its next production day?

## Three methods compared

| Method | Uses |
|---|---|
| Average failure rate of each machine | Baseline |
| Life model, exponential or Weibull | Run hours since the last failure or service; Weibull only if it fits clearly better |
| Trained model, logistic regression | Run hours, recent failures, measured condition and its change, speed loss |

The logistic regression was preferred to a neural network or a forest: there are few failures, and each weight can be read and explained.

## Honest evaluation

- The split is chronological: trained on the first 70 % of the days, tested on the last 30 %.
- Features of a day use only earlier days. A test checks it.
- Scores: Brier score, log loss, AUC, precision on the riskiest 10 % of machine-days.

The trained model is used **only if all conditions hold**; otherwise the life model stays in use and the reason is displayed:

1. at least 150 machine-days and 25 failures to train, 10 failures to test;
2. AUC of at least 0.65;
3. a Brier score better than the best simple method, with a 90 % bootstrap interval entirely above zero.

This rule was checked on 12 simulated factories of each kind: a real pattern was accepted 12 times out of 12, pure noise 0 times out of 12.

## Result on the demonstration plant

Training: 444 machine-days, 29 failures. Test: 192 machine-days, 11 failures.

| Method | Brier (lower is better) | Log loss | AUC | Share of failures among the riskiest 10 % of days |
|---|--:|--:|--:|--:|
| Average rate | 0.0551 | 0.2278 | 0.38 | 0 % |
| Life model | 0.0529 | 0.2207 | 0.51 | 21 % |
| Trained model | 0.0452 | 0.1873 | 0.76 | 32 % |

The trained model has the best scores, but with 11 failures its advantage is not statistically significant. **It is refused**, and the life model is used, although it separates failures hardly better than chance (AUC 0.51).

This refusal is the expected behaviour, not a defect. These figures come from a simulated factory and **say nothing about a real plant**.

## From probability to decision

The life model knows the hours run, not the state of the machine. The risk level is therefore the higher of:

| | Medium | High |
|---|---|---|
| Score = probability x criticality / 5 | 12 or more | 30 or more |
| Measured condition | Warning limit passed or abnormal drift | Critical limit passed, or warning with less than 4 days to the limit |

- Drift is detected by an EWMA control chart and the Mann-Kendall test.
- The days to the limit come from the Theil-Sen slope of the last 5 days: an extrapolation, not a promise.
- The service interval minimises the cost per hour (age replacement). It is proposed only for a wear-out law.

Each recommendation shows its evidence and whether it comes from a rule, a statistic or the trained model. Nothing is executed without a person's decision.

## Limits

- Few failures per machine: a real plant needs months of history before the trained model can be judged.
- Associations are not causes.
- Train again after a change of machine, product or maintenance policy.
