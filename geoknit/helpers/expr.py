"""A small, safe expression evaluator (change 04, section 1).

``safe_eval("a * 2 + b", {"a": 1, "b": 2})`` → ``4``. The text is parsed with
``ast`` and walked here (never ``eval``). Allowed: numbers, strings,
``True/False/None``, the given names, ``pi`` and ``e``, ``+ - * / // % **``,
comparisons (also chained), ``and or not``, ``& | ~``, parentheses, subscripts
with a constant key (``a[1]``, ``a["B8"]``) and the functions in
``EXPR_FUNCTIONS``. Operands can be Python numbers, numpy arrays, xarray
DataArrays (dask-backed ones stay lazy) and pandas Series; ``and or not`` on
arrays and Series act element-wise (as ``& | ~``). Text can be compared and
joined with ``+`` but not used with ``* % **``. The text is at most
``EXPR_MAX_LENGTH`` characters, and a ``*`` or ``**`` of whole numbers whose
result would have more than 4300 digits is refused (it could run for hours).
"""

from __future__ import annotations

import ast
import math
import operator
import re
import sys
from collections.abc import Callable, Mapping
from typing import Any

import numpy as np


def _is_array(value: Any) -> bool:
    """A numpy array, an xarray or pandas object, or a dask array (not a scalar)."""
    if isinstance(value, np.ndarray):
        return True
    module = type(value).__module__ or ""
    return module.split(".")[0] in ("xarray", "pandas", "geopandas", "dask")


def _is_xarray(value: Any) -> bool:
    return (type(value).__module__ or "").split(".")[0] == "xarray"


def _is_series(value: Any) -> bool:
    return (type(value).__module__ or "").split(".")[0] in ("pandas", "geopandas")


def _is_plain_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _is_plain_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _digits(value: int) -> float:
    """About how many decimal digits ``value`` has (without converting it to text)."""
    return abs(value).bit_length() * math.log10(2)


def _depth(tree: ast.AST) -> int:
    """How deeply the nodes of ``tree`` nest (walked without recursion)."""
    deepest = 0
    stack: list[tuple[ast.AST, int]] = [(tree, 1)]
    while stack:
        node, depth = stack.pop()
        deepest = max(deepest, depth)
        stack.extend((child, depth + 1) for child in ast.iter_child_nodes(node))
    return deepest


def _too_many_digits(op: ast.operator, left: Any, right: Any) -> bool:
    """True when ``left op right`` on Python ints would have more than
    ``_EXPR_MAX_DIGITS`` digits (so computing it could take very long)."""
    if not (_is_plain_int(left) and _is_plain_int(right)):
        return False
    if isinstance(op, ast.Mult):
        return _digits(left) + _digits(right) > _EXPR_MAX_DIGITS
    if isinstance(op, ast.Pow):  # a negative exponent gives a float
        return right > 0 and abs(left) > 1 and right * math.log10(abs(left)) > _EXPR_MAX_DIGITS
    return False


def _unary(scalar: Callable[[float], Any], array: Callable[[Any], Any]) -> Callable[[Any], Any]:
    """``math`` for Python numbers, the numpy ufunc for everything else (lazy on xarray)."""

    def fn(x: Any) -> Any:
        return scalar(x) if _is_plain_number(x) else array(x)

    return fn


def _expr_log(x: Any, base: Any = None) -> Any:
    if _is_plain_number(x) and (base is None or _is_plain_number(base)):
        return math.log(x) if base is None else math.log(x, base)
    return np.log(x) if base is None else np.log(x) / np.log(base)


def _expr_round(x: Any, digits: int = 0) -> Any:
    if isinstance(x, np.ndarray):
        return np.round(x, digits)
    if _is_array(x):
        return x.round(digits)  # xarray and pandas: stays lazy
    return round(x) if digits == 0 else round(x, digits)


def _expr_extreme(name: str, *args: Any) -> Any:
    """``min``/``max``: one array → its minimum; several values with an array →
    element-wise; plain values → Python's ``min``/``max``."""
    if not args:
        raise ValueError(f"{name}() needs at least one value")
    if len(args) == 1:
        (x,) = args
        return getattr(x, name)() if _is_array(x) else (min if name == "min" else max)(x)
    if any(_is_array(a) for a in args):
        ufunc = np.minimum if name == "min" else np.maximum
        out = args[0]
        for a in args[1:]:
            out = ufunc(out, a)
        return out
    return (min if name == "min" else max)(*args)


def _expr_clip(x: Any, lo: Any, hi: Any) -> Any:
    if _is_array(x):
        return x.clip(lo, hi) if hasattr(x, "clip") else np.clip(x, lo, hi)
    return min(max(x, lo), hi)


def _expr_where(cond: Any, x: Any, y: Any) -> Any:
    """``xarray.where`` when any value is an xarray object, else ``numpy.where``
    (a Series condition keeps its index)."""
    if any(_is_xarray(v) for v in (cond, x, y)):
        return sys.modules["xarray"].where(cond, x, y)
    out = np.where(cond, x, y)
    if _is_series(cond):
        return type(cond)(out, index=cond.index) if hasattr(cond, "index") else out
    return out


def _expr_isnan(x: Any) -> Any:
    if _is_plain_number(x):
        return math.isnan(x)
    return np.isnan(x)


EXPR_FUNCTIONS: dict[str, Callable[..., Any]] = {
    "abs": abs,
    "round": _expr_round,
    "min": lambda *a: _expr_extreme("min", *a),
    "max": lambda *a: _expr_extreme("max", *a),
    "sqrt": _unary(math.sqrt, np.sqrt),
    "exp": _unary(math.exp, np.exp),
    "log": _expr_log,
    "log10": _unary(math.log10, np.log10),
    "sin": _unary(math.sin, np.sin),
    "cos": _unary(math.cos, np.cos),
    "tan": _unary(math.tan, np.tan),
    "floor": _unary(math.floor, np.floor),
    "ceil": _unary(math.ceil, np.ceil),
    "clip": _expr_clip,
    "where": _expr_where,
    "isnan": _expr_isnan,
}
"""The functions an expression may call."""

EXPR_CONSTANTS: dict[str, float] = {"pi": math.pi, "e": math.e}

_EXPR_BINOPS: dict[type, Callable[[Any, Any], Any]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.BitAnd: operator.and_,
    ast.BitOr: operator.or_,
}

_EXPR_COMPARE: dict[type, Callable[[Any, Any], Any]] = {
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
}

_EXPR_MAX_DIGITS = 4300
"""A whole-number result of ``*`` or ``**`` may have at most this many digits."""

EXPR_MAX_LENGTH = 2000
"""The longest expression text accepted, in characters."""

EXPR_MAX_DEPTH = 200
"""The deepest nesting of operations accepted (``1+1+…`` with 200 terms, ``-(-(…))``)."""

_EXPR_SYMBOLS: dict[type, str] = {ast.Mult: "*", ast.Mod: "%", ast.Pow: "**"}

_EXPR_KINDS: dict[type, str] = {
    ast.Attribute: "attribute access",
    ast.Lambda: "lambda",
    ast.ListComp: "comprehension",
    ast.SetComp: "comprehension",
    ast.DictComp: "comprehension",
    ast.GeneratorExp: "comprehension",
    ast.NamedExpr: "assignment",
    ast.IfExp: "if-else",
    ast.Await: "await",
    ast.Yield: "yield",
    ast.YieldFrom: "yield",
    ast.JoinedStr: "f-string",
    ast.List: "list",
    ast.Tuple: "tuple",
    ast.Dict: "dict",
    ast.Set: "set",
    ast.Starred: "star",
    ast.Slice: "slice",
}


class _Evaluator:
    def __init__(self, source: str, names: Mapping[str, Any]) -> None:
        self.source = source
        self.names = names

    def text(self, node: ast.AST) -> str:
        return ast.get_source_segment(self.source, node) or type(node).__name__

    def refuse(self, node: ast.AST, what: str | None = None) -> ValueError:
        kind = what or _EXPR_KINDS.get(type(node), type(node).__name__)
        return ValueError(f'not allowed in an expression: {kind} "{self.text(node)}"')

    def eval(self, node: ast.AST) -> Any:
        if isinstance(node, ast.Constant):
            if node.value is None or isinstance(node.value, bool | int | float | str):
                return node.value
            raise self.refuse(node, "constant")
        if isinstance(node, ast.Name):
            return self.name(node)
        if isinstance(node, ast.BinOp):
            return self.binop(node)
        if isinstance(node, ast.UnaryOp):
            return self.unary(node)
        if isinstance(node, ast.BoolOp):
            return self.boolop(node)
        if isinstance(node, ast.Compare):
            return self.compare(node)
        if isinstance(node, ast.Subscript):
            return self.subscript(node)
        if isinstance(node, ast.Call):
            return self.call(node)
        raise self.refuse(node)

    def name(self, node: ast.Name) -> Any:
        if node.id in self.names:
            return self.names[node.id]
        if node.id in EXPR_CONSTANTS:
            return EXPR_CONSTANTS[node.id]
        if node.id in EXPR_FUNCTIONS:
            raise ValueError(f'"{node.id}" is a function: call it, e.g. {node.id}(x)')
        raise ValueError(f'unknown name "{node.id}"')

    def binop(self, node: ast.BinOp) -> Any:
        op = _EXPR_BINOPS.get(type(node.op))
        if op is None:
            raise self.refuse(node, "operator")
        left, right = self.eval(node.left), self.eval(node.right)
        symbol = _EXPR_SYMBOLS.get(type(node.op))
        if symbol and (isinstance(left, str) or isinstance(right, str)):
            raise self.refuse(node, f'"{symbol}" with text')
        if _too_many_digits(node.op, left, right):
            raise ValueError(
                f'the result of "{self.text(node)}" is too large '
                f"(more than {_EXPR_MAX_DIGITS} digits)"
            )
        try:
            return op(left, right)
        except OverflowError:
            raise ValueError(f'the result of "{self.text(node)}" is too large') from None

    def unary(self, node: ast.UnaryOp) -> Any:
        value = self.eval(node.operand)
        if isinstance(node.op, ast.USub):
            return -value
        if isinstance(node.op, ast.UAdd):
            return +value
        if isinstance(node.op, ast.Invert):
            return ~value
        if isinstance(node.op, ast.Not):
            return ~value if _is_array(value) else not value
        raise self.refuse(node, "operator")  # pragma: no cover

    def boolop(self, node: ast.BoolOp) -> Any:
        is_and = isinstance(node.op, ast.And)
        acc = self.eval(node.values[0])
        for item in node.values[1:]:
            if _is_array(acc):
                nxt = self.eval(item)
                acc = (acc & nxt) if is_and else (acc | nxt)
                continue
            if (is_and and not acc) or (not is_and and acc):
                return acc
            acc = self.eval(item)
        return acc

    def compare(self, node: ast.Compare) -> Any:
        left = self.eval(node.left)
        result: Any = None
        for op_node, right_node in zip(node.ops, node.comparators, strict=True):
            op = _EXPR_COMPARE.get(type(op_node))
            if op is None:
                raise self.refuse(node, "comparison")
            if result is not None and not _is_array(result) and not result:
                return result
            right = self.eval(right_node)
            step = op(left, right)
            result = step if result is None else (result & step if _is_array(result) else step)
            left = right
        return result

    def subscript(self, node: ast.Subscript) -> Any:
        key_node = node.slice
        constant = isinstance(key_node, ast.Constant) or (
            isinstance(key_node, ast.UnaryOp)
            and isinstance(key_node.op, ast.USub)
            and isinstance(key_node.operand, ast.Constant)
        )
        if not constant:
            raise self.refuse(node, "subscript (the key must be a number or text)")
        key = self.eval(key_node)
        if not isinstance(key, int | str) or isinstance(key, bool):
            raise self.refuse(node, "subscript (the key must be a number or text)")
        value = self.eval(node.value)
        try:
            return value[key]
        except (TypeError, KeyError, IndexError) as exc:
            raise ValueError(f'cannot take "{self.text(node)}": {exc}') from None

    def call(self, node: ast.Call) -> Any:
        if isinstance(node.func, ast.Name) and node.func.id not in EXPR_FUNCTIONS:
            allowed = ", ".join(EXPR_FUNCTIONS)
            raise ValueError(
                f'not allowed in an expression: call to "{node.func.id}" (functions: {allowed})'
            )
        if not isinstance(node.func, ast.Name):  # a.b(), (lambda: 1)(): name the callee
            kind = None if type(node.func) in _EXPR_KINDS else "call to"
            raise self.refuse(node.func if kind is None else node, kind)
        if node.keywords or any(isinstance(a, ast.Starred) for a in node.args):
            raise self.refuse(node, "keyword or star argument in")
        args = [self.eval(a) for a in node.args]
        try:
            return EXPR_FUNCTIONS[node.func.id](*args)
        except TypeError as exc:
            raise ValueError(f'{node.func.id}(): {exc} in "{self.text(node)}"') from None
        except OverflowError:
            raise ValueError(f'the result of "{self.text(node)}" is too large') from None


def safe_eval(expression: str, names: Mapping[str, Any]) -> Any:
    """Evaluate ``expression`` with ``names`` (see the module docstring).

    Raises ``ValueError`` naming the part that is not allowed or unknown, and
    for an expression longer than ``EXPR_MAX_LENGTH`` characters, nested too
    deeply, or whose whole-number result would be huge.
    """
    source = expression.strip()
    if not source:
        raise ValueError("the expression is empty")
    if len(source) > EXPR_MAX_LENGTH:
        raise ValueError(
            f"the expression is too long ({len(source)} characters, at most {EXPR_MAX_LENGTH})"
        )
    try:
        tree = ast.parse(source, mode="eval")
    except SyntaxError as exc:
        raise ValueError(f"the expression is not valid: {exc.msg}") from None
    except (RecursionError, MemoryError):
        raise ValueError("the expression is nested too deeply") from None
    if _depth(tree) > EXPR_MAX_DEPTH:
        raise ValueError(f"the expression is nested too deeply (at most {EXPR_MAX_DEPTH} levels)")
    try:
        return _Evaluator(source, names).eval(tree.body)
    except RecursionError:
        raise ValueError("the expression is nested too deeply") from None
    except MemoryError:
        raise ValueError("the expression needs too much memory") from None
    except OverflowError:
        raise ValueError("the result is too large") from None


_EXPR_BACKTICK = re.compile(r"`([^`]*)`")


def _table_source(
    expression: str, frame: Any, extra_names: Mapping[str, Any] | None
) -> tuple[str, dict[str, Any], dict[str, str]]:
    """The expression with backticked columns swapped for placeholder names,
    the names it can use, and placeholder → column."""
    geometry = getattr(frame, "_geometry_column_name", None) or "geometry"
    columns = {str(c): frame[c] for c in frame.columns if str(c) != geometry}
    names: dict[str, Any] = {c: v for c, v in columns.items() if c.isidentifier()}
    placeholders: dict[str, str] = {}

    def swap(match: re.Match[str]) -> str:
        column = match.group(1)
        if column == geometry:
            raise ValueError(f'the geometry column "{column}" cannot be used in an expression')
        if column not in columns:
            raise ValueError(f'unknown column "{column}"')
        key = f"_col{len(placeholders)}_"
        while key in expression:
            key = "_" + key
        placeholders[key] = column
        names[key] = columns[column]
        return key

    source = _EXPR_BACKTICK.sub(swap, expression)
    if "`" in source:
        raise ValueError("a backtick is not closed: write `column name`")
    names.update(extra_names or {})
    return source, names, placeholders


def table_eval(expression: str, frame: Any, extra_names: Mapping[str, Any] | None = None) -> Any:
    """``safe_eval`` over the columns of a DataFrame or GeoDataFrame.

    Columns whose names are valid identifiers can be used directly, any column
    in backticks (`` `land cover` > 2 ``). The geometry column is not available.
    ``extra_names`` (e.g. the component's inputs) win over columns of the same
    name. Returns what the expression gives, usually a Series.
    """
    source, names, placeholders = _table_source(expression, frame, extra_names)
    try:
        return safe_eval(source, names)
    except ValueError as exc:
        message = str(exc)
        for key, column in placeholders.items():
            message = message.replace(key, f"`{column}`")
        raise ValueError(message) from None


def table_columns(
    expression: str, frame: Any, extra_names: Mapping[str, Any] | None = None
) -> list[Any]:
    """The labels of the columns of ``frame`` that ``expression`` uses (as
    ``table_eval`` reads it), each once. Call it after ``table_eval`` succeeded."""
    source, _, placeholders = _table_source(expression, frame, extra_names)
    extra = set(extra_names or {})
    geometry = getattr(frame, "_geometry_column_name", None) or "geometry"
    columns = {str(c): c for c in frame.columns if str(c) != geometry}
    used: list[Any] = []
    for node in ast.walk(ast.parse(source.strip(), mode="eval")):
        if not isinstance(node, ast.Name):
            continue
        column = placeholders.get(node.id)
        if column is None and node.id in columns and node.id not in extra:
            column = node.id
        if column is not None and columns[column] not in used:
            used.append(columns[column])
    return used
