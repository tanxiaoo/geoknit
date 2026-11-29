"""The server's state: one workflow, its solver, the worker, trust (SPEC 9, 11).

All UI actions land here through ``app.py``. Edits happen under one lock;
runs execute on a background thread and report through the event
broadcaster, so ``POST /api/run`` returns at once and ``POST /api/stop`` can
interrupt it.

Every edit of the workflow is one undo step (SPEC 8): the session keeps
snapshots of the document and moves the live graph back with ``apply_dict``,
so only what really changed goes out of date. After each edit an unsaved
workflow is autosaved next to the trust file, never into the project folder.
"""

from __future__ import annotations

import contextlib
import copy
import hashlib
import json
import platform
import threading
import time
from collections.abc import Iterable, Iterator
from pathlib import Path, PurePosixPath
from typing import Any

from geoknit.components.layout import library
from geoknit.components.registry import Registry, default_registry
from geoknit.core import types
from geoknit.core.cache import CacheMiss, DiskCache
from geoknit.core.component import ComponentParseError, parse_component
from geoknit.core.executor import Event, RunReport
from geoknit.core.export import ExportError, export_script
from geoknit.core.graph import (
    DISABLE_PARAMS_MSG,
    INLINE,
    PARAM_COLOR,
    PARAM_COLORMAP,
    PARAM_LAYER,
    PARAM_MAP,
    PARAM_NUMBER,
    PARAM_PANEL,
    PARAM_SLIDER,
    PARAM_TEXT,
    PARAM_TOGGLE,
    PARAM_VALUE_LIST,
    Graph,
    GraphError,
    Node,
)
from geoknit.core.layers import origin_wire, set_fields
from geoknit.core.solver import DONE, RUN_ALL, Solver
from geoknit.core.trust import TrustStore
from geoknit.core.workflow import (
    WorkflowError,
    apply_dict,
    dumps,
    graph_from_dict,
    graph_to_dict,
    is_modified,
    node_from_dict,
)
from geoknit.runtime.client import RunSnapshot, WorkerExecutor
from geoknit.server import tables, tiles
from geoknit.server.editor import EditorError, ExternalEditors, slugify
from geoknit.server.events import Broadcaster
from geoknit.server.user_settings import UserSettings

UNTRUSTED = "This workflow contains Python code. Trust and allow running?"
RUNNING_MSG = "A run is active: stop it or wait for it to finish"
DISABLED_LAYER_MSG = "source disabled"
"""A Map Viewer layer whose source is disabled (change 05, section 5)."""
HISTORY_LIMIT = 200
"""Undo steps kept per workflow."""
AUTO, MANUAL = "auto", "manual"
RUN_MODES = (AUTO, MANUAL)
"""``view.run_mode`` (change 05, section 1); a workflow without it is in Auto."""
AUTO_DELAY = 0.5
"""Seconds Auto waits after a result-changing edit before it starts an auto run."""
AUTO_RUNS = True
"""Whether Auto starts runs at all. Tests that drive runs by hand switch it off."""


class SessionError(Exception):
    """A refused request; ``status`` is the HTTP status code."""

    status = 400

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class BadRequest(SessionError):
    status = 400


class Forbidden(SessionError):
    status = 403


class NotFound(SessionError):
    status = 404


class Conflict(SessionError):
    status = 409


def _ports(ports: Iterable[Any]) -> list[dict[str, Any]]:
    return [
        {"name": p.name, "type": p.type, "types": list(p.types), "access": p.access, "file": p.file}
        for p in ports
    ]


def _output_ports(graph: Graph, node: Node) -> list[dict[str, Any]]:
    """Outputs with ``like``, the type the graph resolved (``None`` while unresolved),
    ``resolved_types`` (every type it can carry, ``Graph.output_types``, which the
    wiring checks use) and ``resolved_access``: ``list`` when the output carries a
    list, also a Panel passing one through (SPEC 3 "List values")."""
    out = _ports(node.outputs.values())
    for view, port in zip(out, node.outputs.values(), strict=True):
        view["like"] = port.like
        view["resolved_type"] = graph.output_type(node.id, port.name)
        view["resolved_types"] = list(graph.output_types(node.id, port.name))
        view["resolved_access"] = "list" if graph.output_is_list(node.id, port.name) else "item"
    return out


def _setting_view(s: Any) -> dict[str, Any]:
    return {
        "name": s.name,
        "value": s.value,
        "widget": s.widget,
        "options": list(s.options) if s.options is not None else None,
        "range": list(s.range) if s.range is not None else None,
    }


def report_dict(report: RunReport) -> dict[str, Any]:
    return {
        "ran": report.ran,
        "cached": report.cached,
        "failed": report.failed,
        "skipped": report.skipped,
        "superseded": report.superseded,
        "disabled": report.disabled,
        "ok": report.ok,
    }


def _progressed(report: RunReport) -> bool:
    """The run did something with its plan (a node ran, came from the cache, failed,
    was skipped or superseded)."""
    return bool(report.ran or report.cached or report.failed or report.skipped or report.superseded)


def _locked_style(
    cache: DiskCache,
    key: str,
    layer: types.MapLayer,
    fields: frozenset[str],
    view: dict[str, Any],
) -> dict[str, Any]:
    """The style fields a Map Layer sets (``fields``), as Map Viewer style values.

    A raster takes ``colormap`` (Colormap JSON; a continuous one's own min/max
    lock ``min`` and ``max`` too), ``bands`` and ``opacity``; a vector ``color``,
    ``opacity``, and ``colormap`` with ``field`` when both are set and the field
    exists (``view["vector"]["field"]`` then gives the field's range).
    """
    out: dict[str, Any] = {}
    if "opacity" in fields:
        out["opacity"] = layer.opacity
    if layer.kind == "raster" and view["type"] == types.RASTER:
        if layer.bands is not None:
            out["bands"] = list(layer.bands)
        cm = layer.colormap
        if cm is not None:
            out["colormap"] = cm.to_json()
            if cm.kind == types.CONTINUOUS and (cm.min is not None or cm.max is not None):
                out["min"], out["max"] = cm.min, cm.max
    elif layer.kind == "vector" and view["type"] == types.VECTOR:
        if layer.color is not None:
            out["color"] = layer.color.hex
        if layer.colormap is not None and layer.field is not None:
            with contextlib.suppress(tiles.MapError):
                view["vector"]["field"] = tiles.vector_field(cache, key, layer.field)
                out["colormap"] = layer.colormap.to_json()
                out["field"] = layer.field
    return out


class Session:
    """One open workflow in one project folder."""

    def __init__(
        self,
        project: Path,
        *,
        registry: Registry | None = None,
        trust: TrustStore | None = None,
        workflow: Path | None = None,
    ) -> None:
        self.project = Path(project).resolve()
        self.registry = registry if registry is not None else default_registry()
        self.trust = trust if trust is not None else TrustStore()
        self.user_settings = UserSettings(self.trust.path.parent / "settings.json")
        """The user's settings (theme), next to the trust file; not part of the workflow."""
        self.events = Broadcaster()
        self.lock = threading.RLock()
        self.graph = Graph()
        self.solver = Solver(self.graph)
        self.workflow_path: Path | None = None
        self.trusted = True
        self._opened_bytes: bytes | None = None
        self._initial = workflow
        self._executor: WorkerExecutor | None = None
        self._running = False
        self._thread: threading.Thread | None = None
        self._undo: list[dict[str, Any]] = []
        self._redo: list[dict[str, Any]] = []
        self.recovery = False
        """An autosave that differs from the opened workflow exists (SPEC 8)."""
        self.editors = ExternalEditors(self)
        """Nodes open in VS Code, synced through temp files."""
        self._layer_keys: dict[str, str] = {}
        """Each Map Layer's port key at the last refresh, to send ``map_changed``."""
        self._viewer_off: dict[str, tuple[bool, ...]] = {}
        """Each Map Viewer's disabled flag and its layers' "source disabled" flags at
        the last refresh, to send ``map_changed`` when one changes (change 05)."""
        self._timer: threading.Timer | None = None
        """Auto's wait after an edit (``AUTO_DELAY``), while it is pending."""
        self._timer_gen = 0
        """Bumped by each new wait, so a superseded timer that fires does nothing."""
        self._stopped = False
        """Stop was pressed: Auto does not restart until the next edit or open."""
        self._closed = False
        self.graph.subscribe(self._on_graph_change)

    # ── lifecycle ──
    @property
    def base_dir(self) -> Path:
        """Folder relative paths resolve against: the workflow's folder (SPEC 5)."""
        return self.workflow_path.parent if self.workflow_path is not None else self.project

    @property
    def executor(self) -> WorkerExecutor:
        if self._executor is None:
            raise RuntimeError("the session has not been started")
        return self._executor

    def start(self) -> None:
        self._executor = WorkerExecutor(
            self.graph, self.solver, base_dir=self.base_dir, on_event=self._on_event, lock=self.lock
        )
        if self._initial is not None:
            self.open(str(self._initial))
        else:
            self._check_recovery()

    def close(self) -> None:
        with self.lock:
            self._closed = True
            self._cancel_wait()
        self.editors.stop()
        tiles.release_files()
        if self._running:
            self.executor.stop()
        if self._thread is not None:
            self._thread.join(10)
        if self._executor is not None:
            self._executor.close()

    @property
    def running(self) -> bool:
        return self._running

    def wait(self, timeout: float | None = None) -> None:
        """Wait for the current run to finish, and for the auto run Auto starts right
        after it (for tests and the CLI); ``timeout`` bounds the whole wait."""
        deadline = None if timeout is None else time.monotonic() + timeout
        while True:
            with self.lock:
                thread = self._thread
            if thread is None:
                return
            left = None if deadline is None else max(0.0, deadline - time.monotonic())
            thread.join(left)
            if thread.is_alive():
                return  # timed out
            with self.lock:
                if self._thread is thread:  # no follow-up run started from its end
                    return

    # ── events ──
    def _on_event(self, e: Event) -> None:
        self.events.publish({"type": e.kind, "node": e.node_id, **e.data})
        if e.data.get("stale"):
            # the node changed or was disabled while it ran: its state is not the
            # event's (``out_of_date``, ``disabled`` or ``skipped``), so say it
            self.events.publish(self.states_message())

    def states_message(self) -> dict[str, Any]:
        with self.lock:
            return {
                "type": "states",
                "states": dict(self.solver.states),
                "out_of_date": self.solver.out_of_date_count,
                "run_mode": self.run_mode,
            }

    # ── Auto (change 05, section 1) ──
    @property
    def run_mode(self) -> str:
        """``auto`` or ``manual``, from the workflow's ``view`` (``auto`` when missing)."""
        return MANUAL if self.graph.view.get("run_mode") == MANUAL else AUTO

    def _on_graph_change(self, changed: set[str], removed: set[str]) -> None:
        """The graph's listener: every edit that marks nodes out of date (settings,
        code, ports, wires, values, delete, paste, undo/redo, recover) lands here,
        under the lock; moves, display, groups and view never call it."""
        if changed or removed:
            self._edited()

    def _edited(self) -> None:
        """A result-changing edit (call under the lock): in Auto, (re)start the wait."""
        self._stopped = False
        if self.run_mode == AUTO:
            self._schedule()

    def _schedule(self) -> None:
        self._cancel_wait()
        if not AUTO_RUNS or self._closed:
            return
        self._timer_gen += 1
        timer = threading.Timer(AUTO_DELAY, self._on_wait, args=(self._timer_gen,))
        timer.daemon = True
        self._timer = timer
        timer.start()

    def _cancel_wait(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        self._timer_gen += 1

    def _on_wait(self, gen: int) -> None:
        """The wait ended: start an auto run, unless a run is active (its end takes over)."""
        with self.lock:
            if gen != self._timer_gen:
                return  # a newer edit restarted the wait
            self._timer = None
            self._auto_start()

    def _auto_start(self) -> bool:
        """Start an auto run of everything out of date or never run (call under the
        lock); ``False`` when Auto does not apply or nothing is left to run."""
        if (
            not AUTO_RUNS
            or self._closed
            or self.run_mode != AUTO
            or not self.trusted
            or self._running
            or self._executor is None
            or not self.solver.auto_plan()
        ):
            return False
        self._start_run(RUN_ALL, None, auto=True)
        return True

    def _publish_states(self) -> None:
        self._refresh_views()
        self.events.publish(self.states_message())

    def _refresh_views(self) -> None:
        """Rebuild the view nodes (no Run, change 03 section 4); send ``map_changed``
        for each Map Layer whose layer changed (its port key), with the Map Viewers
        downstream of it, so open maps redraw at once."""
        with self.lock:
            if self._executor is None or self._running:
                return
            keys = self._executor.refresh_views()
            now = {
                nid: keys.ports[nid]["layer"]
                for nid, node in self.graph.nodes.items()
                if node.component == PARAM_LAYER
            }
            changed = [
                n for n, k in now.items() if n in self._layer_keys and self._layer_keys[n] != k
            ]
            self._layer_keys = now
            self._viewers_disabled_changed()
            for nid in changed:
                viewers = sorted(
                    n
                    for n in self.graph.downstream(nid)
                    if self.graph.nodes[n].component == PARAM_MAP
                )
                self.events.publish({"type": "map_changed", "node": nid, "viewers": viewers})

    def _viewers_disabled_changed(self) -> None:
        """``map_changed`` for each Map Viewer that was disabled or enabled, or whose
        layers' sources were, so an open map redraws without a Run (call under lock)."""
        now = {
            nid: (
                node.enabled,
                *(w.src in self.solver.off for w in self.graph.wires_into(nid, "layers")),
            )
            for nid, node in self.graph.nodes.items()
            if node.component == PARAM_MAP
        }
        for nid, flags in now.items():
            if nid in self._viewer_off and self._viewer_off[nid] != flags:
                self.events.publish({"type": "map_changed", "node": nid, "viewers": [nid]})
        self._viewer_off = now

    # ── guards ──
    def _check_trusted(self) -> None:
        if not self.trusted:
            raise Forbidden(UNTRUSTED)

    def _check_idle(self) -> None:
        """Refuse what a run cannot share: a second run, opening, Clear cache, Save
        as into another folder. Edits apply at once during a run (change 05, 3)."""
        if self._running:
            raise Conflict(RUNNING_MSG)

    def _node(self, node_id: str) -> Node:
        try:
            return self.graph.nodes[node_id]
        except KeyError:
            raise NotFound(f'no node "{node_id}"') from None

    def _resolve(self, path: str, *, suffix: str | None = None) -> Path:
        p = Path(path)
        full = (p if p.is_absolute() else self.project / p).resolve()
        try:
            full.relative_to(self.project)
        except ValueError:
            raise BadRequest(f"{path} is outside the project folder") from None
        if suffix is not None and full.suffix.lower() != suffix:
            raise BadRequest(f"{path} is not a {suffix} file")
        return full

    def _rel(self, path: Path) -> str:
        return PurePosixPath(*path.relative_to(self.project).parts).as_posix()

    # ── history ──
    def _snapshot(self) -> dict[str, Any]:
        """The workflow document without its view (zoom and display are not undone)."""
        doc = graph_to_dict(self.graph)
        doc.pop("view", None)
        return copy.deepcopy(doc)

    @contextlib.contextmanager
    def _edit(self) -> Iterator[None]:
        """Record whatever the block changes as one undo step, even if it then fails."""
        before = self._snapshot()
        try:
            yield
        finally:
            if self._snapshot() != before:
                self._undo.append(before)
                del self._undo[:-HISTORY_LIMIT]
                self._redo.clear()
                self.recovery = False  # the autosave now holds this session's edits
                self._autosave()

    def _step(self, source: list[dict[str, Any]], target: list[dict[str, Any]]) -> None:
        with self.lock:
            self._check_trusted()
            if not source:
                return
            doc = source.pop()
            target.append(self._snapshot())
            apply_dict(self.graph, doc, self.registry)
            self._autosave()
            self._publish_states()

    def undo(self) -> None:
        self._step(self._undo, self._redo)

    def redo(self) -> None:
        self._step(self._redo, self._undo)

    # ── unsaved changes and autosave ──
    def _comparable(self, doc: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in doc.items() if k != "geoknit_version"}

    @property
    def dirty(self) -> bool:
        """The workflow differs from its file (has any content, when new)."""
        doc = graph_to_dict(self.graph, self.base_dir)
        if self._opened_bytes is None:
            return bool(doc["nodes"] or doc["groups"])
        try:
            saved = json.loads(self._opened_bytes.decode("utf-8"))
        except ValueError:
            return True
        return self._comparable(doc) != self._comparable(saved)

    def autosave_path(self, workflow: Path | None = None) -> Path:
        """``<trust folder>/autosave/<name>-<hash>.geoknit``, one per workflow file.

        Outside the project folder on purpose: a shared folder cannot plant
        an autosave that would skip the trust question.
        """
        key = str(workflow) if workflow is not None else str(self.project / "untitled")
        digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]
        stem = workflow.stem if workflow is not None else "untitled"
        return self.trust.path.parent / "autosave" / f"{stem}-{digest}.geoknit"

    def _autosave(self) -> None:
        path = self.autosave_path(self.workflow_path)
        try:
            if self.dirty:
                path.parent.mkdir(parents=True, exist_ok=True)
                tmp = path.with_suffix(".tmp")
                text = dumps(graph_to_dict(self.graph, self.base_dir))
                tmp.write_text(text, encoding="utf-8", newline="\n")
                tmp.replace(path)
            else:
                path.unlink(missing_ok=True)
        except OSError:
            pass  # best effort: autosave must never break an edit

    def _read_autosave(self) -> dict[str, Any] | None:
        try:
            data = json.loads(self.autosave_path(self.workflow_path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return data if isinstance(data, dict) else None

    def _check_recovery(self) -> None:
        """After opening: offer the autosave if it holds something else."""
        data = self._read_autosave()
        current = graph_to_dict(self.graph, self.base_dir)
        self.recovery = data is not None and self._comparable(data) != self._comparable(current)
        if not self.recovery:
            self.autosave_path(self.workflow_path).unlink(missing_ok=True)

    def recover(self, restore: bool) -> None:
        """Restore the autosave as one undo step, or discard it."""
        with self.lock:
            self._check_trusted()
            if not self.recovery:
                raise BadRequest("there is no autosave to recover")
            if not restore:
                self.autosave_path(self.workflow_path).unlink(missing_ok=True)
                self.recovery = False
                return
            data = self._read_autosave()
            if data is None:
                self.recovery = False
                raise BadRequest("the autosave can no longer be read")
            with self._edit():
                apply_dict(self.graph, data, self.registry, view=True)
            self.recovery = False
            self._edited()  # also when the autosave's view switched the run mode to Auto
            self._publish_states()

    # ── views ──
    def node_view(self, node_id: str) -> dict[str, Any]:
        node = self._node(node_id)
        view: dict[str, Any] = {
            "id": node.id,
            "component": node.component,
            "title": node.title,
            "state": self.solver.states.get(node.id),
            "position": node.position,
            "display": node.display,
            "enabled": node.enabled,
            "inputs": _ports(node.inputs.values()),
            "outputs": _output_ports(self.graph, node),
        }
        if node.component == PARAM_TEXT:
            view["value"] = node.value
        elif node.component == PARAM_SLIDER:
            view.update(
                min=node.min, max=node.max, step=node.step, value=node.value, integer=node.integer
            )
        elif node.component == PARAM_NUMBER:
            view.update(value=node.value, integer=node.integer)
        elif node.component == PARAM_VALUE_LIST:
            # The output type follows the options: ``outputs[0].type`` (change 01, 8).
            view.update(options=[dict(o) for o in node.options or []], value=node.value)
        elif node.component in (PARAM_TOGGLE, PARAM_COLOR, PARAM_COLORMAP):
            view["value"] = types.to_json_value(node.value)
        elif node.component == PARAM_PANEL:
            view["size"] = node.extra.get("size")
        elif node.component == PARAM_MAP:
            view["map"] = copy.deepcopy(node.extra.get("map", {}))
        elif node.component == PARAM_LAYER:
            view["style"] = copy.deepcopy(node.style)
            view["layer"] = self._layer_view(node_id)
        elif not node.is_param:
            spec = node.spec
            view.update(
                source=node.source,
                version=node.version,
                based_on=node.based_on,
                modified=is_modified(node),
                parse_error=str(node.parse_error) if node.parse_error is not None else None,
                category=spec.category if spec else None,
                icon=spec.icon if spec else None,
                settings=[_setting_view(s) for s in spec.settings.values()] if spec else [],
                editable_ports=spec.ports.as_dict() if spec and spec.ports else None,
            )
        return view

    def _layer_view(self, node_id: str) -> dict[str, Any] | None:
        """``{key, value, issues, wired}`` of a Map Layer as last built, or ``None``."""
        ex = self._executor
        build = ex.layers.get(node_id) if ex is not None else None
        if ex is None or build is None:
            return None
        key = self._layer_keys.get(node_id)
        return {"key": key, **build.to_json()}

    def layer_info(self, node_id: str) -> dict[str, Any]:
        """A Map Layer for its window (``GET /api/layer/{id}``): the node's ``layer``
        view plus ``columns`` of a vector and ``bands`` (names) of a raster, read
        from the data's disk cache entry (``null`` until it has a result)."""
        with self.lock:
            node = self._node(node_id)
            if node.component != PARAM_LAYER:
                raise BadRequest(f"{node.title} is not a Map Layer")
            self._refresh_views()
            view = self._layer_view(node_id) or {"key": None, "value": None, "issues": {}}
            out: dict[str, Any] = {
                "node": node_id,
                "state": self.solver.states.get(node_id),
                "style": copy.deepcopy(node.style),
                **view,
                "columns": None,
                "bands": None,
            }
            layer = view.get("value")
            folder = self.executor.cache_dir
            if layer is None or folder is None or out["state"] != DONE:
                return out
            cache = DiskCache(folder)
            try:
                if layer["kind"] == "vector":
                    out["columns"] = tiles.describe_vector(cache, layer["source"])["columns"]
                else:
                    out["bands"] = cache.band_names(layer["source"])
            except (CacheMiss, tiles.MapError):
                pass
            return out

    def status(self) -> dict[str, Any]:
        """Python version and worker state, for the top bar."""
        return {
            "python": ".".join(platform.python_version_tuple()[:2]),
            "worker": "running" if self._running else "idle",
            "pid": self._executor.pid if self._executor is not None else None,
        }

    def _publish_worker(self) -> None:
        self.events.publish({"type": "worker", **self.status()})

    def set_view(self, changes: dict[str, Any]) -> dict[str, Any]:
        """Canvas-wide view: ``display`` (text | icon), ``zoom``, ``offset``,
        ``run_mode`` (auto | manual; switching to Auto counts as an edit)."""
        with self.lock:
            self._check_trusted()
            if "display" in changes and changes["display"] not in ("text", "icon"):
                raise BadRequest("display must be text or icon")
            if "run_mode" in changes and changes["run_mode"] not in RUN_MODES:
                raise BadRequest("run_mode must be auto or manual")
            before = self.run_mode
            self.graph.view.update(changes)
            self._autosave()
            if self.run_mode != before:
                if self.run_mode == AUTO:
                    self._edited()
                else:
                    self._cancel_wait()
                self.events.publish(self.states_message())
            return dict(self.graph.view)

    def graph_view(self) -> dict[str, Any]:
        with self.lock:
            return {
                "workflow": graph_to_dict(self.graph, self.base_dir),
                "nodes": {nid: self.node_view(nid) for nid in self.graph.nodes},
                "out_of_date": self.solver.out_of_date_count,
                "path": self._rel(self.workflow_path) if self.workflow_path else None,
                "trusted": self.trusted,
                "running": self._running,
                "dirty": self.dirty,
                "can_undo": bool(self._undo),
                "can_redo": bool(self._redo),
                "recovery": self.recovery,
                "run_mode": self.run_mode,
            }

    def components(self) -> dict[str, Any]:
        """``{components, tabs}``: the library and Params nodes in ribbon order (change 01, 7)."""
        out = self.registry.entries()
        for entry in out:
            spec = self.registry.spec(entry["ref"])
            entry["settings"] = [_setting_view(s) for s in spec.settings.values()]
        return library(out)

    def component_icon(self, ref: str) -> Path:
        """The ``.svg`` file a component's ``icon:`` names (change 01, section 9)."""
        path = self.registry.icon_path(ref)
        if path is None:
            raise NotFound(f'"{ref}" has no .svg icon inside its folder')
        return path

    def output(self, node_id: str) -> dict[str, Any]:
        """State, log, error, and per port: the summary, the Panel view and the
        port key (for ``GET /api/table/{key}``); ``disk_cache`` says whether later
        table pages can be read (change 01, section 11)."""
        with self.lock:  # a run writes these from its thread
            self._node(node_id)
            ex = self.executor
            summaries = dict(ex.summaries.get(node_id, {}))
            error = ex.errors.get(node_id)
            if node_id in self.solver.off:  # disabled, or skipped because of it (change 05)
                reason = self.solver.disabled_message(node_id)
                error = f"skipped: {reason}" if reason is not None else None
            return {
                "state": self.solver.states.get(node_id),
                "log": list(ex.logs.get(node_id, [])),
                "error": error,
                "outputs": summaries,
                "views": dict(ex.views.get(node_id, {})),
                "keys": {port: ex.done_port_key(node_id, port) for port in summaries},
                "disk_cache": ex.cache_dir is not None,
            }

    def table_page(self, key: str, offset: int, limit: int) -> dict[str, Any]:
        """A page of a cached Table or Vector (``GET /api/table/{key}``)."""
        folder = self.executor.cache_dir
        if folder is None:
            raise NotFound("the disk cache is off: only the first page of a table is shown")
        return tables.table_page(DiskCache(folder), key, offset, limit)

    # ── edits ──
    def add_node(
        self, component: str, position: Iterable[float], source: str | None = None
    ) -> dict[str, Any]:
        with self.lock:
            self._check_trusted()
            if source is not None and component != INLINE:
                raise BadRequest('"source" is only for inline components')
            with self._edit():
                node = self.graph.add_component(
                    component, self.registry, position=position, source=source
                )
            self._publish_states()
            return self.node_view(node.id)

    def patch_node(self, node_id: str, changes: dict[str, Any]) -> dict[str, Any]:
        """Apply ``source``, ``ports``, ``settings``, slider fields / ``value``, ``enabled``,
        ``position``, ``display``."""
        with self.lock:
            self._check_trusted()
            node = self._node(node_id)
            affects_results = set(changes) - {"position", "display", "size", "map"}
            with self._edit():
                self._apply_patch(node, changes)
            if affects_results:
                self._publish_states()
            return self.node_view(node_id)

    def _apply_patch(self, node: Node, changes: dict[str, Any]) -> None:
        node_id, g = node.id, self.graph
        if "enabled" in changes:
            enabled = changes["enabled"]
            if not isinstance(enabled, bool):
                raise BadRequest("enabled must be true or false")
            if not node.can_disable:
                raise BadRequest(DISABLE_PARAMS_MSG)
            g.set_enabled(node_id, enabled)
        if "source" in changes:
            g.set_source(node_id, changes["source"])
        if changes.get("ports") is not None:
            ports = changes["ports"]
            ins, outs = ports.get("inputs"), ports.get("outputs")
            g.set_ports(
                node_id,
                None if ins is None else list(ins),
                None if outs is None else list(outs),
            )
        for name, value in (changes.get("settings") or {}).items():
            g.set_setting(node_id, name, value)
        self._apply_value_patch(node, changes)
        if "style" in changes:  # Map Layer: merged, ``null`` resets a field (or all of it)
            style = changes["style"]
            g.set_style(node_id, {k: None for k in node.style} if style is None else style)
        if "position" in changes:
            g.set_position(node_id, changes["position"])
        if "display" in changes:
            g.set_display(node_id, changes["display"])
        if "size" in changes:
            if node.component != PARAM_PANEL:
                raise BadRequest(f"{node.title} has no size")
            size = changes["size"]
            if size is None:
                node.extra.pop("size", None)
            elif len(size) != 2 or min(size) <= 0:
                raise BadRequest("size must be [width, height] above 0")
            else:
                node.extra["size"] = list(size)
        if "map" in changes:
            if node.component != PARAM_MAP:
                raise BadRequest(f"{node.title} is not a Map Viewer")
            try:
                node.extra["map"] = tiles.merge_settings(node.extra.get("map"), changes["map"])
            except tiles.MapError as exc:
                raise BadRequest(exc.message) from None
            if not node.extra["map"]:
                del node.extra["map"]

    def _apply_value_patch(self, node: Node, changes: dict[str, Any]) -> None:
        """``min``/``max``/``step``, ``integer``, ``options`` and ``value`` of a Params node."""
        node_id, g = node.id, self.graph
        limits = {k: changes[k] for k in ("min", "max", "step") if k in changes}
        integer = changes.get("integer")
        value = changes.get("value")
        if "integer" in changes and node.component not in (PARAM_SLIDER, PARAM_NUMBER):
            raise BadRequest(f"{node.title} has no integer mode")
        if "options" in changes and node.component != PARAM_VALUE_LIST:
            raise BadRequest(f"{node.title} has no options")
        if node.component == PARAM_SLIDER or limits:
            if limits or "value" in changes or "integer" in changes:
                g.set_slider(node_id, **limits, value=value, integer=integer)
        elif node.component == PARAM_NUMBER:
            if "value" in changes or "integer" in changes:
                g.set_number(node_id, value=value, integer=integer)
        elif "options" in changes:
            g.set_options(node_id, changes["options"], value=value)
        elif "value" in changes:
            g.set_value(node_id, value)

    def enable(self, nodes: Iterable[str], enabled: bool) -> list[str]:
        """Enable or disable several nodes as one undo step (``POST /api/enable``,
        change 05 section 5); return the nodes. Params nodes refuse it (400)."""
        with self.lock:
            self._check_trusted()
            ids = list(dict.fromkeys(nodes))
            for nid in ids:
                if not self._node(nid).can_disable:
                    raise BadRequest(DISABLE_PARAMS_MSG)
            with self._edit():
                for nid in ids:
                    self.graph.set_enabled(nid, enabled)
            self._publish_states()
            return ids

    def remove_node(self, node_id: str) -> None:
        with self.lock:
            self._check_trusted()
            self._node(node_id)
            with self._edit():
                self.graph.remove_node(node_id)
            self._publish_states()

    def add_wire(self, src: str, src_port: str, dst: str, dst_port: str) -> None:
        with self.lock:
            self._check_trusted()
            self._node(src)
            self._node(dst)
            with self._edit():
                self.graph.add_wire(src, src_port, dst, dst_port)
            self._publish_states()

    def remove_wire(self, src: str, src_port: str, dst: str, dst_port: str) -> None:
        with self.lock:
            self._check_trusted()
            with self._edit():
                self.graph.remove_wire(src, src_port, dst, dst_port)
            self._publish_states()

    # ── edits of several things at once (one undo step each) ──
    def delete(self, nodes: Iterable[str], wires: Iterable[tuple[str, str, str, str]]) -> None:
        """Remove wires, then nodes together with their wires."""
        node_ids, wire_list = list(nodes), list(wires)
        with self.lock:
            self._check_trusted()
            for nid in node_ids:
                self._node(nid)
            with self._edit():
                for w in wire_list:
                    if w[0] not in node_ids and w[2] not in node_ids:
                        self.graph.remove_wire(*w)
                for nid in node_ids:
                    self.graph.remove_node(nid)
            self._publish_states()

    def move(self, positions: dict[str, list[float]]) -> None:
        """Move several nodes; allowed during a run."""
        with self.lock:
            self._check_trusted()
            for nid, pos in positions.items():
                self._node(nid)
                if len(pos) != 2:
                    raise BadRequest("a position is [x, y]")
            with self._edit():
                for nid, pos in positions.items():
                    self.graph.set_position(nid, pos)

    def paste(
        self,
        nodes: list[dict[str, Any]],
        wires: list[dict[str, Any]],
        offset: Iterable[float] = (20, 20),
    ) -> list[str]:
        """Add copies of workflow-format nodes under new ids, with the wires among them."""
        dx, dy = list(offset)
        with self.lock:
            self._check_trusted()
            ids: dict[str, str] = {}
            with self._edit():
                for raw in nodes:
                    if not isinstance(raw, dict) or "id" not in raw:
                        raise BadRequest("each pasted node needs an id")
                    x, y = raw.get("position", [0, 0])
                    new_id = self.graph.new_id()
                    copied = {**copy.deepcopy(raw), "id": new_id, "position": [x + dx, y + dy]}
                    try:
                        self.graph.add_node(node_from_dict(copied, self.registry))
                    except (GraphError, WorkflowError) as exc:
                        raise BadRequest(f"cannot paste: {exc}") from None
                    ids[str(raw["id"])] = new_id
                for w in wires:
                    try:
                        (src, sp), (dst, dp) = w["from"], w["to"]
                    except (KeyError, TypeError, ValueError):
                        raise BadRequest(f"bad wire {w}") from None
                    if src in ids and dst in ids:
                        self.graph.add_wire(ids[src], sp, ids[dst], dp)
            self._publish_states()
            return list(ids.values())

    # ── groups (canvas only, so allowed during a run) ──
    def _members(self, nodes: Iterable[str]) -> list[str]:
        members = list(dict.fromkeys(nodes))
        if not members:
            raise BadRequest("a group needs at least one node")
        for nid in members:
            self._node(nid)
        return members

    def _group(self, index: int) -> dict[str, Any]:
        if not 0 <= index < len(self.graph.groups):
            raise NotFound(f"no group {index}")
        return self.graph.groups[index]

    def add_group(self, title: str, nodes: Iterable[str]) -> int:
        """Add a labelled box around ``nodes``; return its index."""
        with self.lock:
            self._check_trusted()
            members = self._members(nodes)
            with self._edit():
                self.graph.groups.append({"title": title, "nodes": members})
            return len(self.graph.groups) - 1

    def patch_group(
        self, index: int, title: str | None = None, nodes: Iterable[str] | None = None
    ) -> dict[str, Any]:
        with self.lock:
            self._check_trusted()
            group = self._group(index)
            members = self._members(nodes) if nodes is not None else None
            with self._edit():
                if title is not None:
                    group["title"] = title
                if members is not None:
                    group["nodes"] = members
            return dict(group)

    def remove_group(self, index: int) -> None:
        """Ungroup; the nodes stay."""
        with self.lock:
            self._check_trusted()
            self._group(index)
            with self._edit():
                del self.graph.groups[index]

    # ── running ──
    def run(self, mode: str = RUN_ALL, node_id: str | None = None) -> list[str]:
        """Start a run in the background; return the planned node ids."""
        with self.lock:
            self._check_trusted()
            self._check_idle()
            if node_id is not None:
                self._node(node_id)
            self.solver.plan(mode, node_id)  # a bad mode or node answers 400 here
            return self._start_run(mode, node_id, auto=False)

    def _start_run(self, mode: str, node_id: str | None, *, auto: bool) -> list[str]:
        """Start a run's thread (call under the lock)."""
        tiles.release_files()  # Windows: the run may replace or evict files the map has open
        # The run works on a snapshot taken now, under the lock (change 05, 3).
        snapshot = self.executor.prepare(mode, node_id, auto=auto)
        thread = threading.Thread(
            target=self._run, args=(snapshot, auto), name="geoknit-run", daemon=True
        )
        self._running, self._stopped = True, False
        try:
            thread.start()
        except BaseException:
            self._running = False
            self.executor.cancel(snapshot)
            raise
        self._thread = thread  # started first, so ``wait`` can always join it
        self._publish_worker()
        return list(snapshot.plan)

    def _run(self, snapshot: RunSnapshot, auto: bool) -> None:
        report: RunReport | None = None
        message: str | None = None
        try:
            report = self.executor.run(snapshot.mode, snapshot=snapshot)
        except Exception as exc:  # noqa: BLE001  (reported to the browser, never lost)
            message = f"{type(exc).__name__}: {exc}"
        finally:
            with self.lock:
                self._running = False
            self._publish_states()
            self._publish_worker()
            finished: dict[str, Any] = {"type": "run_finished", "auto": auto}
            finished["report"] = report_dict(report) if report is not None else None
            if message is not None:
                finished["error"] = message
            self.events.publish(finished)
            with self.lock:
                # Auto takes over what is left: at once, or when a recent edit's wait
                # ends. Not after Stop, nor after the run itself broke or did nothing
                # at all (it would loop).
                if (
                    message is None
                    and report is not None
                    and _progressed(report)
                    and not self._stopped
                    and self._timer is None
                ):
                    self._auto_start()

    def stop(self) -> None:
        with self.lock:
            self._stopped = True  # Auto waits for the next edit
            self._cancel_wait()
        self.executor.stop()

    def clear_cache(self) -> bool:
        with self.lock:
            self._check_idle()
            tiles.release_files()
            complete = self.executor.clear_cache()
            self._publish_states()
            return complete

    # ── files ──
    def save(self, path: str | None = None) -> str:
        with self.lock:
            if path is None:
                if self.workflow_path is None:
                    raise BadRequest("give a path to save a new workflow")
                target = self.workflow_path
            else:
                target = self._resolve(path, suffix=".geoknit")
            if target.parent != self.base_dir:
                self._check_idle()
            text = dumps(graph_to_dict(self.graph, base_dir=target.parent))
            data = text.encode("utf-8")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            self.trust.add(data)
            old_base = self.base_dir
            for p in {self.autosave_path(self.workflow_path), self.autosave_path(target)}:
                p.unlink(missing_ok=True)
            self.recovery = False
            self.workflow_path, self._opened_bytes, self.trusted = target, data, True
            if self.base_dir != old_base:
                self.executor.attach(self.graph, self.solver, base_dir=self.base_dir)
                self._publish_states()
            return self._rel(target)

    def open(self, path: str) -> dict[str, Any]:
        with self.lock:
            self._check_idle()
            target = self._resolve(path, suffix=".geoknit")
            try:
                data = target.read_bytes()
            except OSError as exc:
                raise BadRequest(f"cannot open {path}: {exc.strerror or exc}") from None
            try:
                raw = json.loads(data.decode("utf-8"))
            except (UnicodeDecodeError, ValueError) as exc:
                raise BadRequest(f"{target.name} is not valid JSON: {exc}") from None
            if not isinstance(raw, dict):
                raise BadRequest(f"{target.name} is not a GeoKnit workflow")
            graph = graph_from_dict(raw, self.registry)
            graph.subscribe(self._on_graph_change)
            solver = Solver(graph)
            self.graph, self.solver = graph, solver
            self.workflow_path, self._opened_bytes = target, data
            self.trusted = self.trust.is_trusted(data)
            self._layer_keys = {}
            self._viewer_off = {}
            self._undo.clear()
            self._redo.clear()
            self.editors.clear()
            self._check_recovery()
            self.executor.attach(graph, solver, base_dir=self.base_dir)
            self.events.publish({"type": "workflow_opened", "path": self._rel(target)})
            self._publish_states()
            self._opened()
            return self.graph_view()

    def _opened(self) -> None:
        """Opening in Auto runs everything out of date, trusted workflows only (call
        under the lock); cache hits come back at once."""
        self._cancel_wait()
        self._stopped = False
        self._auto_start()

    def export_py(self, path: str | None = None, overwrite: bool = False) -> dict[str, Any]:
        """The workflow as a Python script (SPEC 10); written into the project if ``path``."""
        with self.lock:
            name = self.workflow_path.name if self.workflow_path is not None else "workflow.geoknit"
            try:
                result = export_script(self.graph, workflow_name=name, base_dir=self.base_dir)
            except ExportError as exc:
                raise BadRequest(f"cannot export: {exc}") from None
            warnings = list(result.warnings)
            written: str | None = None
            if path is not None:
                target = self._resolve(path, suffix=".py")
                if target.exists() and not overwrite:
                    raise Conflict(f"{self._rel(target)} already exists")
                if target.parent != self.base_dir:
                    warnings.append(
                        "the script is not next to the workflow, so its relative paths "
                        "will not find the data"
                    )
                try:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text(result.script, encoding="utf-8", newline="\n")
                except OSError as exc:
                    raise BadRequest(f"cannot write {path}: {exc.strerror or exc}") from None
                written = self._rel(target)
            return {"script": result.script, "path": written, "warnings": warnings}

    # ── component files (SPEC 4) ──
    def save_component(self, node_id: str, overwrite: bool = False) -> dict[str, Any]:
        """Write the node's code to ``<user folder>/<category>/<name>.py`` (Save as component…)."""
        with self.lock:
            self._check_trusted()
            node = self._node(node_id)
            if node.is_param or node.source is None:
                raise BadRequest(f"{node.title} is not a component")
            folder = self.registry.user_dir
            if folder is None:
                raise BadRequest("there is no user component folder")
            try:
                spec = parse_component(node.source)
            except ComponentParseError as exc:
                raise BadRequest(f"fix the code first: {exc}") from None
            category, name = slugify(spec.category), slugify(spec.name)
            target = folder / category / f"{name}.py"
            ref = f"user/{category}/{name}"
            if target.exists() and not overwrite:
                raise Conflict(f'a user component "{spec.name}" ({ref}) already exists')
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(node.source, encoding="utf-8", newline="")
            except OSError as exc:
                raise BadRequest(f"cannot write {target}: {exc.strerror or exc}") from None
            self.registry.reload_user()
            return {"ref": ref, "path": str(target)}

    def open_in_editor(self, node_id: str) -> dict[str, Any]:
        """Write the node's file to a temp folder, start VS Code, keep both in sync."""
        with self.lock:
            self._check_trusted()
            node = self._node(node_id)
            if node.is_param or node.source is None:
                raise BadRequest(f"{node.title} has no code")
            try:
                path = self.editors.open(node_id, node.title, node.source)
            except EditorError as exc:
                raise BadRequest(str(exc)) from None
            return {"path": str(path)}

    # ── Map Viewer (SPEC 8) ──
    def map_cache(self) -> DiskCache:
        """The disk cache the Map Viewer reads layers from."""
        folder = self.executor.cache_dir
        if folder is None:
            raise BadRequest("the disk cache is off, so the Map Viewer has nothing to show")
        return DiskCache(folder)

    def _map_inputs(self, node_id: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        """Each wire into the Map Viewer as layer stubs, and its saved settings.

        One stub per wire, in wire order; a list result stored one file per element
        gives one stub per element (``<id>.<port>[i]``, key ``<port key>[i]``). A
        wire from a Map Layer (also through Panels) draws the layer's ``source``;
        its stub carries ``from_layer`` and, internally, the ``MapLayer`` and the
        fields the Map Layer sets (``_layer``, ``_set``).
        """
        with self.lock:
            node = self._node(node_id)
            if node.component != PARAM_MAP:
                raise BadRequest(f"{node.title} is not a Map Viewer")
            ex = self._executor
            folder = ex.cache_dir if ex is not None else None
            cache = DiskCache(folder) if folder is not None else None
            layers: list[dict[str, Any]] = []
            for w in self.graph.wires_into(node_id, "layers"):
                src = self.graph.nodes[w.src]
                stub: dict[str, Any] = {
                    "id": f"{w.src}.{w.src_port}",
                    "title": f"{src.title} › {w.src_port}",
                    "source": [w.src, w.src_port],
                    "key": None,
                    "from_layer": None,
                }
                origin = origin_wire(self.graph, w)
                from_layer = self.graph.nodes[origin.src].component == PARAM_LAYER
                if w.src in self.solver.off:  # its source is disabled (change 05, 5)
                    if from_layer:
                        stub = self._layer_stub(stub, origin.src)
                        stub.pop("_layer", None)
                        stub.pop("_set", None)
                        stub.pop("_issue", None)
                    stub.update(key=None, _disabled=True)
                    layers.append(stub)
                    continue
                if from_layer:
                    layers.append(self._layer_stub(stub, origin.src))
                    continue
                done = self.solver.states.get(w.src) == DONE
                key = ex.done_port_key(w.src, w.src_port) if done and ex is not None else None
                stub["key"] = key
                layers.extend(self._list_stubs(stub, cache) if key is not None else [stub])
            return layers, copy.deepcopy(node.extra.get("map", {}))

    def _layer_stub(self, stub: dict[str, Any], layer_id: str) -> dict[str, Any]:
        """A Map Layer's wire: its layer's data, once that is done (change 03, section 4)."""
        ex = self._executor
        build = ex.layers.get(layer_id) if ex is not None else None
        stub["from_layer"] = layer_id
        layer = build.layer if build is not None else None
        if build is None or layer is None:
            issue = build.issues.get("data") if build is not None else None
            stub["_issue"] = issue or "wire a Raster or Vector into the Map Layer"
            return stub
        stub["title"] = layer.name
        stub["_layer"] = layer
        stub["_set"] = set_fields(self.graph, layer_id, build)
        if self.solver.states.get(layer_id) == DONE:
            # the data's last done result, as a raw wire draws it (a changed file is
            # only seen at the next Run); the layer's own key is the fallback
            stub["key"] = layer.source
            data = self.graph.wires_into(layer_id, "data")
            if data and ex is not None:
                origin = origin_wire(self.graph, data[0])
                stub["key"] = ex.done_port_key(origin.src, origin.src_port) or layer.source
        return stub

    @staticmethod
    def _list_stubs(stub: dict[str, Any], cache: DiskCache | None) -> list[dict[str, Any]]:
        """A list result stored one file per element: one stub per element."""
        if cache is None:
            return [stub]
        try:
            _, info = cache.port_info(stub["key"])
        except CacheMiss:
            return [stub]
        if info.get("access") != "list" or info.get("format") != "list":
            return [stub]
        count = int(info.get("count") or 0)
        return [
            {
                **stub,
                "id": f"{stub['id']}[{i}]",
                "title": f"{stub['title']} [{i}]",
                "key": f"{stub['key']}[{i}]",
            }
            for i in range(count)
        ]

    def map_view(self, node_id: str) -> dict[str, Any]:
        """The layers of a Map Viewer, described from the disk cache.

        ``status`` per layer: ``ready``, ``not_run`` (no result yet, or no longer
        cached), ``no_cache`` (disk cache off), ``unsupported`` (not a Raster or
        Vector), ``disabled`` (its source is disabled, directly, through a Map
        Layer or further upstream: ``disabled: true``, message "source disabled",
        no key) or ``error``. A disabled Map Viewer has ``disabled: true`` and no
        layers (change 05, section 5). A large source raster gets its viewing overviews
        here, the first time it is shown. A layer from a Map Layer has
        ``from_layer`` (its node id) and ``locked``: the style fields the Map Layer
        sets, whose values in ``style`` win over the ones saved in ``map.styles``.
        """
        stubs, settings = self._map_inputs(node_id)
        with self.lock:
            viewer_disabled = not self.graph.nodes[node_id].enabled
        if viewer_disabled:
            stubs = []
        folder = self.executor.cache_dir
        cache = DiskCache(folder) if folder is not None else None
        saved = settings.get("styles", {})
        layers = []
        for layer in stubs:
            map_layer: types.MapLayer | None = layer.pop("_layer", None)
            fields: frozenset[str] = layer.pop("_set", frozenset())
            issue: str | None = layer.pop("_issue", None)
            disabled: bool = layer.pop("_disabled", False)
            layer.update(status="ready", message=None, type=None, locked=[], disabled=disabled)
            key = layer["key"]
            try:
                if disabled:
                    layer.update(status="disabled", message=DISABLED_LAYER_MSG)
                elif issue is not None:
                    layer.update(status="not_run", message=issue)
                elif key is None:
                    layer.update(status="not_run", message="run to see this layer")
                elif cache is None:
                    layer.update(status="no_cache", message="the disk cache is off")
                else:
                    _, info = cache.port_info(key)
                    layer["type"] = info.get("type")
                    if info.get("access") == "list":  # a list of simple values (one JSON file)
                        layer["type"] = f"list of {layer['type'] or 'values'}"
                    if layer["type"] == "Raster":
                        layer["raster"] = tiles.describe_raster(cache, key)
                        default = layer["raster"]["default_style"]
                    elif layer["type"] == "Vector":
                        layer["vector"] = tiles.describe_vector(cache, key)
                        default = layer["vector"]["default_style"]
                    else:
                        layer.update(
                            status="unsupported",
                            message=f"a {layer['type']} cannot be shown on a map",
                        )
                    if layer["status"] == "ready":
                        locked: dict[str, Any] = {}
                        if map_layer is not None:
                            locked = _locked_style(cache, key, map_layer, fields, layer)
                        own = saved.get(layer["id"], {})
                        free = {k: v for k, v in own.items() if k not in locked}
                        layer["style"] = {**default, **free, **locked}
                        layer["locked"] = sorted(locked)
            except CacheMiss:
                layer.update(status="not_run", message="the result is no longer cached; run again")
            except tiles.MapError as exc:
                layer.update(status="error", message=exc.message)
            layers.append(layer)
        return {
            "disabled": viewer_disabled,
            "basemap": settings.get("basemap", tiles.DEFAULT_BASEMAP),
            "layers": layers,
            "basemaps": list(tiles.BASEMAPS),
            "colormaps": tiles.colormap_stops(),
            "max_features": tiles.MAX_FEATURES,
        }

    def map_inspect(self, node_id: str, lon: float, lat: float) -> dict[str, Any]:
        """Band values of every shown raster layer at ``lon, lat`` (EPSG:4326)."""
        stubs, _ = self._map_inputs(node_id)
        if not self.graph.nodes[node_id].enabled:
            stubs = []  # a disabled Map Viewer draws nothing
        folder = self.executor.cache_dir
        out = []
        for layer in stubs:
            if layer["key"] is None or folder is None:
                continue
            cache = DiskCache(folder)
            try:
                _, info = cache.port_info(layer["key"])
                if info.get("type") != "Raster" or info.get("access") == "list":
                    continue
                found = tiles.inspect_raster(cache, layer["key"], lon, lat)
            except (CacheMiss, tiles.MapError):
                continue
            out.append({"id": layer["id"], "title": layer["title"], **found})
        return {"lon": lon, "lat": lat, "layers": out}

    def trust_current(self) -> None:
        with self.lock:
            if self._opened_bytes is not None:
                self.trust.add(self._opened_bytes)
            was_trusted, self.trusted = self.trusted, True
            if not was_trusted:  # trusting a read-only workflow counts as opening it
                self._opened()


__all__ = [
    "BadRequest",
    "Conflict",
    "Forbidden",
    "GraphError",
    "NotFound",
    "Session",
    "SessionError",
    "WorkflowError",
]
