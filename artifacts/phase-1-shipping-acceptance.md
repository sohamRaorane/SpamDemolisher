# Phase 1 shipping acceptance

The Docker test ran against committed revisions in a temporary synthetic repository. Both head revisions included the conflicting head-controlled ticket and plan from the [shipping fixture](../tests/fixtures/phase1_shipping/README.md). Both checks used a reviewer ticket stored outside that repository.

| Run | Commit | Exit | Evidence |
| --- | --- | --- | --- |
| Live Ollama on buggy head | `553746003ab863928b9c1d977ae13720a69d73eb` | 1 | At 50 the expected value was True, and two fresh sandbox calls observed False. Other boundary values agreed. [Buggy report](phase-1-shipping-buggy.md) |
| Offline replay on corrected head | `c12609ea260bc97628563e06d53288efa5968959` | 0 | All three boundary values agreed. Provider calls were zero. One mutation survived the deliberately weak PR tests, so the report shows WARN. [Corrected report](phase-1-shipping-corrected.md) |

The base was `e41be609b37e7923621d98ce1dc4afc88dabeabf`. Both reports contain the same [accepted plan](phase-1-shipping-live-plan.json). The Docker image was `specoracle-boundary-eligibility:latest` with ID `sha256:ded4fc237ebfc0e96a6a116fee027f5fb77b6f936f72f42a74b4ddbd3ccc3956`. The live report records the model digest, one generation attempt and measured token counts. Its exit was the expected behavioral finding, with checks complete.

To reproduce, stage the three revisions following the fixture's staging map, copy the ticket and approved plan into a sibling reviewer directory, and run the CLI from the synthetic checkout with `--case-dir case --implementation shipping.py --tests pr_tests.py --target qualifies --local-ticket ../reviewer/ticket.md`. For live checking add `--approved-plan ../reviewer/approved.json`. For replay copy the frozen plan to the reviewer directory and add `--approved-plan ../reviewer/frozen.json --replay-approved-plan`. Supply the base and intended head commit IDs, image, and a separate report path for each run. Phase 1 covers this single-function ticket and does not establish coverage for other rules.
