"""Table tab: Read/Write Table, Add/Delete/Select/Sort Rows, Select/Add Column, Join, Attributes."""

from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
import rioxarray
import shapely
from shapely.geometry import Point

from geoknit.helpers import RASTER_CHUNKS
from tests.components.util import ok, run_builtin

IMD_BREAKS = "0 | 0-20 | 20-40 | 40-60 | 60-80 | 80-100 | 100"


@pytest.fixture(scope="module")
def sample_points(synthetic_data: dict[str, Path]) -> gpd.GeoDataFrame:
    """The sample points of examples/synthetic/imd.geoknit (n=20, seed=42)."""
    imd = rioxarray.open_rasterio(synthetic_data["imd"], chunks=dict(RASTER_CHUNKS), masked=True)
    classes = ok("raster/reclassify", raster=imd, breaks=IMD_BREAKS)["classes"]
    points = ok(
        "sampling/stratified_sample",
        classes=classes,
        value=imd,
        aoi=gpd.read_file(synthetic_data["aoi"]),
        n=20,
        seed=42,
        class_field="cls",
        value_field="IMD",
    )["points"]
    points.insert(0, "id", np.arange(len(points)))
    return points


def error_of(ref: str, cwd: Path | None = None, **values: Any) -> str:
    result = run_builtin(ref, cwd, **values)
    assert not result.ok
    return result.error or ""


# ── Every tool keeps the kind of its input ───────────────────────────────────

OTHER = pd.DataFrame({"cls": [1, 2, 3], "label": ["low", "mid", "high"]})

TOOLS: dict[str, dict[str, Any]] = {
    "table/add_row": {"values": "id=999; cls=2; IMD=33.5"},
    "table/delete_rows": {"rows": "0, 2-4, -1"},
    "table/select_rows": {"where": "cls == 3"},
    "table/sort_rows": {"by": "-IMD, id"},
    "table/select_columns": {"columns": "id, IMD"},
    "table/add_column": {"name": "double", "expression": "IMD * 2"},
    "table/join": {"other": OTHER, "on": "cls"},
}
OUTPUT = {
    "table/add_row": "added",
    "table/delete_rows": "remaining",
    "table/select_rows": "selected",
    "table/sort_rows": "sorted",
    "table/select_columns": "selected",
    "table/add_column": "added",
    "table/join": "joined",
}


@pytest.mark.parametrize("ref", list(TOOLS))
@pytest.mark.parametrize("kind", ["table", "vector"])
def test_tools_keep_table_or_vector(ref: str, kind: str, sample_points: gpd.GeoDataFrame) -> None:
    vector = sample_points
    data = vector if kind == "vector" else pd.DataFrame(vector.drop(columns="geometry"))
    data = data.copy()
    data.attrs["feature_columns"] = ["IMD"]
    values = dict(TOOLS[ref])
    if ref == "table/add_row" and kind == "vector":
        values["geometry"] = gpd.GeoDataFrame(geometry=[Point(510_105, 4_990_105)], crs=vector.crs)
    out = ok(ref, data=data, **values)[OUTPUT[ref]]
    assert out.attrs.get("feature_columns") == ["IMD"]
    assert len(out) > 0
    if kind == "table":
        assert type(out) is pd.DataFrame
        assert "geometry" not in out.columns
        return
    assert isinstance(out, gpd.GeoDataFrame)
    assert out.crs == vector.crs
    assert out.geometry.name == "geometry"
    # Every row that came from the input still has its own geometry.
    before = vector.set_index("id").geometry
    after = out.set_index("id").geometry
    kept = after.index.intersection(before.index)
    assert len(kept) > 0
    assert after.loc[kept].geom_equals(before.loc[kept]).all()


# ── Files ────────────────────────────────────────────────────────────────────


def test_read_table_sniffs_the_separator(tmp_path: Path) -> None:
    (tmp_path / "semi.csv").write_text("id;IMD\n1;10.5\n2;20\n", encoding="utf-8")
    (tmp_path / "t.tsv").write_text("id\tname\n1\ta b\n", encoding="utf-8")
    semi = ok("table/read_table", tmp_path, path="semi.csv")["table"]
    assert list(semi.columns) == ["id", "IMD"]
    assert semi["IMD"].tolist() == [10.5, 20.0]
    tsv = ok("table/read_table", tmp_path, path="t.tsv")["table"]
    assert tsv.loc[0, "name"] == "a b"


def test_read_table_parquet_and_unknown_extension(tmp_path: Path) -> None:
    pd.DataFrame({"a": [1, 2]}).to_parquet(tmp_path / "t.parquet")
    assert ok("table/read_table", tmp_path, path="t.parquet")["table"]["a"].tolist() == [1, 2]
    (tmp_path / "t.xlsx").write_bytes(b"")
    message = error_of("table/read_table", tmp_path, path="t.xlsx")
    assert ".csv" in message and ".tsv" in message and ".parquet" in message


def test_write_table_round_trip(tmp_path: Path) -> None:
    table = pd.DataFrame({"id": [1, 2], "name": ["a", "b"]})
    for name in ("out/t.csv", "out/t.tsv", "out/t.parquet"):
        out = ok("table/write_table", tmp_path, table=table, path=name)
        assert out["file"] == name
        back = ok("table/read_table", tmp_path, path=name)["table"]
        pd.testing.assert_frame_equal(back, table)


def test_write_table_vector_to_csv_writes_wkt_geometry(
    sample_points: gpd.GeoDataFrame, tmp_path: Path
) -> None:
    ok("table/write_table", tmp_path, table=sample_points, path="points.csv")
    written = pd.read_csv(tmp_path / "points.csv")
    assert list(written.columns) == [
        *[c for c in sample_points.columns if c != "geometry"],
        "geometry",
    ]
    geoms = shapely.from_wkt(written["geometry"].to_numpy())
    assert shapely.equals(geoms, sample_points.geometry.to_numpy()).all()


def test_write_table_vector_to_geoparquet(sample_points: gpd.GeoDataFrame, tmp_path: Path) -> None:
    ok("table/write_table", tmp_path, table=sample_points, path="points.parquet")
    back = gpd.read_parquet(tmp_path / "points.parquet")
    assert back.crs == sample_points.crs
    assert back.geometry.geom_equals(sample_points.geometry).all()


def test_write_table_unknown_extension(tmp_path: Path) -> None:
    message = error_of("table/write_table", tmp_path, table=pd.DataFrame({"a": [1]}), path="t.xlsx")
    assert ".csv" in message and ".parquet" in message


# ── Rows ─────────────────────────────────────────────────────────────────────


def test_add_row_converts_to_column_types() -> None:
    table = pd.DataFrame({"id": [1], "area": [2.5], "name": ["a"], "ok": [True]})
    added = ok("table/add_row", data=table, values="id=2; area=3; name=b, c; ok=false")["added"]
    assert added.dtypes.to_dict() == table.dtypes.to_dict()
    assert added.iloc[1].tolist() == [2, 3.0, "b, c", False]
    missing = ok("table/add_row", data=table, values="name=z")["added"]
    assert np.isnan(missing.loc[1, "area"])


def test_add_row_errors() -> None:
    table = pd.DataFrame({"id": [1]})
    assert 'no column "nope"' in error_of("table/add_row", data=table, values="nope=1")
    assert "does not fit" in error_of("table/add_row", data=table, values="id=1.5")
    vector = gpd.GeoDataFrame({"id": [1]}, geometry=[Point(0, 0)], crs="EPSG:32632")
    assert "needs a geometry" in error_of("table/add_row", data=vector, values="id=2")


def test_add_row_reprojects_the_geometry() -> None:
    vector = gpd.GeoDataFrame({"id": [1]}, geometry=[Point(500_000, 0)], crs="EPSG:32632")
    point = gpd.GeoDataFrame(geometry=[Point(9, 0)], crs="EPSG:4326")
    result = run_builtin("table/add_row", data=vector, values="id=2", geometry=point)
    assert result.ok, result.error
    added = result.outputs["added"]
    assert added.crs == vector.crs
    assert added.geometry.iloc[1].distance(Point(500_000, 0)) < 1e-3
    assert any("reprojected" in line for line in result.log)


def test_delete_rows() -> None:
    table = pd.DataFrame({"a": range(10)})
    remaining = ok("table/delete_rows", data=table, rows="0, 3, 5-7, -1")["remaining"]
    assert remaining["a"].tolist() == [1, 2, 4, 8]
    assert "out of range" in error_of("table/delete_rows", data=table, rows="10")


@pytest.mark.parametrize("where", ["cls == 3 and IMD > 50", "cls == 3 and IMD > 30"])
def test_select_rows_matches_pandas_query(where: str, sample_points: gpd.GeoDataFrame) -> None:
    result = run_builtin("table/select_rows", data=sample_points, where=where)
    assert result.ok, result.error
    selected = result.outputs["selected"]
    expected = sample_points.query(where)
    assert selected["id"].tolist() == expected["id"].tolist()
    assert isinstance(selected, gpd.GeoDataFrame) and selected.crs == sample_points.crs
    assert f"kept {len(expected)} of {len(sample_points)} rows" in result.log
    if where.endswith("30"):
        # Class 3 is 20 < IMD <= 40, so IMD > 50 keeps nothing; IMD > 30 keeps some.
        assert 0 < len(selected) < 20


def test_select_rows_invert_and_errors(sample_points: gpd.GeoDataFrame) -> None:
    kept = ok("table/select_rows", data=sample_points, where="cls == 3")["selected"]
    rest = ok("table/select_rows", data=sample_points, where="cls == 3", invert=True)["selected"]
    assert len(kept) + len(rest) == len(sample_points)
    assert (rest["cls"] != 3).all()
    assert "true or false" in error_of("table/select_rows", data=sample_points, where="IMD * 2")
    assert 'unknown name "nope"' in error_of("table/select_rows", data=sample_points, where="nope")


def test_sort_rows() -> None:
    table = pd.DataFrame(
        {"g": [1, 2, 1, 2], "v": [3.0, 1.0, 2.0, np.nan], "land cover": list("abcd")}
    )
    out = ok("table/sort_rows", data=table, by="g, -v")["sorted"]
    assert out["land cover"].tolist() == ["a", "c", "b", "d"]
    out = ok("table/sort_rows", data=table, by="land cover")["sorted"]
    assert out["land cover"].tolist() == list("abcd")
    assert 'no column "x"' in error_of("table/sort_rows", data=table, by="-x")


# ── Columns ──────────────────────────────────────────────────────────────────


def test_select_columns_keeps_geometry(sample_points: gpd.GeoDataFrame) -> None:
    out = ok("table/select_columns", data=sample_points, columns="IMD, id")["selected"]
    assert list(out.columns) == ["IMD", "id", "geometry"]
    table = pd.DataFrame({"a": [1], "b": [2]})
    assert list(ok("table/select_columns", data=table, columns="b")["selected"].columns) == ["b"]
    assert 'no column "c"' in error_of("table/select_columns", data=table, columns="a, c")


def test_add_column() -> None:
    table = pd.DataFrame({"pop": [10, 20], "land area": [2.0, 4.0]})
    added = ok("table/add_column", data=table, name="density", expression="pop / `land area`")
    assert added["added"]["density"].tolist() == [5.0, 5.0]
    flag = ok("table/add_column", data=table, name="big", expression="where(pop > 15, 1, 0)")
    assert flag["added"]["big"].tolist() == [0, 1]
    assert "replace=True" in error_of("table/add_column", data=table, name="pop", expression="1")
    replaced = ok("table/add_column", data=table, name="pop", expression="pop * 2", replace=True)
    assert replaced["added"]["pop"].tolist() == [20, 40]
    assert "geometry" in error_of(
        "table/add_column",
        data=gpd.GeoDataFrame({"a": [1]}, geometry=[Point(0, 0)]),
        name="geometry",
        expression="a",
    )


# ── Combine, Convert ─────────────────────────────────────────────────────────


def test_join() -> None:
    data = pd.DataFrame({"id": [1, 2, 3], "name": ["a", "b", "c"]})
    other = pd.DataFrame({"key": [1, 3], "name": ["x", "z"], "v": [10, 30]})
    left = ok("table/join", data=data, other=other, on="id=key")["joined"]
    assert list(left.columns) == ["id", "name", "key", "name_other", "v"]
    assert left["v"].tolist()[0::2] == [10, 30] and np.isnan(left["v"].iloc[1])
    inner = ok("table/join", data=data, other=other, on="id=key", how="inner")["joined"]
    assert inner["id"].tolist() == [1, 3]
    assert 'other has no column "id"' in error_of("table/join", data=data, other=other, on="id")


def test_attributes(sample_points: gpd.GeoDataFrame) -> None:
    table = ok("table/attributes", vector=sample_points)["table"]
    assert type(table) is pd.DataFrame
    assert "geometry" not in table.columns
    xy = ok("table/attributes", vector=sample_points, add_xy=True)["table"]
    assert np.allclose(xy["x"], sample_points.geometry.x)
    assert np.allclose(xy["y"], sample_points.geometry.y)
    clash = sample_points.assign(x=1)
    assert 'column "x" already exists' in error_of("table/attributes", vector=clash, add_xy=True)
