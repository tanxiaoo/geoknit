// Shapes of the GeoKnit server API (SPEC 9).

export type PortType =
  | "Number"
  | "Text"
  | "Raster"
  | "Vector"
  | "Table"
  | "Model"
  | "Boolean"
  | "Color"
  | "Colormap"
  | "Layer"
  | "Any";
export type NodeState =
  | "never_run"
  | "out_of_date"
  | "running"
  | "done"
  | "error"
  | "skipped"
  /** Switched off by the user; its downstream is `skipped` (change 05, section 5). */
  | "disabled";
export type Display = "default" | "text" | "icon";

export interface PortView {
  name: string;
  /** The first listed type. */
  type: PortType;
  /** Every type an input accepts (SPEC 3); one element for an ordinary port. */
  types?: PortType[];
  access: "item" | "list";
  file?: string | null;
  /** Output only: the input whose wired type it follows (`{like: data}`). */
  like?: string | null;
  /** Output only (`/api/graph`): the type the graph resolved, null while unresolved. */
  resolved_type?: PortType | null;
  /** Output only (`/api/graph`): every type the graph says it can carry, from the wires
   * (`Graph.output_types`): one when resolved, `["Any"]` for an unwired Panel, else the
   * types its unwired source could have. Drag checks use these. */
  resolved_types?: PortType[];
  /** Output only (`/api/graph`): "list" when the output carries a list, also a Panel
   * passing one through (SPEC 3 "List values"). */
  resolved_access?: "item" | "list";
}

export interface SettingView {
  name: string;
  value: unknown;
  widget: "text" | "dropdown" | "number" | "multiline";
  options: unknown[] | null;
  range: [number, number] | null;
}

export interface NodeView {
  id: string;
  component: string;
  title: string;
  state: NodeState | null;
  position: [number, number];
  display: Display;
  /** False for a disabled node (change 05, section 5); Params nodes are always enabled. */
  enabled: boolean;
  inputs: PortView[];
  outputs: PortView[];
  value?: unknown;
  min?: number;
  max?: number;
  step?: number;
  /** Number and Number Slider: whole numbers only (change 01, section 2). */
  integer?: boolean;
  /** Value List: its options; the chosen one is `value` (change 01, section 8). */
  options?: ValueOption[];
  size?: [number, number] | null;
  source?: string;
  version?: string | null;
  based_on?: string | null;
  modified?: boolean;
  parse_error?: string | null;
  category?: string | null;
  icon?: string | null;
  settings?: SettingView[];
  /** The header's `ports:` key; `null` when the ports cannot be edited (SPEC 4). */
  editable_ports?: EditablePorts | null;
  /** Map Viewer: saved basemap and per-layer styles (SPEC 8). */
  map?: MapSettings;
  /** Map Layer: values of its unwired style inputs, set in its window (change 03, 3). */
  style?: MapLayerStyle;
  /** Map Layer: the layer as last built; `null` before the server built it. */
  layer?: MapLayerBuild | null;
}

/** One option of a Value List: a number or text value under a label. */
export interface ValueOption {
  label: string;
  value: number | string;
}

/** A Colormap as the API and the workflow file give it (`Colormap.to_json()`, change 01).
 * A named ramp's `stops` are left out: they follow from `name` (`GET /api/colormaps`). */
export type ColormapJson =
  | {
      kind: "continuous";
      name: string | null;
      stops?: [number, string][];
      min: number | null;
      max: number | null;
      reverse: boolean;
    }
  | { kind: "classes"; classes: [number, string, string][]; other: string | null };

/** `GET /api/colormaps`: the named ramps, 11 `#RRGGBB` stops each, low to high. */
export type NamedRamps = Record<string, string[]>;

/** Which sides of a component the Settings tab edits, and the types it offers. */
export interface EditablePorts {
  inputs: boolean;
  outputs: boolean;
  /** The first is a new port's type. */
  types: PortType[];
  /** The types offered for inputs: `types`, plus `Any` when the header lists no types. */
  input_types?: PortType[];
}

export interface WireJson {
  from: [string, string];
  to: [string, string];
}

/** Auto runs what an edit made out of date; Manual waits for Run (change 05). */
export type RunMode = "auto" | "manual";

export interface ViewJson {
  display?: "text" | "icon";
  /** Missing means Auto. */
  run_mode?: RunMode;
  zoom?: number;
  offset?: [number, number];
}

export interface GroupJson {
  title: string;
  nodes: string[];
}

export interface WorkflowJson {
  nodes: NodeJson[];
  wires: WireJson[];
  groups: GroupJson[];
  view: ViewJson;
}

/** One node as the .geoknit file stores it (SPEC 5). */
export type NodeJson = { id: string; position: [number, number] } & Record<string, unknown>;

export interface GraphView {
  workflow: WorkflowJson;
  nodes: Record<string, NodeView>;
  out_of_date: number;
  path: string | null;
  trusted: boolean;
  running: boolean;
  /** Differs from its file (any content, for a new workflow). */
  dirty: boolean;
  can_undo: boolean;
  can_redo: boolean;
  /** An autosave from an earlier session can be restored. */
  recovery: boolean;
  run_mode: RunMode;
}

export interface ComponentEntry {
  ref: string;
  version: string;
  origin: string;
  name: string;
  /** The ribbon tab. */
  category: string;
  /** The group inside the tab ("Other" for a pack component without `group:`). */
  group: string;
  icon: string | null;
  description: string;
  inputs: PortView[];
  outputs: PortView[];
  requires: string[];
  /** Extra words the ribbon search matches (`tags:` header). */
  tags: string[];
  settings: SettingView[];
  editable_ports?: EditablePorts | null;
}

/** A ribbon tab: its centre-strip colour and its groups in order (change 01, section 7). */
export interface TabView {
  name: string;
  colour: string;
  groups: string[];
}

/** `GET /api/components`: components and Params nodes in ribbon order, and the tabs. */
export interface Library {
  components: ComponentEntry[];
  tabs: TabView[];
}

export interface FileNode {
  name: string;
  path: string;
  kind: "dir" | "file";
  children?: FileNode[];
}

export interface Status {
  python: string;
  worker: "idle" | "running";
  pid: number | null;
}

/** The user's settings (`GET`/`PATCH /api/settings`, change 02), not the workflow's. */
export interface Settings {
  theme: "system" | "light" | "dark";
}

/** A table cell or index label as the server sends it (change 01, section 11): missing
 * values are null, infinities "inf" / "-inf", dates ISO text, geometries their type name. */
export type CellValue = string | number | boolean | null;

/** A page of a Table or Vector (`GET /api/table/{key}`, and the first page of a view). */
export interface TablePage {
  columns: string[];
  rows: CellValue[][];
  index: CellValue[];
  total_rows: number;
  offset: number;
  /** The geometry columns (`[]` for a Table); their cells hold the geometry type name. */
  geometry: string[];
}

export interface ValueView {
  kind: "value";
  type: "Number" | "Text" | "Boolean";
  /** A Number's NaN and infinities come as "nan", "inf", "-inf". */
  value: number | string | boolean;
}
export interface ColorView {
  kind: "color";
  type?: "Color";
  value: string;
}
export interface ColormapView {
  kind: "colormap";
  type?: "Colormap";
  value: ColormapJson;
}
export interface SummaryView {
  kind: "summary";
  type: PortType | null;
  text: string;
}
/** One list element: a simple value as such, anything else the first line of describe(). */
export type ElementView = ValueView | ColorView | ColormapView | SummaryView;
export interface ListView {
  kind: "list";
  /** The element type, null when the elements are of mixed types. */
  type: PortType | null;
  count: number;
  /** The first 50 elements. */
  items: ElementView[];
}
export type TableView = { kind: "table"; type: "Table" | "Vector" } & TablePage;
/** What a Panel draws for a value (change 01, section 11). */
export type PanelView = ElementView | ListView | TableView;

export interface NodeOutput {
  state: NodeState | null;
  log: string[];
  error: string | null;
  outputs: Record<string, string>;
  /** Per port, the Panel view of its value. */
  views: Record<string, PanelView>;
  /** Per port, its port key (what `GET /api/table/{key}` takes); a Panel's `data` is the
   * key of the output feeding it. */
  keys: Record<string, string | null>;
  /** False when later table pages cannot be read (the disk cache is off). */
  disk_cache: boolean;
}

export interface RunReport {
  ran: string[];
  cached: string[];
  failed: string[];
  skipped: string[];
  /** Nodes changed during the run, so not run in it (change 05, section 3). */
  superseded?: string[];
  /** Disabled nodes and the nodes skipped because of them (change 05, section 5). */
  disabled?: string[];
  ok: boolean;
}

export type ServerEvent =
  | {
      type: "states";
      states: Record<string, NodeState>;
      out_of_date: number;
      run_mode: RunMode;
    }
  | { type: "started"; node: string }
  | { type: "log"; node: string; line: string }
  | {
      type: "done";
      node: string;
      outputs: Record<string, string>;
      /** Per port, the Panel view of its value (change 01, section 11). */
      views: Record<string, PanelView>;
      cached: boolean;
      /** The node changed while it ran: it stays out of date (change 05, section 3). */
      stale?: boolean;
    }
  | {
      type: "error" | "skipped";
      node: string;
      traceback: string;
      /** The node changed, or was disabled, while it ran: it stays out of date
       * (a `states` event follows with its state; change 05, section 3). */
      stale?: boolean;
    }
  | { type: "run_finished"; report: RunReport | null; error?: string; auto?: boolean }
  | { type: "workflow_opened"; path: string }
  | { type: "node_changed"; node: string }
  /** A Map Layer's layer changed (style, or a Params node feeding it): redraw the Map
   * Viewers in `viewers` without a Run (change 03, section 6). */
  | { type: "map_changed"; node: string; viewers: string[] }
  | ({ type: "worker" } & Status);

/** A port as PATCH /api/nodes/{id} `ports` takes it; `was` renames (wires follow). */
export interface PortEdit {
  name: string;
  type: PortType;
  types?: PortType[];
  like?: string | null;
  access?: "item" | "list";
  file?: string | null;
  was?: string;
}

export interface NodePatch {
  settings?: Record<string, unknown>;
  source?: string;
  ports?: { inputs: PortEdit[]; outputs: PortEdit[] };
  position?: [number, number];
  display?: Display;
  enabled?: boolean;
  value?: unknown;
  min?: number;
  max?: number;
  step?: number;
  integer?: boolean;
  options?: ValueOption[];
  size?: [number, number] | null;
  map?: { basemap?: Basemap; styles?: Record<string, Partial<LayerStyle> | null> };
  /** Map Layer: merged; a `null` field resets it, `null` resets them all. A colormap may
   * also be sent as a ramp name; it is saved as Colormap JSON. */
  style?: { [K in keyof MapLayerStyle]?: MapLayerStyle[K] | string | null } | null;
}

// ── Map Layer (change 03, section 3) ──

/** A Map Layer's saved `style`: each field present only when set. */
export interface MapLayerStyle {
  colormap?: ColormapJson;
  /** `#RRGGBB` or `#RRGGBBAA`, upper case. */
  color?: string;
  /** 0–1. */
  opacity?: number;
  /** `"1"` or `"4,3,2"`: band numbers (from 1) or names. */
  bands?: string;
  name?: string;
  /** A vector column the colormap colours features by. */
  field?: string;
}

/** The Layer value (`MapLayer.to_json()`). `null` style fields: the Map Viewer's default. */
export interface MapLayerJson {
  /** Port key of the data. */
  source: string;
  kind: "raster" | "vector";
  name: string;
  colormap: ColormapJson | null;
  color: string | null;
  opacity: number;
  bands: number[] | null;
  field: string | null;
}

/** A Map Layer as the server built it (node view `layer`, GET /api/layer/{id}). */
export interface MapLayerBuild {
  /** Port key of the `layer` output. */
  key: string | null;
  /** `null` without data (see `issues.data`). */
  value: MapLayerJson | null;
  /** Input or style field → why its wired or saved value is not used (it counts as
   * unwired: a component that has not run, the disk cache off, a wrong value). */
  issues: Record<string, string>;
  /** Wired style inputs whose value is used: from a Params node or a component's result. */
  wired: Record<string, "params" | "component">;
}

/** GET /api/layer/{id}: the build plus what the window's dropdowns offer. */
export interface MapLayerInfo extends MapLayerBuild {
  node: string;
  state: NodeState | null;
  style: MapLayerStyle;
  /** Columns of a vector's data once it has a result (the `field` dropdown), else `null`. */
  columns: string[] | null;
  /** Band names of a raster's data once it has a result, else `null`. */
  bands: string[] | null;
}

// ── Map Viewer (SPEC 8, 9) ──

/** `auto` (the default) follows the theme. */
export type Basemap = "auto" | "light" | "dark" | "none";

/** A layer's look; `color` is for vectors, the rest for rasters. `colormap` is a ramp
 * name, `categorical`, or a Colormap (change 03; tiles get it as `cmap`). */
export interface LayerStyle {
  bands: number[];
  colormap: string | ColormapJson;
  min: number | null;
  max: number | null;
  opacity: number;
  visible: boolean;
  color: string;
  /** A vector coloured by a field with `colormap` (set by a Map Layer, change 03). */
  field?: string;
}

/** A vector field's range over the features of the GeoJSON (`GET /api/map`). */
export interface FieldRange {
  name: string;
  numeric: boolean;
  min: number | null;
  max: number | null;
}

export interface MapSettings {
  basemap?: Basemap;
  styles?: Record<string, Partial<LayerStyle>>;
}

export interface MapClass {
  value: number;
  color: string;
}

export interface RasterStats {
  min: number;
  max: number;
  classes: MapClass[] | null;
}

export interface RasterInfo {
  bands: string[];
  dtype: string;
  width: number;
  height: number;
  nodata: number | null;
  crs: string;
  bounds: [number, number, number, number];
  stats: RasterStats;
  default_style: Partial<LayerStyle>;
}

export interface VectorInfo {
  features: number;
  shown: number;
  geometry: string[];
  columns: string[];
  crs: string;
  bounds: [number, number, number, number] | null;
  default_style: Partial<LayerStyle>;
  /** The field a Map Layer colours the vector by, with its range. */
  field?: FieldRange;
}

export type LayerStatus =
  | "ready"
  | "not_run"
  | "no_cache"
  | "unsupported"
  | "error"
  /** Its source is disabled (directly, through a Map Layer, or upstream; change 05). */
  | "disabled";

export interface MapLayer {
  /** `<source node id>.<port>`, and `<source node id>.<port>[i]` for list elements */
  id: string;
  title: string;
  source: [string, string];
  key: string | null;
  status: LayerStatus;
  message: string | null;
  type: PortType | null;
  raster?: RasterInfo;
  vector?: VectorInfo;
  style?: Partial<LayerStyle>;
  /** The Map Layer node this layer comes from (change 03), else `null`. */
  from_layer?: string | null;
  /** Style fields the Map Layer sets: read-only in the viewer, values in `style`. */
  locked?: (keyof LayerStyle)[];
  /** Its source is disabled: status `disabled`, no tiles or GeoJSON (change 05). */
  disabled?: boolean;
}

export interface MapView {
  /** The Map Viewer itself is disabled: `layers` is empty (change 05). */
  disabled?: boolean;
  basemap: Basemap;
  layers: MapLayer[];
  basemaps: Basemap[];
  /** A few colours of each colormap, low to high. */
  colormaps: Record<string, string[]>;
  max_features: number;
}

export interface InspectLayer {
  id: string;
  title: string;
  outside: boolean;
  values: { band: string; value: number | null }[];
}

export interface InspectResult {
  lon: number;
  lat: number;
  layers: InspectLayer[];
}

/** `POST /api/export/py` (SPEC 10). `path` is set when the script was written. */
export interface ExportResult {
  script: string;
  path: string | null;
  warnings: string[];
}
