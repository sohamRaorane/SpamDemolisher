"""Run only a committed recovery freeze. Refuse to replace any previous result."""

import concurrent.futures as cf
import hashlib
import json
from pathlib import Path
import subprocess as sp
import time
from datetime import datetime, timezone

ROOT = Path("validation/recovery")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def write(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, sort_keys=True, indent=2)
        stream.write("\n")


def command(*args):
    return sp.check_output(args, text=True).strip()


def containers():
    return command(
        "docker",
        "ps",
        "-a",
        "--filter",
        "name=specoracle-sandbox-",
        "--format",
        "{{.ID}}",
    ).splitlines()


def verify(pr):
    inputs = ROOT / "inputs" / pr["id"]
    for name, expected in pr["hashes"].items():
        check(digest((inputs / name).read_bytes()) == expected, name)
    image = json.loads(command("docker", "image", "inspect", pr["image"]))[0]
    check(image["Id"] == pr["image"], "Image changed")
    label = image["Config"]["Labels"]["org.specoracle.requirements-lock-sha256"]
    check(
        label.removeprefix("sha256:") == pr["hashes"]["requirements.lock"],
        "Image lock mismatch",
    )
    return inputs.resolve()


def run(pr, number, freeze):
    inputs = verify(pr)
    key = pr["id"]
    repo = Path.home() / (key[:2] + "10")
    out = (ROOT / "results" / key / f"run-{number}").resolve()
    out.mkdir(parents=True)
    argv = [
        "specoracle",
        "pr",
        "--repo",
        str(repo),
        "--base",
        pr["base"],
        "--head",
        pr["head"],
        "--image",
        pr["image"],
        "--lock",
        str(inputs / "requirements.lock"),
        "--trusted-author",
        "--expected-import",
        pr["expected_import"],
        "--python",
        pr["python"],
        "--test-path",
        pr["test_path"],
        "--harness",
        str(inputs / "harness.py"),
        "--expectations",
        str(inputs / "expectations.json"),
        "--seed",
        str(pr["seed"]),
        "--report",
        str(out / "report.md"),
    ]
    meta = dict(
        argv=argv,
        start=datetime.now(timezone.utc).isoformat(),
        freeze=freeze,
        timeout=pr["outer_timeout"],
    )
    write(out / "start.json", meta)
    start = time.monotonic()
    with (
        (out / "stdout.txt").open("xb") as stdout,
        (out / "stderr.txt").open("xb") as stderr,
    ):
        try:
            code = sp.run(
                argv, timeout=meta["timeout"], stdout=stdout, stderr=stderr
            ).returncode
        except (OSError, sp.TimeoutExpired) as exc:
            stderr.write(str(exc).encode())
            code = None
    verdict = (out / "stdout.txt").read_text(errors="replace").strip()
    if not (out / "report.md").exists():
        verdict = "NO_REPORT"
    write(
        out / "meta.json",
        dict(meta, exit_code=code, verdict=verdict, duration=time.monotonic() - start),
    )
    print(number, key, verdict, code, flush=True)


def main():
    freeze = command("git", "rev-parse", "HEAD")
    raw = (ROOT / "frozen.json").read_bytes()
    check(
        digest(raw) == (ROOT / "frozen.sha256").read_text().split()[0],
        "Manifest changed",
    )
    manifest = json.loads(raw)
    check(
        command("git", "rev-parse", "HEAD^") == manifest["tool_sha"],
        "Unexpected parent",
    )
    check(not (ROOT / "results").exists(), "Already started")
    check(
        len({p["head"] for p in manifest["prs"]}) == len(manifest["prs"]) == 10,
        "Wrong sample",
    )
    for p in manifest["prs"]:
        verify(p)
    check(not containers(), "Unexpected existing sandbox")
    for number in range(1, 4):
        sp.check_call(["git", "diff", "--exit-code", manifest["tool_sha"], "--", "src"])
        sp.check_call(
            [
                "git",
                "diff",
                "--exit-code",
                freeze,
                "--",
                str(ROOT / "inputs"),
                str(ROOT / "frozen.json"),
                str(ROOT / "frozen.sha256"),
            ]
        )
        with cf.ThreadPoolExecutor(6) as pool:
            list(
                pool.map(lambda pr: run(pr, number, freeze), reversed(manifest["prs"]))
            )
        left = containers()
        write(ROOT / "results" / f"after-{number}.json", left)
        check(not left, "Inspect containers before continuing")


if __name__ == "__main__":
    main()
