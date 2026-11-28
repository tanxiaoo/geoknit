"""safe_eval and table_eval (change 04, section 1)."""

from __future__ import annotations

import math
import time

import dask.array as da
import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
import xarray as xr
from shapely.geometry import Point

from geoknit.helpers import safe_eval, table_columns, table_eval


def test_numbers() -> None:
    assert safe_eval("a * 2 + b", {"a": 1, "b": 2}) == 4
    assert safe_eval("(a + 1) ** 2 // 3 % 2 - -1", {"a": 2}) == 2
    assert safe_eval("pi", {}) == math.pi and safe_eval("e", {}) == math.e
    assert safe_eval("1 < a <= 3 != 4", {"a": 2}) is True
    assert safe_eval("1 < a < 2", {"a": 5}) is False
    assert safe_eval("a > 1 and not b", {"a": 2, "b": False}) is True
    assert safe_eval("a or 7", {"a": 0}) == 7
    assert safe_eval("6 & 3 | 8", {}) == 10
    assert safe_eval("~a", {"a": 0}) == -1
    assert safe_eval('s == "x"', {"s": "x"}) is True
    assert safe_eval("None", {}) is None


def test_short_circuit_on_scalars() -> None:
    assert safe_eval("b != 0 and a / b > 1", {"a": 1, "b": 0}) is False


def test_functions_on_numbers() -> None:
    assert safe_eval("sqrt(16) + abs(-1) + floor(2.7) + ceil(0.2)", {}) == 8
    assert safe_eval("round(2.345, 2)", {}) == 2.35
    assert safe_eval("min(3, 1, 2) + max(1, 5)", {}) == 6
    assert safe_eval("clip(15, 0, 10)", {}) == 10
    assert safe_eval("log10(100) + log(e) + log(8, 2)", {}) == pytest.approx(6)
    assert safe_eval("exp(0) + sin(0) + cos(0) + tan(0)", {}) == 2
    assert safe_eval("isnan(x)", {"x": float("nan")}) is True
    assert safe_eval("where(a > 0, 1, 2)", {"a": 3}) == 1


def test_subscripts() -> None:
    assert safe_eval("a[1] + a[-1]", {"a": [1, 2, 3]}) == 5
    assert safe_eval('d["B8"] * 2', {"d": {"B8": 4}}) == 8


@pytest.mark.parametrize(
    ("expression", "part"),
    [
        ('__import__("os")', '"__import__"'),
        ("a.real", 'attribute access "a.real"'),
        ("a.__class__.__bases__", "attribute access"),
        ("lambda: 1", 'lambda "lambda: 1"'),
        ("(lambda: 1)()", 'lambda "lambda: 1"'),
        ("z + 1", 'unknown name "z"'),
        ("[x for x in a]", "comprehension"),
        ('open("f")', '"open"'),
        ("abs(x=1)", "keyword"),
        ("a[1:2]", "subscript"),
        ("a[b]", "subscript"),
        ("a if a else 1", "if-else"),
        ("(a := 1)", "assignment"),
        ("a in a", "comparison"),
        ("a @ a", "operator"),
        ("(1, 2)", "tuple"),
        ("max", '"max" is a function'),
    ],
)
def test_refusals_name_the_part(expression: str, part: str) -> None:
    with pytest.raises(ValueError) as info:
        safe_eval(expression, {"a": 1, "b": 0})
    assert part in str(info.value)


def test_syntax_and_empty() -> None:
    with pytest.raises(ValueError, match="not valid"):
        safe_eval("a +", {"a": 1})
    with pytest.raises(ValueError, match="empty"):
        safe_eval("  ", {})
    with pytest.raises(ValueError, match="too large"):
        safe_eval("9 ** 9 ** 9", {})


@pytest.mark.parametrize(
    ("expression", "part"),
    [
        ("(10**10000)**10000 > 1", "too large"),
        ("9**9999 * 9**9999", "too large"),
        ("a**a**a**a", "too large"),
        ("1.5**100000", "too large"),
        ("(10**400)**-2", "too large"),
        ("exp(1000)", "too large"),
        ('"a" * 10**9', '"*" with text'),
        ('10**9 * "a"', '"*" with text'),
        ('"%9999999d" % 1', '"%" with text'),
        ('"a" ** 2', '"**" with text'),
        ("1" + " + 1" * 1000, "too long"),
        ("-" * 1990 + "1", "nested too deeply"),
        ("+".join(["1"] * 900), "nested too deeply"),
        ("(" * 300 + "1" + ")" * 300, "not valid"),
        ('a["x"]', 'cannot take "a["x"]"'),
    ],
)
def test_refuses_huge_or_deep_expressions_quickly(expression: str, part: str) -> None:
    start = time.perf_counter()
    with pytest.raises(ValueError) as info:
        safe_eval(expression, {"a": 9})
    assert part in str(info.value)
    assert time.perf_counter() - start < 1


def test_big_but_harmless_numbers() -> None:
    assert safe_eval("2**-100000", {}) == 0.0
    assert safe_eval("(-2)**11", {}) == -2048
    assert safe_eval("10**4000 * 10 > 1", {}) is True
    assert safe_eval('"a" + "b" == "ab"', {}) is True


def _lazy_raster() -> xr.DataArray:
    data = da.from_array(np.arange(16, dtype="float32").reshape(4, 4), chunks=2)
    return xr.DataArray(data, dims=("y", "x"))


@pytest.mark.parametrize(
    "expression",
    [
        "sqrt(a) * 2 + b",
        "where(a > 5, a, 0)",
        "a > 2 and not a > 10",
        "(a > 2) & (b < 3) | ~(a == 4)",
        "clip(a, 1, 4)",
        "max(a, 3)",
        "round(a / 3, 1)",
        "isnan(log(a))",
        "1 < a < 9",
    ],
)
def test_dask_rasters_stay_lazy(expression: str) -> None:
    a = _lazy_raster()
    out = safe_eval(expression, {"a": a, "b": a * 0 + 1})
    assert isinstance(out, xr.DataArray)
    assert isinstance(out.data, da.Array), expression


def test_element_wise_on_arrays() -> None:
    a = _lazy_raster()
    out = safe_eval("a > 2 and a < 6", {"a": a}).compute()
    assert out.values.ravel().tolist() == [v > 2 and v < 6 for v in range(16)]
    w = safe_eval("where(a > 7, 1, 0)", {"a": a}).compute()
    assert int(w.sum()) == 8
    arr = np.array([1, 5, 9])
    assert safe_eval("where(x > 4, x, 0)", {"x": arr}).tolist() == [0, 5, 9]
    assert safe_eval("not x > 4", {"x": arr}).tolist() == [True, False, False]
    assert safe_eval("min(x)", {"x": arr}) == 1


def test_series() -> None:
    s = pd.Series([1, 5, 9], index=[10, 20, 30])
    out = safe_eval("where(s > 4 or s == 1, s, 0)", {"s": s})
    assert isinstance(out, pd.Series) and out.index.tolist() == [10, 20, 30]
    assert out.tolist() == [1, 5, 9]
    assert safe_eval("s * 2 > 9", {"s": s}).tolist() == [False, True, True]


def test_table_columns_and_backticks() -> None:
    df = pd.DataFrame({"cls": [1, 3, 3, 2], "IMD": [10, 60, 40, 80], "land cover": [1, 2, 2, 5]})
    out = table_eval("cls == 3 and IMD > 50", df)
    assert out.tolist() == df.eval("cls == 3 and IMD > 50").tolist()
    assert table_eval("`land cover` * 2 + t", df, {"t": 1}).tolist() == [3, 5, 5, 11]
    with pytest.raises(ValueError, match='unknown column "nope"'):
        table_eval("`nope` > 1", df)
    with pytest.raises(ValueError, match="`land cover`"):
        table_eval("`land cover`.sum()", df)
    with pytest.raises(ValueError, match="backtick"):
        table_eval("`land cover > 1", df)


def test_table_geometry_is_not_a_name() -> None:
    gdf = gpd.GeoDataFrame({"v": [1, 2]}, geometry=[Point(0, 0), Point(1, 1)], crs="EPSG:3857")
    assert table_eval("v + 1", gdf).tolist() == [2, 3]
    with pytest.raises(ValueError, match='unknown name "geometry"'):
        table_eval("geometry", gdf)
    with pytest.raises(ValueError, match="geometry column"):
        table_eval("`geometry`", gdf)


def test_table_columns_lists_the_columns_used() -> None:
    frame = pd.DataFrame({"IMD": [1.0], "land cover": [2], "a": [3], 4: [5]})
    used = table_columns("IMD > a and `land cover` == 2 or `4` > b", frame, {"b": 1})
    assert sorted(map(str, used)) == ["4", "IMD", "a", "land cover"]
    assert 4 in used  # the column's own label
    assert table_columns("a > 1", frame, {"a": 0}) == []  # an input wins over the column
