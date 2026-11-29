// Change 04 step 2 "Done when": Number Slider → Multiply → Greater Than → Panel shows True,
// and moving the slider below the threshold shows False after Run. Clears the canvas first
// (shared server).

import { expect, test, type Page } from "@playwright/test";

async function api(page: Page, method: string, path: string, data?: unknown): Promise<unknown> {
  const res = await page.request.fetch(path, { method, data });
  expect(res.ok(), await res.text()).toBeTruthy();
  return res.status() === 204 ? undefined : res.json();
}

test("Slider → Multiply → Greater Than → Panel follows the slider after Run", async ({ page }) => {
  await page.goto("/");
  // this spec runs by hand; new workflows are in Auto (change 05)
  await page.request.patch("/api/view", { data: { run_mode: "manual" } });
  await expect(page.getByTestId("worker-status")).toContainText("idle");
  const g = (await api(page, "GET", "/api/graph")) as { nodes: Record<string, unknown> };
  await api(page, "POST", "/api/delete", { nodes: Object.keys(g.nodes), wires: [] });
  const add = async (body: unknown) =>
    ((await api(page, "POST", "/api/nodes", body)) as { id: string }).id;
  const slider = await add({ component: "param/slider", position: [80, 100] });
  const times = await add({ component: "builtin/maths/multiply", position: [380, 100] });
  const above = await add({ component: "builtin/maths/greater_than", position: [640, 100] });
  const panel = await add({ component: "param/panel", position: [900, 100] });
  await api(page, "PATCH", `/api/nodes/${slider}`, { value: 5 });
  await api(page, "PATCH", `/api/nodes/${times}`, { settings: { b: 2 } });
  await api(page, "PATCH", `/api/nodes/${above}`, { settings: { b: 6 } });
  await api(page, "POST", "/api/wires", { from: [slider, "value"], to: [times, "a"] });
  await api(page, "POST", "/api/wires", { from: [times, "result"], to: [above, "a"] });
  await api(page, "POST", "/api/wires", { from: [above, "result"], to: [panel, "data"] });

  await page.reload(); // show the nodes added through the API
  await expect(page.getByTestId(`port-${above}-out-result`)).toHaveAttribute(
    "data-type",
    "Boolean",
  );
  await page.getByTestId("run").click();
  await expect(page.getByTestId(`node-${panel}`)).toHaveAttribute("data-state", "done");
  await expect(page.getByTestId(`panel-text-${panel}`)).toHaveText("True"); // 5 × 2 > 6

  // move the slider down to 2: 2 × 2 = 4 is below the threshold
  // through the slider's dialog: single key presses can be lost while the node re-renders
  await page.getByTestId(`slider-value-${slider}`).dblclick();
  await page.getByTestId("slider-value").fill("2");
  await page.getByTestId("slider-ok").click();
  await expect(page.getByTestId(`slider-value-${slider}`)).toHaveText("2");
  await expect(page.getByTestId(`node-${panel}`)).toHaveAttribute("data-state", "out_of_date");
  await page.getByTestId("run").click();
  await expect(page.getByTestId(`node-${panel}`)).toHaveAttribute("data-state", "done");
  await expect(page.getByTestId(`panel-text-${panel}`)).toHaveText("False");
});
