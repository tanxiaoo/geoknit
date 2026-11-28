"""Validation tab: Regression Accuracy, Confusion Matrix, Area-adjusted Accuracy;
Script tab: Python."""

from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
import rioxarray
import xarray as xr
from shapely.geometry import Point

from geoknit.helpers import RASTER_CHUNKS
from tests.components.util import ok, run_builtin


@pytest.fixture(scope="module")
def imd(synthetic_data: dict[str, Path]) -> xr.DataArray:
    return rioxarray.open_rasterio(synthetic_data["imd"], chunks=dict(RASTER_CHUNKS), masked=True)


def _points(xs: list[float], ys: list[float], **fields: list[object]) -> gpd.GeoDataFrame:
    return gpd.GeoDataFrame(
        fields, geometry=[Point(x, y) for x, y in zip(xs, ys, strict=True)], crs=32632
    )


def test_regression_accuracy_against_known_errors(imd: xr.DataArray) -> None:
    xs = [510_505.0, 510_995.0, 511_505.0, 511_905.0]
    ys = [5_039_005.0, 5_038_505.0, 5_038_205.0, 5_039_505.0]
    truth = [imd.sel(x=x, y=y, method="nearest").values.item() for x, y in zip(xs, ys, strict=True)]
    observed = [t + d for t, d in zip(truth, [2.0, -2.0, 4.0, 0.0], strict=True)]
    ref = _points(
        xs + [400_000.0, 510_015.0, 510_605.0],
        ys + [5_000_000.0, 5_039_985.0, 5_039_005.0],
        imd_ref=observed + [1.0, 1.0, None],
    )  # + one outside, one on nodata, one without a value
    result = run_builtin("validation/regression_accuracy", map=imd, reference=ref, field="imd_ref")
    assert result.ok, result.error
    m = result.outputs["metrics"].iloc[0]
    assert list(result.outputs["metrics"].columns) == ["n", "dropped", "RMSE", "MAE", "R²", "bias"]
    assert (m["n"], m["dropped"]) == (4, 3)
    assert m["RMSE"] == pytest.approx(np.sqrt((4 + 4 + 16) / 4))
    assert m["MAE"] == pytest.approx(2.0)
    assert m["bias"] == pytest.approx(1.0)  # observed − predicted
    obs = np.array(observed)
    r2 = 1 - 24 / np.sum((obs - obs.mean()) ** 2)
    assert m["R²"] == pytest.approx(r2)
    assert any("1 outside the map, 1 on nodata, 1 without a value" in line for line in result.log)


def test_regression_accuracy_reprojects_reference_and_checks_field(imd: xr.DataArray) -> None:
    ref = _points([510_505.0], [5_039_005.0], v=[50.0]).to_crs(4326)
    m = ok("validation/regression_accuracy", map=imd, reference=ref, field="v")["metrics"]
    assert m.loc[0, "n"] == 1
    bad = run_builtin("validation/regression_accuracy", map=imd, reference=ref, field="nope")
    assert 'no field "nope"' in (bad.error or "")


def test_confusion_matrix(imd: xr.DataArray) -> None:
    classes = ok("raster/reclassify", raster=imd, breaks="0-50 | 50-100")["classes"]
    sample = ok(
        "sampling/stratified_sample",
        classes=classes, value=imd,
        aoi=gpd.GeoDataFrame(geometry=[Point(511_000, 5_039_000).buffer(900)], crs=32632),
        n=5, seed=0,
    )["points"]  # fmt: skip
    ref = sample.assign(truth=sample["cls"])
    ref.loc[ref.index[0], "truth"] = 2 if ref.loc[ref.index[0], "cls"] == 1 else 1  # one mistake
    out = ok("validation/confusion_matrix", map=classes, reference=ref, field="truth")
    matrix = out["matrix"].set_index("reference \\ map")
    assert int(np.trace(matrix.to_numpy())) == 9 and int(matrix.to_numpy().sum()) == 10
    metrics = out["metrics"]
    assert list(metrics["metric"][:2]) == ["overall accuracy", "kappa"]
    assert metrics.loc[0, "value"] == pytest.approx(0.9)
    assert 0.7 < metrics.loc[1, "value"] < 0.9
    f1 = metrics[metrics["metric"] == "F1"]
    assert list(f1["class"]) == ["1", "2"]


def test_confusion_matrix_text_reference(imd: xr.DataArray) -> None:
    classes = ok("raster/reclassify", raster=imd, breaks="0-50 | 50-100")["classes"]
    ref = _points([510_505.0, 510_995.0], [5_039_005.0, 5_038_505.0], label=["1", "2"])
    out = ok("validation/confusion_matrix", map=classes, reference=ref, field="label")
    assert set(out["matrix"].columns) - {"reference \\ map"} <= {"1", "2"}


def test_python_template_prints_to_out() -> None:
    result = run_builtin("script/python")
    assert result.ok, result.error
    assert result.outputs["out"] == "hello from GeoKnit\n"
    assert isinstance(pd.DataFrame(), pd.DataFrame)


# ── Change 04 step 8: Area-adjusted Accuracy (Olofsson et al. 2014) ──

# Olofsson et al. (2014), section 5, Table 8: sample counts (rows = map class,
# columns = reference class) and mapped areas in 30 m Landsat pixels of the
# classes deforestation, forest gain, stable forest and stable non-forest.
OLOFSSON_COUNTS = [[66, 0, 5, 4], [0, 55, 8, 12], [1, 0, 153, 11], [2, 1, 9, 313]]
OLOFSSON_PIXELS = [200_000, 150_000, 3_200_000, 6_450_000]
HA_PER_PIXEL = 0.09


def test_area_accuracy_reproduces_olofsson_2014() -> None:
    """Done-when: the worked example of Olofsson et al. (2014), section 5.2, Tables 8-9."""
    from geoknit.helpers import Z_95, area_accuracy

    est = area_accuracy(OLOFSSON_COUNTS, OLOFSSON_PIXELS)
    # Table 9: the error matrix in estimated proportions of area (4 decimals).
    table_9 = [
        [0.0176, 0, 0.0013, 0.0011],
        [0, 0.0110, 0.0016, 0.0024],
        [0.0019, 0, 0.2967, 0.0213],
        [0.0040, 0.0020, 0.0179, 0.6212],
    ]
    assert np.round(est.proportions, 4).tolist() == table_9
    assert np.round(est.area_proportions, 4).tolist() == [0.0235, 0.0130, 0.3175, 0.6460]
    # Section 5.2.1: accuracies ± 95 % CI (2 decimals).
    assert round(est.overall, 2) == 0.95 and round(Z_95 * est.overall_se, 2) == 0.02
    assert np.round(est.users, 2).tolist() == [0.88, 0.73, 0.93, 0.96]
    assert np.round(Z_95 * est.users_se, 2).tolist() == [0.07, 0.10, 0.04, 0.02]
    assert np.round(est.producers, 2).tolist() == [0.75, 0.85, 0.93, 0.96]
    # The paper prints ± 0.21, 0.23, 0.03, 0.01. Eq. 7 of the paper gives 0.21 and
    # 0.03 but 0.25 and 0.02 for forest gain and stable non-forest (the printed values
    # do not follow from eq. 7 and Table 8; every other number above matches).
    assert np.round(Z_95 * est.producers_se, 2).tolist() == [0.21, 0.25, 0.03, 0.02]
    # Section 5.2.2: S(p.1) = 0.0035; areas ± 95 % CI in hectares.
    assert round(float(est.area_proportions_se[0]), 4) == 0.0035
    assert round(float(est.areas[0])) == 235_086  # pixels
    areas_ha = est.areas * HA_PER_PIXEL
    ci_ha = Z_95 * est.areas_se * HA_PER_PIXEL
    assert np.round(areas_ha).tolist() == [21_158, 11_686, 285_770, 581_386]
    assert np.round(ci_ha).tolist() == [6_158, 3_756, 15_510, 16_282]


def test_area_accuracy_checks_its_input() -> None:
    from geoknit.helpers import area_accuracy

    with pytest.raises(ValueError, match="square"):
        area_accuracy([[1, 2, 3]], [1])
    with pytest.raises(ValueError, match="2 classes but 3 mapped areas"):
        area_accuracy([[1, 0], [0, 1]], [1, 2, 3])
    lone = area_accuracy([[3, 1], [0, 1]], [10, 10])  # one sample unit in stratum 2
    assert np.isnan(lone.users_se[1]) and lone.users[1] == 1.0


def _class_map(imd: xr.DataArray) -> xr.DataArray:
    return ok("raster/reclassify", raster=imd, breaks="0-50 | 50-100")["classes"]


def test_area_adjusted_accuracy_on_the_synthetic_map(imd: xr.DataArray) -> None:
    from rasterio.features import geometry_mask

    from geoknit.helpers import area_accuracy

    classes = _class_map(imd)
    aoi = gpd.GeoDataFrame(geometry=[Point(511_000, 5_039_000).buffer(900)], crs=32632)
    sample = ok(
        "sampling/stratified_sample", classes=classes, value=imd, aoi=aoi, n=20, seed=0
    )["points"]  # fmt: skip
    ref = sample.assign(truth=sample["cls"])
    flip = ref.index[:3]  # three class-1 points that are class 2 on the ground
    assert (ref.loc[flip, "cls"] == 1).all()
    ref.loc[flip, "truth"] = 2
    result = run_builtin(
        "validation/area_adjusted_accuracy", map=classes, reference=ref, field="truth", aoi=aoi
    )
    assert result.ok, result.error
    metrics, areas = result.outputs["metrics"], result.outputs["areas"]
    assert list(metrics.columns) == ["metric", "class", "value", "se", "ci95"]
    assert list(areas.columns) == [
        "class", "n_samples", "mapped_pixels", "mapped_area", "weight",
        "estimated_pixels", "estimated_area", "se", "ci95",
    ]  # fmt: skip
    # Strata weights: the map's pixel counts inside the AOI.
    c = classes.isel(band=0).values
    inside = ~geometry_mask(aoi.geometry, out_shape=c.shape, transform=classes.rio.transform())
    pixels = [int((inside & (c == k)).sum()) for k in (1, 2)]
    assert areas["mapped_pixels"].tolist() == pixels
    assert areas["mapped_area"].tolist() == [p * 100.0 for p in pixels]  # 10 m pixels
    expected = area_accuracy([[17, 3], [0, 20]], pixels)
    assert metrics.loc[0, "value"] == pytest.approx(expected.overall)
    assert metrics.loc[0, "ci95"] == pytest.approx(1.96 * expected.overall_se)
    users = metrics[metrics["metric"] == "user's accuracy"]
    assert users["value"].tolist() == pytest.approx([17 / 20, 1.0])
    assert areas["estimated_area"].tolist() == pytest.approx(list(expected.areas * 100.0))
    assert areas["estimated_area"].sum() == pytest.approx(sum(pixels) * 100.0)
    assert areas.loc[1, "estimated_area"] > areas.loc[1, "mapped_area"]  # class 2 omitted

    # Without an aoi: the bounding box of the points; text labels work too.
    text_ref = ref.assign(truth=ref["truth"].astype(str))
    out = ok("validation/area_adjusted_accuracy", map=classes, reference=text_ref, field="truth")
    x0, y0, x1, y1 = ref.total_bounds
    assert out["areas"]["mapped_pixels"].sum() <= int((x1 - x0) / 10 + 2) * int((y1 - y0) / 10 + 2)
    assert out["metrics"].loc[0, "value"] == pytest.approx(37 / 40, abs=0.1)


def test_area_adjusted_accuracy_errors(imd: xr.DataArray) -> None:
    classes = _class_map(imd)
    ref = _points([510_505.0], [5_039_005.0], truth=[1])
    bad = run_builtin("validation/area_adjusted_accuracy", map=classes, reference=ref, field="nope")
    assert 'no field "nope"' in (bad.error or "")
    geographic = classes.rio.reproject("EPSG:4326")
    bad = run_builtin(
        "validation/area_adjusted_accuracy", map=geographic, reference=ref, field="truth"
    )
    assert "projected CRS" in (bad.error or "")
