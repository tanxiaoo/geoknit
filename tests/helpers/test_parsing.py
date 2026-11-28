"""parse_positions, parse_coords, parse_geometry, parse_mapping (change 04, section 1)."""

from __future__ import annotations

import pytest

from geoknit.helpers import parse_coords, parse_geometry, parse_mapping, parse_positions


def test_positions() -> None:
    assert parse_positions("0, 3, 5-7, -1", n=10) == [0, 3, 5, 6, 7, 9]
    assert parse_positions("-3--1", n=10) == [7, 8, 9]
    assert parse_positions("8-9, 9, 0", n=10) == [8, 9, 0]  # order kept, no repeats
    assert parse_positions(" 2 - 4 ,", n=5) == [2, 3, 4]
    assert parse_positions("", n=5) == []


@pytest.mark.parametrize(
    ("text", "item"),
    [("0, 10", '"10"'), ("-11", '"-11"'), ("x", '"x"'), ("7-5", '"7-5"'), ("2-x", '"2-x"')],
)
def test_bad_positions_name_the_item(text: str, item: str) -> None:
    with pytest.raises(ValueError) as info:
        parse_positions(text, n=10)
    assert item in str(info.value)


def test_coords() -> None:
    assert parse_coords("0 0, 10 0, 10 10") == [(0, 0), (10, 0), (10, 10)]
    assert parse_coords("0;0, 1.5 ; -2e1") == [(0, 0), (1.5, -20)]
    assert parse_coords("LINESTRING (0 0, 10 0, 10 10)") == [(0, 0), (10, 0), (10, 10)]
    assert parse_coords("POLYGON ((0 0, 10 0, 10 10, 0 0))") == [(0, 0), (10, 0), (10, 10)]
    with pytest.raises(ValueError, match='"1 2 3"'):
        parse_coords("0 0, 1 2 3")
    with pytest.raises(ValueError, match='"a b"'):
        parse_coords("0 0, a b")


def test_coords_and_wkt_give_equal_geometry() -> None:
    text = "0 0, 10 0, 10 10"
    polygon = parse_geometry(text, "polygon")
    assert polygon.equals(parse_geometry("POLYGON ((0 0, 10 0, 10 10, 0 0))", "polygon"))
    assert polygon.area == 50
    line = parse_geometry(text, "line")
    assert line.equals(parse_geometry("LINESTRING (0 0, 10 0, 10 10)", "line"))
    assert parse_geometry("3 4", "point").equals(parse_geometry("POINT (3 4)", "point"))
    assert parse_geometry("0 0, 1 0, 1 1, 0 0", "polygon").equals(
        parse_geometry("0 0, 1 0, 1 1", "polygon")
    )


def test_geometry_errors() -> None:
    with pytest.raises(ValueError, match="at least 3"):
        parse_geometry("0 0, 1 1", "polygon")
    with pytest.raises(ValueError, match="at least 2"):
        parse_geometry("0 0", "line")
    with pytest.raises(ValueError, match="one x y"):
        parse_geometry("0 0, 1 1", "point")
    with pytest.raises(ValueError, match="expected a Polygon"):
        parse_geometry("POINT (1 2)", "polygon")
    with pytest.raises(ValueError, match="WKT"):
        parse_geometry("POLYGON ((0 0", "polygon")
    with pytest.raises(ValueError, match="kind"):
        parse_geometry("0 0", "circle")


def test_mapping() -> None:
    assert parse_mapping("a=b, c = d ,") == {"a": "b", "c": "d"}
    assert parse_mapping("x=") == {"x": ""}
    assert parse_mapping("") == {}
    with pytest.raises(ValueError, match='"oops"'):
        parse_mapping("a=b, oops")
    with pytest.raises(ValueError, match='"=b"'):
        parse_mapping("=b")
    with pytest.raises(ValueError, match='"a" is given twice'):
        parse_mapping("a=1, a=2")


def test_mapping_with_another_separator() -> None:
    assert parse_mapping("name=b, c; n = 2;", separator=";") == {"name": "b, c", "n": "2"}
    assert parse_mapping("expr=a=b", separator=";") == {"expr": "a=b"}
