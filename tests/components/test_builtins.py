"""Every built-in component file parses and sits in the folder of its category."""

from pathlib import Path

import pytest

from geoknit.components.registry import BUILTIN_DIR
from geoknit.core.component import parse_component

FILES = sorted(p for p in BUILTIN_DIR.glob("*/*.py") if not p.name.startswith("_"))

EXPECTED = {
    "params": {"point", "polyline", "polygon", "bounding_box"},
    "maths": {
        "add",
        "subtract",
        "multiply",
        "divide",
        "greater_than",
        "less_than",
        "equal",
        "and",
        "or",
        "not",
        "expression",
        "power",
        "modulo",
        "round",
        "min_max",
        "remap",
    },
    "sets": {
        "list_item",
        "list_length",
        "sort_list",
        "reverse_list",
        "series",
        "merge_lists",
        "concatenate",
        "format",
        "split_text",
    },
    "raster": {
        "read_raster",
        "write_raster",
        "build_multiband",
        "band_select",
        "rename_bands",
        "raster_calculator",
        "reclassify",
        "clip",
        "align_raster",
        "reproject_raster",
        "zonal_statistics",
        "rasterize",
        "polygonize",
    },
    "vector": {
        "read_vector",
        "write_vector",
        "reproject",
        "centroid",
        "random_points_in_polygon",
        "buffer",
        "clip",
        "difference",
        "intersection",
        "vertices",
        "dissolve",
        "simplify",
        "convex_hull",
        "area_length",
        "union",
        "spatial_join",
    },
    "table": {
        "read_table",
        "write_table",
        "add_row",
        "delete_rows",
        "select_rows",
        "sort_rows",
        "select_columns",
        "add_column",
        "join",
        "attributes",
        "sample_rows",
        "rename_columns",
        "delete_columns",
        "merge_rows",
        "group_summarize",
        "table_to_points",
    },
    "sampling": {"stratified_sample", "random_sample", "split_points", "extract_values"},
    "model": {
        "random_forest",
        "svm",
        "knn",
        "gradient_boosting",
        "predict_raster",
        "predict_table",
        "feature_importance",
    },
    "validation": {"regression_accuracy", "confusion_matrix", "area_adjusted_accuracy"},
    "script": {"python"},
}


def test_all_spec_components_exist() -> None:
    found: dict[str, set[str]] = {}
    for p in FILES:
        found.setdefault(p.parent.name, set()).add(p.stem)
    assert found == EXPECTED


@pytest.mark.parametrize("path", FILES, ids=lambda p: f"{p.parent.name}/{p.stem}")
def test_builtin_parses(path: Path) -> None:
    spec = parse_component(path.read_text(encoding="utf-8"))
    assert spec.category.lower() == path.parent.name
    assert spec.description
    assert spec.icon
    assert spec.outputs


def test_every_builtin_has_a_test() -> None:
    tests = "\n".join(
        p.read_text(encoding="utf-8") for p in Path(__file__).parent.glob("test_*.py")
    )
    untested = [
        f"{p.parent.name}/{p.stem}" for p in FILES if f'"{p.parent.name}/{p.stem}"' not in tests
    ]
    assert not untested
