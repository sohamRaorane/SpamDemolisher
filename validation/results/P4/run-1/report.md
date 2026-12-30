# SpecOracle PR check

**Verdict:** FAIL

A new failure repeated on the pull request.

Reason: `A new failure repeated in all three runs.`

**Next step:** Open the failing test or file below. Compare its result with the base revision, then rerun after the fix.

## Inputs

- Requested base: `73712728c9d66727a1faeb76f820e60ada92710f`
- Effective base: `73712728c9d66727a1faeb76f820e60ada92710f`
- Head: `241652004c29092e4168ba0e8b8c6137d5ffee29`
- Image digest: `sha256:dc9319f409d7634492b9edefa7d53efa95fedfca095423f54fbe8f18138b17b8`
- Lock digest: `sha256:e503091cc8bd878d12435dfc68c969ef7ab22b0e61c75168ad08f7f235c91770`
- Command argv: `["python", "-m", "pytest", "-q", "tests/test_requirements.py"]`
- Limits: 600s, 2 CPUs, memory `2g`, 256 PIDs, tmpfs `64m`, 8388608 bytes per stream

## Changed paths

- `src/specoracle/requirements/clauses.py`
- `tests/test_requirements.py`

## B/H/X totals

B shows what worked before the change. H runs the pull request’s tests on its code. X runs the original tests on the new code to catch bugs that weaker tests might miss.

- `B` attempt 0: executed=21, passed=21, failed=0, error=0, skipped=0, xfail=0, xpass=0, deselected=0
  - Python `3.12.16`
  - `src.specoracle.requirements` from `src/specoracle/requirements/__init__.py`
- `H` attempt 0: executed=22, passed=21, failed=1, error=0, skipped=0, xfail=0, xpass=0, deselected=0
  - Python `3.12.16`
  - `src.specoracle.requirements` from `src/specoracle/requirements/__init__.py`
- `X` attempt 0: executed=21, passed=21, failed=0, error=0, skipped=0, xfail=0, xpass=0, deselected=0
  - Python `3.12.16`
  - `src.specoracle.requirements` from `src/specoracle/requirements/__init__.py`
- `B` attempt 1: executed=21, passed=21, failed=0, error=0, skipped=0, xfail=0, xpass=0, deselected=0
  - Python `3.12.16`
  - `src.specoracle.requirements` from `src/specoracle/requirements/__init__.py`
- `H` attempt 1: executed=22, passed=21, failed=1, error=0, skipped=0, xfail=0, xpass=0, deselected=0
  - Python `3.12.16`
  - `src.specoracle.requirements` from `src/specoracle/requirements/__init__.py`
- `B` attempt 2: executed=21, passed=21, failed=0, error=0, skipped=0, xfail=0, xpass=0, deselected=0
  - Python `3.12.16`
  - `src.specoracle.requirements` from `src/specoracle/requirements/__init__.py`
- `H` attempt 2: executed=22, passed=21, failed=1, error=0, skipped=0, xfail=0, xpass=0, deselected=0
  - Python `3.12.16`
  - `src.specoracle.requirements` from `src/specoracle/requirements/__init__.py`

## Regressions

None recorded.

## New test failures

- `tests/test_requirements.py::test_tab_continuation`
  - `AssertionError` at `tests/test_requirements.py:217` during `call`
  - `AssertionError: assert 'A' == 'A\\n\\tB' + A - A - B`

## How to rerun

From the original working directory, run one of these commands with the same reviewer files and Docker image.

Linux, macOS or WSL

~~~sh
specoracle pr --repo /home/soham/wp10-target --base 73712728c9d66727a1faeb76f820e60ada92710f --head 241652004c29092e4168ba0e8b8c6137d5ffee29 --image sha256:dc9319f409d7634492b9edefa7d53efa95fedfca095423f54fbe8f18138b17b8 --lock /home/soham/wp10-0218637/validation/inputs/P4/requirements.lock --python 3.12 --test-path tests/test_requirements.py --trusted-author --report /home/soham/wp10-0218637/validation/results/P4/run-1/report.md --expected-import src.specoracle.requirements --source-root src
~~~

PowerShell

~~~powershell
& 'specoracle' 'pr' '--repo' '/home/soham/wp10-target' '--base' '73712728c9d66727a1faeb76f820e60ada92710f' '--head' '241652004c29092e4168ba0e8b8c6137d5ffee29' '--image' 'sha256:dc9319f409d7634492b9edefa7d53efa95fedfca095423f54fbe8f18138b17b8' '--lock' '/home/soham/wp10-0218637/validation/inputs/P4/requirements.lock' '--python' '3.12' '--test-path' 'tests/test_requirements.py' '--trusted-author' '--report' '/home/soham/wp10-0218637/validation/results/P4/run-1/report.md' '--expected-import' 'src.specoracle.requirements' '--source-root' 'src'
~~~

Replay argv: `["specoracle", "pr", "--repo", "/home/soham/wp10-target", "--base", "73712728c9d66727a1faeb76f820e60ada92710f", "--head", "241652004c29092e4168ba0e8b8c6137d5ffee29", "--image", "sha256:dc9319f409d7634492b9edefa7d53efa95fedfca095423f54fbe8f18138b17b8", "--lock", "/home/soham/wp10-0218637/validation/inputs/P4/requirements.lock", "--python", "3.12", "--test-path", "tests/test_requirements.py", "--trusted-author", "--report", "/home/soham/wp10-0218637/validation/results/P4/run-1/report.md", "--expected-import", "src.specoracle.requirements", "--source-root", "src"]`

## Pre-existing failures (PREEXISTING)

None recorded.

## Fixed failures (FIXED)

None recorded.

## Warnings

None recorded.

## Diagnostics

None recorded.

## Not checked

- `No reviewer harness comparison recorded.`

## Test outcomes

- `B` attempt 0: `tests/test_requirements.py::test_assessment_marks_only_executed_complete_coverage_complete` = `passed`
- `B` attempt 0: `tests/test_requirements.py::test_assessment_reports_partial_unmatched_and_uncertain` = `passed`
- `B` attempt 0: `tests/test_requirements.py::test_compiler_declares_identities_matching_generated_source` = `passed`
- `B` attempt 0: `tests/test_requirements.py::test_coverage_preserves_unmatched_entries_on_both_sides` = `passed`
- `B` attempt 0: `tests/test_requirements.py::test_empty_clause_list_is_never_complete` = `passed`
- `B` attempt 0: `tests/test_requirements.py::test_parses_numbered_labeled_and_continued_clauses` = `passed`
- `B` attempt 0: `tests/test_requirements.py::test_parses_strict_requirement_map` = `passed`
- `B` attempt 0: `tests/test_requirements.py::test_prose_ticket_has_no_numbered_clauses` = `passed`
- `B` attempt 0: `tests/test_requirements.py::test_rejects_duplicate_requirement_ids` = `passed`
- `B` attempt 0: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[]` = `passed`
- `B` attempt 0: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": [], \"extra\": true}]` = `passed`
- `B` attempt 0: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": [{\"requirement_id\": \"\", \"path\": \"a.py\", \"qualified_name\": \"one\"}]}]` = `passed`
- `B` attempt 0: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": [{\"requirement_id\": \"R1\", \"path\": \"a.py\", \"qualified_name\": \"one\", \"extra\": \"x\"}]}]` = `passed`
- `B` attempt 0: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": [{\"requirement_id\": \"R1\", \"path\": \"a.py\", \"qualified_name\": \"one\"}, {\"requirement_id\": \"R1\", \"path\": \"a.py\", \"qualified_name\": \"one\"}]}]` = `passed`
- `B` attempt 0: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": [{\"requirement_id\": \"R1\", \"path\": \"a.py\"}]}]` = `passed`
- `B` attempt 0: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": [{\"requirement_id\": \"R1\", \"path\": \"a\\\\n.py\", \"qualified_name\": \"one\"}]}]` = `passed`
- `B` attempt 0: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": {}}]` = `passed`
- `B` attempt 0: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"version\": 1, \"links\": []}]` = `passed`
- `B` attempt 0: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 2, \"links\": []}]` = `passed`
- `B` attempt 0: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": true, \"links\": []}]` = `passed`
- `B` attempt 0: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{]` = `passed`
- `H` attempt 0: `tests/test_requirements.py::test_assessment_marks_only_executed_complete_coverage_complete` = `passed`
- `H` attempt 0: `tests/test_requirements.py::test_assessment_reports_partial_unmatched_and_uncertain` = `passed`
- `H` attempt 0: `tests/test_requirements.py::test_compiler_declares_identities_matching_generated_source` = `passed`
- `H` attempt 0: `tests/test_requirements.py::test_coverage_preserves_unmatched_entries_on_both_sides` = `passed`
- `H` attempt 0: `tests/test_requirements.py::test_empty_clause_list_is_never_complete` = `passed`
- `H` attempt 0: `tests/test_requirements.py::test_parses_numbered_labeled_and_continued_clauses` = `passed`
- `H` attempt 0: `tests/test_requirements.py::test_parses_strict_requirement_map` = `passed`
- `H` attempt 0: `tests/test_requirements.py::test_prose_ticket_has_no_numbered_clauses` = `passed`
- `H` attempt 0: `tests/test_requirements.py::test_rejects_duplicate_requirement_ids` = `passed`
- `H` attempt 0: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[]` = `passed`
- `H` attempt 0: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": [], \"extra\": true}]` = `passed`
- `H` attempt 0: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": [{\"requirement_id\": \"\", \"path\": \"a.py\", \"qualified_name\": \"one\"}]}]` = `passed`
- `H` attempt 0: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": [{\"requirement_id\": \"R1\", \"path\": \"a.py\", \"qualified_name\": \"one\", \"extra\": \"x\"}]}]` = `passed`
- `H` attempt 0: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": [{\"requirement_id\": \"R1\", \"path\": \"a.py\", \"qualified_name\": \"one\"}, {\"requirement_id\": \"R1\", \"path\": \"a.py\", \"qualified_name\": \"one\"}]}]` = `passed`
- `H` attempt 0: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": [{\"requirement_id\": \"R1\", \"path\": \"a.py\"}]}]` = `passed`
- `H` attempt 0: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": [{\"requirement_id\": \"R1\", \"path\": \"a\\\\n.py\", \"qualified_name\": \"one\"}]}]` = `passed`
- `H` attempt 0: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": {}}]` = `passed`
- `H` attempt 0: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"version\": 1, \"links\": []}]` = `passed`
- `H` attempt 0: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 2, \"links\": []}]` = `passed`
- `H` attempt 0: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": true, \"links\": []}]` = `passed`
- `H` attempt 0: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{]` = `passed`
- `H` attempt 0: `tests/test_requirements.py::test_tab_continuation` = `failed`
- `X` attempt 0: `tests/test_requirements.py::test_assessment_marks_only_executed_complete_coverage_complete` = `passed`
- `X` attempt 0: `tests/test_requirements.py::test_assessment_reports_partial_unmatched_and_uncertain` = `passed`
- `X` attempt 0: `tests/test_requirements.py::test_compiler_declares_identities_matching_generated_source` = `passed`
- `X` attempt 0: `tests/test_requirements.py::test_coverage_preserves_unmatched_entries_on_both_sides` = `passed`
- `X` attempt 0: `tests/test_requirements.py::test_empty_clause_list_is_never_complete` = `passed`
- `X` attempt 0: `tests/test_requirements.py::test_parses_numbered_labeled_and_continued_clauses` = `passed`
- `X` attempt 0: `tests/test_requirements.py::test_parses_strict_requirement_map` = `passed`
- `X` attempt 0: `tests/test_requirements.py::test_prose_ticket_has_no_numbered_clauses` = `passed`
- `X` attempt 0: `tests/test_requirements.py::test_rejects_duplicate_requirement_ids` = `passed`
- `X` attempt 0: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[]` = `passed`
- `X` attempt 0: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": [], \"extra\": true}]` = `passed`
- `X` attempt 0: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": [{\"requirement_id\": \"\", \"path\": \"a.py\", \"qualified_name\": \"one\"}]}]` = `passed`
- `X` attempt 0: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": [{\"requirement_id\": \"R1\", \"path\": \"a.py\", \"qualified_name\": \"one\", \"extra\": \"x\"}]}]` = `passed`
- `X` attempt 0: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": [{\"requirement_id\": \"R1\", \"path\": \"a.py\", \"qualified_name\": \"one\"}, {\"requirement_id\": \"R1\", \"path\": \"a.py\", \"qualified_name\": \"one\"}]}]` = `passed`
- `X` attempt 0: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": [{\"requirement_id\": \"R1\", \"path\": \"a.py\"}]}]` = `passed`
- `X` attempt 0: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": [{\"requirement_id\": \"R1\", \"path\": \"a\\\\n.py\", \"qualified_name\": \"one\"}]}]` = `passed`
- `X` attempt 0: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": {}}]` = `passed`
- `X` attempt 0: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"version\": 1, \"links\": []}]` = `passed`
- `X` attempt 0: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 2, \"links\": []}]` = `passed`
- `X` attempt 0: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": true, \"links\": []}]` = `passed`
- `X` attempt 0: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{]` = `passed`
- `B` attempt 1: `tests/test_requirements.py::test_assessment_marks_only_executed_complete_coverage_complete` = `passed`
- `B` attempt 1: `tests/test_requirements.py::test_assessment_reports_partial_unmatched_and_uncertain` = `passed`
- `B` attempt 1: `tests/test_requirements.py::test_compiler_declares_identities_matching_generated_source` = `passed`
- `B` attempt 1: `tests/test_requirements.py::test_coverage_preserves_unmatched_entries_on_both_sides` = `passed`
- `B` attempt 1: `tests/test_requirements.py::test_empty_clause_list_is_never_complete` = `passed`
- `B` attempt 1: `tests/test_requirements.py::test_parses_numbered_labeled_and_continued_clauses` = `passed`
- `B` attempt 1: `tests/test_requirements.py::test_parses_strict_requirement_map` = `passed`
- `B` attempt 1: `tests/test_requirements.py::test_prose_ticket_has_no_numbered_clauses` = `passed`
- `B` attempt 1: `tests/test_requirements.py::test_rejects_duplicate_requirement_ids` = `passed`
- `B` attempt 1: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[]` = `passed`
- `B` attempt 1: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": [], \"extra\": true}]` = `passed`
- `B` attempt 1: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": [{\"requirement_id\": \"\", \"path\": \"a.py\", \"qualified_name\": \"one\"}]}]` = `passed`
- `B` attempt 1: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": [{\"requirement_id\": \"R1\", \"path\": \"a.py\", \"qualified_name\": \"one\", \"extra\": \"x\"}]}]` = `passed`
- `B` attempt 1: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": [{\"requirement_id\": \"R1\", \"path\": \"a.py\", \"qualified_name\": \"one\"}, {\"requirement_id\": \"R1\", \"path\": \"a.py\", \"qualified_name\": \"one\"}]}]` = `passed`
- `B` attempt 1: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": [{\"requirement_id\": \"R1\", \"path\": \"a.py\"}]}]` = `passed`
- `B` attempt 1: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": [{\"requirement_id\": \"R1\", \"path\": \"a\\\\n.py\", \"qualified_name\": \"one\"}]}]` = `passed`
- `B` attempt 1: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": {}}]` = `passed`
- `B` attempt 1: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"version\": 1, \"links\": []}]` = `passed`
- `B` attempt 1: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 2, \"links\": []}]` = `passed`
- `B` attempt 1: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": true, \"links\": []}]` = `passed`
- `B` attempt 1: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{]` = `passed`
- `H` attempt 1: `tests/test_requirements.py::test_assessment_marks_only_executed_complete_coverage_complete` = `passed`
- `H` attempt 1: `tests/test_requirements.py::test_assessment_reports_partial_unmatched_and_uncertain` = `passed`
- `H` attempt 1: `tests/test_requirements.py::test_compiler_declares_identities_matching_generated_source` = `passed`
- `H` attempt 1: `tests/test_requirements.py::test_coverage_preserves_unmatched_entries_on_both_sides` = `passed`
- `H` attempt 1: `tests/test_requirements.py::test_empty_clause_list_is_never_complete` = `passed`
- `H` attempt 1: `tests/test_requirements.py::test_parses_numbered_labeled_and_continued_clauses` = `passed`
- `H` attempt 1: `tests/test_requirements.py::test_parses_strict_requirement_map` = `passed`
- `H` attempt 1: `tests/test_requirements.py::test_prose_ticket_has_no_numbered_clauses` = `passed`
- `H` attempt 1: `tests/test_requirements.py::test_rejects_duplicate_requirement_ids` = `passed`
- `H` attempt 1: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[]` = `passed`
- `H` attempt 1: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": [], \"extra\": true}]` = `passed`
- `H` attempt 1: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": [{\"requirement_id\": \"\", \"path\": \"a.py\", \"qualified_name\": \"one\"}]}]` = `passed`
- `H` attempt 1: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": [{\"requirement_id\": \"R1\", \"path\": \"a.py\", \"qualified_name\": \"one\", \"extra\": \"x\"}]}]` = `passed`
- `H` attempt 1: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": [{\"requirement_id\": \"R1\", \"path\": \"a.py\", \"qualified_name\": \"one\"}, {\"requirement_id\": \"R1\", \"path\": \"a.py\", \"qualified_name\": \"one\"}]}]` = `passed`
- `H` attempt 1: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": [{\"requirement_id\": \"R1\", \"path\": \"a.py\"}]}]` = `passed`
- `H` attempt 1: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": [{\"requirement_id\": \"R1\", \"path\": \"a\\\\n.py\", \"qualified_name\": \"one\"}]}]` = `passed`
- `H` attempt 1: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": {}}]` = `passed`
- `H` attempt 1: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"version\": 1, \"links\": []}]` = `passed`
- `H` attempt 1: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 2, \"links\": []}]` = `passed`
- `H` attempt 1: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": true, \"links\": []}]` = `passed`
- `H` attempt 1: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{]` = `passed`
- `H` attempt 1: `tests/test_requirements.py::test_tab_continuation` = `failed`
- `B` attempt 2: `tests/test_requirements.py::test_assessment_marks_only_executed_complete_coverage_complete` = `passed`
- `B` attempt 2: `tests/test_requirements.py::test_assessment_reports_partial_unmatched_and_uncertain` = `passed`
- `B` attempt 2: `tests/test_requirements.py::test_compiler_declares_identities_matching_generated_source` = `passed`
- `B` attempt 2: `tests/test_requirements.py::test_coverage_preserves_unmatched_entries_on_both_sides` = `passed`
- `B` attempt 2: `tests/test_requirements.py::test_empty_clause_list_is_never_complete` = `passed`
- `B` attempt 2: `tests/test_requirements.py::test_parses_numbered_labeled_and_continued_clauses` = `passed`
- `B` attempt 2: `tests/test_requirements.py::test_parses_strict_requirement_map` = `passed`
- `B` attempt 2: `tests/test_requirements.py::test_prose_ticket_has_no_numbered_clauses` = `passed`
- `B` attempt 2: `tests/test_requirements.py::test_rejects_duplicate_requirement_ids` = `passed`
- `B` attempt 2: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[]` = `passed`
- `B` attempt 2: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": [], \"extra\": true}]` = `passed`
- `B` attempt 2: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": [{\"requirement_id\": \"\", \"path\": \"a.py\", \"qualified_name\": \"one\"}]}]` = `passed`
- `B` attempt 2: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": [{\"requirement_id\": \"R1\", \"path\": \"a.py\", \"qualified_name\": \"one\", \"extra\": \"x\"}]}]` = `passed`
- `B` attempt 2: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": [{\"requirement_id\": \"R1\", \"path\": \"a.py\", \"qualified_name\": \"one\"}, {\"requirement_id\": \"R1\", \"path\": \"a.py\", \"qualified_name\": \"one\"}]}]` = `passed`
- `B` attempt 2: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": [{\"requirement_id\": \"R1\", \"path\": \"a.py\"}]}]` = `passed`
- `B` attempt 2: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": [{\"requirement_id\": \"R1\", \"path\": \"a\\\\n.py\", \"qualified_name\": \"one\"}]}]` = `passed`
- `B` attempt 2: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": {}}]` = `passed`
- `B` attempt 2: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"version\": 1, \"links\": []}]` = `passed`
- `B` attempt 2: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 2, \"links\": []}]` = `passed`
- `B` attempt 2: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": true, \"links\": []}]` = `passed`
- `B` attempt 2: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{]` = `passed`
- `H` attempt 2: `tests/test_requirements.py::test_assessment_marks_only_executed_complete_coverage_complete` = `passed`
- `H` attempt 2: `tests/test_requirements.py::test_assessment_reports_partial_unmatched_and_uncertain` = `passed`
- `H` attempt 2: `tests/test_requirements.py::test_compiler_declares_identities_matching_generated_source` = `passed`
- `H` attempt 2: `tests/test_requirements.py::test_coverage_preserves_unmatched_entries_on_both_sides` = `passed`
- `H` attempt 2: `tests/test_requirements.py::test_empty_clause_list_is_never_complete` = `passed`
- `H` attempt 2: `tests/test_requirements.py::test_parses_numbered_labeled_and_continued_clauses` = `passed`
- `H` attempt 2: `tests/test_requirements.py::test_parses_strict_requirement_map` = `passed`
- `H` attempt 2: `tests/test_requirements.py::test_prose_ticket_has_no_numbered_clauses` = `passed`
- `H` attempt 2: `tests/test_requirements.py::test_rejects_duplicate_requirement_ids` = `passed`
- `H` attempt 2: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[]` = `passed`
- `H` attempt 2: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": [], \"extra\": true}]` = `passed`
- `H` attempt 2: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": [{\"requirement_id\": \"\", \"path\": \"a.py\", \"qualified_name\": \"one\"}]}]` = `passed`
- `H` attempt 2: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": [{\"requirement_id\": \"R1\", \"path\": \"a.py\", \"qualified_name\": \"one\", \"extra\": \"x\"}]}]` = `passed`
- `H` attempt 2: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": [{\"requirement_id\": \"R1\", \"path\": \"a.py\", \"qualified_name\": \"one\"}, {\"requirement_id\": \"R1\", \"path\": \"a.py\", \"qualified_name\": \"one\"}]}]` = `passed`
- `H` attempt 2: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": [{\"requirement_id\": \"R1\", \"path\": \"a.py\"}]}]` = `passed`
- `H` attempt 2: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": [{\"requirement_id\": \"R1\", \"path\": \"a\\\\n.py\", \"qualified_name\": \"one\"}]}]` = `passed`
- `H` attempt 2: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"links\": {}}]` = `passed`
- `H` attempt 2: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 1, \"version\": 1, \"links\": []}]` = `passed`
- `H` attempt 2: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": 2, \"links\": []}]` = `passed`
- `H` attempt 2: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{\"version\": true, \"links\": []}]` = `passed`
- `H` attempt 2: `tests/test_requirements.py::test_rejects_malformed_requirement_maps[{]` = `passed`
- `H` attempt 2: `tests/test_requirements.py::test_tab_continuation` = `failed`

## Limitations

Evidence is process-reported by the project's pytest run; valid only for trusted authors.

Only selected tests and any recorded harness cases were evaluated. Untested behavior remains unknown.
