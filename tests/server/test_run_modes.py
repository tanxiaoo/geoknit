"""Auto and Manual (change 05, section 1): the wait after an edit, auto runs, the
run's end, Stop, and the auto run on open."""

import json
import shutil
import threading
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from geoknit.core.executor import RunReport
from geoknit.runtime import client as client_module
from geoknit.server import session as session_module
from geoknit.server.session import Session
from tests.conftest import SYNTHETIC, load_make_data
from tests.server.test_api import _add, _wire
from tests.server.test_edits_during_run import ADD, SOURCE

FAILING = """\
# geoknit: component
# name: Broken
# category: Script
# outputs:
#   y: Number

# --- code ---
raise ValueError("broken on purpose")
"""


class Recorder:
    """Every event the session publishes, as it publishes it (from any thread)."""

    def __init__(self, session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
        self.events: list[tuple[float, dict[str, Any]]] = []
        self._cond = threading.Condition()
        publish = session.events.publish

        def record(msg: dict[str, Any]) -> None:
            with self._cond:
                self.events.append((time.monotonic(), msg))
                self._cond.notify_all()
            publish(msg)

        monkeypatch.setattr(session.events, "publish", record)

    def of(self, kind: str) -> list[dict[str, Any]]:
        with self._cond:
            return [m for _, m in self.events if m["type"] == kind]

    def finished(self) -> list[dict[str, Any]]:
        return self.of("run_finished")

    def wait(self, kind: str, count: int = 1, timeout: float = 60, **match: Any) -> float:
        """Wait for the ``count``-th ``kind`` event matching ``match``; return its time."""
        deadline = time.monotonic() + timeout
        with self._cond:
            while True:
                found = [
                    t
                    for t, m in self.events
                    if m["type"] == kind and all(m.get(k) == v for k, v in match.items())
                ]
                if len(found) >= count:
                    return found[count - 1]
                left = deadline - time.monotonic()
                assert left > 0, f"no {kind} {match} (#{count}) in {timeout} s: {self.events}"
                self._cond.wait(left)

    def runs_started(self) -> int:
        return sum(m.get("worker") == "running" for m in self.of("worker"))


def _session(client: TestClient) -> Session:
    return client.app.state.session  # type: ignore[attr-defined,no-any-return]


def _states(client: TestClient) -> dict[str, str]:
    return {n: v["state"] for n, v in client.get("/api/graph").json()["nodes"].items()}


def _mode(client: TestClient, mode: str) -> None:
    r = client.patch("/api/view", json={"run_mode": mode})
    assert r.status_code == 200, r.text


def _chain(client: TestClient, pause: float) -> tuple[str, str, str]:
    """Slow Source → Slow Add → Slow Add, built in Manual (so nothing runs yet)."""
    _mode(client, "manual")
    a = _add(client, "inline", source=SOURCE.replace("pause = 0.5", f"pause = {pause}"))
    b = _add(client, "inline", source=ADD.replace("pause = 0.5", f"pause = {pause}"))
    c = _add(client, "inline", source=ADD.replace("pause = 0.5", f"pause = {pause}"))
    assert _wire(client, a, "y", b, "x").status_code == 201  # type: ignore[attr-defined]
    assert _wire(client, b, "y", c, "x").status_code == 201  # type: ignore[attr-defined]
    return a, b, c


def _run_by_hand(client: TestClient, rec: Recorder) -> None:
    count = len(rec.finished())
    assert client.post("/api/run", json={}).status_code == 202
    rec.wait("run_finished", count + 1)


def test_run_mode_in_the_view(client: TestClient, project: Path) -> None:
    graph = client.get("/api/graph").json()
    assert graph["run_mode"] == "auto"  # a workflow without the key is in Auto
    assert "run_mode" not in graph["workflow"]["view"]
    with client.websocket_connect("/ws") as ws:
        assert ws.receive_json()["run_mode"] == "auto"
        assert client.patch("/api/view", json={"run_mode": "manual"}).json()["run_mode"] == (
            "manual"
        )
        msg = ws.receive_json()
        assert msg["type"] == "states" and msg["run_mode"] == "manual"
    assert client.get("/api/graph").json()["run_mode"] == "manual"
    r = client.patch("/api/view", json={"run_mode": "sometimes"})
    assert r.status_code == 400 and r.json()["detail"] == "run_mode must be auto or manual"
    _add(client, "param/text")
    assert client.post("/api/workflow/save", json={"path": "m.geoknit"}).status_code == 200
    saved = json.loads((project / "m.geoknit").read_text(encoding="utf-8"))
    assert saved["view"]["run_mode"] == "manual"
    reopened = client.post("/api/workflow/open", json={"path": "m.geoknit"}).json()
    assert reopened["run_mode"] == "manual"


@pytest.mark.usefixtures("auto_runs")
def test_auto_runs_the_downstream_after_the_wait(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = _session(client)
    rec = Recorder(session, monkeypatch)
    a, b, c = _chain(client, pause=0)
    _run_by_hand(client, rec)
    assert rec.finished()[-1]["auto"] is False
    _mode(client, "auto")  # counts as an edit, but nothing is out of date
    time.sleep(1)
    assert rec.runs_started() == 1

    before = rec.runs_started()
    t0 = time.monotonic()
    assert client.patch(f"/api/nodes/{b}", json={"settings": {"k": 2}}).status_code == 200
    started = rec.wait("worker", before + 1, worker="running")
    assert 0.4 <= started - t0 < 3, started - t0
    rec.wait("run_finished", 2)
    finished = rec.finished()[-1]
    assert finished["auto"] is True
    assert finished["report"]["ran"] == [b, c] and finished["report"]["ok"]
    assert set(_states(client).values()) == {"done"}


@pytest.mark.usefixtures("auto_runs")
def test_three_quick_edits_start_one_run(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = _session(client)
    rec = Recorder(session, monkeypatch)
    a, b, c = _chain(client, pause=0)
    _run_by_hand(client, rec)
    _mode(client, "auto")
    for k in (2, 3, 4):
        assert client.patch(f"/api/nodes/{a}", json={"settings": {"k": k}}).status_code == 200
        time.sleep(0.2)
    rec.wait("run_finished", 2)
    time.sleep(1)
    assert len(rec.finished()) == 2 and rec.runs_started() == 2
    assert rec.finished()[-1]["report"]["ran"] == [a, b, c]
    assert client.get(f"/api/nodes/{c}/output").json()["outputs"]["y"] == "6"


@pytest.mark.usefixtures("auto_runs")
def test_manual_runs_nothing(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    session = _session(client)
    rec = Recorder(session, monkeypatch)
    a, _, _ = _chain(client, pause=0)
    assert client.patch(f"/api/nodes/{a}", json={"settings": {"k": 2}}).status_code == 200
    time.sleep(1.2)
    assert rec.runs_started() == 0 and not rec.finished()
    assert set(_states(client).values()) == {"never_run"}


@pytest.mark.usefixtures("auto_runs")
def test_an_edit_during_an_auto_run_leads_to_a_second_one(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = _session(client)
    rec = Recorder(session, monkeypatch)
    a, b, c = _chain(client, pause=0.5)
    _mode(client, "auto")  # counts as an edit: everything has never run
    rec.wait("log", node=b)  # b's code is running
    assert client.patch(f"/api/nodes/{a}", json={"settings": {"k": 2}}).status_code == 200
    rec.wait("run_finished", 2)
    first, second = rec.finished()
    assert first["auto"] and second["auto"]
    assert first["report"]["ran"] == [a, b] and first["report"]["superseded"] == [c]
    assert second["report"]["ran"] == [a, b, c] and second["report"]["ok"]
    assert set(_states(client).values()) == {"done"}
    assert client.get(f"/api/nodes/{c}/output").json()["outputs"]["y"] == "4"
    time.sleep(1)
    assert len(rec.finished()) == 2


@pytest.mark.usefixtures("auto_runs")
def test_stop_leads_to_no_auto_run(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    session = _session(client)
    rec = Recorder(session, monkeypatch)
    a, b, c = _chain(client, pause=0.5)
    _mode(client, "auto")
    rec.wait("log", node=b)
    assert client.patch(f"/api/nodes/{a}", json={"settings": {"k": 2}}).status_code == 200
    assert client.post("/api/stop").status_code == 200
    rec.wait("run_finished")
    time.sleep(1.5)
    assert len(rec.finished()) == 1 and rec.runs_started() == 1
    assert not session.running
    # the next edit starts Auto again
    assert client.patch(f"/api/nodes/{a}", json={"settings": {"k": 3}}).status_code == 200
    rec.wait("run_finished", 2)
    last = rec.finished()[-1]
    assert last["auto"] is True and last["report"]["ran"] == [a, b, c]


@pytest.mark.usefixtures("auto_runs")
def test_errors_are_not_retried_until_an_edit(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = _session(client)
    rec = Recorder(session, monkeypatch)
    broken = _add(client, "inline", source=FAILING)  # in Auto: runs after the wait
    rec.wait("run_finished")
    assert rec.finished()[0]["report"]["failed"] == [broken]
    time.sleep(1.5)
    assert len(rec.finished()) == 1  # no loop on the error
    banner = client.get("/api/graph").json()
    assert banner["out_of_date"] == 1  # the banner still asks for Run
    fixed = FAILING.replace('raise ValueError("broken on purpose")', "y = 1")
    assert client.patch(f"/api/nodes/{broken}", json={"source": fixed}).status_code == 200
    rec.wait("run_finished", 2)
    assert rec.finished()[-1]["report"]["ran"] == [broken]


def _synthetic(project: Path) -> bytes:
    load_make_data()(project / "data")
    shutil.copy(SYNTHETIC / "imd.geoknit", project / "imd.geoknit")
    return (project / "imd.geoknit").read_bytes()


@pytest.mark.usefixtures("auto_runs")
def test_opening_in_auto_runs_the_workflow(
    client: TestClient, project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = _session(client)
    rec = Recorder(session, monkeypatch)
    session.trust.add(_synthetic(project))
    view = client.post("/api/workflow/open", json={"path": "imd.geoknit"}).json()
    assert view["trusted"] and view["run_mode"] == "auto" and view["running"]
    rec.wait("run_finished", timeout=300)
    first = rec.finished()[0]
    assert first["auto"] is True and first["report"]["ok"], first
    components = {
        nid for nid, n in view["nodes"].items() if not n["component"].startswith("param/")
    }
    assert components <= set(first["report"]["ran"]) | set(first["report"]["cached"])

    client.post("/api/workflow/open", json={"path": "imd.geoknit"})
    rec.wait("run_finished", 2, timeout=300)
    second = rec.finished()[1]
    assert second["auto"] and second["report"]["ok"]
    assert components <= set(second["report"]["cached"])  # every component from the cache
    assert client.get("/api/graph").json()["out_of_date"] == 0


@pytest.mark.usefixtures("auto_runs")
def test_an_untrusted_open_runs_nothing_until_trusted(
    client: TestClient, project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = _session(client)
    rec = Recorder(session, monkeypatch)
    _synthetic(project)
    view = client.post("/api/workflow/open", json={"path": "imd.geoknit"}).json()
    assert view["trusted"] is False and not view["running"]
    time.sleep(1.2)
    assert rec.runs_started() == 0
    assert client.post("/api/workflow/trust").json() == {"trusted": True}  # counts as opening
    rec.wait("run_finished", timeout=300)
    assert rec.finished()[0]["auto"] and rec.finished()[0]["report"]["ok"]


@pytest.mark.usefixtures("auto_runs")
def test_a_workflow_named_on_the_command_line_runs_in_auto(
    project: Path, trust_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from geoknit.components.registry import default_registry
    from geoknit.core.trust import TrustStore

    trust = TrustStore(trust_file)
    trust.add(_synthetic(project))
    session = Session(
        project,
        registry=default_registry(project / "no-user-components", packs=False),
        trust=trust,
        workflow=project / "imd.geoknit",
    )
    finished = threading.Event()
    reports: list[dict[str, Any]] = []

    def record(msg: dict[str, Any]) -> None:
        if msg["type"] == "run_finished":
            reports.append(msg)
            finished.set()

    monkeypatch.setattr(session.events, "publish", record)
    try:
        session.start()
        assert finished.wait(300)
        assert reports[0]["auto"] and reports[0]["report"]["ok"]
    finally:
        session.close()


def test_auto_runs_are_off_in_the_other_server_tests() -> None:
    assert session_module.AUTO_RUNS is False


CRASHED = "the worker process stopped unexpectedly (exit code"


@pytest.mark.usefixtures("auto_runs")
def test_a_worker_that_dies_at_the_start_does_not_loop_auto(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The worker fails before the first node: the plan's nodes become ``error``,
    so Auto does not start the same run again and again."""
    session = _session(client)
    rec = Recorder(session, monkeypatch)
    calls = {"n": 0}

    def crash() -> None:
        calls["n"] += 1
        raise client_module._Crashed

    monkeypatch.setattr(session.executor, "_ensure_ready", crash)
    _mode(client, "manual")
    a = _add(client, "inline", source=SOURCE.replace("pause = 0.5", "pause = 0"))
    _mode(client, "auto")
    rec.wait("run_finished")
    time.sleep(1.5)
    assert calls["n"] == 1 and len(rec.finished()) == 1
    assert rec.finished()[0]["report"]["failed"] == [a]
    assert _states(client) == {a: "error"}
    assert client.get(f"/api/nodes/{a}/output").json()["error"].startswith(CRASHED)


@pytest.mark.usefixtures("auto_runs")
def test_a_run_that_does_nothing_does_not_restart_auto(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = _session(client)
    rec = Recorder(session, monkeypatch)
    ex = session.executor

    def nothing(mode: str, node_id: str | None = None, *, snapshot: Any = None) -> RunReport:
        ex.cancel(snapshot)
        return RunReport()

    monkeypatch.setattr(ex, "run", nothing)
    _add(client, "inline", source=SOURCE.replace("pause = 0.5", "pause = 0"))
    rec.wait("run_finished")
    time.sleep(1.5)
    assert len(rec.finished()) == 1 and rec.runs_started() == 1


@pytest.mark.usefixtures("auto_runs")
def test_a_child_of_a_failed_node_outside_the_plan_is_skipped(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An auto run leaves an ``error`` node out; its child is skipped because of
    it, not told to run it first."""
    session = _session(client)
    rec = Recorder(session, monkeypatch)
    _mode(client, "manual")
    broken = _add(client, "inline", source=FAILING)
    child = _add(client, "inline", source=ADD.replace("pause = 0.5", "pause = 0"))
    assert _wire(client, broken, "y", child, "x").status_code == 201  # type: ignore[attr-defined]
    _run_by_hand(client, rec)
    assert _states(client) == {broken: "error", child: "skipped"}
    _mode(client, "auto")
    assert client.patch(f"/api/nodes/{child}", json={"settings": {"k": 2}}).status_code == 200
    rec.wait("run_finished", 2)
    report = rec.finished()[-1]["report"]
    assert report["skipped"] == [child] and report["failed"] == [], report
    assert _states(client) == {broken: "error", child: "skipped"}
    error = client.get(f"/api/nodes/{child}/output").json()["error"]
    assert error == f"skipped: upstream {broken} failed"


def test_stop_right_as_a_run_starts_is_not_lost(client: TestClient) -> None:
    """Stop between taking the snapshot and the runner starting still stops it."""
    session = _session(client)
    a = _add(client, "inline", source=SOURCE.replace("pause = 0.5", "pause = 0"))
    ex = session.executor
    snapshot = ex.prepare()
    ex.stop()
    report = ex.run(snapshot=snapshot)
    assert report.ran == [] and report.cached == []
    assert _states(client)[a] != "done"
    # the executor is usable again
    with session.lock:
        assert ex.run().ran == [a]


def test_wait_covers_the_follow_up_auto_run(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``Session.wait`` returns after the auto run Auto starts when a run ends, and
    its timeout bounds the whole wait."""
    session = _session(client)
    rec = Recorder(session, monkeypatch)
    _mode(client, "manual")
    a = _add(client, "inline", source=SOURCE.replace("pause = 0.5", "pause = 1.5"))
    _mode(client, "auto")
    monkeypatch.setattr(session_module, "AUTO_RUNS", True)
    assert client.post("/api/run", json={}).status_code == 202
    rec.wait("started", node=a)
    # an edit during the run: its wait ends while the run is active, so the run's
    # end starts the follow-up auto run
    assert client.patch(f"/api/nodes/{a}", json={"settings": {"k": 2}}).status_code == 200
    began = time.monotonic()
    session.wait(0.1)
    assert time.monotonic() - began < 1 and session.running
    session.wait(60)
    assert not session.running
    assert [m["auto"] for m in rec.finished()] == [False, True]
    assert _states(client) == {a: "done"}
