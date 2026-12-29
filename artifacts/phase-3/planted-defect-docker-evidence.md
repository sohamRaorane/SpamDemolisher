# Phase 3 planted-defect Docker evidence

Status: **DIFFERENT**. A reviewer-owned synthetic committed repository returned `base` for the base commit and `planted` for the head commit. The hardened comparator ran each side twice and reported the stable change in case `plant/charset`.

- Synthetic base SHA: `657d588fe76ccdc323126c83714bb4438de1f24b`
- Synthetic head SHA: `c23972aa46eb964ad59151aedb78b1bd52ff3c61`
- Harness SHA-256: `sha256:6adbf06a8fef1b9560079fc26eed5d208f55789b363b38a7a8f7d48bca79993f`
- Image ID: `sha256:7d8d40774a3d295d6b22410e400849384d3db2daf413b65fe999f8e93f40be21`
- Seed: `4002`
- Base runs: 2; head runs: 2
- Difference case IDs: `plant/charset`
- Incomplete reason: `None`

The synthetic repository and harness were temporary and local to `.phase-worktrees`, then removed. This rerun executed against the updated comparator (with bare-CR ambiguity handling). This verifies the controlled difference path; it does not establish hostile-code integrity.
