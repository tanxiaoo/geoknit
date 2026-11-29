// The middle-click radial menu (change 05, section 4): five items clockwise from the top,
// greyed with a tooltip where they do not apply, each doing what its label says.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, test, vi } from "vitest";
import type { ComponentEntry, GraphView, NodeView } from "./apiTypes";
import { nodeDescription, RadialMenu, radialItems } from "./components/RadialMenu";
import { ICONS } from "./icons/registry";
import { initialState, store } from "./store";
import { strings } from "./strings";
import { PARAM_LAYER, PARAM_MAP, PARAM_PANEL, PARAM_SLIDER, PARAM_TEXT } from "./types";

function view(id: string, component: string, extra: Partial<NodeView> = {}): NodeView {
  return {
    id,
    component,
    title: id,
    state: "out_of_date",
    position: [0, 0],
    display: "default",
    enabled: true,
    inputs: [{ name: "raster", type: "Raster", access: "item" }],
    outputs: [{ name: "classes", type: "Raster", access: "list" }],
    ...extra,
  };
}

const comp = view("n1", "builtin/raster/reclassify", {
  source: "# geoknit: component\n# name: Reclassify\n# description: Turn a raster into classes.\n",
});
const slider = view("n2", PARAM_SLIDER, { inputs: [], outputs: [] });
const panel = view("n3", PARAM_PANEL);
const viewer = view("n4", PARAM_MAP);
const layer = view("n5", PARAM_LAYER);
const text = view("n6", PARAM_TEXT);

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

function open(v: NodeView, onClose = vi.fn()) {
  store.set({ graph: graphOf([comp, slider, panel, viewer, layer, text]) });
  render(<RadialMenu view={v} x={100} y={100} onClose={onClose} />);
  return onClose;
}

const item = (action: string) => screen.getByTestId(`radial-${action}`);
const greyed = (action: string) => item(action).getAttribute("aria-disabled") === "true";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  store.set({ ...initialState });
});

describe("the items", () => {
  test("five items for a component, clockwise from the top, none greyed", () => {
    open(comp);
    const items = screen.getAllByRole("menuitem");
    expect(items.map((b) => b.textContent)).toEqual([
      strings.disableNode,
      strings.runToHere,
      strings.radialSettings,
      strings.radialShowAsIcon,
      strings.radialHelp,
    ]);
    expect(items.map((b) => b.dataset.icon)).toEqual([
      "lucide:power-off",
      "lucide:step-forward",
      "lucide:settings-2",
      "lucide:image",
      "lucide:circle-help",
    ]);
    expect(items.some((b) => b.getAttribute("aria-disabled") === "true")).toBe(false);
    // the first is at the top, the second to its right (clockwise)
    expect(parseFloat(items[0].style.top)).toBeLessThan(0);
    expect(Math.abs(parseFloat(items[0].style.left))).toBeLessThan(1e-6);
    expect(parseFloat(items[1].style.left)).toBeGreaterThan(0);
  });

  test("every icon is in the registry", () => {
    for (const v of [comp, { ...comp, enabled: false }, { ...comp, display: "icon" as const }])
      for (const i of radialItems(v)) expect(ICONS[i.icon], i.icon).toBeDefined();
    expect(radialItems({ ...comp, enabled: false })[0]).toMatchObject({
      label: strings.enableNode,
      icon: "lucide:power",
    });
    expect(radialItems({ ...comp, display: "icon" })[3]).toMatchObject({
      label: strings.radialShowAsText,
      icon: "lucide:type",
    });
  });

  test("Enable/Disable greyed for a Slider, with a tooltip saying why", () => {
    const setEnabled = vi.spyOn(store, "setEnabled").mockResolvedValue();
    const onClose = open(slider);
    expect(screen.getAllByRole("menuitem")).toHaveLength(5);
    expect(greyed("enable")).toBe(true);
    expect(item("enable").title).toBe(strings.cannotDisable);
    expect(greyed("run")).toBe(false);
    expect(greyed("settings")).toBe(false);
    expect(greyed("display")).toBe(true);
    expect(item("display").title).toBe(strings.radialNoDisplay);
    fireEvent.click(item("enable"));
    expect(setEnabled).not.toHaveBeenCalled();
    expect(onClose).not.toHaveBeenCalled();
  });

  test("Settings/Code greyed for a Panel and a Text, with a tooltip saying why", () => {
    open(panel);
    expect(greyed("settings")).toBe(true);
    expect(item("settings").title).toBe(strings.radialNoWindow);
    expect(greyed("enable")).toBe(true);
    cleanup();
    open(text);
    expect(greyed("settings")).toBe(true);
  });

  test("Map Viewer and Map Layer can be disabled; only Map Layer can change its display", () => {
    expect(radialItems(viewer)[0].disabled).toBeUndefined();
    expect(radialItems(viewer)[3].disabled).toBe(strings.radialNoDisplay);
    expect(radialItems(layer)[0].disabled).toBeUndefined();
    expect(radialItems(layer)[3].disabled).toBeUndefined();
  });
});

describe("what the items do", () => {
  test("Disable disables the node and closes the menu", () => {
    const setEnabled = vi.spyOn(store, "setEnabled").mockResolvedValue();
    const onClose = open(comp);
    fireEvent.click(item("enable"));
    expect(setEnabled).toHaveBeenCalledWith(["n1"], false);
    expect(onClose).toHaveBeenCalled();
  });

  test("Run to here runs to the node", () => {
    const run = vi.spyOn(store, "run").mockResolvedValue();
    open(comp);
    fireEvent.click(item("run"));
    expect(run).toHaveBeenCalledWith("to_node", "n1");
  });

  test("Settings/Code opens the window of each kind", () => {
    const win = vi.spyOn(store, "openWindow").mockImplementation(() => undefined);
    const map = vi.spyOn(store, "openMap").mockImplementation(() => undefined);
    const lay = vi.spyOn(store, "openLayer").mockImplementation(() => undefined);
    const param = vi.spyOn(store, "openParamWindow");
    for (const v of [comp, viewer, layer, slider]) {
      open(v);
      fireEvent.click(item("settings"));
      cleanup();
    }
    expect(win).toHaveBeenCalledWith("n1");
    expect(map).toHaveBeenCalledWith("n4");
    expect(lay).toHaveBeenCalledWith("n5");
    expect(param).toHaveBeenCalledWith("n2");
    expect(store.getState().paramWindow).toBe("n2");
  });

  test("Show as Icon sets the node's display", () => {
    const patch = vi.spyOn(store, "patchNode").mockResolvedValue();
    open(comp);
    fireEvent.click(item("display"));
    expect(patch).toHaveBeenCalledWith("n1", { display: "icon" });
  });

  test("Esc closes it", () => {
    const onClose = open(comp);
    fireEvent.keyDown(window, { key: "Escape" });
    expect(onClose).toHaveBeenCalled();
  });

  test("a press outside closes it", () => {
    const onClose = open(comp);
    fireEvent.pointerDown(document.body);
    expect(onClose).toHaveBeenCalled();
  });
});

describe("Help", () => {
  test("a popover with the description and the ports", () => {
    open(comp);
    fireEvent.click(item("help"));
    const help = screen.getByTestId("radial-help");
    expect(help.textContent).toContain("Turn a raster into classes.");
    expect(help.textContent).toContain(strings.helpPort("raster", "Raster", "item"));
    expect(help.textContent).toContain("classes: Raster, list");
    expect(screen.queryByTestId("radial-menu")).toBeNull();
  });

  test("Params nodes take their description from the server's Params entry", () => {
    const library = [{ ref: PARAM_SLIDER, description: "A number set by dragging" }];
    expect(nodeDescription(slider, library as ComponentEntry[])).toBe("A number set by dragging");
    expect(nodeDescription(slider, [])).toBe(strings.helpNoDescription);
    expect(nodeDescription(comp, [])).toBe("Turn a raster into classes.");
  });
});
