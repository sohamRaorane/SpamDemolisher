"""Classify Python source lines without executing project code."""

from types import CodeType


def executable_lines(source: bytes | str, filename: str = "<source>") -> set[int]:
    """Collect source lines with bytecode, including nested scopes, without running it."""
    pending = [compile(source, filename, "exec", dont_inherit=True)]
    lines: set[int] = set()
    while pending:
        code = pending.pop()
        for start, end, line in code.co_lines():
            if line is not None and line > 0 and start < end:
                lines.add(line)
        pending.extend(value for value in code.co_consts if isinstance(value, CodeType))
    return lines
