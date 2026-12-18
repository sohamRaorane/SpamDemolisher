"""Entry point: ``python -m src.specoracle.extract``.

Prints JSON containing only the ticket text and changed public interface
records (path, name, sanitized signature, docstring). Changed-line data
stays internal and is never printed.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .git_reader import extract_changes, to_payload
from .parser import ExtractError


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="specoracle-extract")
    parser.add_argument("--base", required=True, help="base git ref")
    parser.add_argument("--head", required=True, help="head git ref")
    parser.add_argument("--ticket", required=True, help="path to ticket file")
    args = parser.parse_args(argv)

    try:
        ticket_text = Path(args.ticket).read_text(encoding="utf-8")
    except OSError as exc:
        print(f"error: cannot read ticket: {exc}", file=sys.stderr)
        return 1

    try:
        extraction = extract_changes(
            base_ref=args.base,
            head_ref=args.head,
            ticket_text=ticket_text,
            repo=Path.cwd(),
        )
    except ExtractError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(to_payload(extraction), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
