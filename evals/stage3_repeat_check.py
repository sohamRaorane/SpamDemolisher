"""Run a command twice and report exactly which output fields differ.

Usage: python -m evals.stage3_repeat_check -- python -m your.evaluator
Exit codes: 0 same, 1 different, 2 could not compare.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from typing import Any


def differences(first: Any, second: Any, path: str = "$") -> list[str]:
    if type(first) is not type(second):
        return [f"{path}: {first!r} != {second!r}"]
    if isinstance(first, dict):
        found = []
        for key in sorted(set(first) | set(second)):
            if key not in first or key not in second:
                found.append(f"{path}.{key}: present in only one run")
            else:
                found += differences(first[key], second[key], f"{path}.{key}")
        return found
    if isinstance(first, list):
        if len(first) != len(second):
            return [f"{path}: length {len(first)} != {len(second)}"]
        return [
            line
            for index, pair in enumerate(zip(first, second))
            for line in differences(*pair, f"{path}[{index}]")
        ]
    return [] if first == second else [f"{path}: {first!r} != {second!r}"]


def _run(command: list[str]) -> tuple[int, Any]:
    done = subprocess.run(
        command, check=False, capture_output=True, env={**os.environ, "PYTHONUTF8": "1"}
    )
    text = done.stdout.decode("utf-8")
    if not text.strip():
        raise ValueError(
            f"no output (exit {done.returncode}): "
            + done.stderr.decode("utf-8", "replace")[-500:]
        )
    try:
        return done.returncode, json.loads(text)
    except json.JSONDecodeError:
        return done.returncode, text.splitlines()


def main(argv: list[str] | None = None) -> int:
    command = list(sys.argv[1:] if argv is None else argv)
    if command[:1] == ["--"]:
        command = command[1:]
    if not command:
        print("give the command to run after --")
        return 2
    try:
        first, second = _run(command), _run(command)
    except (OSError, ValueError) as exc:
        print(f"could not compare: {exc}")
        return 2
    found = differences(
        {"exit_code": first[0], "output": first[1]},
        {"exit_code": second[0], "output": second[1]},
    )
    print("\n".join(found) if found else "identical")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
