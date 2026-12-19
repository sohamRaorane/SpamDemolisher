# SpecOracle golden evaluation

Plans are checked-in deterministic replays; no model generation was run. This first golden set exercises the supported integer inclusive-threshold plan only. It does not estimate general language understanding or live-provider cost.

- Eligible cases: 20
- Attempted cases: 20/20
- Completed cases: 20/20
- Incomplete cases: 0/20

| Metric | Numerator / denominator | Result |
|---|---:|---:|
| Bug detection rate | 20/20 completed buggy implementations | 20/20 (100.0%) |
| False positive rate | 0/20 completed references | 0/20 (0.0%) |
| Mutation kill score | 0/20 resolved mutants | 0/20 (0.0%) |
| Weak-test detection | 20/20 completed weak suites with survivors | 20/20 (100.0%) |
| Cost per case | 0 tokens, $0.00 / 20 replayed cases | $0.00, 0 tokens per case |
| Latency per case | 221.109s / 20 attempted cases | 11.055s average |

Unresolved mutation outcomes are excluded from the kill-score denominator and cause the case to be listed as incomplete.

## Incomplete runs

- None.
