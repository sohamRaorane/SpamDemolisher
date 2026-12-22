# T-010 baseline comparison

**Overall status:** INCOMPLETE

All baselines use the same hand-labeled cases. Model results are only included when their prompt and input hashes match the checked-in case files and each run has an independent provenance link. No live provider usage is inferred from saved responses.

Detection and false-positive denominators count completed implementation groups. PR tests contribute one run per variant; the model baselines require all three independent attempts for a group to count. Detection and false-positive decisions use the majority result, while consistency requires unanimity.

| Baseline | Bug detection | False positives | Unanimous groups | Complete cases | Eligible cases |
|---|---:|---:|---:|---:|---:|
| PR tests | N/A | N/A | N/A | 0/20 | 20 |
| Model review | 20/20 (100.0%) | 0/20 (0.0%) | 40/40 (100.0%) | 20/20 | 20 |
| Visible generation | N/A | N/A | N/A | 0/20 | 20 |

## Incomplete evidence

### PR tests

- Docker preflight did not complete successfully (exit=125, timeout=False, cleanup=none): docker: request returned Internal Server Error for API route and version http://%2F%2F.%2Fpipe%2FdockerDesktopLinuxEngine/_ping, check if the server supports the requested API version. See 'docker run --help'.

### Model review

- None.

### Visible generation

- Docker preflight did not complete successfully (exit=125, timeout=False, cleanup=none): docker: request returned Internal Server Error for API route and version http://%2F%2F.%2Fpipe%2FdockerDesktopLinuxEngine/_ping, check if the server supports the requested API version. See 'docker run --help'.
