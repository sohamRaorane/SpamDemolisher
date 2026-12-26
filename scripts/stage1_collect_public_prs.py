"""Select a reproducible, factual sample from a captured public PR frame."""

from __future__ import annotations

import argparse
import csv
import hashlib
import re
from datetime import date, datetime, timezone
from pathlib import Path

REQUIRED_COLUMNS = {
    "repository",
    "pr_number",
    "pr_url",
    "title",
    "created_at_utc",
    "merged_at_utc",
    "retrieved_at_utc",
}
SAMPLE_COLUMNS = [
    "repository",
    "pr_number",
    "pr_url",
    "title",
    "created_at_utc",
    "merged_at_utc",
    "issue_urls",
    "issue_url_scope",
    "changed_paths",
    "path_categories",
    "additions",
    "deletions",
    "changed_test_paths",
    "retrieved_at_utc",
]
PR_URL = re.compile(r"^https://github\.com/([^/]+)/([^/]+)/pull/(\d+)$")
WINDOW_START = date(2025, 12, 26)
WINDOW_END = date(2026, 12, 26)
DEFAULT_OUTPUT_PATH = Path("artifacts/stage-1/reproduced-selection.csv")


def sample_key(pr_url: str) -> bytes:
    """Return the stable Stage 1 v1 ranking key for a canonical PR URL."""
    return hashlib.sha256(f"stage1-v1\n{pr_url.strip()}".encode("utf-8")).digest()


def parse_utc_timestamp(value: str, field: str, url: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError(f"invalid {field} for {url}: {value!r}") from error
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise ValueError(f"{field} must be a UTC timestamp for {url}: {value!r}")
    return parsed


def is_test_path(path: str) -> bool:
    normalized = path.replace("\\", "/").lower()
    parts = normalized.split("/")
    name = parts[-1]
    return (
        any(part in {"test", "tests", "testdata"} for part in parts[:-1])
        or name.startswith("test_")
        or (name.endswith("_test.py") and name.endswith(".py"))
    )


def categories_for_paths(paths: list[str]) -> list[str]:
    categories: set[str] = set()
    for path in paths:
        path_categories: set[str] = set()
        normalized = path.replace("\\", "/").lower()
        parts = normalized.split("/")
        suffix = Path(normalized).suffix
        if is_test_path(path):
            path_categories.add("tests")
        elif suffix in {".py", ".pyi"}:
            path_categories.add("python")
        if any(part in {"docs", "documentation"} for part in parts) or suffix in {
            ".md",
            ".rst",
            ".txt",
        }:
            path_categories.add("docs")
        if ".github" in parts or suffix in {
            ".yaml",
            ".yml",
            ".toml",
            ".ini",
            ".cfg",
            ".json",
        }:
            path_categories.add("config")
        categories.update(path_categories or {"other"})
    return sorted(categories or {"other"})


def load_candidates(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        missing = REQUIRED_COLUMNS - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"candidate frame is missing columns: {sorted(missing)}")
        rows = list(reader)

    seen: set[str] = set()
    for row in rows:
        url = row["pr_url"].strip()
        match = PR_URL.fullmatch(url)
        if not match:
            raise ValueError(f"invalid public PR URL: {url!r}")
        owner, name, number = match.groups()
        if f"{owner}/{name}" != row["repository"] or number != row["pr_number"]:
            raise ValueError(f"PR URL does not match repository and number: {url}")
        if url in seen:
            raise ValueError(f"duplicate PR URL: {url}")
        seen.add(url)
        if not row["created_at_utc"] or not row["merged_at_utc"]:
            raise ValueError(f"missing created or merged date for {url}")
        created = parse_utc_timestamp(row["created_at_utc"], "created_at_utc", url)
        merged = parse_utc_timestamp(row["merged_at_utc"], "merged_at_utc", url)
        if not WINDOW_START <= created.date() <= WINDOW_END:
            raise ValueError(f"created date outside Stage 1 window for {url}")
        if merged < created:
            raise ValueError(f"merged date precedes created date for {url}")
        if not row["retrieved_at_utc"]:
            raise ValueError(f"missing retrieval date for {url}")
        try:
            date.fromisoformat(row["retrieved_at_utc"])
        except ValueError as error:
            raise ValueError(f"invalid retrieval date for {url}") from error
    return rows


def select_sample(
    rows: list[dict[str, str]], per_repository: int = 5
) -> list[dict[str, str]]:
    by_repository: dict[str, list[dict[str, str]]] = {}
    for row in rows:
        by_repository.setdefault(row["repository"], []).append(row)

    selected: list[dict[str, str]] = []
    for repository in sorted(by_repository):
        ranked = sorted(
            by_repository[repository], key=lambda row: sample_key(row["pr_url"])
        )
        selected.extend(ranked[:per_repository])
    return sorted(
        selected, key=lambda row: (row["repository"], sample_key(row["pr_url"]))
    )


def write_sample(rows: list[dict[str, str]], output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=SAMPLE_COLUMNS)
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    "repository": row["repository"],
                    "pr_number": row["pr_number"],
                    "pr_url": row["pr_url"],
                    "title": row["title"],
                    "created_at_utc": row["created_at_utc"],
                    "merged_at_utc": row["merged_at_utc"],
                    "issue_urls": "unknown",
                    "issue_url_scope": "unknown",
                    "changed_paths": "unknown",
                    "path_categories": "unknown",
                    "additions": "unknown",
                    "deletions": "unknown",
                    "changed_test_paths": "unknown",
                    "retrieved_at_utc": row["retrieved_at_utc"],
                }
            )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input", type=Path, default=Path("artifacts/stage-1/candidate-frame.csv")
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_PATH,
    )
    parser.add_argument("--per-repository", type=int, default=5)
    args = parser.parse_args()
    if args.per_repository < 1:
        parser.error("--per-repository must be positive")
    rows = load_candidates(args.input)
    sample = select_sample(rows, args.per_repository)
    write_sample(sample, args.output)
    print(
        f"candidates={len(rows)} sampled={len(sample)} repositories={len({r['repository'] for r in sample})}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
