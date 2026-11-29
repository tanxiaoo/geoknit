"""Runs a graph through the worker process (SPEC 6).

``WorkerExecutor`` has the same surface as ``geoknit.core.executor.InProcessExecutor``
(``run``, ``summaries``, ``views``, ``logs``, ``errors``, ``solver``, events) but sends each
component to a spawned worker, keyed by cache keys, and can ``stop()`` a run
from another thread.
"""

from __future__ import annotations

import multiprocessing
import threading
import time
from dataclasses import dataclass, field
from multiprocessing.connection import Connection
from multiprocessing.process import BaseProcess
from pathlib import Path
from typing import Any

from geoknit.core import types, views
from geoknit.core.cache import DEFAULT_LIMIT, CacheMiss, DiskCache, GraphKeys, compute_keys
from geoknit.core.executor import (
    SUPERSEDED_MSG,
    Event,
    EventFn,
    RunGuard,
    RunReport,
    snapshot_parents,
)
from geoknit.core.graph import (
    PARAM_LAYER,
    PARAM_MAP,
    PARAM_PANEL,
    VALUE_PARAMS,
    Graph,
)
from geoknit.core.layers import LayerBuild, origin_wire
from geoknit.core.solver import (
    DONE,
    ERROR,
    OUT_OF_DATE,
    RUN_ALL,
    RUN_TEST,
    RUNNING,
    SKIPPED,
    Solver,
)
from geoknit.runtime import protocol as p
from geoknit.runtime.worker import worker_main

STOPPED = "stopped"
READY_TIMEOUT = 120.0
"""Seconds to wait for a new worker to start (imports can be slow on a cold disk)."""
_POLL = 0.05


class WorkerStartError(RuntimeError):
    """The worker process did not start."""


class _Stopped(Exception):
    pass


class _Crashed(Exception):
    pass


class WorkerExecutor:
    """Plans runs with the solver and executes components in a worker process."""

    def __init__(
        self,
        graph: Graph,
        solver: Solver | None = None,
        *,
        base_dir: Path | None = None,
        cache_dir: Path | None = None,
        cache_limit: int = DEFAULT_LIMIT,
        use_disk_cache: bool = True,
        on_event: EventFn | None = None,
        lock: threading.RLock | None = None,
    ) -> None:
        self.graph = graph
        self.solver = solver or Solver(graph)
        self.base_dir = base_dir
        self._auto_cache_dir = cache_dir is None
        if cache_dir is None and base_dir is not None and use_disk_cache:
            cache_dir = base_dir / ".geoknit" / "cache"
        self.cache_dir = cache_dir if use_disk_cache else None
        self.cache_limit = cache_limit
        self.on_event = on_event
        self.summaries: dict[str, dict[str, str]] = {}
        self.views: dict[str, dict[str, dict[str, Any]]] = {}
        """Panel view of each output, per node (change 01, section 11)."""
        self.logs: dict[str, list[str]] = {}
        self.errors: dict[str, str] = {}
        self._done_ports: dict[str, dict[str, str]] = {}
        """Port keys each node had when it last finished, to spot changed files."""
        self.layers: dict[str, LayerBuild] = {}
        """Each Map Layer's layer as last built (``refresh_views``), for its window."""

        self.lock = lock if lock is not None else threading.RLock()
        """Guards the graph, the states and the stores above. A server passes its
        session lock, so a run's snapshot and its results are taken under the same
        lock as edits (change 05, section 3)."""
        self._guard: RunGuard | None = None
        """The active run's superseded set."""
        self._live: tuple[int, GraphKeys] | None = None
        """Keys of the live graph during a run, with the edit count they belong to."""
        self._lock = threading.Lock()
        """Guards the worker process (``_running``, ``_proc``)."""
        self._proc: BaseProcess | None = None
        self._conn: Connection | None = None
        self._ready = False
        self._running = False
        self._stop_requested = False
        graph.subscribe(self._on_change)
        self._start()

    # ── process management ──
    def _start(self) -> None:
        ctx = multiprocessing.get_context("spawn")
        parent, child = ctx.Pipe()
        proc = ctx.Process(
            target=worker_main,
            args=(
                child,
                str(self.base_dir) if self.base_dir is not None else None,
                str(self.cache_dir) if self.cache_dir is not None else None,
                self.cache_limit,
            ),
            name="geoknit-worker",
            daemon=True,
        )
        proc.start()
        child.close()
        self._proc, self._conn, self._ready = proc, parent, False

    def _kill(self) -> None:
        proc, conn = self._proc, self._conn
        if proc is not None and proc.is_alive():
            proc.terminate()
            proc.join(1)
            if proc.is_alive():  # pragma: no cover
                proc.kill()
                proc.join(1)
        if conn is not None:
            conn.close()
        self._proc, self._conn, self._ready = None, None, False

    def clear_cache(self) -> bool:
        """ "Clear cache": empty worker memory and the disk cache; every node becomes
        out of date. ``False`` if some cache files could not be deleted yet."""
        with self._lock:
            if self._running:
                raise RuntimeError("stop the run before clearing the cache")
            self._running = True
        try:
            self._ensure_ready()
            self._send(p.ClearCache())
            while True:
                msg = self._recv()
                if isinstance(msg, p.Cleared):
                    complete = msg.complete
                    break
        except (_Stopped, _Crashed):
            self._recover()
            complete = False
        finally:
            with self._lock:
                self._running = False
        self._done_ports.clear()
        self.solver.invalidate(set(self.graph.nodes))
        return complete

    def attach(self, graph: Graph, solver: Solver | None = None, *, base_dir: Path | None) -> None:
        """Switch to another workflow, keeping the worker when its folder is the same.

        The worker's working directory is fixed for its life (SPEC 6), so a
        new ``base_dir`` restarts it; with an automatic cache folder the cache
        moves along to ``<base_dir>/.geoknit/cache``.
        """
        with self._lock:
            if self._running:
                raise RuntimeError("stop the run before opening another workflow")
        if graph is not self.graph:
            graph.subscribe(self._on_change)
        self.graph = graph
        self.solver = solver or Solver(graph)
        for store in (self.summaries, self.views, self.logs, self.errors, self._done_ports):
            store.clear()
        self.layers.clear()
        self.solver.invalidate(set(graph.nodes))  # results here belong to the old setup
        if base_dir != self.base_dir:
            self.base_dir = base_dir
            if self._auto_cache_dir and self.cache_dir is not None and base_dir is not None:
                self.cache_dir = base_dir / ".geoknit" / "cache"
            self.restart()

    def restart(self) -> None:
        """Replace the worker with a fresh one (in-memory results are lost)."""
        with self._lock:
            self._kill()
            self._start()

    def stop(self) -> None:
        """Stop: terminate the worker; the running node ends ``error: stopped``.

        Safe to call from another thread while ``run`` is executing. A fresh
        worker is started; the disk cache stays.
        """
        with self._lock:
            if not self._running:
                self._kill()
                self._start()
                return
            self._stop_requested = True
            proc = self._proc
        if proc is not None and proc.is_alive():
            proc.terminate()

    def close(self) -> None:
        """Shut the worker down."""
        with self._lock:
            if self._conn is not None and self._proc is not None and self._proc.is_alive():
                try:
                    self._conn.send(p.Shutdown())
                    self._proc.join(2)
                except OSError:
                    pass
            self._kill()

    def __enter__(self) -> WorkerExecutor:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    @property
    def pid(self) -> int | None:
        return self._proc.pid if self._proc is not None else None

    # ── messaging ──
    def _send(self, msg: p.ToWorker) -> None:
        assert self._conn is not None
        try:
            self._conn.send(msg)
        except OSError:
            if self._stop_requested:
                raise _Stopped from None
            raise _Crashed from None

    def _recv(self, timeout: float | None = None) -> p.FromWorker:
        deadline = None if timeout is None else time.monotonic() + timeout
        while True:
            if self._stop_requested:
                raise _Stopped
            conn, proc = self._conn, self._proc
            assert conn is not None and proc is not None
            try:
                if conn.poll(_POLL):
                    return conn.recv()
            except (EOFError, OSError):
                if self._stop_requested:
                    raise _Stopped from None
                raise _Crashed from None
            if not proc.is_alive() and not conn.poll(0):
                if self._stop_requested:
                    raise _Stopped
                raise _Crashed
            if deadline is not None and time.monotonic() > deadline:
                raise WorkerStartError("the worker process did not start in time")

    def _ensure_ready(self) -> None:
        if self._ready:
            return
        msg = self._recv(READY_TIMEOUT)
        if not isinstance(msg, p.Ready):  # pragma: no cover
            raise WorkerStartError(f"unexpected first message from the worker: {msg!r}")
        self._ready = True

    # ── graph changes ──
    def _on_change(self, changed: set[str], removed: set[str]) -> None:
        for n in removed:
            for store in (self.summaries, self.views, self.logs, self.errors, self._done_ports):
                store.pop(n, None)
            self.layers.pop(n, None)
        guard = self._guard
        if guard is not None:  # an edit during a run: those nodes are not run in it
            guard.supersede(changed | removed)
            for n in changed:
                if n in self.graph.nodes:
                    guard.supersede(self.solver.downstream(n))

    # ── view nodes (change 03, section 4) ──
    def refresh_views(self, keys: GraphKeys | None = None) -> GraphKeys:
        """Set the view nodes' states from their sources and build every Map Layer's
        layer (style values from Params nodes and the disk cache); a done Map Layer
        gets its layer as summary, view and done port key. Nothing runs."""
        if keys is None:
            keys = compute_keys(self.graph, self.base_dir, self)
        self.solver.refresh_views()
        for nid, node in self.graph.nodes.items():
            if node.component == PARAM_MAP and self.solver.states.get(nid) == DONE:
                self.summaries[nid], self.views[nid], self._done_ports[nid] = {}, {}, {}
            if node.component != PARAM_LAYER:
                continue
            build = keys.layers[nid]
            self.layers[nid] = build
            if self.solver.states.get(nid) == DONE and build.layer is not None:
                summary = types.describe(build.layer)
                self.summaries[nid] = {"layer": summary}
                self.views[nid] = {"layer": views.safe_view(build.layer, summary)}
                self._done_ports[nid] = dict(keys.ports[nid])
            else:
                for store in (self.summaries, self.views, self._done_ports):
                    store.pop(nid, None)
        return keys

    def _done_key(self, node_id: str, port: str) -> str:
        if self.solver.states.get(node_id) != DONE:
            raise LookupError(f"{self.graph.node(node_id).title} has no result yet; run it")
        key = self.done_port_key(node_id, port)
        if key is None:  # pragma: no cover  (done nodes have their port keys)
            raise LookupError(f"{self.graph.node(node_id).title} has no result yet; run it")
        if self.cache_dir is None:
            raise LookupError("the disk cache is off, so a component's result cannot be read")
        return key

    def value(self, node_id: str, port: str) -> Any:
        """``DoneResults``: a done component's output, read from its disk cache entry."""
        key = self._done_key(node_id, port)
        assert self.cache_dir is not None
        try:
            return DiskCache(self.cache_dir).read_port(key)
        except CacheMiss:
            raise LookupError("the result is no longer cached; run again") from None

    def data_type(self, node_id: str, port: str) -> str | None:
        try:
            key = self._done_key(node_id, port)
            assert self.cache_dir is not None
            _, info = DiskCache(self.cache_dir).port_info(key)
        except (LookupError, CacheMiss):
            return None
        return None if info.get("access") == "list" else info.get("type")

    def band_names(self, node_id: str, port: str) -> list[str] | None:
        try:
            key = self._done_key(node_id, port)
            assert self.cache_dir is not None
            return DiskCache(self.cache_dir).band_names(key)
        except (LookupError, CacheMiss):
            return None

    def done_port_key(self, node_id: str, port: str) -> str | None:
        """Cache key of an output as of the node's last successful run, if any."""
        return self._done_ports.get(node_id, {}).get(port)

    def _emit(self, kind: str, node_id: str, **data: Any) -> None:
        if self.on_event is not None:
            self.on_event(Event(kind, node_id, data))

    # ── running ──
    def prepare(
        self, mode: str = RUN_ALL, node_id: str | None = None, *, auto: bool = False
    ) -> RunSnapshot:
        """Take the run's snapshot under ``lock`` (change 05, section 3): the plan,
        each node's source, kind, input and node keys, the Params values. From now
        on edits add the nodes they change to the run's superseded set; ``run``
        must follow (or ``cancel``). ``auto`` plans an auto run (``Solver.auto_plan``).

        The worker counts as running from here, so a Stop between ``prepare`` and
        ``run`` (from another thread) is not lost: ``run`` then ends at once."""
        with self.lock:
            keys = compute_keys(self.graph, self.base_dir, self)
            stale = {
                n
                for n, ports in self._done_ports.items()
                if self.solver.states.get(n) == DONE
                and keys.ports.get(n) != ports
                and not self.graph.nodes[n].is_view
            }
            if stale:  # a file it reads changed on disk (SPEC 6 "Out of date")
                self.solver.invalidate(stale)
            plan = self.solver.auto_plan() if auto else self.solver.plan(mode, node_id)
            planned = set(plan)
            snapshot = RunSnapshot(
                mode=mode,
                plan=plan,
                keys=keys,
                nodes={nid: self._snap_node(nid, keys) for nid in plan},
                ready={n for n, state in self.solver.states.items() if state == DONE},
                failed={
                    n: state
                    for n, state in self.solver.states.items()
                    if state in (ERROR, SKIPPED) and n not in planned
                },
                views={n for n, v in self.graph.nodes.items() if v.is_view},
                guard=RunGuard(plan, snapshot_parents(self.graph, plan)),
                disabled=self.solver.disabled_order(),
            )
            self.refresh_views(keys)
            with self._lock:
                if self._running:
                    raise RuntimeError("a run is active")
                self._running, self._stop_requested = True, False
            self._guard = snapshot.guard
            self._live = (snapshot.guard.generation, keys)
            return snapshot

    def cancel(self, snapshot: RunSnapshot) -> None:
        """Drop a prepared snapshot that will not be run (``run`` was never called)."""
        with self.lock:
            if self._guard is snapshot.guard:
                self._guard, self._live = None, None
        with self._lock:
            self._running, self._stop_requested = False, False

    def _snap_node(self, nid: str, keys: GraphKeys) -> NodeRun:
        g, node = self.graph, self.graph.nodes[nid]
        inputs: dict[str, str | list[str]] = {}
        list_keys: set[str] = set()
        for name, upstream in keys.inputs[nid].items():
            if node.inputs[name].access == "list":
                inputs[name] = upstream
                wires = g.wires_into(nid, name)  # same order as ``upstream``
                list_keys.update(
                    k
                    for k, w in zip(upstream, wires, strict=True)
                    if g.output_is_list(w.src, w.src_port)
                )
            else:
                inputs[name] = upstream[0]
        panel = g.wires_into(nid, "data") if node.component == PARAM_PANEL else []
        return NodeRun(
            id=nid,
            component=node.component,
            is_param=node.is_param,
            source=node.source,
            parse_error=str(node.parse_error) if node.parse_error is not None else None,
            node_key=keys.nodes[nid],
            ports=dict(keys.ports[nid]),
            inputs=inputs,
            list_keys=frozenset(list_keys),
            output_types=g.resolved_output_types(nid) if not node.is_param else {},
            list_outputs=g.list_outputs(nid) if not node.is_param else frozenset(),
            wires=[(w.src, w.dst_port) for w in g.wires_into(nid)],
            panel_src=(panel[0].src, panel[0].src_port) if panel else None,
            write_paths=write_paths(g, nid, keys),
        )

    def _current_keys(self, *, fresh: bool = False) -> GraphKeys:
        """Keys of the live graph (call under ``lock``); computed again only after
        an edit during the run, or when ``fresh``."""
        guard = self._guard
        generation = guard.generation if guard is not None else -1
        if fresh or self._live is None or self._live[0] != generation:
            self._live = (generation, compute_keys(self.graph, self.base_dir, self))
        return self._live[1]

    def run(
        self,
        mode: str = RUN_ALL,
        node_id: str | None = None,
        *,
        snapshot: RunSnapshot | None = None,
    ) -> RunReport:
        """Run a plan on its snapshot (``prepare``; taken here without one)."""
        if snapshot is None:
            snapshot = self.prepare(mode, node_id)
        report = RunReport(disabled=list(snapshot.disabled))
        values = dict(snapshot.keys.values)
        outcomes: dict[str, str] = {}
        try:
            try:
                self._ensure_ready()
                for key, value in values.items():
                    self._send(p.PutValue(key, value))
            except _Stopped:
                self._recover()
                return report
            except _Crashed:
                # The worker died before the first node: the plan's nodes fail, so
                # Auto, which leaves ``error`` nodes out, does not start it again.
                message = self._crash_message()
                self._recover()
                for nid in snapshot.plan:
                    with self.lock:
                        superseded = snapshot.guard.check(nid)
                    if superseded:
                        report.superseded.append(nid)
                    else:
                        run = snapshot.nodes[nid]
                        self._finish_error(run, message, ERROR, outcomes, report, check=True)
                return report
            for nid in snapshot.plan:
                go = self._run_node(snapshot, snapshot.nodes[nid], values, outcomes, report)
                if not go:
                    break
                self._after_node(nid, values)
        finally:
            with self.lock:
                self._guard, self._live = None, None
            with self._lock:
                self._running, self._stop_requested = False, False
        return report

    def _after_node(self, nid: str, values: dict[str, Any]) -> None:
        """Refresh the view nodes after ``nid`` ran. A component wired into a Map
        Layer's style input (directly or through Panels) now has a result, so the
        keys are computed again and the new layers sent to the worker."""
        with self.lock:
            node = self.graph.nodes.get(nid)
            feeds_style = (
                node is not None
                and not node.is_param
                and any(
                    not self.graph.carries(w) and origin_wire(self.graph, w).src == nid
                    for w in self.graph.wires
                )
            )
            keys = self._current_keys(fresh=feeds_style)
            new = {k: v for k, v in keys.values.items() if k not in values}
            values.update(new)
            self.refresh_views(keys)
        try:
            for key, value in new.items():
                self._send(p.PutValue(key, value))
        except (_Stopped, _Crashed):
            pass  # the next node's run finds the worker gone and recovers

    def _crash_message(self) -> str:
        code = self._proc.exitcode if self._proc is not None else None
        return f"the worker process stopped unexpectedly (exit code {code})"

    def _recover(self) -> None:
        with self._lock:
            self._kill()
            self._start()

    def _blocked(
        self, snapshot: RunSnapshot, run: NodeRun, outcomes: dict[str, str]
    ) -> tuple[str, str] | None:
        """``(state, message)`` when ``run`` cannot start: a parent in this run failed,
        or an input has no result. Decided from this run's outcomes (call under
        ``lock``); view nodes, which the runner refreshes, by their state."""
        if snapshot.mode == RUN_TEST:
            return None

        def state_of(n: str) -> str | None:
            if n in outcomes:
                return outcomes[n]
            if n in snapshot.views:
                return self.solver.states.get(n)
            if n in snapshot.failed:  # failed before this run, which left it out
                return snapshot.failed[n]
            return DONE if n in snapshot.ready else None

        failed = next(
            (n for n in snapshot.guard.parents[run.id] if state_of(n) in (ERROR, SKIPPED)), None
        )
        if failed is not None:
            return SKIPPED, f"skipped: upstream {failed} failed"
        for src, port in run.wires:
            if state_of(src) != DONE:
                return ERROR, f'input "{port}": {src} has no result yet; run it first'
        return None

    def _run_node(
        self,
        snapshot: RunSnapshot,
        run: NodeRun,
        values: dict[str, Any],
        outcomes: dict[str, str],
        report: RunReport,
    ) -> bool:
        """Run one node; ``False`` when the run must end (stopped)."""
        nid = run.id
        with self.lock:
            if snapshot.guard.check(nid):
                report.superseded.append(nid)
                if nid in self.graph.nodes:
                    self.logs[nid] = [SUPERSEDED_MSG]
                self._emit("log", nid, line=SUPERSEDED_MSG)
                return True
            blocked = self._blocked(snapshot, run, outcomes)
            if blocked is not None:
                self._finish_error(run, blocked[1], blocked[0], outcomes, report)
                return True
            self.solver.states[nid] = RUNNING
            self.logs[nid] = []
            self.errors.pop(nid, None)
            if run.is_param:
                self._emit("started", nid)
                self._finish_param(run, snapshot, outcomes, report)
                return True
            if run.parse_error is not None or run.source is None:
                self._finish_error(run, str(run.parse_error), ERROR, outcomes, report)
                return True

        assert run.node_key is not None
        try:
            self._send(
                p.RunNode(
                    nid,
                    run.source,
                    run.inputs,
                    run.node_key,
                    run.output_types,
                    run.list_keys,
                    run.list_outputs,
                )
            )
            while True:
                msg = self._recv()
                if isinstance(msg, p.Started):
                    self._emit("started", nid)
                elif isinstance(msg, p.Log):
                    with self.lock:
                        if nid in self.graph.nodes:
                            self.logs.setdefault(nid, []).append(msg.line)
                    self._emit("log", nid, line=msg.line)
                elif isinstance(msg, p.Done):
                    self._finish_done(run, msg, outcomes, report)
                    return True
                elif isinstance(msg, p.Error):
                    self._finish_error(run, msg.traceback, ERROR, outcomes, report, check=True)
                    return True
        except _Stopped:
            self._finish_error(run, STOPPED, ERROR, outcomes, report)
            self._recover()
            return False
        except _Crashed:
            message = self._crash_message()
            self._finish_error(run, message, ERROR, outcomes, report, check=True)
            self._recover()
            self._ensure_ready()
            # The new worker needs the parameter values again.
            for key, value in values.items():
                self._send(p.PutValue(key, value))
            return True

    def _is_current(self, run: NodeRun) -> bool:
        """The node still has the key it was run with (call under ``lock``)."""
        if run.id not in self.graph.nodes:
            return False
        guard = self._guard
        if guard is None or not guard.edited:
            return True
        return self._current_keys().nodes.get(run.id) == run.node_key

    def _finish_done(
        self, run: NodeRun, msg: p.Done, outcomes: dict[str, str], report: RunReport
    ) -> None:
        """A component's result (change 05, section 3): ``done`` only when its key is
        still the one it ran with; otherwise it stays out of date (the result stays
        cached under its key) and a deleted node is forgotten."""
        nid = run.id
        summaries = {port: o["summary"] for port, o in msg.outputs.items()}
        views_ = {port: o["view"] for port, o in msg.outputs.items()}
        with self.lock:
            exists = nid in self.graph.nodes
            off = nid in self.solver.off
            current = self._is_current(run) and not off
            if exists:
                self.summaries[nid], self.views[nid] = summaries, views_
                if current:
                    self.solver.states[nid] = DONE
                    self._done_ports[nid] = dict(run.ports)
                else:
                    # disabled during the run (it or a node upstream): it keeps
                    # ``disabled`` / ``skipped``; otherwise it stays out of date
                    if not off:
                        self.solver.states[nid] = OUT_OF_DATE
                    self._done_ports.pop(nid, None)
                    self._path_changed(run)
            outcomes[nid] = DONE
            (report.cached if msg.cached else report.ran).append(nid)
            extra = {} if current else {"stale": True}
            self._emit("done", nid, outputs=summaries, views=views_, cached=msg.cached, **extra)

    def _path_changed(self, run: NodeRun) -> None:
        """A file writer whose ``file: write`` path changed while it ran wrote the old
        path: say so in its Output (call under ``lock``)."""
        if not run.write_paths:
            return
        now = write_paths(self.graph, run.id, self._current_keys())
        for name, old in run.write_paths.items():
            if old is not None and now.get(name) != old:
                line = f"writing {old} — path changed during the run"
                self.logs.setdefault(run.id, []).append(line)
                self._emit("log", run.id, line=line)

    def _finish_param(
        self, run: NodeRun, snapshot: RunSnapshot, outcomes: dict[str, str], report: RunReport
    ) -> None:
        """A Params node, from the snapshot (call under ``lock``)."""
        nid = run.id
        if run.component in VALUE_PARAMS:
            value = snapshot.keys.values[run.ports["value"]]
            summary = types.describe(value)
            self.summaries[nid] = {"value": summary}
            self.views[nid] = {"value": views.safe_view(value, summary)}
        elif run.component == PARAM_MAP:
            self.summaries[nid] = {}
            self.views[nid] = {}
        else:
            assert run.component == PARAM_PANEL
            src, port = run.panel_src or ("", "")
            upstream = self.summaries.get(src, {}).get(port)
            if upstream is None:
                upstream = types.describe(None)
                view = views.safe_view(None, upstream)
            else:  # the view of the value passing through
                view = self.views.get(src, {}).get(port) or views.safe_view(None, upstream)
            self.summaries[nid] = {"data": upstream}
            self.views[nid] = {"data": view}
        self.solver.states[nid] = DONE
        self._done_ports[nid] = dict(run.ports)
        outcomes[nid] = DONE
        report.ran.append(nid)
        self._emit("done", nid, outputs=self.summaries[nid], views=self.views[nid], cached=False)

    def _finish_error(
        self,
        run: NodeRun,
        message: str,
        state: str,
        outcomes: dict[str, str],
        report: RunReport,
        *,
        check: bool = False,
    ) -> None:
        """``error`` or ``skipped``. With ``check`` (a component's own error), a node
        whose key changed meanwhile stays out of date instead; a node disabled
        meanwhile (it or a node upstream) keeps ``disabled`` / ``skipped``. Either
        way, and for a deleted node, the event carries ``stale: true``."""
        nid = run.id
        with self.lock:
            stale = nid not in self.graph.nodes
            if not stale:
                off = nid in self.solver.off
                stale = off or (check and not self._is_current(run))
                if not off:
                    self.solver.states[nid] = OUT_OF_DATE if stale else state
                self.errors[nid] = message
                for store in (self.summaries, self.views, self._done_ports):
                    store.pop(nid, None)
            outcomes[nid] = state
            (report.skipped if state == SKIPPED else report.failed).append(nid)
            extra = {"stale": True} if stale else {}
            kind = "skipped" if state == SKIPPED else "error"
            self._emit(kind, nid, traceback=message, **extra)


@dataclass
class NodeRun:
    """One plan node as the run's snapshot holds it (change 05, section 3)."""

    id: str
    component: str
    is_param: bool
    source: str | None
    parse_error: str | None
    node_key: str | None
    ports: dict[str, str]
    inputs: dict[str, str | list[str]]
    list_keys: frozenset[str]
    output_types: dict[str, str]
    list_outputs: frozenset[str]
    wires: list[tuple[str, str]]
    """``(source node, input port)`` of each wire into the node."""
    panel_src: tuple[str, str] | None
    """A Panel's upstream ``(node, port)``."""
    write_paths: dict[str, str | None]
    """The path each ``file: write`` input gives (``None``: not known in advance)."""


@dataclass
class RunSnapshot:
    """What a run works on, taken under the lock when it starts."""

    mode: str
    plan: list[str]
    keys: GraphKeys
    nodes: dict[str, NodeRun]
    ready: set[str]
    """Nodes ``done`` when the run started."""
    failed: dict[str, str]
    """Nodes outside the plan in ``error`` or ``skipped`` when the run started: their
    children are skipped ("upstream … failed"), not told to run them first."""
    views: set[str]
    """View nodes (never run; their state follows their sources)."""
    guard: RunGuard
    disabled: list[str] = field(default_factory=list)
    """Disabled nodes and the nodes skipped because of them (``RunReport.disabled``)."""


def write_paths(graph: Graph, node_id: str, keys: GraphKeys) -> dict[str, str | None]:
    """The path each ``file: write`` input of a component gives: the setting of the
    same name, or the value wired into it (a Text, also through Panels); ``None``
    when another component computes it."""
    node = graph.nodes[node_id]
    if node.is_param or node.spec is None:
        return {}
    out: dict[str, str | None] = {}
    for name, port in node.spec.inputs.items():
        if port.file != "write":
            continue
        wires = graph.wires_into(node_id, name)
        if wires:
            key = keys.ports.get(wires[0].src, {}).get(wires[0].src_port)
            value = keys.values.get(key) if key is not None else None
        else:
            setting = node.spec.settings.get(name)
            value = setting.value if setting is not None else None
        out[name] = str(value) if value is not None else None
    return out
