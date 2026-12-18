"""Small AST-based comparison mutations restricted to changed source lines."""

from __future__ import annotations

import ast
import io
import tokenize
from dataclasses import dataclass


@dataclass(frozen=True)
class Mutant:
    """One source edit that changes a comparison operator."""

    mutation_id: str
    line: int
    original: str
    replacement: str
    source: str

    @property
    def description(self) -> str:
        return f"replace {self.original} with {self.replacement}"


_OPERATOR_MUTATIONS: dict[type[ast.cmpop], tuple[tuple[type[ast.cmpop], str], ...]] = {
    ast.GtE: ((ast.Gt, ">"),),
    ast.Gt: ((ast.GtE, ">="), (ast.LtE, "<=")),
    ast.LtE: ((ast.Lt, "<"),),
    ast.Lt: ((ast.LtE, "<="), (ast.GtE, ">=")),
    ast.Eq: ((ast.NotEq, "!="),),
    ast.NotEq: ((ast.Eq, "=="),),
}


def generate_mutants(
    source: str, changed_lines: set[int] | frozenset[int]
) -> list[Mutant]:
    """Return comparison-operator mutants whose operator is on a changed line.

    Lines are one-based. Mutations are emitted one at a time and preserve all
    untouched source text. Unsupported operators and unchanged lines are ignored.
    """
    if type(source) is not str:
        raise TypeError("source must be a string")
    if not isinstance(changed_lines, (set, frozenset)) or any(
        type(line) is not int or line < 1 for line in changed_lines
    ):
        raise ValueError("changed_lines must contain positive one-based integers")
    tree = ast.parse(source)
    line_offsets = _line_offsets(source)
    tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
    mutants: list[Mutant] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Compare):
            continue
        for op_index, operator in enumerate(node.ops):
            op_text = _operator_text(operator)
            if op_text is None:
                continue
            left = node.left if op_index == 0 else node.comparators[op_index - 1]
            right = node.comparators[op_index]
            token = _find_operator_token(tokens, left, right, op_text)
            if token is None:
                continue
            line, column = token.start
            if line not in changed_lines:
                continue
            start = line_offsets[line - 1] + column
            end = start + len(op_text)
            for replacement_op, replacement_text in _OPERATOR_MUTATIONS.get(
                type(operator), ()
            ):
                mutated = source[:start] + replacement_text + source[end:]
                mutation_id = f"L{line}:{op_text}-to-{replacement_text}"
                mutants.append(
                    Mutant(mutation_id, line, op_text, replacement_text, mutated)
                )
    return mutants


def _find_operator_token(
    tokens: list[tokenize.TokenInfo], left: ast.expr, right: ast.expr, spelling: str
) -> tokenize.TokenInfo | None:
    """Find the exact comparison token between its adjacent AST operands."""
    if left.end_lineno is None or left.end_col_offset is None:
        return None
    start = (left.end_lineno, left.end_col_offset)
    end = (right.lineno, right.col_offset)
    for token in tokens:
        if token.type == tokenize.OP and token.string == spelling:
            if start <= token.start and token.end <= end:
                return token
    return None


def _line_offsets(source: str) -> list[int]:
    offsets = [0]
    for line in source.splitlines(keepends=True):
        offsets.append(offsets[-1] + len(line))
    return offsets


def _operator_text(operator: ast.cmpop) -> str | None:
    return {
        ast.GtE: ">=",
        ast.Gt: ">",
        ast.LtE: "<=",
        ast.Lt: "<",
        ast.Eq: "==",
        ast.NotEq: "!=",
    }.get(type(operator))
