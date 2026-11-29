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
    "table/sample_rows": {"n": 5, "seed": 1},
    "table/rename_columns": {"mapping": "cls=class"},
    "table/delete_columns": {"columns": "cls"},
}
OUTPUT = {
    "table/add_row": "added",
    "table/delete_rows": "remaining",
    "table/select_rows": "selected",
    "table/sort_rows": "sorted",
    "table/select_columns": "selected",
    "table/add_column": "added",
    "table/join": "joined",
    "table/sample_rows": "sampled",
    "table/rename_columns": "renamed",
    "table/delete_columns": "remaining",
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


@pytest.mark.parametrize(
    ("where", "invert", "kept"),
    [
        ("IMD > 50", False, [3]),
        ("not IMD > 50", False, [1]),
        ("IMD > 50", True, [1]),
        ("not `IMD` > 50 or id == 2", False, [1]),  # row 2 has no IMD
        ("id >= 1", False, [1, 2, 3]),
        ("isnan(IMD)", False, [2]),
    ],
)
def test_select_rows_missing_values_never_match(where: str, invert: bool, kept: list[int]) -> None:
    data = pd.DataFrame({"id": [1, 2, 3], "IMD": [10.0, np.nan, 80.0]})
    selected = ok("table/select_rows", data=data, where=where, invert=invert)["selected"]
    assert selected["id"].tolist() == kept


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


# ── Sample Rows, Rename / Delete Columns (0.1.x) ─────────────────────────────


def test_sample_rows() -> None:
    table = pd.DataFrame({"a": range(100)})
    sampled = ok("table/sample_rows", data=table, n=10, seed=3)["sampled"]
    assert len(sampled) == 10 and sampled["a"].is_unique
    assert sampled["a"].is_monotonic_increasing  # rows keep their order
    again = ok("table/sample_rows", data=table, n=10, seed=3)["sampled"]
    assert sampled["a"].tolist() == again["a"].tolist()
    other = ok("table/sample_rows", data=table, n=10, seed=4)["sampled"]
    assert sampled["a"].tolist() != other["a"].tolist()
    fraction = ok("table/sample_rows", data=table, n=10, seed=3, fraction=0.25)["sampled"]
    assert len(fraction) == 25
    assert "cannot pick 200 rows from 100" in error_of("table/sample_rows", data=table, n=200)
    assert "fraction must be" in error_of("table/sample_rows", data=table, fraction=1.5)
    assert "whole number" in error_of("table/sample_rows", data=table, n=2.5)


def test_rename_columns(sample_points: gpd.GeoDataFrame) -> None:
    out = ok("table/rename_columns", data=sample_points, mapping="cls=class, IMD = imd")["renamed"]
    assert {"class", "imd", "geometry"} <= set(out.columns)
    assert not {"cls", "IMD"} & set(out.columns)
    assert out.geometry.name == "geometry"
    table = pd.DataFrame({"a": [1], "b": [2]})
    assert 'no column "c"' in error_of("table/rename_columns", data=table, mapping="c=d")
    assert 'two columns would be called "b"' in error_of(
        "table/rename_columns", data=table, mapping="a=b"
    )
    assert "geometry column" in error_of(
        "table/rename_columns", data=sample_points, mapping="geometry=geom"
    )
    assert "name=value" in error_of("table/rename_columns", data=table, mapping="a")


def test_delete_columns(sample_points: gpd.GeoDataFrame) -> None:
    out = ok("table/delete_columns", data=sample_points, columns="cls, IMD")["remaining"]
    assert list(out.columns) == [c for c in sample_points.columns if c not in ("cls", "IMD")]
    assert "always keeps it" in error_of(
        "table/delete_columns", data=sample_points, columns="geometry"
    )
    table = pd.DataFrame({"a": [1], "b": [2]})
    assert 'no column "c"' in error_of("table/delete_columns", data=table, columns="c")
    assert "at least one column" in error_of("table/delete_columns", data=table, columns=" ,")


# ── Merge Rows, Group & Summarize, Table to Points (0.1.x) ───────────────────


def test_merge_rows_tables() -> None:
    first = pd.DataFrame({"id": [1, 2], "v": [1.0, 2.0]})
    first.attrs["feature_columns"] = ["v"]
    second = pd.DataFrame({"id": [3], "w": ["x"]})
    merged = ok("table/merge_rows", tables=[first, second])["merged"]
    assert type(merged) is pd.DataFrame
    assert merged["id"].tolist() == [1, 2, 3]
    assert np.isnan(merged["v"].iloc[2]) and merged["w"].iloc[2] == "x"
    assert merged.attrs["feature_columns"] == ["v"]


def test_merge_rows_vectors_reprojects_to_the_first(sample_points: gpd.GeoDataFrame) -> None:
    head, tail = sample_points.iloc[:5], sample_points.iloc[5:]
    result = run_builtin("table/merge_rows", tables=[head, tail.to_crs("EPSG:4326")])
    assert result.ok, result.error
    assert "input 2 reprojected from EPSG:4326 to EPSG:32632" in result.log
    merged = result.outputs["merged"]
    assert isinstance(merged, gpd.GeoDataFrame) and merged.crs == sample_points.crs
    assert merged.geometry.name == "geometry"
    assert merged["id"].tolist() == sample_points["id"].tolist()
    dist = merged.geometry.distance(sample_points.geometry.reset_index(drop=True))
    assert dist.max() < 1e-3


def test_merge_rows_needs_one_kind(sample_points: gpd.GeoDataFrame) -> None:
    table = pd.DataFrame(sample_points.drop(columns="geometry"))
    message = error_of("table/merge_rows", tables=[sample_points, table])
    assert "all Tables or all Vectors, not a mix (Vector, Table)" in message
    assert "nothing to merge" in error_of("table/merge_rows", tables=[])


def test_group_summarize(sample_points: gpd.GeoDataFrame) -> None:
    summary = "IMD=mean, n=count, IMD_max=max(IMD), sd=std(IMD), total=sum(IMD)"
    table = ok("table/group_summarize", data=sample_points, by="cls", summary=summary)["table"]
    assert type(table) is pd.DataFrame
    assert list(table.columns) == ["cls", "IMD", "n", "IMD_max", "sd", "total"]
    expected = sample_points.groupby("cls")["IMD"]
    assert table["cls"].tolist() == sorted(sample_points["cls"].unique())
    assert np.allclose(table["IMD"], expected.mean().to_numpy())
    assert table["n"].tolist() == expected.size().tolist()
    assert np.allclose(table["IMD_max"], expected.max().to_numpy())
    assert np.allclose(table["sd"], expected.std().to_numpy(), equal_nan=True)
    assert table["n"].sum() == len(sample_points)


def test_group_summarize_whole_table_and_errors() -> None:
    data = pd.DataFrame({"g": ["a", "a", "b"], "v": [1.0, np.nan, 5.0], "s": ["x", "y", "z"]})
    one = ok("table/group_summarize", data=data, summary="n=count, ok=count(v), v=median")
    assert one["table"].to_dict("records") == [{"n": 3, "ok": 2, "v": 3.0}]
    first = ok("table/group_summarize", data=data, by="g", summary="s=min")["table"]
    assert first["s"].tolist() == ["x", "z"]
    counted = ok("table/group_summarize", data=data, by="g", summary="n=count()")["table"]
    assert counted["n"].tolist() == [2, 1]

    def error(**values: Any) -> str:
        return error_of("table/group_summarize", data=data, **values)

    assert '"v=mode": "mode" is not a summary' in error(summary="v=mode")
    assert 'no column "x"' in error(summary="x=mean")
    assert 'column "s" is not numeric' in error(summary="s=mean")
    assert 'no column "h" to group by' in error(by="h", summary="n=count")
    assert '"g" is a group column' in error(by="g", summary="g=count")


def test_table_to_points() -> None:
    table = pd.DataFrame(
        {
            "name": ["a", "b", "c", "d"],
            "lon": [9.1, 9.2, np.nan, 9.3],
            "lat": [45.4, 45.5, 45.6, None],
        }
    )
    result = run_builtin("table/table_to_points", table=table, x="lon", y="lat")
    assert result.ok, result.error
    points = result.outputs["points"]
    assert isinstance(points, gpd.GeoDataFrame) and points.crs.to_epsg() == 4326
    assert points["name"].tolist() == ["a", "b"]
    assert (points.geometry.x.tolist(), points.geometry.y.tolist()) == ([9.1, 9.2], [45.4, 45.5])
    assert "2 points, 2 rows without x/y dropped" in result.log
    utm = pd.DataFrame({"x": [500_000], "y": [5_000_000]})
    out = ok("table/table_to_points", table=utm, crs="EPSG:32632")["points"]
    assert out.crs.to_epsg() == 32632
    assert 'no column "x" for x' in error_of("table/table_to_points", table=table)
    assert 'the x column "name" must hold numbers' in error_of(
        "table/table_to_points", table=table, x="name", y="lat"
    )
