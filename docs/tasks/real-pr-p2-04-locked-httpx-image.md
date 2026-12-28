# Prepare the trusted HTTPX test image

- ID: R2-04
- Approved scope: README Real-PR readiness Phase 2 and user's 2026-12-28 approval
- Assigned tier: Builder — GPT-6-Luna
- Status: In progress

## Goal

Produce a reviewer-owned, digest-pinned Python 3.12.3 Docker image recipe and a complete hash-pinned test dependency lock for the exact HTTPX base/head commits. Do not install or execute HTTPX source in this task.

## Files allowed to change

- `artifacts/phase-2/httpx-test-requirements.in`
- `artifacts/phase-2/httpx-test-requirements.lock`
- `artifacts/phase-2/Dockerfile`
- `artifacts/phase-2/httpx-image-build.md`

## Constraints

- Use only the exact base `e347fb5e93b91f7cf63a575f595f33db8d90fe20` dependency inputs and Python 3.12.3.
- Pin the base image by immutable digest and every Python dependency by exact version and artifact hash.
- Preserve the owner's `chardet==5.2.0` condition.
- Exclude installing the HTTPX project itself so runtime imports come from the staged snapshot.
- Build the image from trusted inputs only; record Docker command, base digest, image ID, and dependency-lock digest.
- Do not edit upstream PR files, CI, or root checkout. Do not run HTTPX tests.

## Acceptance criteria

- [ ] Lock is complete and `pip install --require-hashes` succeeds in the image build.
- [ ] Base Python image is an immutable Python 3.12.3 digest.
- [ ] `docker image inspect` records the final image ID and exact lock digest.
- [ ] No HTTPX project code is copied into or installed in the image.

## Test commands

Record Docker build and inspect commands, `python --version`, package list, and lock hash. Do not run tests.

## Dependencies

None; the Phase 2 environment setup is explicitly approved by the user.
