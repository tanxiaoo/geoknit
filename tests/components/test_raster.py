"""Raster tab: Read/Write Raster, Build Multiband, Band Select, Rename Bands,
Raster Calculator, Reclassify, Clip, Align Raster, Reproject Raster, Zonal
Statistics, Rasterize, Polygonize."""

from pathlib import Path

import geopandas as gpd
import numpy as np
import pytest
import rioxarray
import xarray as xr
from shapely.geometry import Point, box

from geoknit.components.registry import default_registry
from geoknit.core.cache import _read_raster, _write_raster, file_view_source
from geoknit.core.component import PRINT_PORT, RunResult, parse_component, run_component
from geoknit.core.executor import InProcessExecutor
from geoknit.core.graph import PARAM_SLIDER, PARAM_TEXT, Graph
from geoknit.core.solver import OUT_OF_DATE
from geoknit.core.types import raster_band_names
from tests.components.test_maths import _with_inputs
from tests.components.util import ok, run_builtin

IMD_BREAKS = "0 | 0-20 | 20-40 | 40-60 | 60-80 | 80-100 | 100"


def _read(path: Path, **settings: object) -> xr.DataArray:
    return ok("raster/read_raster", path=str(path), **settings)["raster"]


def _grid(values: list[float]) -> xr.DataArray:
    """A 1 × 1 × n float raster in EPSG:32632."""
    da = xr.DataArray(
        np.array(values, dtype="float32").reshape(1, 1, -1),
        dims=("band", "y", "x"),
        coords={
            "band": [1],
            "y": [5000005.0],
            "x": [500005.0 + 10 * i for i in range(len(values))],
        },
    )
    return da.rio.write_crs("EPSG:32632")


def test_read_raster_is_lazy_and_keeps_band_names(synthetic_data: dict[str, Path]) -> None:
    raster = _read(synthetic_data["predictors"])
    assert hasattr(raster.data, "dask")
    assert raster_band_names(raster) == [f"A{i:02d}" for i in range(8)]
    assert file_view_source(raster) is not None  # the cache stores a reference, not a copy
    imd = _read(synthetic_data["imd"])
    assert float(imd.max()) == 100.0 and bool(np.isnan(imd.values).any())  # masked nodata


def test_read_raster_band_selection(synthetic_data: dict[str, Path]) -> None:
    raster = _read(synthetic_data["predictors"], bands="A03,2")
    assert raster_band_names(raster) == ["A03", "A01"]
    result = run_builtin("raster/read_raster", path=str(synthetic_data["predictors"]), bands="A99")
    assert "no band A99" in (result.error or "")


def test_reclassify_imd_breaks() -> None:
    """PLAN Phase 3: classes 1–7, values at 0, 20, 20.5 and 100."""
    raster = _grid([0, 20, 20.5, 100, 55, np.nan, 120])
    classes = ok("raster/reclassify", raster=raster, breaks=IMD_BREAKS)["classes"]
    assert classes.dtype == np.uint8
    assert classes.values.ravel().tolist() == [1, 2, 3, 7, 4, 0, 0]
    assert classes.rio.nodata == 0
    assert classes.rio.crs.to_epsg() == 32632


def test_reclassify_is_lazy_on_the_synthetic_raster(synthetic_data: dict[str, Path]) -> None:
    classes = ok("raster/reclassify", raster=_read(synthetic_data["imd"]), breaks=IMD_BREAKS)[
        "classes"
    ]
    assert hasattr(classes.data, "dask")
    values = set(np.unique(classes.values).tolist())
    assert values == {0, 1, 2, 3, 4, 5, 6, 7}  # 0 = the nodata block


def test_reclassify_keep_and_bad_breaks() -> None:
    raster = _grid([5, 500])
    classes = ok("raster/reclassify", raster=raster, breaks="0-10", no_match="keep")["classes"]
    assert classes.values.ravel().tolist() == [1, 0]
    assert classes.rio.nodata is None
    result = run_builtin("raster/reclassify", raster=raster, breaks="0-10 | x")
    assert 'break rule 2 "x"' in (result.error or "")


def test_write_raster_writes_a_cog(synthetic_data: dict[str, Path], tmp_path: Path) -> None:
    raster = _read(synthetic_data["predictors"])
    out = ok("raster/write_raster", tmp_path, map=raster, path="outputs/p.tif")
    assert out["file"] == "outputs/p.tif"
    written = rioxarray.open_rasterio(tmp_path / "outputs" / "p.tif")
    assert raster_band_names(written) == raster_band_names(raster)
    import rasterio

    with rasterio.open(tmp_path / "outputs" / "p.tif") as ds:
        assert ds.overviews(1) or ds.width <= 512  # small files may have no overview
        assert ds.profile.get("tiled", False) or ds.block_shapes[0][0] > 1
    assert np.allclose(written.values, raster.values, equal_nan=True)


def test_clip_to_aoi(synthetic_data: dict[str, Path]) -> None:
    raster = _read(synthetic_data["imd"])
    aoi = gpd.GeoDataFrame(geometry=[box(510_500, 5_039_000, 511_000, 5_039_500)], crs=32632)
    clipped = ok("raster/clip", raster=raster, aoi=aoi.to_crs(4326))["clipped"]
    assert clipped.sizes["x"] in (50, 51) and clipped.sizes["y"] in (50, 51)
    assert raster_band_names(clipped) == ["IMD"]


def test_align_raster_to_a_coarser_grid(synthetic_data: dict[str, Path]) -> None:
    source = _read(synthetic_data["imd"])
    reference = source.rio.reproject(source.rio.crs, resolution=20)
    aligned = ok("raster/align_raster", source=source, reference=reference, resampling="average")[
        "raster"
    ]
    assert aligned.sizes == reference.sizes
    assert aligned.rio.transform() == reference.rio.transform()


def test_band_select(synthetic_data: dict[str, Path]) -> None:
    raster = _read(synthetic_data["predictors"])
    selected = ok("raster/band_select", raster=raster, bands="A07, A00")["selected"]
    assert raster_band_names(selected) == ["A07", "A00"]
    assert np.allclose(selected.values[0], raster.values[7], equal_nan=True)
    result = run_builtin("raster/band_select", raster=raster, bands="9")
    assert "no band 9" in (result.error or "")


# ── Build Multiband ──


def test_build_multiband_same_grid(synthetic_data: dict[str, Path]) -> None:
    imd = _read(synthetic_data["imd"])
    a07 = _read(synthetic_data["predictors"], bands="A07")
    stacked = ok("raster/build_multiband", rasters=[imd, a07])["stacked"]
    assert stacked.sizes["band"] == 2
    assert raster_band_names(stacked) == ["IMD", "A07"]
    assert stacked.band.values.tolist() == [1, 2]
    assert hasattr(stacked.data, "dask")  # lazy
    assert np.allclose(stacked.values[1], a07.values[0], equal_nan=True)
    # repeated names get _2, _3; names="" keeps them, names="..." renames all
    again = ok("raster/build_multiband", rasters=[imd, imd, imd])["stacked"]
    assert raster_band_names(again) == ["IMD", "IMD_2", "IMD_3"]
    named = ok("raster/build_multiband", rasters=[imd, a07], names="B4, B8")["stacked"]
    assert raster_band_names(named) == ["B4", "B8"]
    result = run_builtin("raster/build_multiband", rasters=[imd, a07], names="B4")
    assert "names gives 1 name(s) but the stack has 2 bands" in (result.error or "")


def test_build_multiband_different_grids_suggests_align_raster(
    synthetic_data: dict[str, Path],
) -> None:
    imd = _read(synthetic_data["imd"])
    coarse = imd.rio.reproject(imd.rio.crs, resolution=20)
    result = run_builtin("raster/build_multiband", rasters=[imd, coarse])
    assert not result.ok and "Align Raster" in (result.error or "")
    shifted = imd.assign_coords(x=imd.x + 5)
    result = run_builtin("raster/build_multiband", rasters=[imd, shifted])
    assert "raster 2 is not on the grid of raster 1" in (result.error or "")
    assert "Align Raster" in (result.error or "")


# ── Rename Bands ──


def test_rename_bands(synthetic_data: dict[str, Path]) -> None:
    raster = _read(synthetic_data["predictors"], bands="A03,A07")
    renamed = ok("raster/rename_bands", raster=raster, names="B4, B8")["renamed"]
    assert raster_band_names(renamed) == ["B4", "B8"]
    assert raster_band_names(raster) == ["A03", "A07"]  # the input is untouched
    assert hasattr(renamed.data, "dask")
    for names, message in [
        ("B4", "1 name(s) given but the raster has 2 band(s): A03, A07"),
        ("B4, B4", "band names must differ: B4"),
        ("", "no names given"),
    ]:
        result = run_builtin("raster/rename_bands", raster=raster, names=names)
        assert message in (result.error or ""), result.error


# ── Raster Calculator ──


def _calc(expression: str, inputs: dict[str, tuple[str, object]], **settings: object) -> RunResult:
    """Run Raster Calculator with ``inputs`` (name → (type, value)) as its editable inputs."""
    ports = [{"name": name, "type": kind} for name, (kind, _) in inputs.items()]
    source = _with_inputs("raster/raster_calculator", ports, expression=expression, **settings)
    values = {name: value for name, (_, value) in inputs.items()}
    return run_component(parse_component(source), values, filename="<calc>", print_port=PRINT_PORT)


def test_raster_calculator_ndvi_matches_numpy(synthetic_data: dict[str, Path]) -> None:
    predictors = _read(synthetic_data["predictors"])
    out = ok(
        "raster/raster_calculator",
        a=predictors,
        expression='(a["A07"] - a["A03"]) / (a["A07"] + a["A03"])',
    )["result"]
    assert hasattr(out.data, "dask")  # still lazy
    assert out.dtype == np.float32 and out.sizes["band"] == 1
    assert out.rio.nodata == -9999 and out.rio.crs.to_epsg() == 32632
    values = out.values[0]
    loaded = predictors.values
    expected = (loaded[7] - loaded[3]) / (loaded[7] + loaded[3])
    valid = np.isfinite(expected)
    assert np.allclose(values[valid], expected[valid], atol=1e-6)
    assert (values[~valid] == -9999).all()
    assert np.isnan(loaded[:, :20, :20]).all() and (values[:20, :20] == -9999).all()
    # a[8] / a[4] by number give the same raster
    by_number = ok(
        "raster/raster_calculator", a=predictors, expression="(a[8] - a[4]) / (a[8] + a[4])"
    )["result"]
    assert np.array_equal(by_number.values, out.values)


def test_raster_calculator_nodata_survives_the_cache(
    synthetic_data: dict[str, Path], tmp_path: Path
) -> None:
    """Written as the cache writes a Raster (a COG), the nodata block reads back as nodata."""
    imd = _read(synthetic_data["imd"])
    out = ok("raster/raster_calculator", a=imd, expression="a / 100")["result"]
    info = _write_raster(tmp_path, "result", out)
    assert info["format"] == "cog"
    back = _read_raster(tmp_path / info["file"], info)
    assert back.rio.nodata == -9999
    assert (back.values[0, :20, :20] == -9999).all()
    masked = rioxarray.open_rasterio(tmp_path / info["file"], masked=True)
    assert np.isnan(masked.values[0, :20, :20]).all()
    assert not np.isnan(masked.values[0, 20:, 20:]).any()
    assert np.allclose(masked.values[0, 20:, 20:], imd.values[0, 20:, 20:] / 100, atol=1e-6)


def test_raster_calculator_single_band_and_comparisons(synthetic_data: dict[str, Path]) -> None:
    imd = _read(synthetic_data["imd"])
    out = ok("raster/raster_calculator", a=imd, expression="a > 50", dtype="uint8", nodata=255)[
        "result"
    ]
    assert out.dtype == np.uint8 and out.rio.nodata == 255
    values, loaded = out.values[0], imd.values[0]
    assert set(np.unique(values).tolist()) == {0, 1, 255}
    assert (values[:20, :20] == 255).all()  # NaN > 50 is False, but nodata stays nodata
    valid = ~np.isnan(loaded)
    assert np.array_equal(values[valid], (loaded[valid] > 50).astype("uint8"))
    same = ok("raster/raster_calculator", a=imd, expression='a[1] + a["IMD"]')["result"]
    assert np.allclose(same.values[0][valid], 2 * loaded[valid])


def test_raster_calculator_errors(synthetic_data: dict[str, Path]) -> None:
    predictors = _read(synthetic_data["predictors"])
    imd = _read(synthetic_data["imd"])
    result = run_builtin("raster/raster_calculator", a=predictors, expression="a * 2")
    assert 'input "a" has 8 bands (A00, A01, A02, A03, A04, A05, A06, A07)' in str(result.error)
    assert 'a[1] or a["A00"]' in str(result.error)
    result = run_builtin("raster/raster_calculator", a=predictors, expression='a["B8"]')
    assert "no band B8" in str(result.error)
    result = run_builtin("raster/raster_calculator", a=imd, expression="a.values")
    assert "not allowed in an expression" in str(result.error)
    result = run_builtin("raster/raster_calculator", a=imd, expression="2 + 3")
    assert "gives one value, not a raster" in str(result.error)
    result = run_builtin("raster/raster_calculator", a=imd, expression="a", dtype="uint8")
    assert "nodata -9999 does not fit uint8" in str(result.error)
    coarse = imd.rio.reproject(imd.rio.crs, resolution=20)
    result = _calc("a + b", {"a": ("Raster", imd), "b": ("Raster", coarse)})
    assert not result.ok and "Align Raster" in str(result.error)


def test_raster_calculator_two_rasters_and_a_number(synthetic_data: dict[str, Path]) -> None:
    imd = _read(synthetic_data["imd"])
    predictors = _read(synthetic_data["predictors"])
    result = _calc(
        'a * k + b["A00"]',
        {"a": ("Raster", imd), "b": ("Raster", predictors), "k": ("Number", 2)},
    )
    assert result.ok, result.error
    values = result.outputs["result"].values[0]
    expected = imd.values[0] * 2 + predictors.values[0]
    valid = np.isfinite(expected)
    assert np.allclose(values[valid], expected[valid], atol=1e-4)
    assert (values[~valid] == -9999).all()


def test_raster_calculator_reruns_when_the_slider_moves(synthetic_data: dict[str, Path]) -> None:
    registry = default_registry(packs=False)
    g = Graph()
    text = g.add_component(PARAM_TEXT).id
    g.set_value(text, str(synthetic_data["imd"]))
    read = g.add_component("builtin/raster/read_raster", registry).id
    g.add_wire(text, "value", read, "path")
    calc = g.add_component("builtin/raster/raster_calculator", registry).id
    g.set_ports(calc, [{"name": "a", "type": "Raster"}, {"name": "t", "type": "Number"}], None)
    g.set_setting(calc, "expression", "where(a > t, 1, 0)")
    slider = g.add_component(PARAM_SLIDER).id
    g.set_slider(slider, min=0, max=100, step=1, value=50)
    g.add_wire(read, "raster", calc, "a")
    g.add_wire(slider, "value", calc, "t")

    ex = InProcessExecutor(g)
    assert ex.run().ok, ex.errors
    first = ex.output(calc, "result")
    assert hasattr(first.data, "dask")
    above_50 = int((first.values == 1).sum())

    g.set_slider(slider, value=80)
    assert ex.solver.states[calc] == OUT_OF_DATE
    assert ex.solver.states[read] != OUT_OF_DATE  # only what the slider feeds re-runs
    report = ex.run()
    assert report.ok and calc in report.ran and read not in report.ran
    above_80 = int((ex.output(calc, "result").values == 1).sum())
    assert 0 < above_80 < above_50
    loaded = rioxarray.open_rasterio(synthetic_data["imd"], masked=True).values
    assert above_80 == int((loaded > 80).sum())


# ── Change 04 step 8: Reproject Raster, Zonal Statistics, Rasterize, Polygonize ──


def test_reproject_raster(synthetic_data: dict[str, Path]) -> None:
    raster = _read(synthetic_data["imd"])
    result = run_builtin("raster/reproject_raster", raster=raster, crs="EPSG:3035")
    assert result.ok, result.error
    out = result.outputs["reprojected"]
    assert out.rio.crs.to_epsg() == 3035
    assert raster_band_names(out) == ["IMD"]
    assert any("reprojected to EPSG:3035" in line for line in result.log)
    coarse = ok("raster/reproject_raster", raster=raster, crs="EPSG:32632", resolution=40)[
        "reprojected"
    ]
    assert coarse.rio.resolution() == (40.0, -40.0) and coarse.sizes["x"] == 50
    bad = run_builtin("raster/reproject_raster", raster=raster, crs="not a crs")
    assert "not a CRS" in (bad.error or "")


def _zones() -> gpd.GeoDataFrame:
    return gpd.GeoDataFrame(
        {"zone": ["a", "b", "c", "outside"]},
        geometry=[
            box(510_000, 5_039_000, 510_500, 5_039_800),  # overlaps the nodata block
            box(510_800, 5_038_000, 511_700, 5_038_900).buffer(-100, join_style="mitre"),
            Point(511_500, 5_039_300).buffer(250),
            box(400_000, 5_000_000, 400_100, 5_000_100),
        ],
        crs=32632,
    )


def test_zonal_statistics_mean_matches_numpy(synthetic_data: dict[str, Path]) -> None:
    """Done-when: the mean equals a rasterstats-style mean computed with numpy."""
    from rasterio.features import geometry_mask

    raster = _read(synthetic_data["imd"])
    zones = _zones()
    result = run_builtin("raster/zonal_statistics", raster=raster, zones=zones)
    assert result.ok, result.error
    stats = result.outputs["stats"]
    assert list(stats.columns) == [
        "zone",
        "geometry",
        "IMD_mean",
        "IMD_min",
        "IMD_max",
        "IMD_count",
    ]
    assert stats.crs == zones.crs and stats.geometry.equals(zones.geometry)
    loaded = rioxarray.open_rasterio(synthetic_data["imd"], masked=True)
    values = loaded.values[0]
    for i, geom in enumerate(zones.geometry[:3]):
        inside = ~geometry_mask([geom], out_shape=values.shape, transform=loaded.rio.transform())
        pixels = values[inside & ~np.isnan(values)]
        assert stats.loc[i, "IMD_mean"] == pytest.approx(float(pixels.mean()), rel=1e-6)
        assert stats.loc[i, "IMD_count"] == pixels.size
        assert stats.loc[i, "IMD_min"] == pytest.approx(float(pixels.min()))
        assert stats.loc[i, "IMD_max"] == pytest.approx(float(pixels.max()))
    assert stats.loc[3, "IMD_count"] == 0 and np.isnan(stats.loc[3, "IMD_mean"])
    assert any("1 without valid pixels" in line for line in result.log)


def test_zonal_statistics_settings_and_crs(synthetic_data: dict[str, Path]) -> None:
    raster = _read(synthetic_data["predictors"])
    zones = _zones().iloc[:3].to_crs(4326)
    result = run_builtin(
        "raster/zonal_statistics", raster=raster, zones=zones,
        stats="median, std, majority, sum", band="A03", all_touched=True,
    )  # fmt: skip
    assert result.ok, result.error
    stats = result.outputs["stats"]
    assert {"A03_median", "A03_std", "A03_majority", "A03_sum"} <= set(stats.columns)
    assert stats.crs == zones.crs  # the zones keep their CRS
    assert any("the zones reprojected" in line for line in result.log)
    bad = run_builtin("raster/zonal_statistics", raster=raster, zones=zones, stats="mean, mode")
    assert "unknown statistic mode" in (bad.error or "")


def test_rasterize(synthetic_data: dict[str, Path]) -> None:
    reference = _read(synthetic_data["imd"])
    zones = _zones().assign(code=[1, 2, 3, 4])
    result = run_builtin(
        "raster/rasterize", vector=zones.to_crs(4326), reference=reference, field="code"
    )
    assert result.ok, result.error
    raster = result.outputs["raster"]
    assert hasattr(raster.data, "dask")  # lazy, burned window by window
    assert raster.rio.transform() == reference.rio.transform()
    assert raster.sizes == reference.sizes
    assert raster_band_names(raster) == ["code"]
    values = raster.values[0]
    assert set(np.unique(values).tolist()) == {0, 1, 2, 3}  # zone 4 is off the grid
    # Same pixels as rasterio on the whole grid.
    from rasterio.features import rasterize as burn

    zones_utm = zones.iloc[:3]
    expected = burn(
        zip(zones_utm.geometry, zones_utm["code"], strict=True),
        out_shape=values.shape, transform=reference.rio.transform(), fill=0,
    )  # fmt: skip
    # Reprojecting to 4326 and back moves vertices by far less than a pixel.
    assert (values != expected).mean() < 0.002
    ones = ok("raster/rasterize", vector=zones, reference=reference, fill=255, all_touched=True)[
        "raster"
    ]
    assert set(np.unique(ones.values).tolist()) == {1, 255}
    text = run_builtin("raster/rasterize", vector=zones, reference=reference, field="zone")
    assert "not numeric" in (text.error or "")


def test_polygonize(synthetic_data: dict[str, Path]) -> None:
    classes = ok("raster/reclassify", raster=_read(synthetic_data["imd"]), breaks="0-50 | 50-100")[
        "classes"
    ]
    polygons = ok("raster/polygonize", raster=classes)["polygons"]
    assert set(polygons["value"].unique()) == {1, 2}  # nodata 0 skipped
    assert polygons["value"].dtype == np.int64
    assert polygons.crs.to_epsg() == 32632
    # The polygons cover exactly the valid pixels.
    values = classes.values[0]
    for v in (1, 2):
        area = polygons.loc[polygons["value"] == v].area.sum()
        assert area == pytest.approx(int((values == v).sum()) * 100.0)


# ── Review fixes ──


def _small(values: np.ndarray, y: list[float]) -> xr.DataArray:
    """A 1-band raster with 10 m pixels, rows at the given y centres."""
    rows, cols = values.shape
    da = xr.DataArray(
        values.reshape(1, rows, cols),
        dims=("band", "y", "x"),
        coords={"band": [1], "y": y, "x": [5.0 + 10 * i for i in range(cols)]},
    )
    return da.rio.write_crs("EPSG:32632")


def test_zonal_statistics_on_a_raster_whose_rows_run_upwards() -> None:
    values = np.arange(16, dtype="float32").reshape(4, 4)
    up = _small(values, [5.0, 15.0, 25.0, 35.0])  # y grows with the row
    down = up.isel(y=slice(None, None, -1))
    zones = gpd.GeoDataFrame({"id": [1]}, geometry=[box(0, 0, 20, 20)], crs=32632)
    expected = float(values[:2, :2].mean())  # the pixels with y 5 and 15, x 5 and 15
    for raster in (up, down):
        stats = ok("raster/zonal_statistics", raster=raster, zones=zones, stats="mean, count")
        row = stats["stats"].iloc[0]
        assert row.filter(like="_count").iloc[0] == 4
        assert row.filter(like="_mean").iloc[0] == pytest.approx(expected)


@pytest.mark.parametrize("dtype", ["uint32", "uint64", "int64", "float16", "float64"])
def test_polygonize_casts_other_dtypes(dtype: str) -> None:
    values = np.array([[1, 1, 2], [1, 2, 2]], dtype=dtype)
    raster = _small(values, [15.0, 5.0])
    polygons = ok("raster/polygonize", raster=raster)["polygons"]
    assert sorted(polygons["value"].tolist()) == [1, 2]
    assert polygons.area.sum() == pytest.approx(600.0)


def test_polygonize_refuses_values_beyond_int32() -> None:
    raster = _small(np.array([[1, 2**40]], dtype="int64"), [5.0])
    result = run_builtin("raster/polygonize", raster=raster)
    assert not result.ok and "do not fit int32" in str(result.error)


def test_rasterize_keeps_large_whole_numbers() -> None:
    reference = _small(np.zeros((2, 2), dtype="float32"), [15.0, 5.0])
    small = gpd.GeoDataFrame({"v": np.array([7], dtype="int64")}, geometry=[box(0, 0, 20, 20)])
    out = ok("raster/rasterize", vector=small.set_crs(32632), reference=reference, field="v")
    assert out["raster"].dtype == np.int32 and (out["raster"].values == 7).all()
    big = small.assign(v=np.array([2**40 + 1], dtype="int64")).set_crs(32632)
    out = ok("raster/rasterize", vector=big, reference=reference, field="v")["raster"]
    assert out.dtype == np.float64 and (out.values == 2**40 + 1).all()
    huge = small.assign(v=np.array([2**62], dtype="int64")).set_crs(32632)
    result = run_builtin("raster/rasterize", vector=huge, reference=reference, field="v")
    assert not result.ok and "too large to burn exactly" in str(result.error)


def test_raster_calculator_negative_band_index(synthetic_data: dict[str, Path]) -> None:
    predictors = _read(synthetic_data["predictors"])
    last = ok("raster/raster_calculator", a=predictors, expression="a[-1] - a[8]")["result"]
    values = last.values[0]
    assert (values != -9999).any() and (values[values != -9999] == 0).all()
    result = run_builtin("raster/raster_calculator", a=predictors, expression="a[-9]")
    assert not result.ok and "a[-9] needs at least 9 bands (it has 8)" in str(result.error)
    result = run_builtin(
        "raster/raster_calculator", a=predictors, expression="a[1]" + " + 1" * 1000
    )
    assert not result.ok and "too long" in str(result.error)


def test_reproject_raster_unknown_resampling(synthetic_data: dict[str, Path]) -> None:
    raster = _read(synthetic_data["imd"])
    result = run_builtin(
        "raster/reproject_raster", raster=raster, crs="EPSG:3035", resampling="fast"
    )
    assert not result.ok
    assert 'unknown resampling "fast"; use one of nearest, bilinear' in str(result.error)
