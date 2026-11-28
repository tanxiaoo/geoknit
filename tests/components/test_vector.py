"""Vector tab: Read/Write Vector, Reproject, Centroid, Random Points, Buffer, overlays."""

from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pytest
from shapely.geometry import LineString, Polygon, box

from geoknit.helpers import PROJECTED_HINT
from tests.components.util import ok, run_builtin


def test_read_vector(synthetic_data: dict[str, Path]) -> None:
    ref = ok("vector/read_vector", path=str(synthetic_data["reference"]))["vector"]
    assert len(ref) == 150
    assert {"PLOTID", "stratum", "imd_ref"} <= set(ref.columns)
    assert ref.crs.to_epsg() == 32632
    aoi = ok("vector/read_vector", path=str(synthetic_data["aoi"]), layer="aoi")["vector"]
    assert len(aoi) == 1


@pytest.mark.parametrize("name", ["out.gpkg", "out.geojson", "out.shp", "sub/out.parquet"])
def test_write_vector_round_trip(
    synthetic_data: dict[str, Path], tmp_path: Path, name: str
) -> None:
    ref = gpd.read_file(synthetic_data["reference"])
    out = ok("vector/write_vector", tmp_path, vector=ref, path=name)
    assert out["file"] == name
    ok("vector/write_vector", tmp_path, vector=ref.head(5), path=name)  # overwrite, not append
    back = ok("vector/read_vector", tmp_path, path=name)["vector"]
    assert len(back) == 5


def test_write_vector_unknown_extension(synthetic_data: dict[str, Path], tmp_path: Path) -> None:
    ref = gpd.read_file(synthetic_data["reference"])
    result = run_builtin("vector/write_vector", tmp_path, vector=ref, path="out.xyz")
    assert "cannot tell the format" in (result.error or "")


def test_reproject(synthetic_data: dict[str, Path]) -> None:
    ref = gpd.read_file(synthetic_data["reference"])
    out = ok("vector/reproject", vector=ref, crs="EPSG:4326")["reprojected"]
    assert out.crs.to_epsg() == 4326
    assert 8 < out.geometry.x.mean() < 10  # longitude near Milan


# ── Centroid, Random Points in Polygon, Buffer, Clip, Difference, Intersection ──


def log_of(result: Any) -> str:
    return "\n".join(result.log)


def error_of(ref: str, **values: Any) -> str:
    result = run_builtin(ref, **values)
    assert not result.ok
    return result.error or ""


@pytest.fixture(scope="module")
def strips(synthetic_data: dict[str, Path]) -> gpd.GeoDataFrame:
    """The synthetic AOI cut into three vertical strips, with an id and a name each."""
    aoi = gpd.read_file(synthetic_data["aoi"])
    shape = aoi.geometry.iloc[0]
    minx, miny, maxx, maxy = shape.bounds
    edges = np.linspace(minx, maxx, 4)
    parts = [
        shape.intersection(box(a, miny, b, maxy)) for a, b in zip(edges, edges[1:], strict=False)
    ]
    return gpd.GeoDataFrame(
        {"id": [10, 20, 30], "name": ["west", "middle", "east"]}, geometry=parts, crs=aoi.crs
    )


def test_centroid(strips: gpd.GeoDataFrame) -> None:
    c = ok("vector/centroid", vector=strips)["centroids"]
    assert list(c.geom_type) == ["Point"] * 3
    assert list(c["name"]) == ["west", "middle", "east"]
    assert c.crs == strips.crs
    assert c.geometry.geom_equals(strips.geometry.centroid).all()


def test_centroid_inside() -> None:
    # A C shape: its centroid is in the gap, its representative point is not.
    c_shape = Polygon([(0, 0), (10, 0), (10, 2), (2, 2), (2, 8), (10, 8), (10, 10), (0, 10)])
    layer = gpd.GeoDataFrame({"v": [1]}, geometry=[c_shape], crs="EPSG:32632")
    assert not c_shape.contains(ok("vector/centroid", vector=layer)["centroids"].geometry[0])
    inside = ok("vector/centroid", vector=layer, inside=True)["centroids"]
    assert c_shape.contains(inside.geometry[0])
    assert inside["v"].tolist() == [1]


def random_points(strips: gpd.GeoDataFrame, **values: Any) -> gpd.GeoDataFrame:
    values = {"n": 50, "seed": 1, **values}
    return ok("vector/random_points_in_polygon", polygons=strips, **values)["points"]


def test_random_points_per_polygon(strips: gpd.GeoDataFrame) -> None:
    points = random_points(strips)
    assert len(points) == 150
    assert points["id"].tolist() == list(range(1, 151))
    assert points.crs == strips.crs
    assert points["name"].value_counts().to_dict() == {"west": 50, "middle": 50, "east": 50}
    assert points["id_polygon"].value_counts().to_dict() == {10: 50, 20: 50, 30: 50}
    owner = strips.set_index("name").geometry
    for name, point in zip(points["name"], points.geometry, strict=True):
        assert owner[name].contains(point)
    assert points.geometry.geom_equals(random_points(strips).geometry).all()
    assert not points.geometry.geom_equals(random_points(strips, seed=2).geometry).all()


def test_random_points_total(strips: gpd.GeoDataFrame) -> None:
    points = random_points(strips, n=100, per="total")
    assert len(points) == 100
    counts = points["name"].value_counts()
    expected = 100 * strips.area / strips.area.sum()
    for name, share in zip(strips["name"], expected, strict=True):
        assert abs(counts.get(name, 0) - share) < 1


def test_random_points_min_distance(strips: gpd.GeoDataFrame) -> None:
    points = random_points(strips, n=20, min_distance=100)
    assert len(points) == 60
    xy = np.column_stack([points.geometry.x, points.geometry.y])
    gaps = np.sqrt(((xy[:, None] - xy[None]) ** 2).sum(-1)) + np.eye(len(xy)) * 1e9
    assert gaps.min() >= 100
    # Too many for the space: fewer points and a line saying so.
    result = run_builtin(
        "vector/random_points_in_polygon", polygons=strips, n=500, seed=1, min_distance=300
    )
    assert result.ok, result.error
    assert len(result.outputs["points"]) < 1500
    assert "only" in log_of(result)


def test_random_points_refuses(strips: gpd.GeoDataFrame) -> None:
    lines = gpd.GeoDataFrame(geometry=[LineString([(0, 0), (1, 1)])], crs="EPSG:32632")
    assert "polygons" in error_of("vector/random_points_in_polygon", polygons=lines, n=5, seed=1)
    assert "whole number" in error_of(
        "vector/random_points_in_polygon", polygons=strips, n=2.5, seed=1
    )
    geographic = strips.to_crs("EPSG:4326")
    msg = error_of(
        "vector/random_points_in_polygon", polygons=geographic, n=5, seed=1, min_distance=10
    )
    assert PROJECTED_HINT in msg
    assert len(random_points(geographic, n=5)) == 15  # without min_distance degrees are fine


def test_buffer(strips: gpd.GeoDataFrame) -> None:
    pts = ok("vector/centroid", vector=strips)["centroids"]
    out = ok("vector/buffer", vector=pts, distance=50)["buffered"]
    assert list(out["name"]) == ["west", "middle", "east"]
    assert out.area.iloc[0] == pytest.approx(np.pi * 50**2, rel=5e-3)
    one = ok("vector/buffer", vector=strips, distance=10, dissolve=True)["buffered"]
    assert len(one) == 1 and list(one.columns) == ["geometry"]
    line = gpd.GeoDataFrame(geometry=[LineString([(0, 0), (100, 0)])], crs="EPSG:32632")
    flat = ok("vector/buffer", vector=line, distance=10, cap="flat")["buffered"]
    assert flat.area.iloc[0] == pytest.approx(2000)
    square = ok("vector/buffer", vector=line, distance=10, cap="square")["buffered"]
    assert square.area.iloc[0] == pytest.approx(2400)
    assert "cap must be" in error_of("vector/buffer", vector=line, distance=1, cap="pointy")


def test_buffer_geographic_crs(strips: gpd.GeoDataFrame) -> None:
    msg = error_of("vector/buffer", vector=strips.to_crs("EPSG:4326"), distance=100)
    assert "reproject to a projected CRS first (e.g. EPSG:32632)" in msg


def test_clip(synthetic_data: dict[str, Path], strips: gpd.GeoDataFrame) -> None:
    ref = gpd.read_file(synthetic_data["reference"])
    west = strips.iloc[[0]]
    clipped = ok("vector/clip", vector=ref, mask=west)["clipped"]
    assert 0 < len(clipped) < len(ref)
    assert set(clipped.columns) == set(ref.columns)
    expected = ref[ref.intersects(west.geometry.iloc[0])]
    assert sorted(clipped["PLOTID"]) == sorted(expected["PLOTID"])


def test_clip_reprojects_mask(strips: gpd.GeoDataFrame) -> None:
    mask = strips.iloc[[1]].to_crs("EPSG:4326")
    result = run_builtin("vector/clip", vector=strips, mask=mask)
    assert result.ok, result.error
    assert "mask reprojected from EPSG:4326 to EPSG:32632" in log_of(result)
    clipped = result.outputs["clipped"]
    assert clipped.crs == strips.crs
    assert clipped.area.sum() == pytest.approx(strips.area.iloc[1], rel=1e-4)


def test_difference(strips: gpd.GeoDataFrame, synthetic_data: dict[str, Path]) -> None:
    aoi = gpd.read_file(synthetic_data["aoi"])
    out = ok("vector/difference", vector=aoi, other=strips.iloc[[1]])["difference"]
    assert len(out) == 1 and out["name"].tolist() == ["synthetic aoi"]
    assert out.area.iloc[0] == pytest.approx(strips.area.iloc[[0, 2]].sum())


def test_difference_with_itself_is_empty(synthetic_data: dict[str, Path]) -> None:
    aoi = gpd.read_file(synthetic_data["aoi"])
    out = ok("vector/difference", vector=aoi, other=aoi)["difference"]
    assert len(out) == 0
    assert out.crs == aoi.crs
    assert "name" in out.columns


def test_intersection(strips: gpd.GeoDataFrame, synthetic_data: dict[str, Path]) -> None:
    aoi = gpd.read_file(synthetic_data["aoi"])
    minx, miny, maxx, maxy = aoi.geometry.iloc[0].bounds
    north = box(minx, (miny + maxy) / 2, maxx, maxy)
    other = gpd.GeoDataFrame(
        {"id": [7], "zone": ["north"]}, geometry=[north], crs="EPSG:32632"
    ).to_crs("EPSG:4326")
    result = run_builtin("vector/intersection", vector=strips, other=other)
    assert result.ok, result.error
    assert "other reprojected from EPSG:4326 to EPSG:32632" in log_of(result)
    out = result.outputs["intersection"]
    assert len(out) == 3
    assert {"id", "name", "id_other", "zone"} <= set(out.columns)
    assert out["id"].tolist() == [10, 20, 30]
    assert out["id_other"].tolist() == [7, 7, 7]
    assert out.crs == strips.crs
    assert out.area.sum() == pytest.approx(aoi.geometry.iloc[0].intersection(north).area, rel=1e-4)


def test_match_crs_needs_both_crs(strips: gpd.GeoDataFrame) -> None:
    bare = gpd.GeoDataFrame(geometry=list(strips.geometry))
    assert "no CRS" in error_of("vector/difference", vector=strips, other=bare)
