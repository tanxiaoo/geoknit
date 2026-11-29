"""The examples in docs/writing-components.md parse and run."""

import re
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rioxarray

from geoknit.core.component import HEADER_MARK, parse_component, run_component
from geoknit.core.settings_edit import set_ports, set_setting
from geoknit.helpers import RASTER_CHUNKS
from tests.conftest import ROOT

GUIDE = ROOT / "docs" / "writing-components.md"


def _components() -> list[str]:
    blocks = re.findall(r"```python\n(.*?)```", GUIDE.read_text(encoding="utf-8"), re.S)
    return [b for b in blocks if b.startswith(f"# {HEADER_MARK}")]


def test_every_component_in_the_guide_parses() -> None:
    sources = _components()
    assert sources, "the guide has no complete component"
    for source in sources:
        parse_component(source)


def test_the_first_example_runs(synthetic_data: dict[str, Path]) -> None:
    spec = parse_component(_components()[0])
    assert spec.name == "Normalized Difference"
    raster = rioxarray.open_rasterio(
        synthetic_data["predictors"], chunks=dict(RASTER_CHUNKS), masked=True
    )
    result = run_component(spec, {"raster": raster})
    assert result.ok, result.error
    index = result.outputs["index"]
    assert index.sizes["band"] == 1 and index.attrs["long_name"] == ("index",)
    assert index.rio.crs == raster.rio.crs
    a, b = raster.sel(band=8).values, raster.sel(band=4).values
    expected = (a - b) / (a + b)
    np.testing.assert_allclose(index.values[0], expected, rtol=1e-6, equal_nan=True)
    assert result.log == ["(A07 - A03) / (A07 + A03)"]


def _component(name: str) -> str:
    """The guide's component called ``name``."""
    found = [s for s in _components() if parse_component(s).name == name]
    assert len(found) == 1, f"the guide has {len(found)} components called {name}"
    return found[0]


def test_the_table_or_vector_example_follows_its_input(synthetic_data: dict[str, Path]) -> None:
    """Change 04 step 6: `[Table, Vector]` + `like:` gives back what came in."""
    spec = parse_component(_component("First Rows"))
    assert spec.inputs["data"].types == ("Table", "Vector")
    assert spec.outputs["first"].like == "data"
    points = gpd.read_file(synthetic_data["reference"])
    result = run_component(spec, {"data": points, "n": 5}, output_types={"first": "Vector"})
    assert result.ok, result.error
    first = result.outputs["first"]
    assert isinstance(first, gpd.GeoDataFrame) and len(first) == 5
    assert first.crs == points.crs
    assert list(first.columns) == list(points.columns)
    assert result.log == [f"kept 5 of {len(points)} rows"]

    table = pd.DataFrame(points.drop(columns="geometry"))
    result = run_component(spec, {"data": table}, output_types={"first": "Table"})
    assert result.ok, result.error
    first = result.outputs["first"]
    assert not isinstance(first, gpd.GeoDataFrame) and len(first) == 10  # the setting n = 10


def test_the_editable_ports_example_sees_added_inputs(synthetic_data: dict[str, Path]) -> None:
    """Change 04 step 6: an input added in Settings › Inputs reaches the code via INPUTS."""
    source = _component("Weighted Sum")
    spec = parse_component(source)
    assert spec.ports is not None and list(spec.inputs) == ["a", "b"]
    added = set_ports(
        source,
        [
            {"name": "a", "type": "Raster"},
            {"name": "slope", "type": "Raster"},
            {"name": "c", "type": "Number"},
        ],
        [{"name": "total", "type": "Raster"}],
    )
    added = set_setting(added, "weights", "a=2, slope=1, c=0.5")
    spec = parse_component(added)
    assert list(spec.inputs) == ["a", "slope", "c"]
    predictors = rioxarray.open_rasterio(
        synthetic_data["predictors"], chunks=dict(RASTER_CHUNKS), masked=True
    )
    a, slope = predictors.sel(band=[1]), predictors.sel(band=[2])
    result = run_component(spec, {"a": a, "slope": slope, "c": 10})
    assert result.ok, result.error
    total = result.outputs["total"]
    assert hasattr(total.data, "dask")  # still lazy
    assert total.rio.crs == predictors.rio.crs and total.sizes["band"] == 1
    expected = 2 * a.values + slope.values + 0.5 * 10
    np.testing.assert_allclose(total.values, expected, rtol=1e-6, equal_nan=True)
    # newer dask/xarray may add warning lines to the log; the printed line is what counts
    assert "2 × a + 1 × slope + 0.5 × c" in result.log

    result = run_component(spec, {"a": predictors, "slope": slope, "c": 1})
    assert not result.ok and '"a" has 8 bands' in str(result.error)
