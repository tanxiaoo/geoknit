// Change 05 step 4 "Done when" (Playwright): a middle click on a node opens the radial
// menu and its "Disable" disables the node; a middle drag of 50 px started on a node pans
// the canvas and opens no menu. Clears the canvas first (the specs share one server) and
// leaves the workflow in Manual, idle, for the specs after it.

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

async function centre(page: Page, testId: string): Promise<{ x: number; y: number }> {
  const box = await page.getByTestId(testId).boundingBox();
  if (!box) throw new Error(`${testId} is not visible`);
  return { x: box.x + box.width / 2, y: box.y + box.height / 2 };
}

const transform = (page: Page) =>
  page.locator(".react-flow__viewport").evaluate((el) => (el as HTMLElement).style.transform);

test("middle click opens the radial menu; a middle drag from a node pans", async ({ page }) => {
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
  const reclassify = ids[doc.nodes.findIndex((n) => n.id === "n4")];
  await page.reload();
  await expect(page.getByTestId("worker-status")).toContainText("idle");
  await page.getByTestId("fit").click();
  const node = page.getByTestId(`node-${reclassify}`);
  await expect(node).toBeVisible();

  // a middle click (no movement) opens the menu, centred on the pointer
  const at = await centre(page, `node-${reclassify}`);
  await page.mouse.move(at.x, at.y);
  await page.mouse.down({ button: "middle" });
  await page.mouse.up({ button: "middle" });
  // the menu itself is a 0 × 0 point at the centre; its five items sit around it
  const menu = page.getByTestId("radial-menu");
  const items = menu.getByRole("menuitem");
  await expect(items).toHaveCount(5);
  for (let i = 0; i < 5; i++) await expect(items.nth(i)).toBeVisible();
  await expect(menu).toHaveAttribute("data-node", reclassify);
  const box = await menu.evaluate((el) => el.getBoundingClientRect().toJSON() as DOMRect);
  expect(Math.abs(box.x - at.x)).toBeLessThan(2);
  expect(Math.abs(box.y - at.y)).toBeLessThan(2);

  // Esc closes it
  await page.keyboard.press("Escape");
  await expect(menu).toHaveCount(0);

  // open it again; "Disable" disables the node and closes the menu
  await page.mouse.down({ button: "middle" });
  await page.mouse.up({ button: "middle" });
  await expect(items).toHaveCount(5);
  const disable = page.getByTestId("radial-enable");
  await expect(disable).toHaveText("Disable");
  await disable.click();
  await expect(menu).toHaveCount(0);
  await expect(node).toHaveAttribute("data-disabled", "true");
  await expect(node).toHaveAttribute("data-state", "disabled");
  expect((await graph(page)).nodes[reclassify].enabled).toBe(false);

  // a middle drag of 50 px started on the node pans the canvas and opens no menu
  const before = await transform(page);
  await page.mouse.move(at.x, at.y);
  await page.mouse.down({ button: "middle" });
  await page.mouse.move(at.x + 50, at.y, { steps: 10 });
  await page.mouse.up({ button: "middle" });
  await expect.poll(() => transform(page)).not.toBe(before);
  await expect(menu).toHaveCount(0);
  const after = await centre(page, `node-${reclassify}`);
  expect(after.x - at.x).toBeGreaterThan(40);

  // enable it again and leave the shared server in Manual, idle
  await api(page, "PATCH", `/api/nodes/${reclassify}`, { enabled: true });
  const end = await graph(page);
  expect(end.nodes[reclassify].enabled).toBe(true);
  expect(end.run_mode).toBe("manual");
  expect(end.running).toBe(false);
});
