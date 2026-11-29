// Change 05 step 3 "Done when" (Playwright): Ctrl+E on two selected nodes greys both; a
// Map Viewer with one disabled source shows the other layer and lists the first as
// "source disabled". Clears the canvas first (the specs share one server) and leaves the
// workflow in Manual, idle, for the specs after it. The basemap is "none": no internet.

import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, test, type Page } from "@playwright/test";

const WORKFLOW = fileURLToPath(new URL("../../examples/synthetic/imd.geoknit", import.meta.url));

interface Graph {
  running: boolean;
  run_mode: string;
  nodes: Record<string, { state: string | null; enabled: boolean }>;
}

async function api(page: Page, method: string, path: string, data?: unknown): Promise<unknown> {
  const res = await page.request.fetch(path, { method, data });
  expect(res.ok(), await res.text()).toBeTruthy();
  return res.status() === 204 ? undefined : res.json();
}

const graph = async (page: Page) => (await api(page, "GET", "/api/graph")) as Graph;

test("Ctrl+E greys two nodes; the map lists the disabled source and shows the other", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page.getByTestId("worker-status")).toContainText("idle");
  // run by hand: nothing runs while the nodes arrive or are disabled
  await api(page, "PATCH", "/api/view", { run_mode: "manual" });
  const g0 = await graph(page);
  await api(page, "POST", "/api/delete", { nodes: Object.keys(g0.nodes), wires: [] });
  const doc = JSON.parse(readFileSync(WORKFLOW, "utf-8")) as {
    nodes: { id: string }[];
    wires: unknown[];
  };
  const { ids } = (await api(page, "POST", "/api/paste", {
    nodes: doc.nodes,
    wires: doc.wires,
    offset: [0, 0],
  })) as { ids: string[] };
  const newId = (old: string) => ids[doc.nodes.findIndex((n) => n.id === old)];
  const layer = newId("n24"); // Map Layer of the classes (Reclassify n4)
  const viewer = newId("n25"); // Map Viewer: the Map Layer, then Split Points › test
  const split = newId("n10");
  const calc = newId("n26"); // Raster Calculator, unrelated to the map
  await api(page, "PATCH", `/api/nodes/${viewer}`, { map: { basemap: "none" } });

  // run what the viewer needs
  await api(page, "POST", "/api/run", { mode: "to_node", node_id: viewer });
  await expect
    .poll(
      async () => {
        const g = await graph(page);
        return !g.running && g.nodes[split].state === "done";
      },
      { timeout: 120_000 },
    )
    .toBe(true);
  await page.reload();
  await expect(page.getByTestId("worker-status")).toContainText("idle");
  await page.getByTestId("fit").click();

  // select the Map Layer and the Raster Calculator, then Ctrl+E
  const layerNode = page.getByTestId(`node-${layer}`);
  const calcNode = page.getByTestId(`node-${calc}`);
  await layerNode.click();
  await calcNode.click({ modifiers: ["Control"] });
  await expect(page.locator(".react-flow__node.selected")).toHaveCount(2);
  await page.keyboard.press("Control+e");
  for (const n of [layerNode, calcNode]) {
    await expect(n).toHaveAttribute("data-disabled", "true");
    await expect(n).toHaveClass(/gk-node--disabled/);
    await expect(n).toHaveAttribute("data-state", "disabled");
  }
  const g1 = await graph(page);
  expect(g1.nodes[layer].enabled).toBe(false);
  expect(g1.nodes[calc].enabled).toBe(false);
  expect(g1.nodes[split].enabled).toBe(true);
  // the Map Layer's outgoing wire is greyed; the raw points wire is not
  await expect(page.getByTestId(`wire-${layer}.layer>${viewer}.layers`)).toHaveAttribute(
    "data-disabled",
    "true",
  );
  await expect(page.getByTestId(`wire-${split}.test>${viewer}.layers`)).not.toHaveAttribute(
    "data-disabled",
    "true",
  );

  // the map: the Map Layer's layer is listed as "source disabled" and not drawn
  const rasterId = `${layer}.layer`;
  const pointsId = `${split}.test`;
  await page.getByTestId(`node-${viewer}`).dblclick();
  const win = page.getByTestId("map-window");
  await expect(win).toBeVisible();
  await expect(win.locator(".gk-map-layers > li")).toHaveCount(2);
  const off = page.getByTestId(`layer-${rasterId}`);
  await expect(off).toHaveAttribute("data-status", "disabled");
  await expect(off).toHaveClass(/gk-map-layer--disabled/);
  await expect(page.getByTestId(`layer-disabled-${rasterId}`)).toHaveText("source disabled");
  await expect(page.getByTestId(`layer-${pointsId}`)).toHaveAttribute("data-status", "ready");
  await expect(page.getByTestId("map-canvas")).toHaveAttribute("data-ready", "true");
  await expect
    .poll(() => page.evaluate(() => window.__geoknitMap!.getStyle().layers.map((l) => l.id)))
    .toContain(`gk-layer-${pointsId}-circle`);
  const drawn = await page.evaluate(() => window.__geoknitMap!.getStyle().layers.map((l) => l.id));
  expect(drawn.some((id) => id.startsWith(`gk-layer-${rasterId}`))).toBe(false);
  await page.getByTestId("map-close").click();

  // Ctrl+E again on both (the double-click selected the viewer): both are enabled
  await layerNode.click();
  await calcNode.click({ modifiers: ["Control"] });
  await expect(page.locator(".react-flow__node.selected")).toHaveCount(2);
  await page.keyboard.press("Control+e");
  await expect(layerNode).not.toHaveAttribute("data-disabled", "true");
  await expect(calcNode).not.toHaveAttribute("data-disabled", "true");

  // leave the shared server in Manual, idle
  const end = await graph(page);
  expect(end.run_mode).toBe("manual");
  expect(end.running).toBe(false);
});
