# Stage 1 public PR collection method

## Scope and source

The candidate frame contains public pull requests returned by GitHub repository-scoped search for `is:merged created:2025-12-26..2026-12-26`, sorted by creation date descending. Retrieval used the connected GitHub integration on 2026-12-26. The ten repositories were Django, Flask, FastAPI, Pydantic, Requests, HTTPX, NumPy, pandas, pytest, and SQLAlchemy. The query requested up to 100 newest matches per repository. This is a bounded convenience frame, not a complete census: repositories with more than 100 matches are truncated at the recent end, and repository choice is purposive.

The committed `candidate-frame.csv` records every returned row, its canonical public PR URL, title, creation and merge timestamps, and retrieval date. Search result ordering does not determine sample selection. No PR code was run and no private or credentialed repository data was accessed.

## Stable sample selection

Run `python scripts/stage1_collect_public_prs.py`. The script validates required columns, public PR URLs, unique URLs, dates, and retrieval dates. Within each repository, it ranks candidates by the raw SHA-256 digest of UTF-8 `stage1-v1\n` followed by the trimmed canonical PR URL, then selects the five lowest digests. This makes selection independent of CSV row order. A repository with fewer than five candidates contributes all of them; no additional repositories or time ranges are substituted. Only objective metadata is copied to the sample. Uncollected objective fields are written as `unknown`; subjective assessment fields are intentionally absent and require the human rubric.

## Fields and missingness

Dates, URLs, titles, and merged state come from public search results. Explicit issue URLs come from PR descriptions and are recorded only when the description contains a URL to a GitHub issue or a `/ticket/<number>` path. Changed paths and additions/deletions come from public PR metadata and patch file lists. Test paths are identified from a `test`, `tests`, or `testdata` directory, a basename beginning `test_`, or a `.py` basename ending `_test`. Missing issue URLs and changed test paths are recorded as `unknown`; fields are never imputed from titles or inferred by a model.

Changed paths receive multi-label categories using fixed path rules: `tests` for the test-path rule above; `python` for `.py` or `.pyi` paths not already categorized as tests; `docs` for paths under `docs` or `documentation`, or `.md`, `.rst`, and `.txt` files; `config` for `.yaml`, `.yml`, `.toml`, `.ini`, `.cfg`, or `.json` files or paths under `.github`; and `other` for remaining paths. A PR may have several categories. These are file-path proxies only. Human task clarity, behavior testability, setup support, ambiguity, and evidence sufficiency remain unreviewed until two people complete separate forms.

## Reproduction and limitations

The script reproduces the sample from the captured candidate frame; it does not make network requests. Recreating the frame requires rerunning the stated GitHub searches, which can change as GitHub search indexing or repository history changes. Preserve the retrieval date and candidate frame for exact reproduction. Search result caps and purposive repository selection limit generalization. Public PR behavior does not establish willingness to use SpecOracle; team interest remains unknown without direct feedback.
