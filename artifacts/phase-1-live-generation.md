# Phase 1 local model evidence

The integrated generator accepted a [live Ollama response](phase-1-shipping-live-plan.json) on its first request. It used the reviewer-owned synthetic shipping ticket and the public interface extracted from the buggy shipping fixture with Python AST. The transport sent the ticket and approved interface fields only. The approved plan was used afterward for local comparison.

| Measurement | Observed |
| --- | --- |
| Model | `qwen3:4b@sha256:359d7dd4bcdab3d86b87d73ac27966f4dbb9f5efdfcc75d34a8764a09474fae7` |
| Input and output tokens | 472 and 118 |
| Generation elapsed | 1.891 seconds |
| Attempts | 1 |
| Outcome | Valid v1 plan within reviewer-approved bounds |
| Scope | `qualifies(total=...)`, inclusive threshold 50, range 49 through 51 |

The model copied a complete rule sentence from the ticket. The structured output and system guidance asked for that quotation and nearby samples. The generator and CLI retained their original validation and reviewer-confirmation rules.

This smoke test used fixture files as input to AST extraction and exercised generation with the integrated adapter. The frozen plan is ready for a separate Docker replay on committed buggy and corrected revisions. `docker ps -q` exited 1 with HTTP 500, so no reproducible runtime mismatch or corrected pass is claimed here. The plan answers one synthetic requirement.
