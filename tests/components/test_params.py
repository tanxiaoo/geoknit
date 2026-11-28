"""Params tab, Geometry group: Point, Polyline, Polygon (change 04 step 2)."""

from __future__ import annotations

import geopandas as gpd
import pytest

from tests.components.util import ok, run_builtin


def test_point() -> None:
    point = ok("params/point", x=9.19, y=45.46)["point"]
    assert isinstance(point, gpd.GeoDataFrame) and len(point) == 1
    assert point.crs.to_epsg() == 4326
    geom = point.geometry.iloc[0]
    assert geom.geom_type == "Point" and (geom.x, geom.y) == (9.19, 45.46)
    projected = ok("params/point", x=500000, y=5000000, crs="EPSG:32632")["point"]
    assert projected.crs.to_epsg() == 32632


@pytest.mark.parametrize("ref", ["params/point", "params/polyline", "params/polygon"])
def test_bad_crs(ref: str) -> None:
    values = {"x": 0, "y": 0} if ref == "params/point" else {"coords": "0 0, 1 0, 1 1"}
    result = run_builtin(ref, crs="EPSG:nope", **values)
    assert not result.ok and '"EPSG:nope" is not a CRS' in str(result.error)


def test_point_needs_finite_coordinates() -> None:
    result = run_builtin("params/point", x=float("nan"), y=0)
    assert not result.ok and "x and y must be finite numbers" in str(result.error)


def test_polyline_from_coordinates_and_wkt() -> None:
    line = ok("params/polyline", coords="0 0, 10 0, 10 10", crs="EPSG:32632")["line"]
    assert len(line) == 1 and line.crs.to_epsg() == 32632
    geom = line.geometry.iloc[0]
    assert geom.geom_type == "LineString" and list(geom.coords) == [(0, 0), (10, 0), (10, 10)]
    wkt = ok("params/polyline", coords="LINESTRING (0 0, 10 0, 10 10)")["line"]
    assert wkt.geometry.iloc[0].equals(geom)
    result = run_builtin("params/polyline", coords="0 0")
    assert not result.ok and "a line needs at least 2 points" in str(result.error)


def test_polygon_ring_is_closed_automatically() -> None:
    polygon = ok("params/polygon", coords="0 0, 10 0, 10 10, 0 10")["polygon"]
    geom = polygon.geometry.iloc[0]
    assert geom.geom_type == "Polygon" and geom.area == 100
    assert list(geom.exterior.coords)[0] == list(geom.exterior.coords)[-1]
    closed = ok("params/polygon", coords="0 0, 10 0, 10 10, 0 10, 0 0")["polygon"]
    assert closed.geometry.iloc[0].equals(geom)
    wkt = ok("params/polygon", coords="POLYGON ((0 0, 10 0, 10 10, 0 10, 0 0))")["polygon"]
    assert wkt.geometry.iloc[0].equals(geom)


@pytest.mark.parametrize(
    ("coords", "message"),
    [
        ("0 0, 10 10, 10 0, 0 10", "the polygon is not valid: Self-intersection"),
        ("0 0, 1 1", "a polygon needs at least 3 points"),
        ("0 0, 1 x, 2 2", 'point "1 x" must be two numbers'),
        ("LINESTRING (0 0, 1 1)", "expected a Polygon in WKT"),
    ],
)
def test_invalid_polygon_is_an_error(coords: str, message: str) -> None:
    result = run_builtin("params/polygon", coords=coords)
    assert not result.ok and message in str(result.error)


# ── Bounding Box (0.1.x) ──


def test_bounding_box() -> None:
    out = ok("params/bounding_box", xmin=0, ymin=10, xmax=20, ymax=40, crs="EPSG:32632")["box"]
    assert isinstance(out, gpd.GeoDataFrame) and len(out) == 1
    assert out.crs.to_epsg() == 32632
    assert out.geometry.iloc[0].bounds == (0, 10, 20, 40)
    assert out.area.iloc[0] == 600


@pytest.mark.parametrize(
    ("values", "message"),
    [
        ({"xmin": 5, "xmax": 5}, "xmin must be smaller than xmax"),
        ({"ymin": 2, "ymax": 1}, "ymin must be smaller than ymax"),
        ({"xmin": float("nan")}, "xmin must be a finite number"),
        ({"crs": "nope"}, '"nope" is not a CRS'),
    ],
)
def test_bounding_box_errors(values: dict, message: str) -> None:
    corners = {"xmin": 0, "ymin": 0, "xmax": 1, "ymax": 1, **values}
    result = run_builtin("params/bounding_box", **corners)
    assert not result.ok and message in str(result.error)
