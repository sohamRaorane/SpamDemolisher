"""Verify the archived ten-PR round offline. Run with python verify.py."""

import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CODES = {"PASS": 0, "FAIL": 1, "INCOMPLETE": 2, "WARN": 3, "NOT CHECKED": 4}


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read(path: Path):
    return json.loads(path.read_bytes())


def main() -> None:
    if not __debug__:
        raise SystemExit("Run without -O so all validation checks execute.")
    manifest = ROOT / "frozen.json"
    assert (
        digest(manifest.read_bytes()) == (ROOT / "frozen.sha256").read_text().split()[0]
    )
    entries = read(manifest)["prs"]
    comparison = read(ROOT / "comparison.json")
    assert len(entries) == len(comparison) == 10
    assert len({p["head"] for p in entries}) == 10
    assert len(list((ROOT / "results").glob("*/*/report.md"))) == 30
    for p in entries:
        key = p["id"]
        inputs = ROOT / "inputs" / key[:2]
        assert digest((inputs / "requirements.lock").read_bytes()) == p["lock_sha256"]
        assert digest((inputs / "harness.py").read_bytes()) == p["harness_sha256"]
        assert len(comparison[key]) == 3
        hashes = set()
        for i, archived in enumerate(comparison[key], 1):
            folder = ROOT / "results" / key / f"run-{i}"
            meta = read(folder / "meta.json")
            assert all(meta[k] == val for k, val in read(folder / "start.json").items())
            args = meta["argv"]
            for option in ("base", "head", "image"):
                assert args[args.index("--" + option) + 1] == p[option]
            text = (folder / "report.md").read_text(encoding="utf-8")
            status = (folder / "stdout.txt").read_text().strip()
            assert status == meta["verdict"] == archived["status"]
            assert CODES[status] == meta["exit_code"] == archived["exit"]
            assert f"**Verdict:** {status}" in text
            assert "## Not checked" in text
            assert (folder / "stderr.txt").stat().st_size == 0
            assert text.count("Unexecuted changed line: ") == archived["lines"]
            assert (p["harness_sha256"] in text) == archived["harness"]
            assert (
                re.findall(r"^- Different case: `(.*?)`", text, re.M)
                == archived["cases"]
            )
            counts = re.findall(r"^- `([BHX])` attempt 0: executed=(\d+)", text, re.M)
            assert dict(counts) == archived["counts"]
            destination = args[args.index("--report") + 1]
            normalized = text.replace(destination, "<report>")
            assert digest(normalized.encode()) == archived["digest"]
            hashes.add(archived["digest"])
        assert len(hashes) == 1, key
        print(key, comparison[key][0]["status"], "3/3")
    for i in range(1, 4):
        assert read(ROOT / "results" / f"after-{i}.json") == []


if __name__ == "__main__":
    main()
