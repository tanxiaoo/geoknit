// Enable / Disable (change 05, section 5): the Ctrl+E toggle, the right-click item, the
// greyed node and its greyed outgoing wires.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { Position, ReactFlowProvider } from "@xyflow/react";
import { afterEach, describe, expect, test, vi } from "vitest";
import type { GraphView, NodeView } from "./apiTypes";
import { EnableItem } from "./components/Canvas";
import { ComponentNode } from "./components/nodes/ComponentNode";
import { MapNode } from "./components/nodes/MapNode";
import { TypedEdge } from "./components/TypedEdge";
import { initialState, store } from "./store";
import { strings } from "./strings";
import { canDisable, enableToggle, needsRun, PARAM_LAYER, PARAM_MAP, PARAM_SLIDER } from "./types";

function view(id: string, component: string, extra: Partial<NodeView> = {}): NodeView {
  return {
    id,
    component,
    title: id,
    state: "out_of_date",
    position: [0, 0],
    display: "text",
    enabled: true,
    inputs: [{ name: "x", type: "Number", access: "item" }],
    outputs: [{ name: "y", type: "Number", access: "item" }],
    ...extra,
  };
}

const comp = view("n1", "builtin/raster/reclassify");
const off = view("n2", "builtin/model/random_forest", { enabled: false, state: "disabled" });
const slider = view("n3", PARAM_SLIDER);
const viewer = view("n4", PARAM_MAP);
const layer = view("n5", PARAM_LAYER);

function graphOf(nodes: NodeView[]): GraphView {
  return {
    workflow: { nodes: [], wires: [], groups: [], view: {} },
    nodes: Object.fromEntries(nodes.map((n) => [n.id, n])),
    out_of_date: 0,
    path: null,
    trusted: true,
    running: false,
    dirty: false,
    can_undo: false,
    can_redo: false,
    recovery: false,
    run_mode: "manual",
  };
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  store.set({ ...initialState });
});

describe("which nodes can be disabled", () => {
  test("components, Map Layer and Map Viewer; not the other Params nodes", () => {
    expect(canDisable(comp)).toBe(true);
    expect(canDisable(view("n9", "inline"))).toBe(true);
    expect(canDisable(viewer)).toBe(true);
    expect(canDisable(layer)).toBe(true);
    expect(canDisable(slider)).toBe(false);
    expect(canDisable(view("n9", "param/panel"))).toBe(false);
    expect(canDisable(view("n9", "param/text"))).toBe(false);
  });

  test("a disabled node shows no orange dot", () => {
    expect(needsRun("disabled")).toBe(false);
    expect(needsRun("skipped")).toBe(true);
  });
});

describe("Ctrl+E", () => {
  test("any enabled node in the selection: all are disabled, Params nodes left out", () => {
    expect(enableToggle([comp, off, slider])).toEqual({ nodes: ["n1", "n2"], enabled: false });
    expect(enableToggle([comp, viewer, layer])).toEqual({
      nodes: ["n1", "n4", "n5"],
      enabled: false,
    });
  });

  test("all disabled: all are enabled", () => {
    const off2 = view("n6", "inline", { enabled: false });
    expect(enableToggle([off, off2, slider])).toEqual({ nodes: ["n2", "n6"], enabled: true });
  });

  test("only Params nodes selected: nothing happens", async () => {
    expect(enableToggle([slider])).toBeNull();
    expect(enableToggle([])).toBeNull();
    const enable = vi.spyOn(store.api, "enable");
    store.set({ graph: graphOf([slider]) });
    await store.toggleEnabled(["n3"]);
    expect(enable).not.toHaveBeenCalled();
  });

  test("toggleEnabled sends one POST /api/enable and reloads the graph", async () => {
    const enable = vi.spyOn(store.api, "enable").mockResolvedValue({ nodes: [], enabled: false });
    const graph = vi.spyOn(store.api, "graph").mockResolvedValue(graphOf([comp, off, slider]));
    store.set({ graph: graphOf([comp, off, slider]) });
    await store.toggleEnabled(["n1", "n2", "n3"]);
    expect(enable).toHaveBeenCalledTimes(1);
    expect(enable).toHaveBeenCalledWith(["n1", "n2"], false);
    expect(graph).toHaveBeenCalled();
  });
});

describe("the right-click item", () => {
  test("Disable for an enabled node, Enable for a disabled one", () => {
    const setEnabled = vi.spyOn(store, "setEnabled").mockResolvedValue();
    const g = graphOf([comp, off, slider]);
    const onDone = vi.fn();
    const { unmount } = render(<EnableItem graph={g} targets={["n1"]} onDone={onDone} />);
    const item = screen.getByTestId("menu-enable");
    expect(item.textContent).toBe(strings.shortcut(strings.disableNode, "Ctrl+E"));
    expect(item.textContent).toBe("Disable (Ctrl+E)");
    fireEvent.click(item);
    expect(onDone).toHaveBeenCalled();
    expect(setEnabled).toHaveBeenCalledWith(["n1"], false);
    unmount();
    render(<EnableItem graph={g} targets={["n2"]} onDone={onDone} />);
    expect(screen.getByTestId("menu-enable").textContent).toBe("Enable (Ctrl+E)");
  });

  test("greyed for a Params node, with a tooltip saying why", () => {
    const setEnabled = vi.spyOn(store, "setEnabled").mockResolvedValue();
    render(<EnableItem graph={graphOf([slider])} targets={["n3"]} onDone={() => undefined} />);
    const item = screen.getByTestId("menu-enable") as HTMLButtonElement;
    expect(item.disabled).toBe(true);
    expect(item.title).toBe(strings.cannotDisable);
    fireEvent.click(item);
    expect(setEnabled).not.toHaveBeenCalled();
  });
});

describe("the disabled look", () => {
  function draw(Node: typeof ComponentNode | typeof MapNode, v: NodeView) {
    const props = { id: v.id, data: { view: v }, selected: false };
    return <Node {...(props as unknown as Parameters<typeof ComponentNode>[0])} />;
  }

  test("a disabled node is greyed; an enabled one is drawn as before", () => {
    store.set({ graph: graphOf([comp, off, viewer]) });
    render(
      <ReactFlowProvider>
        {draw(ComponentNode, comp)}
        {draw(ComponentNode, off)}
        {draw(MapNode, { ...viewer, enabled: false, state: "disabled" })}
      </ReactFlowProvider>,
    );
    const on = screen.getByTestId("node-n1");
    expect(on.className).not.toContain("gk-node--disabled");
    expect(on.dataset.disabled).toBeUndefined();
    const n2 = screen.getByTestId("node-n2");
    expect(n2.className).toContain("gk-node--disabled");
    expect(n2.dataset.disabled).toBe("true");
    expect(n2.dataset.state).toBe("disabled");
    expect(n2.title).toBe(strings.disabledHint);
    expect(n2.querySelector(".gk-dot")).toBeNull();
    expect(screen.getByTestId("node-n4").className).toContain("gk-node--disabled");
  });

  test("a wire out of a disabled node is grey", () => {
    const edge = (disabled: boolean) =>
      render(
        <ReactFlowProvider>
          <svg>
            <TypedEdge
              {...({
                id: `w${disabled}`,
                source: "n2",
                target: "n1",
                sourceX: 0,
                sourceY: 0,
                targetX: 100,
                targetY: 50,
                sourcePosition: Position.Right,
                targetPosition: Position.Left,
                sourceHandleId: "out:y",
                targetHandleId: "in:x",
                selected: false,
                data: { colour: "var(--gk-type-number)", faded: false, disabled },
              } as unknown as Parameters<typeof TypedEdge>[0])}
            />
          </svg>
        </ReactFlowProvider>,
      );
    edge(true);
    const grey = screen.getByTestId("wire-wtrue");
    expect(grey.dataset.disabled).toBe("true");
    const path = grey.querySelector("path.react-flow__edge-path") as SVGPathElement;
    expect(path.style.stroke).toBe("var(--gk-wire-disabled)");
    edge(false);
    const normal = screen.getByTestId("wire-wfalse");
    expect(normal.dataset.disabled).toBeUndefined();
    const p2 = normal.querySelector("path.react-flow__edge-path") as SVGPathElement;
    expect(p2.style.stroke).toBe("var(--gk-type-number)");
  });
});
