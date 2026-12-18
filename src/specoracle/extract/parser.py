"""Pure AST parsing of public synchronous top-level functions.

The source is only parsed, never imported or executed. Signatures are
rebuilt node-by-node so decorators, bodies and complex executable
default/annotation expressions cannot leak into the result.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass


class ExtractError(ValueError):
    """Raised for syntax errors, invalid refs and other extract failures."""


DOCSTRING_MAX_CHARS = 400
_DOCSTRING_TRUNCATION = " [...]"


@dataclass(frozen=True)
class PublicFunction:
    """A public top-level function interface extracted from head source."""

    path: str
    name: str
    signature: str
    docstring: str
    line_start: int
    line_end: int


_SAFE_STRING_ANNOTATION = re.compile(
    r"^[A-Za-z_][A-Za-z0-9_.]*"
    r"(?:\[[A-Za-z0-9_., |]+\])?$"
)


def _safe_annotation(node: ast.expr | None) -> str | None:
    """Render a simple annotation, or ``None`` if it is not provably safe."""
    if node is None:
        return None
    if isinstance(node, ast.Constant):
        if node.value is None:
            return "None"
        if isinstance(node.value, str):
            text = node.value.strip()
            if _SAFE_STRING_ANNOTATION.match(text):
                return text
        return None
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parts: list[str] = []
        current: ast.expr = node
        while isinstance(current, ast.Attribute):
            parts.append(current.attr)
            current = current.value
        if isinstance(current, ast.Name):
            parts.append(current.id)
            return ".".join(reversed(parts))
        return None
    if isinstance(node, ast.Subscript):
        value = _safe_annotation(node.value)
        slice_text = _safe_annotation(node.slice)
        if value is not None and slice_text is not None:
            return f"{value}[{slice_text}]"
        return None
    if isinstance(node, ast.Tuple):
        tuple_parts: list[str | None] = [_safe_annotation(elt) for elt in node.elts]
        if all(part is not None for part in tuple_parts):
            return ", ".join(part for part in tuple_parts if part is not None)
        return None
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        left = _safe_annotation(node.left)
        right = _safe_annotation(node.right)
        if left is not None and right is not None:
            return f"{left} | {right}"
        return None
    return None


_SCALAR_TYPES = (str, int, float, bool, type(None))


def _safe_default(node: ast.expr | None) -> str | None:
    """Render a simple literal default, or ``None`` if it must be masked."""
    if node is None:
        return None
    if isinstance(node, ast.Constant):
        if isinstance(node.value, _SCALAR_TYPES) and not isinstance(
            node.value, complex
        ):
            return repr(node.value)
        return None
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        if (
            isinstance(node.operand, ast.Constant)
            and isinstance(node.operand.value, (int, float))
            and not isinstance(node.operand.value, bool)
        ):
            sign = "-" if isinstance(node.op, ast.USub) else "+"
            return f"{sign}{node.operand.value!r}"
        return None
    if isinstance(node, (ast.Tuple, ast.List)):
        rendered: list[str] = []
        for elt in node.elts:
            text = _safe_default(elt)
            if text is None:
                return None
            rendered.append(text)
        opening = "(" if isinstance(node, ast.Tuple) else "["
        closing = ")" if isinstance(node, ast.Tuple) else "]"
        return f"{opening}{', '.join(rendered)}{closing}"
    return None


def _render_arg(arg: ast.arg, default: ast.expr | None, *, has_default: bool) -> str:
    text = arg.arg
    if arg.annotation is not None:
        annotation = _safe_annotation(arg.annotation)
        text += f": {annotation if annotation is not None else '...'}"
    if has_default:
        rendered_default = _safe_default(default)
        text += f" = {rendered_default if rendered_default is not None else '...'}"
    return text


def _build_signature(node: ast.FunctionDef) -> str:
    arguments = node.args
    positional: list[ast.arg] = list(arguments.posonlyargs) + list(arguments.args)
    # Defaults align to the tail of (posonlyargs + args).
    tail_defaults: list[ast.expr] = list(arguments.defaults)
    default_by_index: dict[int, ast.expr] = {}
    first_default = len(positional) - len(tail_defaults)
    for offset, default in enumerate(tail_defaults):
        default_by_index[first_default + offset] = default

    parts: list[str] = []
    for index, arg in enumerate(positional):
        has_default = index in default_by_index
        parts.append(
            _render_arg(arg, default_by_index.get(index), has_default=has_default)
        )
        if arguments.posonlyargs and index == len(arguments.posonlyargs) - 1:
            parts.append("/")

    if arguments.vararg is not None:
        parts.append("*" + _render_arg(arguments.vararg, None, has_default=False))
    elif arguments.kwonlyargs:
        parts.append("*")

    for arg, kw_default in zip(
        arguments.kwonlyargs, arguments.kw_defaults, strict=True
    ):
        parts.append(_render_arg(arg, kw_default, has_default=kw_default is not None))

    if arguments.kwarg is not None:
        parts.append("**" + _render_arg(arguments.kwarg, None, has_default=False))

    signature = f"def {node.name}({', '.join(parts)})"
    if node.returns is not None:
        returns = _safe_annotation(node.returns)
        signature += f" -> {returns if returns is not None else '...'}"
    return signature + ":"


def _bound_docstring(node: ast.FunctionDef) -> str:
    docstring = ast.get_docstring(node) or ""
    if len(docstring) <= DOCSTRING_MAX_CHARS:
        return docstring
    limit = DOCSTRING_MAX_CHARS - len(_DOCSTRING_TRUNCATION)
    return docstring[:limit].rstrip() + _DOCSTRING_TRUNCATION


def parse_public_functions(source: str, path: str) -> tuple[PublicFunction, ...]:
    """Parse *source* and return public synchronous top-level functions.

    Private names (leading ``_``), async functions, nested functions and
    methods are skipped. Decorators are never reproduced in signatures.
    Raises :class:`ExtractError` on syntax errors.
    """
    try:
        tree = ast.parse(source, filename=path)
    except SyntaxError as exc:
        raise ExtractError(f"{path}: syntax error: {exc}") from exc

    functions: list[PublicFunction] = []
    for node in tree.body:
        if not isinstance(node, ast.FunctionDef):
            continue
        if node.name.startswith("_"):
            continue
        line_start = node.lineno
        for decorator in node.decorator_list:
            line_start = min(line_start, decorator.lineno)
        functions.append(
            PublicFunction(
                path=path,
                name=node.name,
                signature=_build_signature(node),
                docstring=_bound_docstring(node),
                line_start=line_start,
                line_end=node.end_lineno or node.lineno,
            )
        )
    return tuple(functions)
