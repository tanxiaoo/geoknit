"""Enable / Disable in the engine (change 05, section 5): states, plans, the
workflow file, undo through ``apply_dict``, the in-process executor and export."""

import json
from pathlib import Path

import pytest

from geoknit.components.registry import default_registry
from geoknit.core.executor import InProcessExecutor
from geoknit.core.export import export_script
from geoknit.core.graph import PARAM_LAYER, PARAM_MAP, PARAM_SLIDER, PARAM_TEXT, Graph, GraphError
from geoknit.core.solver import (
    DISABLED,
    DONE,
    OUT_OF_DATE,
    RUN_TEST,
    RUN_TO_NODE,
    SKIPPED,
    STATES,
    Solver,
)
from geoknit.core.workflow import (
    apply_dict,
    dumps,
    graph_from_dict,
    graph_to_dict,
    load_workflow,
    save_workflow,
)
from tests.conftest import SYNTHETIC
from tests.core.test_export import _run_script, _text_graph

MSG = "input from Length (n4), which is disabled"


def test_disabled_is_a_state() -> None:
    assert DISABLED == "disabled" and DISABLED in STATES


def test_disabling_skips_the_downstream_at_once() -> None:
    g, ids = _text_graph()  # n3 Repeat → n4 Length → n5 Half → n6 Repeat → n8 Panel
    ex = InProcessExecutor(g)
    assert ex.run().ok
    s = ex.solver
    g.set_enabled("n4", False)
    assert s.states["n4"] == DISABLED
    assert {s.states[n] for n in ("n5", "n6", "n8")} == {SKIPPED}
    assert s.states["n3"] == DONE and s.states[ids["p1"]] == DONE
    assert s.disabled_message("n6") == MSG and s.disabled_message("n4") is None
    assert s.out_of_date_count == 0 and s.plan() == [] and s.auto_plan() == []
    assert "n6" not in s.plan(RUN_TO_NODE, "n6")
    with pytest.raises(GraphError, match=r"input from Length \(n4\), which is disabled"):
        s.plan(RUN_TEST, "n6")
    with pytest.raises(GraphError, match=r"Length \(n4\) is disabled"):
        s.plan(RUN_TEST, "n4")

    report = ex.run()
    assert report.ok and report.ran == [] and report.disabled == ["n4", "n5", "n6", "n8"]

    g.set_enabled("n4", True)  # enabling again: out of date, and the cache key is unchanged
    assert {s.states[n] for n in ("n4", "n5", "n6", "n8")} == {OUT_OF_DATE}
    assert s.plan() == ["n4", "n5", "n6", "n8"]
    assert ex.run().ok


def test_the_nearest_disabled_node_is_named() -> None:
    g, _ = _text_graph()
    s = Solver(g)
    g.set_enabled("n4", False)
    g.set_enabled("n5", False)
    assert s.states["n5"] == DISABLED
    assert s.disabled_message("n6") == "input from Half (n5), which is disabled"
    g.set_enabled("n5", True)
    assert s.states["n5"] == SKIPPED and s.disabled_message("n6") == MSG


def test_params_nodes_cannot_be_disabled() -> None:
    g = Graph()
    for kind in (PARAM_TEXT, PARAM_SLIDER):
        nid = g.add_component(kind).id
        with pytest.raises(GraphError, match="Params nodes cannot be disabled"):
            g.set_enabled(nid, False)
    for kind in (PARAM_LAYER, PARAM_MAP):  # view nodes can be
        nid = g.add_component(kind).id
        g.set_enabled(nid, False)
        assert not g.nodes[nid].enabled


def test_a_map_viewer_is_not_skipped_by_a_disabled_source() -> None:
    g, _ = _text_graph()
    s = Solver(g)
    layer = g.add_component(PARAM_LAYER).id
    viewer = g.add_component(PARAM_MAP).id
    g.add_wire(layer, "layer", viewer, "layers")
    g.set_enabled(layer, False)
    assert s.states[layer] == DISABLED and s.states[viewer] == DONE
    g.set_enabled(viewer, False)
    assert s.states[viewer] == DISABLED


def test_enabled_false_is_saved_only_when_disabled(tmp_path: Path) -> None:
    registry = default_registry(tmp_path / "none", packs=False)
    g = load_workflow(SYNTHETIC / "imd.geoknit", registry)
    g.set_enabled("n4", False)
    first = tmp_path / "a.geoknit"
    save_workflow(g, first)
    data = json.loads(first.read_text(encoding="utf-8"))
    flags = {n["id"]: n.get("enabled") for n in data["nodes"] if "enabled" in n}
    assert flags == {"n4": False}

    again = load_workflow(first, registry)
    assert not again.nodes["n4"].enabled and Solver(again).states["n4"] == DISABLED
    second = tmp_path / "b.geoknit"
    save_workflow(again, second)
    assert second.read_bytes() == first.read_bytes()

    again.set_enabled("n4", True)
    save_workflow(again, second)
    assert second.read_bytes() == (SYNTHETIC / "imd.geoknit").read_bytes()


def test_a_params_node_saved_as_disabled_is_refused() -> None:
    g = Graph()
    g.add_component(PARAM_TEXT)
    data = graph_to_dict(g)
    data["nodes"][0]["enabled"] = False
    with pytest.raises(ValueError, match="Params nodes cannot be disabled"):
        graph_from_dict(data)


def test_apply_dict_handles_a_change_of_enabled_alone() -> None:
    """Undo and redo of a disable: only ``enabled`` differs, and it changes results."""
    g, _ = _text_graph()
    ex = InProcessExecutor(g)
    assert ex.run().ok
    before = json.loads(dumps(graph_to_dict(g)))
    g.set_enabled("n4", False)
    after = json.loads(dumps(graph_to_dict(g)))

    apply_dict(g, before)  # undo
    assert g.nodes["n4"].enabled
    assert ex.solver.states["n3"] == DONE  # upstream untouched
    assert {ex.solver.states[n] for n in ("n4", "n5", "n6", "n8")} == {OUT_OF_DATE}
    apply_dict(g, after)  # redo
    assert not g.nodes["n4"].enabled and ex.solver.states["n4"] == DISABLED


def test_export_comments_out_a_disabled_node_and_its_downstream(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    g, ids = _text_graph()
    g.set_enabled("n4", False)
    result = export_script(g)
    assert result.warnings == ["n4 Length is disabled: it and 3 nodes downstream are commented out"]
    script = result.script
    lines = script.splitlines()
    assert "# def n04_length(text):" in lines
    assert "# def n05_half(x):" in lines and "# def n06_repeat(text):" in lines
    assert "    # n04_n = n04_length(text=n03_repeated)" in lines
    assert "def n03_repeat(text, times):" in lines  # upstream stays
    assert any(line.startswith("N02_") for line in lines)  # the slider constant stays
    assert '_panel("n8"' not in script  # a Panel downstream prints nothing
    panels = _run_script(script, tmp_path, monkeypatch)
    assert panels == {ids["p1"]: "ab-ab-ab"}
