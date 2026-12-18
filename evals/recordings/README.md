# T-010 recordings

`t10.json` stores genuine model responses for the model-review and implementation-visible-generation baselines. Do not fill it with invented outputs. Export the canonical prompts with:

```powershell
python -m evals.compare --export-prompts artifacts/t10-prompts.json
```

For each prompt, make three independent requests in three fresh contexts. Do not show one attempt the previous attempts or their results. Use the same model within each three-attempt group. Save one JSON object per response under the matching top-level array in this document:

```json
{
  "version": 1,
  "model_reviews": [],
  "visible_generation": []
}
```

Each response object has exactly these fields:

```json
{
  "case_id": "adult_eligibility",
  "variant": "buggy_impl_off_by_one.py",
  "attempt": 1,
  "attempt_id": "the-final-path-component-of-the-t3-thread-link",
  "run_url": "t3-thread://v2/thread/the-final-path-component-of-the-t3-thread-link",
  "provider": "ChatGPT Plus subagent",
  "model": "gpt-6-luna",
  "captured_at": "2026-12-18T22:00:00+05:30",
  "fresh_context": true,
  "prompt_sha256": "64 lowercase hexadecimal characters from the exported prompt",
  "input_sha256": "64 lowercase hexadecimal characters from the exported input",
  "raw_response": "the exact model response"
}
```

Model-review records are required for the reference and every buggy implementation. Their raw response must be JSON with exactly `verdict` (`bug` or `correct`) and a non-empty `rationale`. Visible-generation records are required for every buggy implementation; each raw response must be a valid supported structured plan. The evaluator runs that plan against both the reference and that bug in Docker.

Run the comparison with:

```powershell
python -m evals.compare --recordings evals/recordings/t10.json
```

The evaluator rejects stale hashes, duplicate attempt IDs or thread links, malformed records, non-independent contexts, and groups other than attempts 1, 2, and 3. It reports missing groups as incomplete. Keep the original thread links so the source of each response can be checked. Token counts and spend are not included unless separately measured by the provider.
