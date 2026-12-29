# HTTPX #4002 Phase 2 test selection evidence

## Pins and scope

Base: `e347fb5e93b91f7cf63a575f595f33db8d90fe20`.
Head: `2710ee095137b83f1c81cd9d25d1b05e8f14f479`.

Selected command:

```text
python -m pytest -q -rs -p no:cacheprovider --tb=short tests/test_decoders.py tests/test_exceptions.py tests/models/test_responses.py
```

The owner-reported results were base 874 passed and head 914 passed; head tests against base reportedly had 21 optimization-specific failures. The provided report does not contain its exact command or complete selection.

## Earlier selected-file results

Before Docker-side file-mode verification was added, the exact selected command was run through the Phase 2 runner in one reviewer image. It yielded:

| Code/test tree | Pytest result | Runner status |
|---|---:|---|
| Base/base | 149 passed, 0 skipped | PASS |
| Head/head | 189 passed, 0 skipped | PASS |
| Base implementation blobs for `_decoders.py`, `_exceptions.py`, `_models.py` with head tests | 168 passed, 21 failed, 0 skipped | FAIL |

That image was `sha256:e8e910fc031f80b8129e8e5a0bc5b766797160f367b0e04ae54eba7c88e0f355`, built with the previous CRLF lock bytes. All three runs verified Python 3.12.3 and `httpx/__init__.py`. The 40-test base-to-head increase and 21 optimization-specific cross failures reproduced. The owner-reported 874/914 totals did not.

The cross commit was `ad6f5d4dacc66c9ba5c33a5a9c3bd61648135bfa`, parented to the pinned head and differing only in the three base implementation blobs. The reverse pairing (base tests with head code) was not run. Earlier-run limits were 600 seconds, 2 CPUs, 2 GiB memory, and 256 PIDs.

## Final mode-restored runner results

The lock has an explicit LF checkout rule in `.gitattributes`; its raw SHA-256 is `307b46f9ada7b203088146ae03131dcde98db763d6bae15329eccbf9b9acb539`. The image is `sha256:7d8d40774a3d295d6b22410e400849384d3db2daf413b65fe999f8e93f40be21`, with the same digest in its lock label. Every completed run verified Python 3.12.3 and the staged `httpx/__init__.py` origin. The runner copies the read-only host staging tree into container tmpfs, restores Git modes, verifies them, then starts pytest in that same container.

The selected command completed without output truncation:

| Code/test tree | Pytest result | Runner status |
|---|---:|---|
| Base/base | 149 passed, 0 skipped | PASS |
| Head/head | 189 passed, 0 skipped | PASS |
| Base implementation blobs with head tests | 168 passed, 21 failed, 0 skipped | FAIL (expected cross-pair regression signal) |

The full-project command `python -m pytest -q -rs --tb=no -p no:cacheprovider` completed with exit 1 on all three trees. Base reported 1,413 passed, 4 failed, and 1 skipped; head reported 1,453 passed, 4 failed, and 1 skipped; the cross pairing reported 1,432 passed, 25 failed, and 1 skipped. Three common failures attempt external network access and fail under the required `--network none` sandbox. The fourth common failure is a Click `DeprecationWarning` treated as an error by the project's tests. The cross run adds 21 optimization-specific failures. Full runs used the same pinned image, lock, Python, and import-origin checks.

The earlier full command without `--tb=no` exceeded the 64 KiB output cap and was correctly classified `INCOMPLETE`; rerunning with traceback suppression retained the summary and was classified `FAIL`. A focused full-project diagnostic with short tracebacks confirmed the four common failure causes.

The owner's reported 874/914 counts still cannot be matched because the supplied evidence omitted its exact command and selection. The reproducible selected-file gate passes on base/head and finds the expected 21 cross-pair failures. The full-project gate is not a clean pass under the no-network sandbox. Do not treat these results as equivalent to the owner report.

## 2026-12-29 fresh replay after sandbox and lock-attestation fixes

The same selected command was rerun through the final public sandbox API with the pinned image and lock listed above. The runner completed each sandbox without timeout, output truncation, or cleanup errors. Pytest results were base/base **149 passed**, head/head **189 passed**, and base implementation with head tests **168 passed / 21 failed** (the expected optimization-specific cross-pair failures). The synthetic cross revision was `ee34b791ed308cad0a21878dd9d2ecb3b6556463`.

All three runner statuses are **INCOMPLETE** because Python version, import origin, and executed-test count are emitted by project-controlled pytest code and are not independently verified. Runtime output reported Python 3.12.3 and `httpx/__init__.py`; this is diagnostic evidence only. The replay confirms sandbox execution and the selected test behavior, not tamper-proof provenance or a PASS/FAIL verdict.
