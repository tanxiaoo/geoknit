"""Enable / Disable through the API (change 05, section 5): PATCH and POST
/api/enable, states without a run, Test, undo, the Map Viewer, and Auto."""

import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from geoknit.server.session import Session
from tests.conftest import SYNTHETIC
from tests.server.conftest import collect_until_finished, make_client
from tests.server.test_api import _add, _wire
from tests.server.test_edits_during_run import ADD, SOURCE
from tests.server.test_run_modes import Recorder, _mode

MSG = "input from Reclassify (n4), which is disabled"
DOWNSTREAM = {"n9", "n10", "n13", "n16", "n17", "n19", "n21", "n22", "n24", "n29", "n31", "n32"}


def _session(client: TestClient) -> Session:
    return client.app.state.session  # type: ignore[attr-defined,no-any-return]


def _nodes(client: TestClient) -> dict[str, dict[str, Any]]:
    return client.get("/api/graph").json()["nodes"]  # type: ignore[no-any-return]


def _states(client: TestClient) -> dict[str, str]:
    return {n: v["state"] for n, v in _nodes(client).items()}


def _run(client: TestClient) -> dict[str, Any]:
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()  # the states on connect
        r = client.post("/api/run", json={"mode": "all"})
        assert r.status_code == 202, r.text
        report: dict[str, Any] = collect_until_finished(ws)[-1]["report"]
    _session(client).wait(60)
    return report


def _layers(client: TestClient, viewer: str) -> dict[str, dict[str, Any]]:
    r = client.get(f"/api/map/{viewer}")
    assert r.status_code == 200, r.text
    return {layer["id"]: layer for layer in r.json()["layers"]}


@pytest.fixture(scope="module")
def imd(
    tmp_path_factory: pytest.TempPathFactory, synthetic_data: dict[str, Path]
) -> Iterator[TestClient]:
    """The synthetic workflow, run once (Manual: nothing runs unless asked)."""
    root = tmp_path_factory.mktemp("enable")
    project = root / "project"
    (project / "data").mkdir(parents=True)
    for path in synthetic_data.values():
        shutil.copy(path, project / "data" / path.name)
    shutil.copy(SYNTHETIC / "imd.geoknit", project / "imd.geoknit")
    with make_client(project, root / "home" / "trusted.json") as client:
        client.post("/api/workflow/open", json={"path": "imd.geoknit"})
        client.post("/api/workflow/trust")
        report = _run(client)
        assert report["ok"], report
        yield client


def test_disabling_reclassify_skips_its_downstream_without_a_run(imd: TestClient) -> None:
    r = imd.patch("/api/nodes/n4", json={"enabled": False})
    assert r.status_code == 200, r.text
    assert r.json()["enabled"] is False and r.json()["state"] == "disabled"
    graph = imd.get("/api/graph").json()
    assert not graph["running"]
    states = {n: v["state"] for n, v in graph["nodes"].items()}
    assert states["n4"] == "disabled"
    assert {states[n] for n in DOWNSTREAM} == {"skipped"}
    assert states["n2"] == states["n12"] == states["n26"] == "done"  # not downstream
    assert states["n25"] == "done"  # a Map Viewer skips only the affected layers
    assert graph["nodes"]["n2"]["enabled"] is True
    assert graph["out_of_date"] == 0  # the banner leaves them out
    for nid in ("n9", "n22", "n32"):
        assert imd.get(f"/api/nodes/{nid}/output").json()["error"] == f"skipped: {MSG}"
    assert imd.get("/api/nodes/n4/output").json()["error"] is None

    r = imd.post("/api/run", json={"mode": "test", "node_id": "n9"})  # Test says why
    assert r.status_code == 400 and r.json()["detail"] == MSG
    report = _run(imd)
    assert report["ok"] and report["ran"] == [] and report["cached"] == []
    assert set(report["disabled"]) == DOWNSTREAM | {"n4"}

    r = imd.patch("/api/nodes/n4", json={"enabled": True})
    assert r.status_code == 200 and r.json()["state"] == "out_of_date"
    assert {_states(imd)[n] for n in DOWNSTREAM - {"n24"}} == {"out_of_date"}
    report = _run(imd)
    assert report["ok"] and report["disabled"] == []
    assert {"n4", "n9", "n16", "n17"} <= set(report["cached"])  # the cache key is unchanged
    assert set(_states(imd).values()) == {"done"}


def test_params_nodes_are_refused(imd: TestClient) -> None:
    r = imd.patch("/api/nodes/n1", json={"enabled": False})
    assert r.status_code == 400 and r.json()["detail"] == "Params nodes cannot be disabled"
    r = imd.post("/api/enable", json={"nodes": ["n4", "n22"], "enabled": False})
    assert r.status_code == 400 and r.json()["detail"] == "Params nodes cannot be disabled"
    assert _nodes(imd)["n4"]["enabled"] is True  # nothing changed
    r = imd.patch("/api/nodes/n4", json={"enabled": None})
    assert r.status_code == 400
    assert imd.post("/api/enable", json={"nodes": ["nope"], "enabled": False}).status_code == 404


def test_enable_on_two_nodes_is_one_undo_step(imd: TestClient) -> None:
    r = imd.post("/api/enable", json={"nodes": ["n26", "n31"], "enabled": False})
    assert r.status_code == 200 and r.json() == {"nodes": ["n26", "n31"], "enabled": False}
    nodes = _nodes(imd)
    assert nodes["n26"]["state"] == nodes["n31"]["state"] == "disabled"
    assert nodes["n27"]["state"] == nodes["n32"]["state"] == "skipped"
    saved = imd.get("/api/graph").json()["workflow"]["nodes"]
    assert {n["id"] for n in saved if n.get("enabled") is False} == {"n26", "n31"}

    assert imd.post("/api/undo").status_code == 200
    nodes = _nodes(imd)
    assert nodes["n26"]["enabled"] and nodes["n31"]["enabled"]
    assert nodes["n26"]["state"] == "out_of_date"
    assert imd.post("/api/redo").status_code == 200
    nodes = _nodes(imd)
    assert not nodes["n26"]["enabled"] and not nodes["n31"]["enabled"]
    assert imd.post("/api/undo").status_code == 200
    _run(imd)


def test_map_viewer_with_a_disabled_source(
    imd: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    rec = Recorder(_session(imd), monkeypatch)
    viewer = _add(imd, "param/map")
    for src, port in (("n24", "layer"), ("n12", "raster")):
        assert _wire(imd, src, port, viewer, "layers").status_code == 201  # type: ignore[attr-defined]
    _run(imd)
    assert {v["status"] for v in _layers(imd, viewer).values()} == {"ready"}

    def check(off: str) -> None:
        layers = _layers(imd, viewer)
        assert layers["n24.layer"]["status"] == "disabled", (off, layers)
        assert layers["n24.layer"]["disabled"] is True
        assert layers["n24.layer"]["message"] == "source disabled"
        assert layers["n24.layer"]["key"] is None
        assert layers["n12.raster"]["status"] == "ready" and not layers["n12.raster"]["disabled"]
        assert _states(imd)[viewer] == "done"

    for off in ("n4", "n24"):  # upstream of the Map Layer, then the Map Layer itself
        count = len(rec.of("map_changed"))
        assert imd.patch(f"/api/nodes/{off}", json={"enabled": False}).status_code == 200
        check(off)
        assert {"type": "map_changed", "node": viewer, "viewers": [viewer]} in (
            rec.of("map_changed")[count:]
        )  # an open map redraws without a Run
        assert imd.patch(f"/api/nodes/{off}", json={"enabled": True}).status_code == 200
    _run(imd)
    assert {v["status"] for v in _layers(imd, viewer).values()} == {"ready"}

    assert imd.patch(f"/api/nodes/{viewer}", json={"enabled": False}).status_code == 200
    view = imd.get(f"/api/map/{viewer}").json()
    assert view["disabled"] is True and view["layers"] == []
    assert _states(imd)[viewer] == "disabled"
    assert imd.get(f"/api/map/{viewer}/inspect?lon=9.19&lat=45.46").json()["layers"] == []
    assert imd.patch(f"/api/nodes/{viewer}", json={"enabled": True}).status_code == 200
    assert imd.get(f"/api/map/{viewer}").json()["disabled"] is False
    assert imd.delete(f"/api/nodes/{viewer}").status_code == 204


def test_a_read_only_workflow_refuses_it(client: TestClient, project: Path) -> None:
    shutil.copy(SYNTHETIC / "imd.geoknit", project / "imd.geoknit")
    view = client.post("/api/workflow/open", json={"path": "imd.geoknit"}).json()
    assert view["trusted"] is False
    assert client.patch("/api/nodes/n4", json={"enabled": False}).status_code == 403
    assert client.post("/api/enable", json={"nodes": ["n4"], "enabled": False}).status_code == 403


@pytest.mark.usefixtures("auto_runs")
def test_in_auto_enabling_again_runs_from_the_cache(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = _session(client)
    rec = Recorder(session, monkeypatch)
    _mode(client, "manual")
    a = _add(client, "inline", source=SOURCE.replace("pause = 0.5", "pause = 0"))
    b = _add(client, "inline", source=ADD.replace("pause = 0.5", "pause = 0"))
    assert _wire(client, a, "y", b, "x").status_code == 201  # type: ignore[attr-defined]
    _mode(client, "auto")  # counts as an edit: the auto run follows the wait
    rec.wait("run_finished")
    assert set(rec.finished()[0]["report"]["ran"]) == {a, b}

    assert client.patch(f"/api/nodes/{a}", json={"enabled": False}).status_code == 200
    assert _states(client) == {a: "disabled", b: "skipped"}
    assert client.patch(f"/api/nodes/{a}", json={"enabled": True}).status_code == 200
    rec.wait("run_finished", 2)
    second = rec.finished()[1]
    assert second["auto"] is True and second["report"]["ok"]
    assert set(second["report"]["cached"]) == {a, b} and second["report"]["ran"] == []
    assert _states(client) == {a: "done", b: "done"}


def test_disabling_the_running_node_keeps_it_disabled(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A disable during a run is an edit (change 05, section 3): the running node
    finishes, its result is cached, and it and its downstream stay off."""
    session = _session(client)
    rec = Recorder(session, monkeypatch)
    a = _add(client, "inline", source=SOURCE)
    b = _add(client, "inline", source=ADD.replace("pause = 0.5", "pause = 0"))
    assert _wire(client, a, "y", b, "x").status_code == 201  # type: ignore[attr-defined]
    assert client.post("/api/run", json={}).status_code == 202
    rec.wait("started", node=a)
    assert client.patch(f"/api/nodes/{a}", json={"enabled": False}).status_code == 200
    assert _states(client)[a] == "disabled"  # at once, while it still runs
    rec.wait("run_finished")
    report = rec.finished()[0]["report"]
    assert report["ok"] and report["superseded"] == [b], report
    assert _states(client) == {a: "disabled", b: "skipped"}
    # its result arrives stale, and a ``states`` event right after keeps it disabled
    with rec._cond:
        events = [m for _, m in rec.events]
    i = next(i for i, m in enumerate(events) if m["type"] == "done" and m["node"] == a)
    assert events[i]["stale"] is True
    after = events[i + 1]
    assert after["type"] == "states", events[i:]
    assert after["states"][a] == "disabled" and after["states"][b] == "skipped"
    assert client.patch(f"/api/nodes/{a}", json={"enabled": True}).status_code == 200
    assert client.post("/api/run", json={}).status_code == 202
    rec.wait("run_finished", 2)
    assert rec.finished()[1]["report"]["cached"] == [a]
