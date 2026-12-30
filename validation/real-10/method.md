# Real PR validation method

The tool under test is `eb065dbb1a353990148a0e9e01692a496df91268`. The [manifest](frozen.json) and [checksum](frozen.sha256) were committed in `05ff1e2a5589efbfc18b76d3c043eeb526e298b9` before any scored command. The intervening changes are validation files only. See [screening](screening.md) for selection history. No candidate was edited. All ten are real merged PRs. Related fixes and reversions make this a targeted sample.

## Inputs and manual work

For each PR the reviewer checked origin, author role, ancestry, changed paths and source evidence. Each record has an oracle, links and a named probe. Two reviewer-written harnesses were shared across ten PRs. The tool did not infer expected behavior from an issue. No time sheet was kept for preparation. Elapsed command times are recorded separately.

- [More-itertools](inputs/mi/harness.py) uses three slice probes. The original test environment lists coverage and Ruff and runs unittest. Pytest 9.1.1 collected the tests for this validation.
- [Soup Sieve](inputs/ss/harness.py) uses six selectors covering the seven changes. Base test requirements include pytest, pytest-cov, Beautiful Soup, lxml and html5lib. The lock omits the Soup Sieve distribution pulled in by Beautiful Soup so imports resolve to the staged project.

Each environment used Python 3.12.16. Wheel hashes came from pip download with binary-only resolution. The build contexts contained only Dockerfile and requirements.lock. The recipes install the resolved list with dependency resolution disabled. The Docker image label is the raw lowercase SHA-256 of the lock. The CLI used immutable image IDs. The tool ran on WSL2 with Python 3.12.14 and Docker Desktop 29.10.2. A local launcher translated only the WSL staging directory for the Docker Desktop read-only mount.

## Execution and interpretation

The runner used up to four parallel PR checks and waited for a whole batch before the next repetition. The 600 second limit applies per project attempt. Each invocation has its exact arguments and start time in start.json and its process exit, duration and contemporaneous container names in meta.json. Other checks can still be running at that instant. The after-N inventories record batch boundaries.

Each check requested the full tests directory, with base tests on base (B), head tests on head (H) and base tests on head (X). A completed comparison also traces a separate reviewer harness. Changed executable head lines listed under Not checked were not observed by that harness. They do not measure pytest coverage. An incomplete project run skips the comparison, so missing line data must not be counted as zero.

The repeat check replaces only each run's absolute Markdown destination with a common placeholder and compares the entire report plus verdict and exit code. A WARN indicates a concern or observed difference. Only a repeated failure for the identified regression satisfies the known-bug criterion.

## Evidence rejection investigation

The three More-itertools and four later Soup Sieve PRs contain unittest subtests in both revisions. The earlier three Soup Sieve pairs do not. A separate synthetic diagnostic in each frozen Docker image, outside the score, ran the following test with the tool's pytest evidence plugin.

```python
import unittest

class TestProbe(unittest.TestCase):
    def test_one(self):
        with self.subTest(label=1):
            self.assertEqual(1, 1)
```

In both images pytest exited 0. The plugin emitted setup, call, call, teardown for the single node. All four records were passed. The decoder raised ValueError at [the phase sequence check](../../src/specoracle/verify/pytest_evidence.py#L268). Pytest creates a report for each subtest before it reports the parent. This reproduces a specific incompatibility. The scored reports retain only the generic error, so this is a likely explanation for those failures, not proof of every rejected record.

A follow-up should identify genuine subtest reports separately, retain failures and skips, and still reject duplicate ordinary phases. A second issue is distinguishing an agreed requirement violation from a behavior difference. Automatically failing every difference would incorrectly penalize intended fixes. Any changed tool needs fresh PRs for a new score.
