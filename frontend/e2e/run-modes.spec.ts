// Change 05 step 2 "Done when": on the synthetic example in Auto, moving the `n` slider
// (Stratified Sample's sample size) and releasing it updates the metrics Panel without
// pressing Run. Clears the canvas first (the specs share one server) and leaves the
// workflow in Manual, idle, for the specs after it.

import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { expect, test, type Page } from "@playwright/test";

const WORKFLOW = fileURLToPath(new URL("../../examples/synthetic/imd.geoknit", import.meta.url));

interface Graph {
  running: boolean;
  run_mode: string;
  nodes: Record<string, { state: string | null }>;
}

async function api(page: Page, method: string, path: string, data?: unknown): Promise<unknown> {
  const res = await page.request.fetch(path, { method, data });
  expect(res.ok(), await res.text()).toBeTruthy();
  return res.status() === 204 ? undefined : res.json();
}

const graph = async (page: Page) => (await api(page, "GET", "/api/graph")) as Graph;

async function allDone(page: Page): Promise<void> {
  await expect
    .poll(
      async () => {
        const now = await graph(page);
        return !now.running && Object.values(now.nodes).every((n) => n.state === "done");
      },
      { timeout: 180_000 },
    )
    .toBe(true);
}

test("in Auto, releasing the n slider updates the metrics Panel without Run", async ({ page }) => {
  const finished: boolean[] = []; // run_finished.auto of each run
  page.on("websocket", (ws) =>
    ws.on("framereceived", (f) => {
      const ev = JSON.parse(String(f.payload)) as { type?: string; auto?: boolean };
      if (ev.type === "run_finished") finished.push(ev.auto === true);
    }),
  );
  await page.goto("/");
  await expect(page.getByTestId("worker-status")).toContainText("idle");
  // build in Manual, so nothing runs while the nodes arrive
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
  const slider = newId("n7"); // n of Stratified Sample
  const metrics = newId("n22"); // the metrics Panel
  await page.reload();
  await expect(page.getByTestId("run-manual")).toHaveClass(/gk-on/);

  // switching to Auto counts as an edit: the whole workflow runs, no Run pressed
  await page.getByTestId("run-auto").click();
  await expect(page.getByTestId("run-auto")).toHaveClass(/gk-on/);
  expect((await graph(page)).run_mode).toBe("auto");
  await allDone(page);
  const panel = page.getByTestId(`panel-text-${metrics}`);
  await expect(panel).toContainText("RMSE");
  const before = await panel.innerText();
  const runs = finished.length;

  // drag the slider and release it
  await page.getByTestId("fit").click();
  const range = page.getByTestId(`node-${slider}`).locator("input[type=range]");
  const box = await range.boundingBox();
  if (box === null) throw new Error("the slider is not on screen");
  const y = box.y + box.height / 2;
  await page.mouse.move(box.x + box.width * 0.02, y);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width * 0.3, y, { steps: 5 });
  await page.mouse.up();
  await expect(page.getByTestId(`slider-value-${slider}`)).not.toHaveText("20");

  await expect(panel).not.toHaveText(before, { timeout: 120_000 });
  await expect(panel).toContainText("RMSE");
  await allDone(page);
  expect(finished.length).toBeGreaterThan(runs);
  expect(finished.slice(runs).every((auto) => auto)).toBe(true);
  await expect(page.getByTestId("banner")).toHaveCount(0); // nothing left to run

  // leave the shared server in Manual, idle
  await page.getByTestId("run-manual").click();
  await expect.poll(async () => (await graph(page)).run_mode).toBe("manual");
  await expect.poll(async () => (await graph(page)).running).toBe(false);
});
