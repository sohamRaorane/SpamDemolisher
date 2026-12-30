# SpecOracle PR check

**Verdict:** PASS

The tests that ran showed no new failures.

Reason: `No regression was observed in the tests that ran.`

**Next step:** Review any existing failures and the areas listed under Not checked.

## Inputs

- Requested base: `d643c89bb75ced1cc601ec7173d0de590e95ca6f`
- Effective base: `d643c89bb75ced1cc601ec7173d0de590e95ca6f`
- Head: `49e23689211e8a252fda18ea36e775c12921a5c0`
- Image digest: `sha256:dc9319f409d7634492b9edefa7d53efa95fedfca095423f54fbe8f18138b17b8`
- Lock digest: `sha256:e503091cc8bd878d12435dfc68c969ef7ab22b0e61c75168ad08f7f235c91770`
- Command argv: `["python", "-m", "pytest", "-q", "tests/test_generation.py"]`
- Limits: 600s, 2 CPUs, memory `2g`, 256 PIDs, tmpfs `64m`, 8388608 bytes per stream

## Changed paths

- `.agent/PROGRESS.md`
- `.agent/tasks.json`
- `ENGINEERING_DECISIONS.md`
- `README.md`
- `src/specoracle/cli.py`
- `src/specoracle/generate/cache.py`
- `src/specoracle/generate/cost.py`
- `src/specoracle/generate/generator.py`
- `src/specoracle/generate/provider.py`
- `src/specoracle/report.py`
- `tests/test_cli_failure_classification.py`
- `tests/test_cli_report.py`
- `tests/test_generation.py`
- `tests/test_generation_cache.py`
- `tests/test_generation_cost.py`
- `tests/test_generation_provider.py`

## B/H/X totals

B shows what worked before the change. H runs the pull request’s tests on its code. X runs the original tests on the new code to catch bugs that weaker tests might miss.

- `B` attempt 0: executed=5, passed=5, failed=0, error=0, skipped=0, xfail=0, xpass=0, deselected=0
  - Python `3.12.16`
  - `src.specoracle.generate.generator` from `src/specoracle/generate/generator.py`
- `H` attempt 0: executed=20, passed=20, failed=0, error=0, skipped=0, xfail=0, xpass=0, deselected=0
  - Python `3.12.16`
  - `src.specoracle.generate.generator` from `src/specoracle/generate/generator.py`
- `X` attempt 0: executed=5, passed=5, failed=0, error=0, skipped=0, xfail=0, xpass=0, deselected=0
  - Python `3.12.16`
  - `src.specoracle.generate.generator` from `src/specoracle/generate/generator.py`

## Regressions

None recorded.

## New test failures

None recorded.

## How to rerun

From the original working directory, run one of these commands with the same reviewer files and Docker image.

Linux, macOS or WSL

~~~sh
specoracle pr --repo /home/soham/wp10-target --base d643c89bb75ced1cc601ec7173d0de590e95ca6f --head 49e23689211e8a252fda18ea36e775c12921a5c0 --image sha256:dc9319f409d7634492b9edefa7d53efa95fedfca095423f54fbe8f18138b17b8 --lock /home/soham/wp10-0218637/validation/inputs/P2/requirements.lock --python 3.12 --test-path tests/test_generation.py --trusted-author --report /home/soham/wp10-0218637/validation/results/P2/run-3/report.md --expected-import src.specoracle.generate.generator --source-root src
~~~

PowerShell

~~~powershell
& 'specoracle' 'pr' '--repo' '/home/soham/wp10-target' '--base' 'd643c89bb75ced1cc601ec7173d0de590e95ca6f' '--head' '49e23689211e8a252fda18ea36e775c12921a5c0' '--image' 'sha256:dc9319f409d7634492b9edefa7d53efa95fedfca095423f54fbe8f18138b17b8' '--lock' '/home/soham/wp10-0218637/validation/inputs/P2/requirements.lock' '--python' '3.12' '--test-path' 'tests/test_generation.py' '--trusted-author' '--report' '/home/soham/wp10-0218637/validation/results/P2/run-3/report.md' '--expected-import' 'src.specoracle.generate.generator' '--source-root' 'src'
~~~

Replay argv: `["specoracle", "pr", "--repo", "/home/soham/wp10-target", "--base", "d643c89bb75ced1cc601ec7173d0de590e95ca6f", "--head", "49e23689211e8a252fda18ea36e775c12921a5c0", "--image", "sha256:dc9319f409d7634492b9edefa7d53efa95fedfca095423f54fbe8f18138b17b8", "--lock", "/home/soham/wp10-0218637/validation/inputs/P2/requirements.lock", "--python", "3.12", "--test-path", "tests/test_generation.py", "--trusted-author", "--report", "/home/soham/wp10-0218637/validation/results/P2/run-3/report.md", "--expected-import", "src.specoracle.generate.generator", "--source-root", "src"]`

## Pre-existing failures (PREEXISTING)

None recorded.

## Fixed failures (FIXED)

None recorded.

## Warnings

None recorded.

## Diagnostics

- `Non-Python changes are covered only through observed test behavior.`

## Not checked

- `No reviewer harness comparison recorded.`

## Test outcomes

- `B` attempt 0: `tests/test_generation.py::test_provider_error_is_safe_and_terminal` = `passed`
- `B` attempt 0: `tests/test_generation.py::test_recovers_malformed_response_without_echoing_it` = `passed`
- `B` attempt 0: `tests/test_generation.py::test_terminal_and_invalid_outputs[{\"unsupported\": true}]` = `passed`
- `B` attempt 0: `tests/test_generation.py::test_terminal_and_invalid_outputs[{\"version\":1,\"target\":\"eligible\",\"criterion\":\"fabricated\",\"input\":{\"kind\":\"integer_range\",\"argument\":\"age\",\"minimum\":0,\"maximum\":100},\"assertion\":{\"kind\":\"true_at_or_above\",\"argument\":\"age\",\"threshold\":18}}]` = `passed`
- `B` attempt 0: `tests/test_generation.py::test_terminal_and_invalid_outputs[{\"version\":1,\"target\":\"invented\",\"criterion\":\"Age is at least 18\",\"input\":{\"kind\":\"integer_range\",\"argument\":\"age\",\"minimum\":0,\"maximum\":100},\"assertion\":{\"kind\":\"true_at_or_above\",\"argument\":\"age\",\"threshold\":18}}]` = `passed`
- `H` attempt 0: `tests/test_generation.py::test_cache_key_changes_for_prompt_ticket_interface_model_and_schema` = `passed`
- `H` attempt 0: `tests/test_generation.py::test_cache_key_never_contains_provider_credentials` = `passed`
- `H` attempt 0: `tests/test_generation.py::test_cached_plan_is_revalidated_before_use` = `passed`
- `H` attempt 0: `tests/test_generation.py::test_explicit_model_cannot_override_provider_identity` = `passed`
- `H` attempt 0: `tests/test_generation.py::test_identical_valid_request_hits_cache_without_provider_call` = `passed`
- `H` attempt 0: `tests/test_generation.py::test_metered_retries_sum_token_usage_and_cost` = `passed`
- `H` attempt 0: `tests/test_generation.py::test_mock_provider_model_is_not_mistaken_for_declared_identity` = `passed`
- `H` attempt 0: `tests/test_generation.py::test_mock_provider_without_cache_uses_its_string_result` = `passed`
- `H` attempt 0: `tests/test_generation.py::test_plan_cache_requires_a_model_identity` = `passed`
- `H` attempt 0: `tests/test_generation.py::test_provider_error_is_safe_and_terminal` = `passed`
- `H` attempt 0: `tests/test_generation.py::test_provider_generation_settings_are_part_of_cache_identity` = `passed`
- `H` attempt 0: `tests/test_generation.py::test_recovers_malformed_response_without_echoing_it` = `passed`
- `H` attempt 0: `tests/test_generation.py::test_slotted_provider_generation_settings_are_part_of_cache_identity` = `passed`
- `H` attempt 0: `tests/test_generation.py::test_static_metered_provider_method_is_supported` = `passed`
- `H` attempt 0: `tests/test_generation.py::test_terminal_and_invalid_outputs[{\"unsupported\": true}]` = `passed`
- `H` attempt 0: `tests/test_generation.py::test_terminal_and_invalid_outputs[{\"version\":1,\"target\":\"eligible\",\"criterion\":\"fabricated\",\"input\":{\"kind\":\"integer_range\",\"argument\":\"age\",\"minimum\":0,\"maximum\":100},\"assertion\":{\"kind\":\"true_at_or_above\",\"argument\":\"age\",\"threshold\":18}}]` = `passed`
- `H` attempt 0: `tests/test_generation.py::test_terminal_and_invalid_outputs[{\"version\":1,\"target\":\"invented\",\"criterion\":\"Age is at least 18\",\"input\":{\"kind\":\"integer_range\",\"argument\":\"age\",\"minimum\":0,\"maximum\":100},\"assertion\":{\"kind\":\"true_at_or_above\",\"argument\":\"age\",\"threshold\":18}}]` = `passed`
- `H` attempt 0: `tests/test_generation.py::test_uninitialized_metered_slot_falls_back_to_provider_callable` = `passed`
- `H` attempt 0: `tests/test_generation.py::test_unsuccessful_generation_is_not_cached[{\"unsupported\":true}]` = `passed`
- `H` attempt 0: `tests/test_generation.py::test_unsuccessful_generation_is_not_cached[{\"version\":1,\"target\":\"other\",\"criterion\":\"Age is at least 18\",\"input\":{\"kind\":\"integer_range\",\"argument\":\"age\",\"minimum\":0,\"maximum\":100},\"assertion\":{\"kind\":\"true_at_or_above\",\"argument\":\"age\",\"threshold\":18}}]` = `passed`
- `X` attempt 0: `tests/test_generation.py::test_provider_error_is_safe_and_terminal` = `passed`
- `X` attempt 0: `tests/test_generation.py::test_recovers_malformed_response_without_echoing_it` = `passed`
- `X` attempt 0: `tests/test_generation.py::test_terminal_and_invalid_outputs[{\"unsupported\": true}]` = `passed`
- `X` attempt 0: `tests/test_generation.py::test_terminal_and_invalid_outputs[{\"version\":1,\"target\":\"eligible\",\"criterion\":\"fabricated\",\"input\":{\"kind\":\"integer_range\",\"argument\":\"age\",\"minimum\":0,\"maximum\":100},\"assertion\":{\"kind\":\"true_at_or_above\",\"argument\":\"age\",\"threshold\":18}}]` = `passed`
- `X` attempt 0: `tests/test_generation.py::test_terminal_and_invalid_outputs[{\"version\":1,\"target\":\"invented\",\"criterion\":\"Age is at least 18\",\"input\":{\"kind\":\"integer_range\",\"argument\":\"age\",\"minimum\":0,\"maximum\":100},\"assertion\":{\"kind\":\"true_at_or_above\",\"argument\":\"age\",\"threshold\":18}}]` = `passed`

## Limitations

Evidence is process-reported by the project's pytest run; valid only for trusted authors.

Only selected tests and any recorded harness cases were evaluated. Untested behavior remains unknown.
