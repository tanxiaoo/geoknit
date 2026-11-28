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
