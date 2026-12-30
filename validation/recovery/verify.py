"""Recompute all claims from the original files without Docker."""

import json
import re
from pathlib import Path
from hashlib import sha256

root = Path(__file__).resolve().parent
codes = {"PASS": 0, "FAIL": 1, "INCOMPLETE": 2, "WARN": 3, "NOT CHECKED": 4}


def digest(raw):
    return sha256(raw).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def audit():
    if not __debug__:
        raise SystemExit("Do not disable checks")
    raw = (root / "frozen.json").read_bytes()
    assert digest(raw) == (root / "frozen.sha256").read_text().split()[0]
    manifest = json.loads(raw)
    prs = manifest["prs"]
    assert (
        len({p["head"] for p in prs}) == len(prs) == 10
        and len({p["repo"] for p in prs}) >= 2
    )
    assert len(list(root.glob("results/*/run-*/meta.json"))) == 30
    for number in range(1, 4):
        assert read(root / "results" / f"after-{number}.json") == []
    freezes = set()
    output = {}
    for p in prs:
        key = p["id"]
        assert p["head_repo"] == p["repo"] and p["role"] in {"OWNER", "COLLABORATOR"}
        for name, value in p["hashes"].items():
            assert digest((root / "inputs" / key / name).read_bytes()) == value
        rows = []
        for i in range(1, 4):
            folder = root / "results" / key / f"run-{i}"
            meta = read(folder / "meta.json")
            freezes.add(meta["freeze"])
            assert all(meta[k] == v for k, v in read(folder / "start.json").items())
            args = meta["argv"]

            def flag(name):
                return args[args.index("--" + name) + 1]

            for name in (
                "base",
                "head",
                "image",
                "python",
                "seed",
                "test_path",
                "expected_import",
            ):
                assert flag(name.replace("_", "-")) == str(p[name])
            for name, file in [
                ("lock", "requirements.lock"),
                ("harness", "harness.py"),
                ("expectations", "expectations.json"),
            ]:
                assert flag(name).endswith("/inputs/" + key + "/" + file)
            assert flag("report").endswith(f"/results/{key}/run-{i}/report.md")
            path = folder / "report.md"
            report = path.read_text(encoding="utf8") if path.exists() else ""
            status = meta["verdict"]
            if report:
                assert status == (folder / "stdout.txt").read_text().strip()
                assert f"**Verdict:** {status}" in report and "## Not checked" in report
                assert all(p[name] in report for name in ("base", "head", "image"))
            else:
                assert status == "NO_REPORT"
            exits_ok = status in codes and codes[status] == meta["exit_code"]
            lines = re.search(
                r"Executable changed head lines missed by the harness: (\d+)", report
            )
            if lines:
                assert report.count("Unexecuted changed line: ") == int(lines[1])
            counts = dict(
                re.findall(r"^- `([BHX])` attempt 0: executed=(\d+)", report, re.M)
            )
            observed = (
                all(int(counts.get(s, "0")) > 0 for s in "BH")
                and "## Test outcomes" in report
            )
            named = any(
                f"- `{p['probe']} ({label}): expected " in report
                for label in p["expected_evidence"]
            )
            if key == "mi1420":
                named = (
                    named
                    and "test_relative_seek_past_end"
                    in report.split("## Warnings")[-1].split("## Test outcomes")[0]
                )
            reason_ok = named and all(
                p["hashes"][name] in report
                for name in ("harness.py", "expectations.json")
            )
            rows.append(
                dict(
                    status=status,
                    exit=meta["exit_code"],
                    exit_ok=exits_ok,
                    counts=counts,
                    observed=observed,
                    reason_ok=reason_ok,
                    lines=int(lines[1]) if lines else None,
                    digest=digest(report.replace(flag("report"), "<report>").encode()),
                )
            )
        output[key] = rows
    assert len(freezes) == 1
    return manifest, freezes.pop(), output


def metrics(manifest, output):
    total = detected = known = false = stable = lines = exits = 0
    for p in manifest["prs"]:
        rows = output[p["id"]]
        total += all(
            r["status"] in ("PASS", "WARN", "FAIL") and r["observed"] for r in rows
        )
        stable += len(
            {(r["digest"], r["status"], r["exit"]) for r in rows}
        ) == 1 and all(r["status"] in codes for r in rows)
        lines += sum(r["lines"] is not None for r in rows)
        exits += sum(r["exit_ok"] for r in rows)
        if p["truth"] == "regression":
            known += 1
            detected += all(r["status"] == "FAIL" and r["reason_ok"] for r in rows)
        else:
            false += any(r["status"] == "FAIL" for r in rows)
    return dict(
        completed=total,
        detected=detected,
        known=known,
        false_failures=false,
        stable=stable,
        lines=lines,
        exits=exits,
        passed=total >= 7
        and detected == known > 0
        and false == 0
        and stable == 10
        and lines == exits == 30,
    )


if __name__ == "__main__":
    manifest, freeze, output = audit()
    if (root / "comparison.json").exists():
        assert read(root / "comparison.json") == output
    print(freeze, metrics(manifest, output))
    for key, rows in output.items():
        print(
            key,
            [r["status"] for r in rows],
            rows[0]["reason_ok"],
            len({r["digest"] for r in rows}),
        )
