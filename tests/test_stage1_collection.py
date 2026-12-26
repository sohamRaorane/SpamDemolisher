import csv
from pathlib import Path

import pytest

from scripts.stage1_collect_public_prs import (
    DEFAULT_OUTPUT_PATH,
    categories_for_paths,
    is_test_path,
    load_candidates,
    sample_key,
    select_sample,
    write_sample,
)


def candidate(repository: str, number: int) -> dict[str, str]:
    return {
        "repository": repository,
        "pr_number": str(number),
        "pr_url": f"https://github.com/{repository}/pull/{number}",
        "title": f"PR {number}",
        "created_at_utc": "2026-06-01T00:00:00Z",
        "merged_at_utc": "2026-06-02T00:00:00Z",
        "retrieved_at_utc": "2026-12-26",
    }


def test_sample_key_is_stable_and_uses_canonical_url() -> None:
    url = "https://github.com/example/project/pull/1"
    assert sample_key(url) == sample_key(url)
    assert sample_key(url) != sample_key(url + "/")


def test_default_reproduction_output_cannot_overwrite_enriched_sample() -> None:
    assert DEFAULT_OUTPUT_PATH != Path("artifacts/stage-1/public-pr-sample.csv")


def test_selection_is_deterministic_and_caps_each_repository() -> None:
    rows = [candidate("example/one", number) for number in range(9)]
    rows += [candidate("example/two", number) for number in range(3)]
    first = select_sample(rows, per_repository=5)
    second = select_sample(list(reversed(rows)), per_repository=5)
    assert [row["pr_url"] for row in first] == [row["pr_url"] for row in second]
    assert len(first) == 8
    assert sum(row["repository"] == "example/one" for row in first) == 5
    assert sum(row["repository"] == "example/two" for row in first) == 3


def test_load_candidates_rejects_duplicate_public_urls(tmp_path: Path) -> None:
    path = tmp_path / "candidates.csv"
    fields = list(candidate("example/one", 1))
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerow(candidate("example/one", 1))
        writer.writerow(candidate("example/one", 1))
    with pytest.raises(ValueError, match="duplicate PR URL"):
        load_candidates(path)


def test_load_candidates_rejects_dates_outside_the_approved_window(
    tmp_path: Path,
) -> None:
    path = tmp_path / "candidates.csv"
    row = candidate("example/one", 1)
    row["created_at_utc"] = "2025-12-25T23:59:59Z"
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(row))
        writer.writeheader()
        writer.writerow(row)
    with pytest.raises(ValueError, match="outside Stage 1 window"):
        load_candidates(path)


def test_write_sample_marks_uncollected_fields_unknown(tmp_path: Path) -> None:
    output = tmp_path / "sample.csv"
    write_sample([candidate("example/one", 1)], output)
    with output.open(encoding="utf-8", newline="") as stream:
        row = next(csv.DictReader(stream))
    assert row["issue_urls"] == "unknown"
    assert row["issue_url_scope"] == "unknown"
    assert row["changed_paths"] == "unknown"
    assert row["additions"] == "unknown"


def test_committed_sample_matches_hash_selection_from_candidate_frame() -> None:
    root = Path(__file__).resolve().parents[1]
    expected = select_sample(
        load_candidates(root / "artifacts/stage-1/candidate-frame.csv")
    )
    with (root / "artifacts/stage-1/public-pr-sample.csv").open(
        encoding="utf-8-sig", newline=""
    ) as stream:
        actual = list(csv.DictReader(stream))
    fields_from_frame = (
        "repository",
        "pr_number",
        "pr_url",
        "title",
        "created_at_utc",
        "merged_at_utc",
        "retrieved_at_utc",
    )
    assert [tuple(row[field] for field in fields_from_frame) for row in actual] == [
        tuple(row[field] for field in fields_from_frame) for row in expected
    ]
    assert len(actual) == 50
    assert len({row["repository"] for row in actual}) == 10
    repo_counts = {
        repo: sum(row["repository"] == repo for row in actual)
        for repo in {row["repository"] for row in actual}
    }
    assert max(repo_counts.values()) <= 5
    assert all(row["changed_paths"] != "unknown" for row in actual)
    assert all(
        row["path_categories"].split(";")
        == categories_for_paths(row["changed_paths"].split(";"))
        for row in actual
    )
    assert all(
        row["additions"].isdigit() and row["deletions"].isdigit() for row in actual
    )
    for row in actual:
        test_paths = [
            path for path in row["changed_paths"].split(";") if is_test_path(path)
        ]
        assert row["changed_test_paths"] == (
            ";".join(test_paths) if test_paths else "unknown"
        )
    issue_rows = [row for row in actual if row["issue_urls"] != "unknown"]
    assert len(issue_rows) == 8
    assert sum(len(row["issue_urls"].split(";")) for row in issue_rows) == 83
    assert sum(row["issue_url_scope"] == "same_repository" for row in issue_rows) == 2
    assert sum(row["issue_url_scope"] == "external_only" for row in issue_rows) == 6
    assert all(
        url.startswith("https://") and '"' not in url and url[-1] not in "\"'.,;!?"
        for row in issue_rows
        for url in row["issue_urls"].split(";")
    )
    category_counts = {
        category: sum(category in row["path_categories"].split(";") for row in actual)
        for category in ("docs", "python", "tests", "config", "other")
    }
    assert category_counts == {
        "docs": 28,
        "python": 24,
        "tests": 18,
        "config": 14,
        "other": 12,
    }


def test_path_categories_are_multi_label_and_path_based() -> None:
    assert categories_for_paths([".github/workflows/release.md"]) == ["config", "docs"]
    assert categories_for_paths(["doc/make.bat"]) == ["other"]
    assert categories_for_paths(["tests/test_api.py", "src/client.py"]) == [
        "python",
        "tests",
    ]
