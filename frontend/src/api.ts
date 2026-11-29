// Typed client for the GeoKnit server (SPEC 9). Every UI action goes through here.

import type {
  Library,
  ExportResult,
  FileNode,
  InspectResult,
  MapLayerInfo,
  MapView,
  NamedRamps,
  RasterStats,
  Settings,
  TablePage,
  GraphView,
  NodeJson,
  NodeOutput,
  NodePatch,
  NodeView,
  Status,
  ViewJson,
  WireJson,
} from "./apiTypes";

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(path, {
    method,
    headers: body === undefined ? undefined : { "content-type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  const data: unknown = text ? JSON.parse(text) : undefined;
  if (!res.ok) {
    const detail = (data as { detail?: unknown } | undefined)?.detail;
    const message =
      typeof detail === "string"
        ? detail
        : Array.isArray(detail)
          ? detail.map((d: { msg?: string }) => d.msg ?? "").join("; ")
          : res.statusText;
    throw new ApiError(message, res.status);
  }
  return data as T;
}

export const api = {
  components: () => request<Library>("GET", "/api/components"),
  colormaps: () => request<NamedRamps>("GET", "/api/colormaps"),
  graph: () => request<GraphView>("GET", "/api/graph"),
  status: () => request<Status>("GET", "/api/status"),
  settings: () => request<Settings>("GET", "/api/settings"),
  patchSettings: (patch: Partial<Settings>) => request<Settings>("PATCH", "/api/settings", patch),
  files: () => request<FileNode>("GET", "/api/files"),
  addNode: (component: string, position: [number, number], source?: string) =>
    request<NodeView>("POST", "/api/nodes", { component, position, source }),
  patchNode: (id: string, patch: NodePatch) =>
    request<NodeView>("PATCH", `/api/nodes/${encodeURIComponent(id)}`, patch),
  removeNode: (id: string) => request<void>("DELETE", `/api/nodes/${encodeURIComponent(id)}`),
  addWire: (from: [string, string], to: [string, string]) =>
    request<unknown>("POST", "/api/wires", { from, to }),
  removeWire: (from: [string, string], to: [string, string]) =>
    request<void>("DELETE", "/api/wires", { from, to }),
  patchView: (view: ViewJson) => request<ViewJson>("PATCH", "/api/view", view),
  run: (mode: "all" | "to_node" | "test" = "all", nodeId?: string) =>
    request<{ plan: string[] }>("POST", "/api/run", { mode, node_id: nodeId }),
  stop: () => request<unknown>("POST", "/api/stop"),
  output: (id: string) =>
    request<NodeOutput>("GET", `/api/nodes/${encodeURIComponent(id)}/output`),
  table: (key: string, offset: number, limit: number) =>
    request<TablePage>(
      "GET",
      `/api/table/${encodeURIComponent(key)}?offset=${offset}&limit=${limit}`,
    ),
  trust: () => request<unknown>("POST", "/api/workflow/trust"),
  save: (path?: string) => request<{ path: string }>("POST", "/api/workflow/save", { path }),
  open: (path: string) => request<GraphView>("POST", "/api/workflow/open", { path }),
  recover: (restore: boolean) => request<GraphView>("POST", "/api/workflow/recover", { restore }),
  undo: () => request<GraphView>("POST", "/api/undo"),
  /** Enable or disable nodes as one undo step (change 05, section 5). */
  enable: (nodes: string[], enabled: boolean) =>
    request<{ nodes: string[]; enabled: boolean }>("POST", "/api/enable", { nodes, enabled }),
  redo: () => request<GraphView>("POST", "/api/redo"),
  remove: (nodes: string[], wires: WireJson[]) =>
    request<void>("POST", "/api/delete", { nodes, wires }),
  move: (positions: Record<string, [number, number]>) =>
    request<unknown>("PATCH", "/api/positions", { positions }),
  paste: (nodes: NodeJson[], wires: WireJson[], offset: [number, number]) =>
    request<{ ids: string[] }>("POST", "/api/paste", { nodes, wires, offset }),
  addGroup: (title: string, nodes: string[]) =>
    request<{ index: number }>("POST", "/api/groups", { title, nodes }),
  patchGroup: (index: number, patch: { title?: string; nodes?: string[] }) =>
    request<unknown>("PATCH", `/api/groups/${index}`, patch),
  removeGroup: (index: number) => request<void>("DELETE", `/api/groups/${index}`),
  saveComponent: (id: string, overwrite = false) =>
    request<{ ref: string; path: string }>(
      "POST",
      `/api/nodes/${encodeURIComponent(id)}/save_component`,
      { overwrite },
    ),
  exportPy: (path?: string, overwrite = false) =>
    request<ExportResult>("POST", "/api/export/py", { path, overwrite }),
  openInVsCode: (id: string) =>
    request<{ path: string }>("POST", `/api/nodes/${encodeURIComponent(id)}/vscode`),
  mapView: (id: string) => request<MapView>("GET", `/api/map/${encodeURIComponent(id)}`),
  layerInfo: (id: string) =>
    request<MapLayerInfo>("GET", `/api/layer/${encodeURIComponent(id)}`),
  mapInspect: (id: string, lon: number, lat: number) =>
    request<InspectResult>(
      "GET",
      `/api/map/${encodeURIComponent(id)}/inspect?lon=${lon}&lat=${lat}`,
    ),
  rasterStats: (key: string, bands: number[]) =>
    request<RasterStats>("GET", `/api/raster/${key}/stats?bands=${bands.join(",")}`),
};

export type Api = typeof api;

/** `GET /api/components/{ref}/icon`: a component's own `.svg` icon (change 01, section 9). */
export function componentIconUrl(ref: string): string {
  return `/api/components/${ref.split("/").map(encodeURIComponent).join("/")}/icon`;
}
