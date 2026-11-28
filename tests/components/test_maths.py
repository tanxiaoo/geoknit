"""Maths tab: Operators, Compare, Logic, Expression (change 04 step 2)."""

from __future__ import annotations

import numpy as np
import pytest

from geoknit.core.component import PRINT_PORT, parse_component, run_component
from geoknit.core.settings_edit import set_ports, set_setting
from tests.components.util import builtin_source, ok, run_builtin

# ── Operators ──


@pytest.mark.parametrize(
    ("ref", "a", "b", "expected"),
    [
        ("maths/add", 2, 3, 5),
        ("maths/subtract", 2, 3, -1),
        ("maths/multiply", 2.5, 4, 10.0),
        ("maths/divide", 7, 2, 3.5),
    ],
)
def test_operators(ref: str, a: float, b: float, expected: float) -> None:
    assert ok(ref, a=a, b=b)["result"] == expected


def test_operators_take_numpy_numbers_and_have_defaults() -> None:
    assert ok("maths/add", a=np.float32(1.5), b=np.int64(2))["result"] == 3.5
    assert ok("maths/add")["result"] == 0
    assert ok("maths/multiply", a=3)["result"] == 3


def test_divide_by_zero_is_an_error_naming_the_inputs() -> None:
    result = run_builtin("maths/divide", a=5, b=0)
    assert not result.ok
    assert result.error is not None
    assert "cannot divide by zero: b is 0 (a = 5)" in result.error


def test_overflow_and_nan_are_errors_not_values() -> None:
    result = run_builtin("maths/multiply", a=1e300, b=1e300)
    assert not result.ok and "a * b is not a finite number" in str(result.error)
    result = run_builtin("maths/add", a=float("nan"), b=1)
    assert not result.ok and "not a finite number" in str(result.error)
    result = run_builtin("maths/subtract", a=float("inf"), b=1)
    assert not result.ok


@pytest.mark.parametrize(
    ("ref", "values"),
    [
        ("maths/power", {"a": 10, "b": 400}),
        ("maths/power", {"a": 10, "b": 10**12}),  # refused before computing
        ("maths/multiply", {"a": 10**200, "b": 10**200}),
        ("maths/add", {"a": 10**400, "b": 1}),
        ("maths/subtract", {"a": 10**400, "b": 1}),
        ("maths/divide", {"a": 10**400, "b": 1}),
        ("maths/modulo", {"a": -1, "b": 10**400}),
        ("maths/expression", {"a": 1, "b": 2, "expression": "10**400"}),
        ("maths/remap", {"x": 10**400}),
        ("maths/round", {"x": 10**400}),
    ],
)
def test_whole_numbers_beyond_floats_are_too_large(ref: str, values: dict[str, object]) -> None:
    result = run_builtin(ref, **values)
    assert not result.ok
    assert "too large" in str(result.error)
    assert "OverflowError" not in str(result.error)


def test_a_boolean_is_not_a_number() -> None:
    result = run_builtin("maths/add", a=True, b=1)
    assert not result.ok and "expected Number, got Boolean" in str(result.error)


# ── Compare ──


@pytest.mark.parametrize(
    ("ref", "a", "b", "or_equal", "expected"),
    [
        ("maths/greater_than", 3, 2, False, True),
        ("maths/greater_than", 2, 2, False, False),
        ("maths/greater_than", 2, 2, True, True),
        ("maths/greater_than", 1, 2, True, False),
        ("maths/less_than", 1, 2, False, True),
        ("maths/less_than", 2, 2, False, False),
        ("maths/less_than", 2, 2, True, True),
        ("maths/less_than", 3, 2, True, False),
    ],
)
def test_greater_and_less(ref: str, a: float, b: float, or_equal: bool, expected: bool) -> None:
    result = ok(ref, a=a, b=b, or_equal=or_equal)["result"]
    assert result is expected


def test_compare_gives_a_real_bool_for_numpy_numbers() -> None:
    assert ok("maths/greater_than", a=np.float64(3), b=np.int32(2))["result"] is True


def test_compare_refuses_nan() -> None:
    result = run_builtin("maths/less_than", a=float("nan"), b=1)
    assert not result.ok and "a is not a number (NaN)" in str(result.error)


def test_equal_with_tolerance() -> None:
    assert ok("maths/equal", a=2, b=2)["result"] is True
    assert ok("maths/equal", a=0.1 + 0.2, b=0.3)["result"] is False
    assert ok("maths/equal", a=0.1 + 0.2, b=0.3, tolerance=1e-9)["result"] is True
    assert ok("maths/equal", a=1, b=1.5, tolerance=0.5)["result"] is True
    assert ok("maths/equal", a=1, b=1.6, tolerance=0.5)["result"] is False
    result = run_builtin("maths/equal", a=1, b=1, tolerance=-1)
    assert not result.ok and "tolerance must be 0 or more" in str(result.error)


# ── Logic ──


@pytest.mark.parametrize("a", [True, False])
@pytest.mark.parametrize("b", [True, False])
def test_and_or(a: bool, b: bool) -> None:
    assert ok("maths/and", a=a, b=b)["result"] is (a and b)
    assert ok("maths/or", a=a, b=b)["result"] is (a or b)


def test_not() -> None:
    assert ok("maths/not", a=True)["result"] is False
    assert ok("maths/not", a=False)["result"] is True
    result = run_builtin("maths/not", a=1)
    assert not result.ok and "expected Boolean" in str(result.error)


# ── Expression ──


def test_expression_default() -> None:
    assert ok("maths/expression", a=1, b=2)["result"] == 4
    assert ok("maths/expression", a=3, b=1, expression="sqrt(a * a) + max(a, b)")["result"] == 6


def test_expression_with_a_boolean_result_is_an_error() -> None:
    result = run_builtin("maths/expression", a=3, b=2, expression="a > b")
    assert not result.ok and "use Greater Than / Equal" in str(result.error)


def test_expression_errors_name_the_inputs() -> None:
    result = run_builtin("maths/expression", a=1, b=0, expression="a / b")
    assert not result.ok and 'division by zero in "a / b" (a = 1, b = 0)' in str(result.error)
    result = run_builtin("maths/expression", a=0, b=0, expression="log(a)")
    assert not result.ok and "is not defined for a = 0, b = 0" in str(result.error)
    result = run_builtin("maths/expression", a=1, b=1, expression="c + 1")
    assert not result.ok and 'unknown name "c"' in str(result.error)
    result = run_builtin("maths/expression", a=1, b=1, expression="'x'")
    assert not result.ok and "gives str, not a number" in str(result.error)
    result = run_builtin("maths/expression", a=1e300, b=1, expression="a * a")
    assert not result.ok and "not a finite number" in str(result.error)


def _with_inputs(ref: str, ports: list[dict[str, str]], **settings: object) -> str:
    """The component's source with its inputs replaced, as the server's port editor does."""
    source = builtin_source(ref)
    outputs = [
        {"name": name, "type": port.type} for name, port in parse_component(source).outputs.items()
    ]
    source = set_ports(source, ports, outputs)
    for name, value in settings.items():
        source = set_setting(source, name, value)
    return source


def test_expression_sees_inputs_the_user_added() -> None:
    source = _with_inputs(
        "maths/expression",
        [
            {"name": "a", "type": "Number"},
            {"name": "b", "type": "Number"},
            {"name": "c", "type": "Number"},
            {"name": "flag", "type": "Boolean"},
        ],
        expression="where(flag, a * c, b)",
    )
    spec = parse_component(source)
    assert list(spec.inputs) == ["a", "b", "c", "flag"]
    values = {"a": 2, "b": 5, "c": 10, "flag": True}
    result = run_component(spec, values, print_port=PRINT_PORT)
    assert result.ok, result.error
    assert result.outputs["result"] == 20
    result = run_component(spec, {**values, "flag": False}, print_port=PRINT_PORT)
    assert result.ok and result.outputs["result"] == 5


# ── a numpy result (where gives a 0-d array) must still be a Number ──


def test_expression_where_gives_a_number() -> None:
    value = ok("maths/expression", a=1, b=2, expression="where(a > b, a, b)")["result"]
    assert value == 2


# ── Power, Modulo, Round, Min / Max, Remap (0.1.x) ──


def test_power_and_modulo() -> None:
    assert ok("maths/power", a=2, b=10)["result"] == 1024
    assert ok("maths/power", a=-8, b=2)["result"] == 64
    assert ok("maths/power", a=9, b=0.5)["result"] == 3
    assert ok("maths/modulo", a=7, b=3)["result"] == 1
    assert ok("maths/modulo", a=-7, b=3)["result"] == 2
    assert ok("maths/modulo", a=7.5, b=2)["result"] == 1.5


@pytest.mark.parametrize(
    ("ref", "a", "b", "message"),
    [
        ("maths/power", 0, -1, "0 to a negative power is a division by zero (a = 0, b = -1)"),
        ("maths/power", -8, 0.5, "a negative number to a fractional power"),
        ("maths/power", 10.0, 400, "a ** b is too large to compute"),
        ("maths/modulo", 5, 0, "division by zero: b is 0 (a = 5)"),
        ("maths/modulo", float("inf"), 2, "a % b is not a finite number"),
    ],
)
def test_power_and_modulo_errors(ref: str, a: float, b: float, message: str) -> None:
    result = run_builtin(ref, a=a, b=b)
    assert not result.ok and message in str(result.error)


def test_round() -> None:
    assert ok("maths/round", x=3.14159, digits=2)["result"] == 3.14
    whole = ok("maths/round", x=2.7)["result"]
    assert whole == 3 and isinstance(whole, int)
    assert ok("maths/round", x=1234, digits=-2)["result"] == 1200
    assert ok("maths/round", x=2.5)["result"] == 2  # halves to even
    result = run_builtin("maths/round", x=1.5, digits=0.5)
    assert not result.ok and "digits must be a whole number" in str(result.error)
    result = run_builtin("maths/round", x=float("nan"))
    assert not result.ok and "x must be a finite number" in str(result.error)


def test_min_max() -> None:
    out = ok("maths/min_max", values=[3, -1.5, 8, 2])
    assert (out["min"], out["max"]) == (-1.5, 8)
    assert ok("maths/min_max", values=[4])["min"] == 4
    for values, message in (([], "the list is empty"), ([1, float("nan")], "NaN")):
        result = run_builtin("maths/min_max", values=values)
        assert not result.ok and message in str(result.error)


def test_remap() -> None:
    assert ok("maths/remap", x=0.5)["result"] == 50
    ranges = {"from_min": 10, "from_max": 20, "to_min": 1, "to_max": 0}
    assert ok("maths/remap", x=12.5, **ranges)["result"] == 0.75
    assert ok("maths/remap", x=30, **ranges)["result"] == -1
    assert ok("maths/remap", x=30, clamp=True, **ranges)["result"] == 0
    assert ok("maths/remap", x=-5, clamp=True, **ranges)["result"] == 1
    result = run_builtin("maths/remap", x=1, from_min=3, from_max=3)
    assert not result.ok and "the range has no width" in str(result.error)
    result = run_builtin("maths/remap", x=float("inf"))
    assert not result.ok and "finite numbers" in str(result.error)
