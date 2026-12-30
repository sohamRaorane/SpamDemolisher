# Phase 3 planted-defect Docker evidence

## WP8 candidate 41b9eac31e7f734cce4ce7b3e76849e1c97b4741

The dedicated Docker acceptance test exited 0 on Windows 11 (one passed). Both comparisons used two base runs and two head runs with seed 4002, expected import `pkg`, and case `value/default`.

| Synthetic revision | Commit | Result |
|---|---|---|
| Base | `ea1a2e433f3718266defc83f103c31e49ac57efc` | Returned `base` |
| Planted | `d1a7feed28e4f3845c8c46b1e4c8f3a19731b5c0` | DIFFERENT, returned `planted` |
| Corrected | `872e0f50dbe9604588c06ceedde80868acb00890` | NO DIFFERENCE OBSERVED, returned `base` |

- Docker image `sha256:afd36a3b068ee1707e3b8840cf804f316a56560948d3a74cc04f8bef6f98afae`
- Harness `sha256:7d088cfa8284c752a8b2e8d7d48860a7a5dca6560e448b9f7a38254516e1c78e`

The fixture creates new local commits on each replay. See [acceptance](acceptance.md) for the command.

## Historical run before WP8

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
