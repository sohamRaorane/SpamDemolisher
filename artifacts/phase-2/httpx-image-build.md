# HTTPX Phase 2 test image build evidence

Inputs: exact base commit `e347fb5e93b91f7cf63a575f595f33db8d90fe20` requirements.txt and pyproject.toml. The package set includes declared runtime extras and pinned test dependencies, including `chardet==5.2.0`; it omits HTTPX source.

Base: `python:3.12.3-slim@sha256:fd3817f3a855f6c2ada16ac9468e5ee93e361005bd226fd5a5ee1a504e038c84`

The lock file uses an exact LF checkout rule in the adjacent `.gitattributes`. Its raw SHA-256 is `307b46f9ada7b203088146ae03131dcde98db763d6bae15329eccbf9b9acb539`.

Build command: `docker build --pull -t specoracle-httpx-test:phase2 -f artifacts/phase-2/Dockerfile artifacts/phase-2`

Build result: succeeded. Image ID: `sha256:7d8d40774a3d295d6b22410e400849384d3db2daf413b65fe999f8e93f40be21`.

The Dockerfile verifies the copied lock against the build digest before installing with `--require-hashes`, then uses that same digest for the image label. `docker image inspect` confirmed the label. A container reported Python 3.12.3 and the copied lock SHA-256 matched the label.

The selected-test evidence and the final Windows mode blocker are recorded in [`httpx-test-selection.md`](httpx-test-selection.md).
