"""Parsers for the short text settings of components (change 04, section 1).

>>> parse_positions("0, 3, 5-7, -1", n=10)
[0, 3, 5, 6, 7, 9]
>>> parse_coords("0 0, 10;0, 10 5")
[(0.0, 0.0), (10.0, 0.0), (10.0, 5.0)]
>>> parse_mapping("a=b, c = d")
{'a': 'b', 'c': 'd'}
"""

from __future__ import annotations

import re
from typing import Any

_POS_INT = r"[+-]?\d+"
_POS_ITEM = re.compile(rf"^({_POS_INT})(?:\s*-\s*({_POS_INT}))?$")

GEOMETRY_KINDS = ("point", "line", "polygon")
"""The ``kind`` values ``parse_geometry`` takes."""


def parse_positions(text: str, n: int) -> list[int]:
    """Positions in a sequence of length ``n``, e.g. ``"0, 3, 5-9"``.

    Items are separated by commas. A position counts from 0; a negative one
    counts from the end (``-1`` is the last). ``a-b`` is the inclusive range
    from ``a`` to ``b``; both ends may be negative (``-3--1`` is the last
    three) and are resolved before the range is taken, so the start must not
    come after the end. The result keeps the order given, without repeats.
    Raises ``ValueError`` naming the item that is not a position or is out of
    range.
    """
    out: list[int] = []
    seen: set[int] = set()
    for raw in text.split(","):
        item = raw.strip()
        if not item:
            continue
        match = _POS_ITEM.match(item)
        if match is None:
            raise ValueError(f'"{item}" is not a position or a range like 5-9')
        start = _position(match.group(1), n, item)
        end = start if match.group(2) is None else _position(match.group(2), n, item)
        if start > end:
            raise ValueError(f'"{item}": the range starts after it ends')
        for i in range(start, end + 1):
            if i not in seen:
                seen.add(i)
                out.append(i)
    return out


def _position(token: str, n: int, item: str) -> int:
    value = int(token)
    if not -n <= value < n:
        last = f"0..{n - 1}" if n else "none: it is empty"
        raise ValueError(f'"{item}" is out of range (positions {last}, or negative from the end)')
    return value + n if value < 0 else value


def _is_wkt(text: str) -> bool:
    return bool(text) and text[0].isalpha()


def _load_wkt(text: str) -> Any:
    import shapely.wkt
    from shapely.errors import ShapelyError

    try:
        return shapely.wkt.loads(text)
    except (ShapelyError, ValueError) as exc:
        raise ValueError(f"not valid WKT: {exc}") from None


def parse_coords(text: str) -> list[tuple[float, float]]:
    """Points from ``"x y, x y, …"``: commas between points, a space or ``;``
    inside a point. Text that starts with a letter is WKT: a point, line or
    ring gives its coordinates, a polygon its outer ring without the repeated
    closing point. Raises ``ValueError`` naming the point that is not two numbers.
    """
    text = text.strip()
    if _is_wkt(text):
        geom = _load_wkt(text)
        if geom.geom_type == "Polygon":
            coords = list(geom.exterior.coords)[:-1]
        elif geom.geom_type in ("Point", "LineString", "LinearRing"):
            coords = list(geom.coords)
        else:
            raise ValueError(f"{geom.geom_type} has several parts: use parse_geometry")
        return [(float(c[0]), float(c[1])) for c in coords]
    points: list[tuple[float, float]] = []
    for raw in text.split(","):
        item = raw.strip()
        if not item:
            continue
        parts = [p for p in re.split(r"[\s;]+", item) if p]
        try:
            numbers = [float(p) for p in parts]
        except ValueError:
            numbers = []
        if len(numbers) != 2:
            raise ValueError(f'point "{item}" must be two numbers "x y"')
        points.append((numbers[0], numbers[1]))
    return points


def parse_geometry(text: str, kind: str) -> Any:
    """A shapely geometry from ``parse_coords`` text or WKT.

    ``kind`` is ``"point"`` (one point), ``"line"`` (at least two points) or
    ``"polygon"`` (at least three; the ring is closed for you). WKT must be of
    that kind (its Multi- form is accepted too).
    """
    from shapely.geometry import LineString, Point, Polygon

    if kind not in GEOMETRY_KINDS:
        raise ValueError(f'kind must be one of {", ".join(GEOMETRY_KINDS)}, not "{kind}"')
    text = text.strip()
    if _is_wkt(text):
        geom = _load_wkt(text)
        wanted = {"point": "Point", "line": "LineString", "polygon": "Polygon"}[kind]
        if geom.geom_type not in (wanted, "Multi" + wanted):
            raise ValueError(f"expected a {wanted} in WKT, got a {geom.geom_type}")
        return geom
    points = parse_coords(text)
    if kind == "point":
        if len(points) != 1:
            raise ValueError(f"a point needs one x y pair, got {len(points)}")
        return Point(points[0])
    if kind == "line":
        if len(points) < 2:
            raise ValueError(f"a line needs at least 2 points, got {len(points)}")
        return LineString(points)
    if len(points) > 1 and points[0] == points[-1]:
        points = points[:-1]
    if len(points) < 3:
        raise ValueError(f"a polygon needs at least 3 points, got {len(points)}")
    return Polygon(points)


def parse_mapping(text: str, separator: str = ",") -> dict[str, str]:
    """``"a=b, c=d"`` → ``{"a": "b", "c": "d"}`` (spaces around items are dropped).

    ``separator`` splits the items (Add Row uses ``";"``, so values may hold
    commas). A value is everything after the first ``=``. Raises
    ``ValueError`` naming an item without ``=``, with an empty name, or
    repeating a name.
    """
    out: dict[str, str] = {}
    for raw in text.split(separator):
        item = raw.strip()
        if not item:
            continue
        key, sep, value = item.partition("=")
        key, value = key.strip(), value.strip()
        if not sep or not key:
            raise ValueError(f'"{item}" must look like name=value')
        if key in out:
            raise ValueError(f'"{key}" is given twice')
        out[key] = value
    return out
