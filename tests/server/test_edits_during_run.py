"""Edits during a run (change 05, section 3): the run works on a snapshot, edits
apply at once, superseded nodes are not run, results pass a key check."""

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from geoknit.core.cache import DiskCache, compute_keys
from geoknit.server.session import Session
from tests.server.conftest import collect_until_finished
from tests.server.test_api import _add, _wire

BUSY = "A run is active: stop it or wait for it to finish"
SUPERSEDED = "skipped: changed during the run"

SOURCE = """\
# geoknit: component
# name: Slow Source
# category: Script
# outputs:
#   y: Number

# --- settings ---
k = 1
pause = 0.5

# --- code ---
import time
print("slow start")
time.sleep(pause)
y = k
"""

ADD = """\
# geoknit: component
# name: Slow Add
# category: Script
# inputs:
#   x: Number
# outputs:
#   y: Number

# --- settings ---
k = 1
pause = 0.5

# --- code ---
import time
print("slow start")
time.sleep(pause)
y = x + k
"""


def _session(client: TestClient) -> Session:
    return client.app.state.session  # type: ignore[attr-defined,no-any-return]


def _wait_for(ws: Any, kind: str, node: str) -> list[dict[str, Any]]:
    """Events up to the first ``kind`` event of ``node``."""
    seen = []
    while True:
        msg = ws.receive_json()
        seen.append(msg)
        if msg["type"] == kind and msg.get("node") == node:
            return seen
        assert msg["type"] != "run_finished", f"the run ended before {kind} of {node}: {seen}"


def _states(client: TestClient) -> dict[str, str]:
    return {n: v["state"] for n, v in client.get("/api/graph").json()["nodes"].items()}


def _chain(client: TestClient, pause: float = 0.5) -> tuple[str, str, str]:
    """Slow Source → Slow Add → Slow Add."""
    a = _add(client, "inline", source=SOURCE.replace("pause = 0.5", f"pause = {pause}"))
    b = _add(client, "inline", source=ADD.replace("pause = 0.5", f"pause = {pause}"))
    c = _add(client, "inline", source=ADD.replace("pause = 0.5", f"pause = {pause}"))
    assert _wire(client, a, "y", b, "x").status_code == 201  # type: ignore[attr-defined]
    assert _wire(client, b, "y", c, "x").status_code == 201  # type: ignore[attr-defined]
    return a, b, c


def _run(client: TestClient, ws: Any, **body: Any) -> dict[str, Any]:
    r = client.post("/api/run", json=body)
    assert r.status_code == 202, r.text
    return r.json()


def _run_all(client: TestClient) -> tuple[list[str], dict[str, Any]]:
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()
        plan = _run(client, ws)["plan"]
        report = collect_until_finished(ws)[-1]["report"]
    return plan, report


def test_setting_change_of_the_running_node(client: TestClient, project: Path) -> None:
    session = _session(client)
    a, b, c = _chain(client)
    old_key = compute_keys(session.graph, session.base_dir).nodes[b]
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()
        _run(client, ws)
        _wait_for(ws, "log", b)  # b's code is running
        r = client.patch(f"/api/nodes/{b}", json={"settings": {"k": 2}})
        assert r.status_code == 200, r.text
        assert _states(client)[b] == "running"  # an edit leaves the running node's state
        events = collect_until_finished(ws)
    done_b = next(e for e in events if e["type"] == "done" and e["node"] == b)
    assert done_b["stale"] is True
    report = events[-1]["report"]
    assert report["ok"] and report["ran"] == [a, b] and report["superseded"] == [c]
    states = _states(client)
    assert states[a] == "done" and states[b] == "out_of_date" and states[c] == "never_run"
    assert SUPERSEDED in client.get(f"/api/nodes/{c}/output").json()["log"]
    assert old_key is not None
    assert DiskCache(project / ".geoknit" / "cache").has(old_key)  # the old result stays

    plan, report = _run_all(client)
    assert plan == [b, c] and report["ok"] and report["ran"] == [b, c]
    assert client.get(f"/api/nodes/{c}/output").json()["outputs"]["y"] == "4"  # 1 + 2 + 1


SLOW_ERROR = """# geoknit: component
# name: Slow Error
# category: Script
# outputs:
#   y: Number

# --- settings ---
k = 1

# --- code ---
import time
print("slow start")
time.sleep(1)
raise ValueError("boom")
"""


def test_error_of_a_node_changed_while_it_runs_stays_out_of_date(client: TestClient) -> None:
    """A component error whose node's key changed meanwhile: the Output shows the
    error, the node stays out of date, and the event says so (``stale``)."""
    a = _add(client, "inline", source=SLOW_ERROR)
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()
        _run(client, ws)
        _wait_for(ws, "log", a)
        assert client.patch(f"/api/nodes/{a}", json={"settings": {"k": 2}}).status_code == 200
        events = collect_until_finished(ws)
    i = next(i for i, e in enumerate(events) if e["type"] == "error" and e["node"] == a)
    assert events[i]["stale"] is True and "boom" in events[i]["traceback"]
    after = events[i + 1]  # right after it, so the browser shows the right state
    assert after["type"] == "states" and after["states"][a] == "out_of_date", events[i:]
    assert _states(client) == {a: "out_of_date"}
    assert "boom" in client.get(f"/api/nodes/{a}/output").json()["error"]


def test_delete_the_running_node_then_undo(client: TestClient) -> None:
    a, b, c = _chain(client, pause=1.5)
    panel = _add(client, "param/panel")
    _wire(client, c, "y", panel, "data")
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()
        _run(client, ws)
        _wait_for(ws, "log", b)
        assert client.delete(f"/api/nodes/{b}").status_code == 204
        assert b not in client.get("/api/graph").json()["nodes"]
        assert client.post("/api/undo").status_code == 200
        graph = client.get("/api/graph").json()
        assert b in graph["nodes"] and graph["running"]  # restored while b still runs
        events = collect_until_finished(ws)
    report = events[-1]["report"]
    assert "error" not in events[-1] and report["ok"] and not report["failed"]
    assert report["superseded"] == [c, panel]
    assert not any(e["type"] == "started" and e["node"] in (c, panel) for e in events)
    states = _states(client)
    assert states[b] == "done"  # back with the key it ran with
    assert states[c] == "never_run" and states[panel] == "never_run"
    wires = client.get("/api/graph").json()["workflow"]["wires"]
    assert {"from": [a, "y"], "to": [b, "x"]} in wires


def test_delete_the_running_node(client: TestClient) -> None:
    a, b, c = _chain(client)
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()
        _run(client, ws)
        _wait_for(ws, "log", b)
        assert client.delete(f"/api/nodes/{b}").status_code == 204
        events = collect_until_finished(ws)
    assert "error" not in events[-1]
    report = events[-1]["report"]
    assert report["ok"] and report["superseded"] == [c]
    assert next(e for e in events if e["type"] == "done" and e["node"] == b)["stale"] is True
    assert b not in _states(client)
    assert _states(client)[c] == "never_run"


def test_edit_before_a_nodes_turn_supersedes_it_and_its_downstream(client: TestClient) -> None:
    a, b, c = _chain(client)
    plan, report = _run_all(client)
    assert report["ok"] and report["ran"] == [a, b, c]
    client.patch(f"/api/nodes/{a}", json={"settings": {"k": 5}})
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()
        assert _run(client, ws)["plan"] == [a, b, c]
        _wait_for(ws, "log", a)
        assert client.patch(f"/api/nodes/{b}", json={"settings": {"k": 10}}).status_code == 200
        events = collect_until_finished(ws)
    report = events[-1]["report"]
    assert report["ok"] and report["ran"] == [a] and report["superseded"] == [b, c]
    assert not report["skipped"] and not report["failed"]
    assert not any(e["type"] == "started" and e["node"] in (b, c) for e in events)
    states = _states(client)
    assert states == {a: "done", b: "out_of_date", c: "out_of_date"}
    for n in (b, c):
        assert client.get(f"/api/nodes/{n}/output").json()["log"] == [SUPERSEDED]

    plan, report = _run_all(client)
    assert plan == [b, c] and report["ran"] == [b, c]
    assert client.get(f"/api/nodes/{c}/output").json()["outputs"]["y"] == "16"  # 5 + 10 + 1


def _write_raster(client: TestClient, path: str, pause: float) -> str:
    """A Write Raster with a ``path`` setting, sleeping ``pause`` before it writes."""
    wr = _add(client, "builtin/raster/write_raster")
    source = client.get("/api/graph").json()["nodes"][wr]["source"]
    source = source.replace(
        'compress = "deflate"', f'compress = "deflate"\npath = "{path}"'
    ).replace("written = write_cog(", f"import time\ntime.sleep({pause})\nwritten = write_cog(")
    assert client.patch(f"/api/nodes/{wr}", json={"source": source}).status_code == 200
    return wr


def _raster_into(client: TestClient, imd: Path, wr: str) -> None:
    text = _add(client, "param/text")
    client.patch(f"/api/nodes/{text}", json={"value": str(imd)})
    read = _add(client, "builtin/raster/read_raster")
    _wire(client, text, "value", read, "path")
    _wire(client, read, "raster", wr, "map")


def test_write_raster_changed_before_its_turn_writes_nothing(
    client: TestClient, project: Path, synthetic_data: dict[str, Path]
) -> None:
    slow = _add(client, "inline", source=SOURCE)  # first in the plan
    wr = _write_raster(client, "out_a.tif", 0)
    _raster_into(client, synthetic_data["imd"], wr)
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()
        assert _run(client, ws)["plan"][0] == slow
        _wait_for(ws, "log", slow)
        r = client.patch(f"/api/nodes/{wr}", json={"settings": {"path": "out_b.tif"}})
        assert r.status_code == 200, r.text
        events = collect_until_finished(ws)
    assert events[-1]["report"]["superseded"] == [wr]
    assert not (project / "out_a.tif").exists() and not (project / "out_b.tif").exists()
    assert client.get(f"/api/nodes/{wr}/output").json()["log"] == [SUPERSEDED]

    _, report = _run_all(client)
    assert report["ok"] and wr in report["ran"]
    assert (project / "out_b.tif").exists() and not (project / "out_a.tif").exists()


def test_write_raster_changed_while_it_runs_writes_the_old_path(
    client: TestClient, project: Path, synthetic_data: dict[str, Path]
) -> None:
    wr = _write_raster(client, "out_a.tif", 0.5)
    _raster_into(client, synthetic_data["imd"], wr)
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()
        _run(client, ws)
        _wait_for(ws, "started", wr)
        r = client.patch(f"/api/nodes/{wr}", json={"settings": {"path": "out_b.tif"}})
        assert r.status_code == 200, r.text
        events = collect_until_finished(ws)
    assert events[-1]["report"]["ok"]
    assert (project / "out_a.tif").exists() and not (project / "out_b.tif").exists()
    out = client.get(f"/api/nodes/{wr}/output").json()
    assert "writing out_a.tif — path changed during the run" in out["log"]
    assert out["state"] == "out_of_date"


def test_save_during_a_run_and_what_still_answers_409(client: TestClient, project: Path) -> None:
    slow = _add(client, "inline", source=SOURCE.replace("pause = 0.5", "pause = 1.5"))
    assert client.post("/api/workflow/save", json={"path": "wf.geoknit"}).status_code == 200
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()
        _run(client, ws)
        _wait_for(ws, "log", slow)
        assert client.patch(f"/api/nodes/{slow}", json={"position": [9, 9]}).status_code == 200
        r = client.post("/api/workflow/save", json={})
        assert r.status_code == 200, r.text
        saved = json.loads((project / "wf.geoknit").read_text(encoding="utf-8"))
        assert saved["nodes"][0]["position"] == [9, 9]  # the live graph
        for method, url, body in (
            ("POST", "/api/run", {}),
            ("POST", "/api/run", {"mode": "test", "node_id": slow}),
            ("POST", "/api/workflow/open", {"path": "wf.geoknit"}),
            ("POST", "/api/cache/clear", {}),
            ("POST", "/api/workflow/save", {"path": "other/wf.geoknit"}),
        ):
            r = client.request(method, url, json=body)
            assert r.status_code == 409, (url, r.text)
            assert r.json()["detail"] == BUSY
        assert client.post("/api/undo").status_code == 200  # undo is an edit like any other
        collect_until_finished(ws)
    assert not (project / "other").exists()
