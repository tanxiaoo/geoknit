// The middle-click radial menu on a node (change 05, section 4): five items clockwise
// from the top, greyed with a tooltip where they do not apply; Help opens a popover.

import { useEffect, useRef, useState } from "react";
import type { ComponentEntry, Display, NodeView, PortView } from "../apiTypes";
import { ICONS } from "../icons/registry";
import { store, useStore } from "../store";
import { strings } from "../strings";
import { canDisable, portTypes, typeLabel } from "../types";
import { nodeKind } from "./nodes/kinds";

export type RadialAction = "enable" | "run" | "settings" | "display" | "help";

export interface RadialItem {
  action: RadialAction;
  label: string;
  icon: string;
  /** Why the item does not apply; the item is greyed with this as its tooltip. */
  disabled?: string;
}

/** The canvas display a node shows now (its own, or the canvas default). */
function shownDisplay(view: NodeView, canvas: Exclude<Display, "default">): "text" | "icon" {
  return view.display === "default" ? canvas : view.display;
}

/** The five items for a node, clockwise from the top. */
export function radialItems(
  view: NodeView,
  canvasDisplay: Exclude<Display, "default"> = "text",
): RadialItem[] {
  const kind = nodeKind(view);
  const on = view.enabled !== false;
  const items: RadialItem[] = [
    {
      action: "enable",
      label: on ? strings.disableNode : strings.enableNode,
      icon: on ? "lucide:power-off" : "lucide:power",
      disabled: canDisable(view) ? undefined : strings.cannotDisable,
    },
    { action: "run", label: strings.runToHere, icon: "lucide:step-forward" },
    {
      action: "settings",
      label: strings.radialSettings,
      icon: "lucide:settings-2",
      disabled:
        kind === "text" || kind === "panel"
          ? strings.radialNoWindow
          : kind === "toggle"
            ? strings.radialToggleNoWindow
            : undefined,
    },
  ];
  const text = shownDisplay(view, canvasDisplay) === "text";
  items.push({
    action: "display",
    label: text ? strings.radialShowAsIcon : strings.radialShowAsText,
    icon: text ? "lucide:image" : "lucide:type",
    disabled: kind === "component" || kind === "layer" ? undefined : strings.radialNoDisplay,
  });
  items.push({
    action: "help",
    label: strings.radialHelp,
    icon: "lucide:circle-help",
  });
  return items;
}

/** A component's description: its header (live, so an edit shows), else the library's;
 * Params nodes have no header and take the server's Params entry. */
export function nodeDescription(view: NodeView, library: ComponentEntry[]): string {
  const header = view.source?.match(/^#\s*description:\s*(.+)$/m)?.[1]?.trim();
  if (header) return header;
  return library.find((c) => c.ref === view.component)?.description || strings.helpNoDescription;
}

function portLine(p: PortView): string {
  return strings.helpPort(p.name, typeLabel(portTypes(p)), p.resolved_access ?? p.access);
}

function Ports({ heading, ports }: { heading: string; ports: PortView[] }) {
  return (
    <div className="gk-help-ports">
      <div className="gk-menu-heading">{heading}</div>
      {ports.length ? (
        <ul>
          {ports.map((p) => (
            <li key={p.name}>{portLine(p)}</li>
          ))}
        </ul>
      ) : (
        <div className="gk-muted">{strings.helpNoPorts}</div>
      )}
    </div>
  );
}

const RADIUS = 76;

export function RadialMenu({
  view,
  x,
  y,
  onClose,
}: {
  view: NodeView;
  /** The centre, in the canvas wrapper's coordinates. */
  x: number;
  y: number;
  onClose: () => void;
}) {
  const canvasDisplay = useStore((s) => s.graph?.workflow.view.display ?? "text");
  const library = useStore((s) => s.components);
  const [help, setHelp] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const items = radialItems(view, canvasDisplay);

  // Esc or a press outside closes it
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    const onDown = (e: PointerEvent) => {
      if (root.current && !root.current.contains(e.target as Node)) onClose();
    };
    window.addEventListener("keydown", onKey);
    window.addEventListener("pointerdown", onDown, true);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("pointerdown", onDown, true);
    };
  }, [onClose]);

  const choose = (item: RadialItem) => {
    if (item.disabled) return;
    if (item.action === "help") {
      setHelp(true);
      return;
    }
    onClose();
    const id = view.id;
    if (item.action === "enable") void store.setEnabled([id], view.enabled === false);
    else if (item.action === "run") void store.run("to_node", id);
    else if (item.action === "display") {
      const text = shownDisplay(view, canvasDisplay) === "text";
      void store.patchNode(id, { display: text ? "icon" : "text" });
    } else {
      const kind = nodeKind(view);
      if (kind === "component") store.openWindow(id);
      else if (kind === "map") store.openMap(id);
      else if (kind === "layer") store.openLayer(id);
      else if (kind === "colormap") store.openColormap(id);
      else store.openParamWindow(id);
    }
  };

  if (help) {
    return (
      <div
        ref={root}
        className="gk-popover gk-help"
        style={{ left: x, top: y }}
        data-testid="radial-help"
        onContextMenu={(e) => e.preventDefault()}
      >
        <div className="gk-help-title">{view.title}</div>
        <p className="gk-help-description">{nodeDescription(view, library)}</p>
        <Ports heading={strings.inputsHeading} ports={view.inputs} />
        <Ports heading={strings.outputsHeading} ports={view.outputs} />
      </div>
    );
  }

  return (
    <div
      ref={root}
      className="gk-radial"
      style={{ left: x, top: y }}
      role="menu"
      aria-label={strings.radialMenu}
      data-testid="radial-menu"
      data-node={view.id}
      onContextMenu={(e) => e.preventDefault()}
    >
      {items.map((item, i) => {
        // clockwise from the top (screen y grows downwards)
        const angle = -Math.PI / 2 + (i * 2 * Math.PI) / items.length;
        const Icon = ICONS[item.icon].Icon;
        return (
          <button
            key={item.action}
            type="button"
            role="menuitem"
            className="gk-radial-item"
            style={{
              left: Math.cos(angle) * RADIUS,
              top: Math.sin(angle) * RADIUS,
            }}
            aria-disabled={item.disabled ? true : undefined}
            title={item.disabled ?? item.label}
            data-testid={`radial-${item.action}`}
            data-icon={item.icon}
            onClick={() => choose(item)}
          >
            <Icon size={16} />
            <span>{item.label}</span>
          </button>
        );
      })}
    </div>
  );
}
