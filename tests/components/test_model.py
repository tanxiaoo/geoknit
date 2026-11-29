"""Model tab: Random Forest, SVM, Predict Raster."""

from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
import rioxarray
import xarray as xr

from geoknit.core.types import ModelBundle, raster_band_names
from geoknit.helpers import RASTER_CHUNKS
from tests.components.util import ok, run_builtin

BANDS = [f"A{i:02d}" for i in range(8)]


@pytest.fixture(scope="module")
def predictors(synthetic_data: dict[str, Path]) -> xr.DataArray:
    return rioxarray.open_rasterio(synthetic_data["predictors"], chunks=dict(RASTER_CHUNKS))


@pytest.fixture(scope="module")
def training(synthetic_data: dict[str, Path], predictors: xr.DataArray) -> pd.DataFrame:
    """The reference points with their predictor values."""
    ref = gpd.read_file(synthetic_data["reference"])
    return ok("sampling/extract_values", points=ref, raster=predictors)["table"]


def test_random_forest_regression(training: pd.DataFrame) -> None:
    result = run_builtin("model/random_forest", table=training, target="imd_ref", n_trees=50)
    assert result.ok, result.error
    model = result.outputs["model"]
    assert isinstance(model, ModelBundle)
    assert (model.task, model.target, model.feature_names) == ("regression", "imd_ref", BANDS)
    assert model.info["n_samples"] == 150
    assert model.info["oob_score"] > 0.5  # the predictors carry the IMD signal
    assert model.estimator.n_estimators == 50
    assert any("out-of-bag" in line for line in result.log)
    again = ok("model/random_forest", table=training, target="imd_ref", n_trees=50)["model"]
    assert np.array_equal(  # same seed, same forest
        again.estimator.predict(training[BANDS].to_numpy()),
        model.estimator.predict(training[BANDS].to_numpy()),
    )


def test_random_forest_features_and_classification(training: pd.DataFrame) -> None:
    out = ok(
        "model/random_forest",
        table=training, target="stratum", task="classification", features="A00, A01", max_depth=4,
    )  # fmt: skip
    model = out["model"]
    assert model.feature_names == ["A00", "A01"]
    assert model.estimator.max_depth == 4
    assert set(model.estimator.classes_) <= {f"IMD_Class_{i}" for i in range(1, 6)}
    plain = training.copy()
    plain.attrs = {}  # without feature_columns: numeric columns except the target
    model = ok("model/random_forest", table=plain, target="imd_ref", n_trees=5)["model"]
    assert model.feature_names == BANDS
    bad = run_builtin("model/random_forest", table=training, target="nope")
    assert 'no target column "nope"' in (bad.error or "")


@pytest.mark.parametrize("task", ["regression", "classification"])
def test_svm(training: pd.DataFrame, task: str) -> None:
    target = "imd_ref" if task == "regression" else "stratum"
    model = ok("model/svm", table=training, target=target, task=task, C=10.0)["model"]
    assert model.task == task and model.feature_names == BANDS
    assert type(model.estimator).__name__ == "Pipeline"  # standardize=True
    raw = ok("model/svm", table=training, target=target, task=task, standardize=False)["model"]
    assert type(raw.estimator).__name__ in ("SVR", "SVC")


def test_predict_raster_regression(training: pd.DataFrame, predictors: xr.DataArray) -> None:
    model = ok("model/random_forest", table=training, target="imd_ref", n_trees=20)["model"]
    result = ok("model/predict_raster", model=model, raster=predictors, window=64)["map"]
    assert hasattr(result.data, "dask")  # lazy until written
    assert result.data.chunks[1][0] == 64
    assert result.dtype == np.float32
    assert raster_band_names(result) == ["imd_ref"]
    assert result.rio.crs.to_epsg() == 32632
    assert result.rio.transform() == predictors.rio.transform()
    values = result.values
    assert np.isnan(values[0, :20, :20]).all()  # nodata block of the predictors
    window = predictors.isel(x=slice(100, 104), y=slice(100, 104)).values
    expected = model.estimator.predict(window.reshape(8, -1).T).reshape(4, 4)
    assert np.allclose(values[0, 100:104, 100:104], expected)


def test_predict_raster_uses_bands_by_name(
    training: pd.DataFrame, predictors: xr.DataArray
) -> None:
    model = ok(
        "model/random_forest", table=training, target="imd_ref", n_trees=5, features="A05,A02"
    )["model"]
    reordered = predictors.isel(band=[7, 5, 2, 0])
    reordered.attrs["long_name"] = ("A07", "A05", "A02", "A00")
    result = ok("model/predict_raster", model=model, raster=reordered)["map"].values
    pixels = predictors.isel(band=[5, 2], x=slice(50, 52), y=slice(50, 52)).values
    assert np.allclose(
        result[0, 50:52, 50:52], model.estimator.predict(pixels.reshape(2, -1).T).reshape(2, 2)
    )


def test_predict_raster_missing_band_is_named(
    training: pd.DataFrame, predictors: xr.DataArray
) -> None:
    """PLAN Phase 3: a raster with a missing band fails with a message naming it."""
    model = ok("model/random_forest", table=training, target="imd_ref", n_trees=5)["model"]
    seven = predictors.isel(band=[0, 1, 2, 4, 5, 6, 7])
    seven.attrs["long_name"] = tuple(b for b in BANDS if b != "A03")
    result = run_builtin("model/predict_raster", model=model, raster=seven)
    assert not result.ok
    assert "the raster has no band A03" in (result.error or "")


def test_predict_raster_classification(training: pd.DataFrame, predictors: xr.DataArray) -> None:
    numeric = training.assign(cls=training["stratum"].str[-1].astype(int))
    model = ok(
        "model/random_forest", table=numeric, target="cls", task="classification", n_trees=10
    )["model"]
    classes = ok("model/predict_raster", model=model, raster=predictors)["map"]
    assert classes.dtype == np.uint8
    values = classes.values
    assert (values[0, :20, :20] == 0).all()  # nodata
    assert set(np.unique(values[0, 20:, 20:])) <= {1, 2, 3, 4, 5}
    text_model = ok(
        "model/random_forest", table=training, target="stratum", task="classification", n_trees=5
    )["model"]
    result = run_builtin("model/predict_raster", model=text_model, raster=predictors)
    assert result.ok, result.error
    assert any("1 = IMD_Class_1" in line for line in result.log)
    assert set(np.unique(result.outputs["map"].values)) <= {0, 1, 2, 3, 4, 5}


# ── Change 04 step 8: k-NN, Gradient Boosting, Predict Table, Feature Importance ──


@pytest.mark.parametrize("task", ["regression", "classification"])
def test_knn(training: pd.DataFrame, task: str) -> None:
    from sklearn.neighbors import KNeighborsRegressor

    target = "imd_ref" if task == "regression" else "stratum"
    model = ok("model/knn", table=training, target=target, task=task, k=7)["model"]
    assert isinstance(model, ModelBundle)
    assert model.task == task and model.feature_names == BANDS
    assert type(model.estimator).__name__ == "Pipeline"  # standardize=True
    assert model.estimator[-1].n_neighbors == 7
    raw = ok("model/knn", table=training, target="imd_ref", standardize=False, weights="distance")[
        "model"
    ]
    X, y = training[BANDS].to_numpy(), training["imd_ref"].to_numpy()
    expected = KNeighborsRegressor(n_neighbors=5, weights="distance").fit(X, y).predict(X[:5])
    assert np.allclose(raw.estimator.predict(X[:5]), expected)
    too_many = run_builtin("model/knn", table=training, target="imd_ref", k=1000)
    assert "only 150 complete rows" in (too_many.error or "")


@pytest.mark.parametrize("task", ["regression", "classification"])
def test_gradient_boosting(training: pd.DataFrame, predictors: xr.DataArray, task: str) -> None:
    target = "imd_ref" if task == "regression" else "stratum"
    out = ok(
        "model/gradient_boosting", table=training, target=target, task=task, n_iter=30,
        learning_rate=0.2, seed=1,
    )  # fmt: skip
    model = out["model"]
    assert type(model.estimator).__name__.startswith("HistGradientBoosting")
    assert model.estimator.n_iter_ == 30 and model.estimator.learning_rate == 0.2
    again = ok(
        "model/gradient_boosting", table=training, target=target, task=task, n_iter=30,
        learning_rate=0.2, seed=1,
    )["model"]  # fmt: skip
    X = training[BANDS].to_numpy()
    assert np.array_equal(model.estimator.predict(X), again.estimator.predict(X))
    if task == "regression":  # new models work with Predict Raster too
        result = ok("model/predict_raster", model=model, raster=predictors)["map"]
        window = predictors.isel(x=slice(60, 63), y=slice(60, 63)).values
        expected = model.estimator.predict(window.reshape(8, -1).T).reshape(3, 3)
        assert np.allclose(result.values[0, 60:63, 60:63], expected)


def test_predict_table(training: pd.DataFrame) -> None:
    model = ok("model/random_forest", table=training, target="imd_ref", n_trees=10)["model"]
    table = training.copy()
    table.loc[table.index[0], "A03"] = np.nan
    result = run_builtin("model/predict_table", model=model, table=table)
    assert result.ok, result.error
    predicted = result.outputs["predicted"]
    assert list(predicted.columns) == [*table.columns, "prediction"]
    assert np.isnan(predicted["prediction"].iloc[0])
    expected = model.estimator.predict(table[BANDS].iloc[1:].to_numpy())
    assert np.allclose(predicted["prediction"].iloc[1:], expected)
    assert any("1 rows with missing values" in line for line in result.log)
    classifier = ok(
        "model/knn", table=training, target="stratum", task="classification"
    )["model"]  # fmt: skip
    labels = ok("model/predict_table", model=classifier, table=training)["predicted"]
    assert set(labels["prediction"]) <= set(training["stratum"])
    bad = run_builtin(
        "model/predict_table", model=model, table=training.drop(columns=["A01", "A05"])
    )
    assert "the table has no column A01, A05" in (bad.error or "")


def test_feature_importance(training: pd.DataFrame) -> None:
    forest = ok("model/random_forest", table=training, target="imd_ref", n_trees=20)["model"]
    built_in = ok("model/feature_importance", model=forest)["importance"]
    assert list(built_in.columns) == ["feature", "importance"]
    assert set(built_in["feature"]) == set(BANDS)
    assert built_in["importance"].sum() == pytest.approx(1.0)
    assert built_in["importance"].is_monotonic_decreasing
    lookup = dict(zip(BANDS, forest.estimator.feature_importances_, strict=True))
    assert all(lookup[f] == pytest.approx(v) for f, v in built_in.itertuples(index=False))

    knn = ok("model/knn", table=training, target="imd_ref")["model"]
    needs_table = run_builtin("model/feature_importance", model=knn)
    assert "wire a table" in (needs_table.error or "")
    result = run_builtin("model/feature_importance", model=knn, table=training, n_repeats=3)
    assert result.ok, result.error
    perm = result.outputs["importance"]
    assert list(perm.columns) == ["feature", "importance", "std"]
    assert perm["importance"].is_monotonic_decreasing
    assert any("permutation importance on 150 rows" in line for line in result.log)
    from sklearn.inspection import permutation_importance

    direct = permutation_importance(
        knn.estimator, training[BANDS].to_numpy(), training["imd_ref"].to_numpy(),
        n_repeats=3, random_state=42,
    )  # fmt: skip
    top = BANDS[int(np.argmax(direct.importances_mean))]
    assert perm.loc[0, "feature"] == top
