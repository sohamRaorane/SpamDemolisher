# T-010 baseline comparison

All baselines use the same hand-labeled cases. Model results are only included when their prompt and input hashes match the checked-in case files and each run has an independent provenance link. No live provider usage is inferred from saved responses.

Detection and false-positive denominators count completed implementation attempts; the PR-test baseline has one run per variant. Consistency counts unanimous groups of three independent attempts.

| Baseline | Bug detection | False positives | Unanimous groups | Complete cases | Eligible cases |
|---|---:|---:|---:|---:|---:|
| PR tests | N/A | N/A | N/A | 0/20 | 20 |
| Model review | N/A | N/A | N/A | 0/20 | 20 |
| Visible generation | N/A | N/A | N/A | 0/20 | 20 |

## Incomplete evidence

### PR tests

- Docker preflight did not complete successfully (exit=125, timeout=False, cleanup=none): docker: request returned Internal Server Error for API route and version http://%2F%2F.%2Fpipe%2FdockerDesktopLinuxEngine/_ping, check if the server supports the requested API version. See 'docker run --help'.
- recordings unavailable or invalid: [Errno 2] No such file or directory: 'evals\\recordings\\t10.json'

### Model review

- Docker preflight did not complete successfully (exit=125, timeout=False, cleanup=none): docker: request returned Internal Server Error for API route and version http://%2F%2F.%2Fpipe%2FdockerDesktopLinuxEngine/_ping, check if the server supports the requested API version. See 'docker run --help'.
- recordings unavailable or invalid: [Errno 2] No such file or directory: 'evals\\recordings\\t10.json'

### Visible generation

- Docker preflight did not complete successfully (exit=125, timeout=False, cleanup=none): docker: request returned Internal Server Error for API route and version http://%2F%2F.%2Fpipe%2FdockerDesktopLinuxEngine/_ping, check if the server supports the requested API version. See 'docker run --help'.
- recordings unavailable or invalid: [Errno 2] No such file or directory: 'evals\\recordings\\t10.json'
