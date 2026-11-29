// Auto | Manual (change 05, sections 1–3): the toolbar switch, the banner, and a
// `done` event for a node that changed while it ran.
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { ReactFlowProvider } from "@xyflow/react";
import { afterEach, describe, expect, test, vi } from "vitest";
import type { GraphView, NodeView, RunMode } from "./apiTypes";
import { CanvasToolbar } from "./components/CanvasToolbar";
import { initialState, reduceEvent, store } from "./store";
import { strings } from "./strings";

function view(id: string, state: NodeView["state"] = "out_of_date"): NodeView {
  return {
    id,
    component: "builtin/script/x",
    title: id,
    state,
    position: [0, 0],
    display: "text",
    enabled: true,
    inputs: [],
    outputs: [{ name: "y", type: "Number", access: "item" }],
  };
}

function graphOf(run_mode: RunMode, out_of_date: number, running = false): GraphView {
  return {
    workflow: { nodes: [], wires: [], groups: [], view: run_mode === "auto" ? {} : { run_mode } },
    nodes: { n1: view("n1") },
    out_of_date,
    path: null,
    trusted: true,
    running,
    dirty: false,
    can_undo: false,
    can_redo: false,
    recovery: false,
    run_mode,
  };
}

function drawToolbar(g: GraphView, running = false) {
  store.set({
    graph: g,
    status: { python: "3.11", worker: running ? "running" : "idle", pid: 1 },
  });
  return render(
    <ReactFlowProvider>
      <CanvasToolbar />
    </ReactFlowProvider>,
  );
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  store.set({ ...initialState });
});

describe("the Auto | Manual switch", () => {
  test("shows the mode and sends a change through PATCH /api/view", () => {
    const setRunMode = vi.spyOn(store, "setRunMode").mockResolvedValue();
    drawToolbar(graphOf("auto", 0));
    expect(screen.getByTestId("run-auto").className).toContain("gk-on");
    expect(screen.getByTestId("run-manual").className).not.toContain("gk-on");
    fireEvent.click(screen.getByTestId("run-auto"));
    expect(setRunMode).not.toHaveBeenCalled(); // already Auto
    fireEvent.click(screen.getByTestId("run-manual"));
    expect(setRunMode).toHaveBeenCalledWith("manual");
  });

  test("setRunMode patches the view and reloads the graph", async () => {
    const patchView = vi.spyOn(store.api, "patchView").mockResolvedValue({ run_mode: "manual" });
    const graph = vi.spyOn(store.api, "graph").mockResolvedValue(graphOf("manual", 0));
    await store.setRunMode("manual");
    expect(patchView).toHaveBeenCalledWith({ run_mode: "manual" });
    expect(graph).toHaveBeenCalled();
    expect(store.getState().graph?.run_mode).toBe("manual");
  });

  test("the states event carries the mode", () => {
    const s = reduceEvent(
      { ...initialState, graph: graphOf("auto", 1) },
      { type: "states", states: { n1: "out_of_date" }, out_of_date: 1, run_mode: "manual" },
    );
    expect(s.graph?.run_mode).toBe("manual");
  });
});

describe("the banner", () => {
  test("Auto shows Running… during a run", () => {
    drawToolbar(graphOf("auto", 1, true), true);
    expect(screen.getByTestId("banner-text").textContent).toBe(strings.autoRunning);
    expect(screen.queryByTestId("banner-run")).toBeNull();
  });

  test("Auto shows the count and Run only when something is left", () => {
    const { unmount } = drawToolbar(graphOf("auto", 0));
    expect(screen.queryByTestId("banner")).toBeNull();
    unmount();
    drawToolbar(graphOf("auto", 2));
    expect(screen.getByTestId("banner-text").textContent).toBe(strings.outOfDate(2));
    expect(screen.getByTestId("banner-run")).toBeTruthy();
  });

  test("Manual shows no banner during a run, the count after it", () => {
    const { unmount } = drawToolbar(graphOf("manual", 1, true), true);
    expect(screen.queryByTestId("banner")).toBeNull();
    unmount();
    drawToolbar(graphOf("manual", 1));
    expect(screen.getByTestId("banner-text").textContent).toBe(strings.outOfDate(1));
  });

  test("the banner follows the store when a run ends", () => {
    drawToolbar(graphOf("auto", 1, true), true);
    act(() => {
      store.set({
        graph: graphOf("auto", 1),
        status: { python: "3.11", worker: "idle", pid: 1 },
      });
    });
    expect(screen.getByTestId("banner-run")).toBeTruthy();
  });
});

describe("done events", () => {
  const start = { ...initialState, graph: graphOf("auto", 1) };
  const done = {
    type: "done" as const,
    node: "n1",
    outputs: { y: "2" },
    views: {},
    cached: false,
  };

  test("a current result makes the node done", () => {
    let s = reduceEvent(start, { type: "started", node: "n1" });
    s = reduceEvent(s, done);
    expect(s.graph?.nodes.n1.state).toBe("done");
  });

  test("a stale result leaves the node out of date, with what ran in its Output", () => {
    let s = reduceEvent(start, { type: "started", node: "n1" });
    expect(s.graph?.nodes.n1.state).toBe("running");
    s = reduceEvent(s, { ...done, stale: true });
    expect(s.graph?.nodes.n1.state).toBe("out_of_date");
    expect(s.summaries.n1).toEqual({ y: "2" });
  });

  test("a stale error leaves the node out of date, with the error in its Output", () => {
    let s = reduceEvent(start, { type: "started", node: "n1" });
    s = reduceEvent(s, { type: "error", node: "n1", traceback: "boom", stale: true });
    expect(s.graph?.nodes.n1.state).toBe("out_of_date");
    expect(s.errors.n1).toBe("boom");
  });

  test("a current error makes the node error", () => {
    let s = reduceEvent(start, { type: "started", node: "n1" });
    s = reduceEvent(s, { type: "error", node: "n1", traceback: "boom" });
    expect(s.graph?.nodes.n1.state).toBe("error");
  });
});
