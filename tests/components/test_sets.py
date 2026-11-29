"""Sets tab: List Item, List Length, Sort List, Series, Format (change 04 step 2)."""

from __future__ import annotations

import runpy
from pathlib import Path

import pytest

from geoknit.components.registry import default_registry
from geoknit.core.component import PRINT_PORT, parse_component, run_component
from geoknit.core.executor import InProcessExecutor
from geoknit.core.export import export_script
from geoknit.core.graph import PARAM_PANEL, PARAM_SLIDER, PARAM_TEXT, Graph, GraphError
from tests.components.test_maths import _with_inputs
from tests.components.util import ok, run_builtin

# ── List Item ──


def test_list_item_positions() -> None:
    items = ["a", "b", "c"]
    assert ok("sets/list_item", items=items)["item"] == "a"
    assert ok("sets/list_item", items=items, index=1)["item"] == "b"
    assert ok("sets/list_item", items=items, index=-1)["item"] == "c"
    assert ok("sets/list_item", items=items, index=-3)["item"] == "a"
    assert ok("sets/list_item", items=items, index=2.0)["item"] == "c"
    assert ok("sets/list_item", items=items, index=4, wrap=True)["item"] == "b"
    assert ok("sets/list_item", items=items, index=-4, wrap=True)["item"] == "c"


@pytest.mark.parametrize(
    ("items", "index", "message"),
    [
        (["a", "b", "c"], 3, "index 3 is out of range for a list of 3 (0..2, or -3..-1"),
        (["a", "b", "c"], -4, "index -4 is out of range"),
        (["a"], 0.5, "index must be a whole number, not 0.5"),
        ([], 0, "the list is empty"),
    ],
)
def test_list_item_errors(items: list[str], index: float, message: str) -> None:
    result = run_builtin("sets/list_item", items=items, index=index)
    assert not result.ok and message in str(result.error)


def _read_raster(g: Graph, path: Path) -> str:
    registry = default_registry(packs=False)
    text = g.add_component(PARAM_TEXT).id
    g.set_value(text, str(path))
    read = g.add_component("builtin/raster/read_raster", registry).id
    g.add_wire(text, "value", read, "path")
    return read


def test_list_item_minus_one_keeps_the_raster_type(synthetic_data: dict[str, Path]) -> None:
    """List Item -1 of a list of Rasters is one Raster, wired on as a Raster."""
    registry = default_registry(packs=False)
    g = Graph()
    first = _read_raster(g, synthetic_data["predictors"])
    last = _read_raster(g, synthetic_data["imd"])
    pick = g.add_component("builtin/sets/list_item", registry).id
    assert g.output_type(pick, "item") is None  # unresolved before anything is wired
    g.add_wire(first, "raster", pick, "items")
    g.add_wire(last, "raster", pick, "items")
    g.set_setting(pick, "index", -1)
    assert g.output_type(pick, "item") == "Raster"
    assert not g.output_is_list(pick, "item")

    # it wires into a Raster input, and not into a Vector one
    bands = g.add_component("builtin/raster/band_select", registry).id
    g.add_wire(pick, "item", bands, "raster")
    reproject = g.add_component("builtin/vector/reproject", registry).id
    with pytest.raises(GraphError, match="Raster can't connect to Vector"):
        g.add_wire(pick, "item", reproject, "vector")
    # wires of another type into the same list are refused
    with pytest.raises(GraphError, match='all wires into "items" must have the same type'):
        g.add_wire(g.add_component(PARAM_TEXT).id, "value", pick, "items")

    ex = InProcessExecutor(g)
    ex.run()
    assert pick not in ex.errors, ex.errors.get(pick)
    item = ex.output(pick, "item")
    assert type(item).__name__ == "DataArray"
    assert item.shape == ex.output(last, "raster").shape
    assert item.attrs.get("long_name") == ex.output(last, "raster").attrs.get("long_name")


# ── List Length ──


def test_list_length() -> None:
    assert ok("sets/list_length", items=[3, 1, 2])["length"] == 3
    assert ok("sets/list_length", items=[])["length"] == 0


# ── Sort List ──


def test_sort_list() -> None:
    assert ok("sets/sort_list", items=[3, 1.5, 2])["sorted"] == [1.5, 2, 3]
    assert ok("sets/sort_list", items=[3, 1, 2], reverse=True)["sorted"] == [3, 2, 1]
    assert ok("sets/sort_list", items=["b", "a", "c"])["sorted"] == ["a", "b", "c"]
    assert ok("sets/sort_list", items=[])["sorted"] == []


@pytest.mark.parametrize(
    ("items", "message"),
    [
        ([1, "a"], "cannot sort Numbers and Text together"),
        ([True, False], "sorts Numbers or Text only, not Boolean"),
        ([float("nan"), 1.0], "NaN"),
    ],
)
def test_sort_list_errors(items: list[object], message: str) -> None:
    result = run_builtin("sets/sort_list", items=items)
    assert not result.ok and message in str(result.error)


def test_sort_list_refuses_rasters(synthetic_data: dict[str, Path]) -> None:
    raster = ok("raster/read_raster", path=str(synthetic_data["imd"]))["raster"]
    result = run_builtin("sets/sort_list", items=[raster, raster])
    assert not result.ok and "not DataArray" in str(result.error)


# ── Series ──


def test_series() -> None:
    assert ok("sets/series")["values"] == list(range(10))
    assert ok("sets/series", start=1, step=0.5, count=4)["values"] == [1, 1.5, 2, 2.5]
    assert ok("sets/series", start=5, step=-2, count=3)["values"] == [5, 3, 1]
    assert ok("sets/series", count=0)["values"] == []
    for count in (-1, 2.5):
        result = run_builtin("sets/series", count=count)
        assert not result.ok and "count must be a whole number" in str(result.error)
    result = run_builtin("sets/series", count=10**9)  # a wired count beyond the slider
    assert not result.ok and "count can be at most 100000" in str(result.error)


# ── Format ──


def test_format_with_the_starting_input() -> None:
    assert ok("sets/format", a="imd", template="{a}.tif")["text"] == "imd.tif"
    assert ok("sets/format", a="imd", template="{a:>5}|{{a}}")["text"] == "  imd|{a}"


def test_format_names_a_missing_input() -> None:
    result = run_builtin("sets/format", a="imd")  # the default template also uses {b}
    assert not result.ok
    assert 'the template uses {b} but there is no input "b" (inputs: a)' in str(result.error)


@pytest.mark.parametrize(
    ("template", "message"),
    [
        ("{}", "write the input name in the braces"),
        ("{a.upper}", "write only an input name"),
        ("{a", "the template is not valid"),
        ("{a:d}", "cannot fill the template"),
        ("{a:{a.__class__}}", "write only an input name"),
        ("{a:>{a.__len__}}", "write only an input name"),
        ("{a:>{b}}", 'no input "b"'),
        ("{a:{}}", "write the input name in the braces"),
        ("{a:>99999999}", "widths and precisions are at most 1000"),
        ("{a:.5000}", "widths and precisions are at most 1000"),
    ],
)
def test_format_errors(template: str, message: str) -> None:
    result = run_builtin("sets/format", a="x", template=template)
    assert not result.ok and message in str(result.error)


def test_format_caps_a_width_given_by_an_input() -> None:
    ports = [{"name": "a", "type": "Text"}, {"name": "w", "type": "Number"}]
    spec = parse_component(_with_inputs("sets/format", ports, template="{a:>{w}}"))
    run = run_component(spec, {"a": "x", "w": 3}, filename="<f>", print_port=PRINT_PORT)
    assert run.ok and run.outputs["text"] == "  x"
    run = run_component(spec, {"a": "x", "w": 10**8}, filename="<f>", print_port=PRINT_PORT)
    assert not run.ok and "at most 1000" in str(run.error)


def test_format_sees_inputs_the_user_added() -> None:
    source = _with_inputs(
        "sets/format",
        [{"name": "a", "type": "Text"}, {"name": "b", "type": "Number"}],
    )
    spec = parse_component(source)
    assert list(spec.inputs) == ["a", "b"]
    result = run_component(spec, {"a": "imd", "b": 2024}, print_port=PRINT_PORT)
    assert result.ok, result.error
    assert result.outputs["text"] == "imd_2024.tif"
    # a Number input keeps its number formatting
    spec = parse_component(
        _with_inputs(
            "sets/format",
            [{"name": "a", "type": "Text"}, {"name": "r2", "type": "Number"}],
            template="{a}: r2 = {r2:.3f}",
        )
    )
    result = run_component(spec, {"a": "rf", "r2": 0.87654}, print_port=PRINT_PORT)
    assert result.ok and result.outputs["text"] == "rf: r2 = 0.877"


# ── export ──


def test_maths_and_sets_export_to_the_same_values(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sort List's ``sorted`` output and the keyword-named files (and, or, not)
    survive the export, which wraps each component's code in a function."""
    registry = default_registry(packs=False)
    g = Graph()

    def add(ref: str, **settings: object) -> str:
        nid = g.add_component(f"builtin/{ref}", registry).id
        for name, value in settings.items():
            g.set_setting(nid, name, value)
        return nid

    def panel(src: str, port: str) -> str:
        nid = g.add_component(PARAM_PANEL).id
        g.add_wire(src, port, nid, "data")
        return nid

    slider = g.add_component(PARAM_SLIDER).id
    g.set_value(slider, 3)
    times = add("maths/multiply", b=4)
    g.add_wire(slider, "value", times, "a")
    above = add("maths/greater_than", b=10)
    g.add_wire(times, "result", above, "a")
    flipped = add("maths/not")
    g.add_wire(above, "result", flipped, "a")
    both = add("maths/and")
    g.add_wire(above, "result", both, "a")
    g.add_wire(flipped, "result", both, "b")
    either = add("maths/or")
    g.add_wire(above, "result", either, "a")
    g.add_wire(flipped, "result", either, "b")
    expr = add("maths/expression")
    g.add_wire(times, "result", expr, "a")
    g.add_wire(slider, "value", expr, "b")
    series = add("sets/series", start=2, step=3, count=4)
    ordered = add("sets/sort_list", reverse=True)
    g.add_wire(series, "values", ordered, "items")
    last = add("sets/list_item", index=-1)
    g.add_wire(ordered, "sorted", last, "items")
    length = add("sets/list_length")
    g.add_wire(ordered, "sorted", length, "items")
    text = g.add_component(PARAM_TEXT).id
    g.set_value(text, "imd")
    fmt = add("sets/format", template="{a}.tif")
    g.add_wire(text, "value", fmt, "a")
    ports = [
        (above, "result"), (both, "result"), (either, "result"), (expr, "result"),
        (ordered, "sorted"), (last, "item"), (length, "length"), (fmt, "text"),
    ]  # fmt: skip
    panels = [panel(n, p) for n, p in ports]

    ex = InProcessExecutor(g)
    assert ex.run().ok, ex.errors
    expected = {p: ex.output(p, "data") for p in panels}
    assert list(expected.values()) == [True, False, True, 27, [11, 8, 5, 2], 2, 4, "imd.tif"]

    path = tmp_path / "exported.py"
    path.write_text(export_script(g).script, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert runpy.run_path(str(path))["main"]() == expected


# ── Reverse List, Merge Lists, Concatenate, Split Text (0.1.x) ──


def test_reverse_and_merge_lists() -> None:
    assert ok("sets/reverse_list", items=[1, 2, 3])["reversed"] == [3, 2, 1]
    assert ok("sets/reverse_list", items=[])["reversed"] == []
    assert ok("sets/merge_lists", items=["a", "b", "c"])["merged"] == ["a", "b", "c"]


def test_merge_lists_merges_wires_and_refuses_mixed_types() -> None:
    registry = default_registry(packs=False)
    g = Graph()
    merge = g.add_component("builtin/sets/merge_lists", registry).id
    for value in ("a", "b"):
        node = g.add_component(PARAM_TEXT).id
        g.set_value(node, value)
        g.add_wire(node, "value", merge, "items")
    assert g.output_type(merge, "merged") == "Text"
    panel = g.add_component(PARAM_PANEL).id
    g.add_wire(merge, "merged", panel, "data")
    ex = InProcessExecutor(g)
    assert ex.run().ok, ex.errors
    assert ex.output(panel, "data") == ["a", "b"]
    with pytest.raises(GraphError, match='all wires into "items" must have the same type'):
        g.add_wire(g.add_component(PARAM_SLIDER).id, "value", merge, "items")


def test_concatenate() -> None:
    assert ok("sets/concatenate", parts=["imd", "2024", "v2"])["text"] == "imd2024v2"
    assert ok("sets/concatenate", parts=["a", "b"], separator=", ")["text"] == "a, b"
    assert ok("sets/concatenate", parts=[])["text"] == ""
    result = run_builtin("sets/concatenate", parts=["a", 2])
    assert not result.ok and "parts" in str(result.error)


def test_split_text() -> None:
    assert ok("sets/split_text", text="IMD, cls ,id")["parts"] == ["IMD", "cls", "id"]
    assert ok("sets/split_text", text="a, b", strip=False)["parts"] == ["a", " b"]
    assert ok("sets/split_text", text="a,,b")["parts"] == ["a", "", "b"]
    assert ok("sets/split_text", text="a_b_c", separator="_")["parts"] == ["a", "b", "c"]
    assert ok("sets/split_text", text=" a  b	c ", separator="")["parts"] == ["a", "b", "c"]
    assert ok("sets/split_text", text="")["parts"] == []
