# T-010 baseline comparison

**Overall status:** INCOMPLETE

All baselines use the same hand-labeled cases. Model results are only included when their prompt and input hashes match the checked-in case files and each run has an independent provenance link. No live provider usage is inferred from saved responses.

Detection and false-positive denominators count completed implementation groups. PR tests contribute one run per variant; the model baselines require all three independent attempts for a group to count. Detection and false-positive decisions use the majority result, while consistency requires unanimity.

| Baseline | Bug detection | False positives | Unanimous groups | Complete cases | Eligible cases |
|---|---:|---:|---:|---:|---:|
| PR tests | 0/20 (0.0%) | 0/20 (0.0%) | N/A | 20/20 | 20 |
| Model review | 20/20 (100.0%) | 0/20 (0.0%) | 40/40 (100.0%) | 20/20 | 20 |
| Visible generation | 10/10 (100.0%) | 0/10 (0.0%) | 20/20 (100.0%) | 10/20 | 20 |

## Incomplete evidence

### PR tests

- None.

### Model review

- None.

### Visible generation

- adult_eligibility/reference/buggy_impl_off_by_one.py: one or more reference runs were incomplete
- adult_eligibility/buggy_impl_off_by_one.py: attempt 2: integer input bounds must include a value below the threshold
- archive_retention_mark/reference/buggy_impl_off_by_one.py: one or more reference runs were incomplete
- archive_retention_mark/buggy_impl_off_by_one.py: attempt 2: integer input bounds must include a value below the threshold
- batch_size_threshold/reference/buggy_impl_off_by_one.py: one or more reference runs were incomplete
- batch_size_threshold/buggy_impl_off_by_one.py: attempt 1: integer input bounds must include a value below the threshold
- capacity_warning_mark/reference/buggy_impl_off_by_one.py: one or more reference runs were incomplete
- capacity_warning_mark/buggy_impl_off_by_one.py: attempt 1: integer input bounds must include a value below the threshold; attempt 2: integer input bounds must include a value below the threshold; attempt 3: integer input bounds must include a value below the threshold
- delivery_distance_band/reference/buggy_impl_off_by_one.py: one or more reference runs were incomplete
- delivery_distance_band/buggy_impl_off_by_one.py: attempt 3: integer input bounds must include a value below the threshold
- fictional_credit_tier/reference/buggy_impl_off_by_one.py: one or more reference runs were incomplete
- fictional_credit_tier/buggy_impl_off_by_one.py: attempt 1: integer input bounds must include a value below the threshold; attempt 2: integer input bounds must include a value below the threshold; attempt 3: integer input bounds must include a value below the threshold
- game_level_unlock/reference/buggy_impl_off_by_one.py: one or more reference runs were incomplete
- game_level_unlock/buggy_impl_off_by_one.py: attempt 1: integer input bounds must include a value below the threshold
- puzzle_unlock_score/reference/buggy_impl_off_by_one.py: one or more reference runs were incomplete
- puzzle_unlock_score/buggy_impl_off_by_one.py: attempt 3: integer input bounds must include a value below the threshold
- sensor_high_alert/reference/buggy_impl_off_by_one.py: one or more reference runs were incomplete
- sensor_high_alert/buggy_impl_off_by_one.py: attempt 2: integer input bounds must include a value below the threshold
- signal_quality_floor/reference/buggy_impl_off_by_one.py: one or more reference runs were incomplete
- signal_quality_floor/buggy_impl_off_by_one.py: attempt 1: integer input bounds must include a value below the threshold
