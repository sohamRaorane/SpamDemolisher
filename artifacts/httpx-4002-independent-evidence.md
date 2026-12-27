# HTTPX #4002 independent evidence

**Status:** `blocked: unsupported` for SpecOracle. This record is not a
SpecOracle result and has not been reproduced inside SpecOracle in this
session. The measurements below are the project owner's reported dry-run
results.

## Reported setup

- Repository: `encode/httpx`
- Base: `e347fb5e93b91f7cf63a575f595f33db8d90fe20`
- Head: `2710ee095137b83f1c81cd9d25d1b05e8f14f479`
- Python: 3.12.3
- Environment: direct host execution; not Docker
- Dependency caveat: pin `chardet==5.2.0`; an unpinned version caused four
  additional failures on both base and head.

## Reported observations

| Check | Result |
|---|---|
| Public `Response` observations, base vs head | 54,649 observations; 0 differences |
| Content-type strings reaching the new regex fast path | 468 of 48,229 unique strings |
| Planted chunker defect | Detected; 645 differences |
| Planted charset defect | Detected; 164 differences |
| Planted byte-counter defect | Not detected; construction reset the counter immediately afterward |
| Selected tests on base | 874 passed |
| Selected tests on head | 914 passed |
| Head tests against base | 21 failed, 893 passed; the 21 failures reportedly assert the optimization itself |

Allowed conclusion: no behavior difference was found for the reported inputs
and methods. This is not proof of equivalence.

## Reported gaps

The dry run did not cover real network streams, subclassed or monkeypatched
responses, custom stream classes, callable `default_encoding`, concurrency,
`elapsed`, or the performance claim. The byte-counter defect was not
observable through the selected constructor path.

## Prototype review

The submitted `observe.py` and `compare.py` are reference material, not
production-ready code to copy. The described `observe.py` splitter may choose
a zero-sized chunk and leave its offset unchanged for an iteration; the
prototype was not available here to establish an indefinite hang. Any
adaptation must guarantee progress and enforce case and time budgets.
`compare.py` should add
input-size and schema bounds, reject duplicate case IDs, and distinguish a
missing record from a record whose value is JSON `null`.

The useful ideas are seeded deterministic inputs, public-behavior observations,
structured JSON output, and listing concrete counterexamples. A SpecOracle
version must run base and head in the restricted Docker sandbox, confirm the
imported checkout path for each side, repeat each side to detect
nondeterminism, list changed head lines the harness did not execute, and
include a planted-defect self-test. It must state that PR code and the
reviewer-owned harness share a process and that hostile code could forge
observations.

## Next evidence needed

Reproduce the supplied observer and comparator in Docker with network disabled,
record the exact image digest and dependency pins, rerun the selected project
tests on both revisions, and verify that the planted charset defect is
reported as a difference. Record any missing dependency or blocked check
explicitly; do not silently skip it. Until that work is complete, this remains
independent evidence and **unsupported by SpecOracle**.
