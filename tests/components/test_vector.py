"""Vector tab: Read/Write Vector, Reproject, Centroid, Random Points, Buffer, overlays."""

from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
from shapely.geometry import LineString, Point, Polygon, box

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
    # The neighbouring strips touch the mask: no lines along the shared edges,
    # at most a sliver polygon from the reprojection round trip.
    assert 1 <= len(clipped) <= 3
    assert set(clipped.geom_type) <= {"Polygon", "MultiPolygon"}
    assert 20 in clipped["id"].tolist()
    assert (clipped.loc[clipped["id"] != 20].area < 1).all()


def test_clip_keeps_the_kind_of_each_feature() -> None:
    vector = gpd.GeoDataFrame(
        {"k": [1, 2, 3]},
        geometry=[box(0, 0, 1, 1), box(1, 0, 2, 1), box(0.5, 0, 1.5, 1)],
        crs=32632,
    )
    mask = gpd.GeoDataFrame(geometry=[box(-1, -1, 1, 2)], crs=32632)
    clipped = ok("vector/clip", vector=vector, mask=mask)["clipped"]
    assert clipped["k"].tolist() == [1, 3]
    assert clipped.geom_type.tolist() == ["Polygon", "Polygon"]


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


# ── Vertices, Dissolve, Simplify, Convex Hull, Area & Length (0.1.x) ──


def test_vertices() -> None:
    square = box(0, 0, 10, 10)
    holed = Polygon([(20, 0), (30, 0), (30, 10), (20, 10)], [[(22, 2), (24, 2), (24, 4)]])
    line = LineString([(0, 20), (5, 25), (10, 20)])
    layer = gpd.GeoDataFrame(
        {"name": ["square", "holed", "line"]}, geometry=[square, holed, line], crs="EPSG:32632"
    )
    points = ok("vector/vertices", vector=layer)["points"]
    assert points.crs == layer.crs
    assert list(points.geom_type.unique()) == ["Point"]
    assert points["name"].value_counts().to_dict() == {"holed": 7, "square": 4, "line": 3}
    line_points = points[points["name"] == "line"]
    assert line_points["vertex"].tolist() == [0, 1, 2]
    assert [(p.x, p.y) for p in line_points.geometry] == [(0, 20), (5, 25), (10, 20)]
    clash = layer.assign(vertex=1)
    assert 'column "vertex" already exists' in error_of("vector/vertices", vector=clash)


def test_dissolve(strips: gpd.GeoDataFrame, synthetic_data: dict[str, Path]) -> None:
    aoi = gpd.read_file(synthetic_data["aoi"])
    one = ok("vector/dissolve", vector=strips)["dissolved"]
    assert len(one) == 1 and list(one.columns) == ["geometry"]
    assert one.area.iloc[0] == pytest.approx(aoi.area.iloc[0], rel=1e-6)
    sides = strips.assign(side=["edge", "centre", "edge"])
    by_side = ok("vector/dissolve", vector=sides, by="side")["dissolved"]
    assert list(by_side.columns) == ["side", "geometry"]
    assert by_side["side"].tolist() == ["centre", "edge"]
    assert by_side.area.iloc[1] == pytest.approx(strips.area.iloc[[0, 2]].sum())
    assert by_side.crs == strips.crs
    assert 'no column "zone"' in error_of("vector/dissolve", vector=strips, by="zone")


def test_simplify() -> None:
    wiggly = LineString([(x, 0.1 * (-1) ** x) for x in range(101)])
    layer = gpd.GeoDataFrame({"v": [1]}, geometry=[wiggly], crs="EPSG:32632")
    result = run_builtin("vector/simplify", vector=layer, tolerance=1)
    assert result.ok, result.error
    out = result.outputs["simplified"]
    assert len(out.geometry.iloc[0].coords) == 2 and out["v"].tolist() == [1]
    assert "101 vertices simplified to 2" in log_of(result)
    kept = ok("vector/simplify", vector=layer, tolerance=0.01)["simplified"]
    assert len(kept.geometry.iloc[0].coords) == 101
    assert "0 or more" in error_of("vector/simplify", vector=layer, tolerance=-1)
    geographic = layer.set_crs("EPSG:4326", allow_override=True)
    assert PROJECTED_HINT in error_of("vector/simplify", vector=geographic, tolerance=1)


def test_convex_hull() -> None:
    c_shape = Polygon([(0, 0), (10, 0), (10, 2), (2, 2), (2, 8), (10, 8), (10, 10), (0, 10)])
    layer = gpd.GeoDataFrame({"v": [1, 2]}, geometry=[c_shape, box(20, 0, 21, 1)], crs="EPSG:32632")
    hulls = ok("vector/convex_hull", vector=layer)["hulls"]
    assert hulls["v"].tolist() == [1, 2]
    assert hulls.area.tolist() == pytest.approx([100, 1])
    one = ok("vector/convex_hull", vector=layer, per_feature=False)["hulls"]
    assert len(one) == 1 and list(one.columns) == ["geometry"]
    assert one.area.iloc[0] == pytest.approx(layer.geometry.union_all().convex_hull.area)
    assert one.area.iloc[0] > hulls.area.sum()
    assert one.crs == layer.crs


def test_area_length(strips: gpd.GeoDataFrame) -> None:
    layer = gpd.GeoDataFrame(
        {"kind": ["square", "line", "point"]},
        geometry=[box(0, 0, 10, 20), LineString([(0, 0), (3, 4)]), Point(1, 1)],
        crs="EPSG:32632",
    )
    out = ok("vector/area_length", vector=layer)["measured"]
    assert out["area"].tolist() == [200, 0, 0]
    assert out["length"].tolist() == [60, 5, 0]
    assert out.crs == layer.crs and out.geometry.geom_equals(layer.geometry).all()
    msg = error_of("vector/area_length", vector=strips.to_crs("EPSG:4326"))
    assert PROJECTED_HINT in msg
    assert 'column "area" already exists' in error_of("vector/area_length", vector=out)


# ── Union, Spatial Join (0.1.x) ──


def test_union() -> None:
    left = gpd.GeoDataFrame({"id": [1], "a": ["L"]}, geometry=[box(0, 0, 2, 2)], crs="EPSG:32632")
    right = gpd.GeoDataFrame({"id": [2], "b": ["R"]}, geometry=[box(1, 0, 3, 2)], crs="EPSG:32632")
    result = run_builtin("vector/union", vector=left, other=right.to_crs("EPSG:4326"))
    assert result.ok, result.error
    assert "other reprojected from EPSG:4326 to EPSG:32632" in log_of(result)
    out = result.outputs["union"]
    assert len(out) == 3 and out.crs == left.crs
    assert {"id", "a", "id_other", "b"} <= set(out.columns)
    both = out[out["a"].notna() & out["b"].notna()]
    assert both.area.sum() == pytest.approx(2, rel=1e-4)
    assert out.area.sum() == pytest.approx(6, rel=1e-4)


@pytest.mark.parametrize("ref", ["vector/union", "vector/intersection"])
def test_overlay_keeps_geometry_name_and_attrs(ref: str) -> None:
    left = gpd.GeoDataFrame({"a": [1]}, geometry=[box(0, 0, 2, 2)], crs="EPSG:32632")
    left = left.rename_geometry("geom")
    left.attrs["source"] = "left.gpkg"
    right = gpd.GeoDataFrame({"b": [2]}, geometry=[box(1, 0, 3, 2)], crs="EPSG:32632")
    out = ok(ref, vector=left, other=right)[ref.split("/")[1]]
    assert out.geometry.name == "geom" and "geometry" not in out.columns
    assert out.attrs.get("source") == "left.gpkg"


def test_spatial_join(strips: gpd.GeoDataFrame) -> None:
    centres = ok("vector/centroid", vector=strips)["centroids"][["geometry"]]
    centres["pt"] = ["p1", "p2", "p3"]
    outside = gpd.GeoDataFrame({"pt": ["far"]}, geometry=[Point(0, 0)], crs=strips.crs)
    points = gpd.GeoDataFrame(pd.concat([centres, outside], ignore_index=True), crs=strips.crs)
    result = run_builtin("vector/spatial_join", vector=points, other=strips, predicate="within")
    assert result.ok, result.error
    joined = result.outputs["joined"]
    assert isinstance(joined, gpd.GeoDataFrame) and joined.crs == strips.crs
    assert joined["pt"].tolist() == ["p1", "p2", "p3", "far"]
    assert joined["name"].tolist()[:3] == ["west", "middle", "east"]
    assert pd.isna(joined["name"].iloc[3])
    assert "index_right" not in joined.columns
    assert joined.geometry.geom_equals(points.geometry).all()
    assert "3 matches for 4 features" in log_of(result)
    # contains: each strip contains its centre point
    contains = ok("vector/spatial_join", vector=strips, other=points, predicate="contains")
    assert contains["joined"]["pt"].tolist() == ["p1", "p2", "p3"]
    # nearest: the far point gets the west strip, with a distance
    nearest = ok("vector/spatial_join", vector=points, other=strips, predicate="nearest")
    near = nearest["joined"]
    assert near["name"].iloc[3] == "west" and near["distance"].iloc[3] > 0
    assert near["distance"].iloc[:3].tolist() == [0, 0, 0]
    assert "predicate must be one of" in error_of(
        "vector/spatial_join", vector=points, other=strips, predicate="touches"
    )
    geographic = points.to_crs("EPSG:4326")
    assert PROJECTED_HINT in error_of(
        "vector/spatial_join", vector=geographic, other=strips, predicate="nearest"
    )


def test_spatial_join_repeats_and_suffixes(strips: gpd.GeoDataFrame) -> None:
    minx, miny, maxx, maxy = strips.total_bounds
    line = gpd.GeoDataFrame(
        {"id": [1]},
        geometry=[LineString([(minx - 1, miny + 1), (maxx + 1, miny + 1)])],
        crs=strips.crs,
    )
    joined = ok("vector/spatial_join", vector=line, other=strips)["joined"]
    assert len(joined) == 3
    assert joined["id"].tolist() == [1, 1, 1]
    assert sorted(joined["id_other"]) == [10, 20, 30]
