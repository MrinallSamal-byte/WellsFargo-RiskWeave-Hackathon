import React, { useEffect, useMemo, useRef } from "react";
import cytoscape from "cytoscape";
import dagre from "cytoscape-dagre";
import { Maximize2, ZoomIn, ZoomOut } from "lucide-react";
import { columnPositions, nodeTypeName, relName } from "./graphGroup";

cytoscape.use(dagre);

export const NODE_COLORS: Record<string, string> = {
  FailureMode: "#DC2626",
  RiskTheme: "#991B1B",
  Application: "#2563EB",
  Control: "#059669",
  KRIDefinition: "#0D9488",
  Vendor: "#7C3AED",
  BusinessProcess: "#4F46E5",
  Process: "#4F46E5",
  KRIObservation: "#0891B2",
  OrgUnit: "#475569",
  AnomalyEpisode: "#EA580C",
  BurstEpisode: "#D97706",
  ControlTest: "#10B981",
  ORE: "#E11D48",
  Incident: "#BE123C",
  Issue: "#B45309",
  Defect: "#9333EA",
  KRI: "#0891B2",
  Complaint: "#F59E0B",
  SecurityAlert: "#6366F1",
  Change: "#64748B",
  BusinessEvent: "#8B5CF6",
  Unresolved: "#F43F5E",
};

type NormNode = { id: string; label: string; node_type: string; props: any };

/** Normalise backend node shapes ({data:{...}} or flat) once, so the canvas, legend and inspector agree. */
export function normaliseNodes(nodes: any[]): NormNode[] {
  return nodes.map((raw) => {
    const d = raw?.data ? raw.data : raw;
    return { id: d.id, label: d.label || d.id, node_type: d.node_type || d.type || "Entity", props: d.props || d };
  });
}

export function GraphCanvas({
  nodes,
  edges,
  height = 460,
  onSelectNode,
  focusId,
  layered = false,
}: {
  nodes: any[];
  edges: any[];
  height?: number;
  onSelectNode?: (n: NormNode | null) => void;
  focusId?: string;
  /** Force the left-to-right layout (used by the grouped view, which stays small). */
  layered?: boolean;
}) {
  const hostRef = useRef<HTMLDivElement | null>(null);
  const cyRef = useRef<cytoscape.Core | null>(null);
  const selectRef = useRef(onSelectNode);
  selectRef.current = onSelectNode;

  const normNodes = useMemo(() => normaliseNodes(nodes), [nodes]);
  const typesPresent = useMemo(() => Array.from(new Set(normNodes.map((n) => n.node_type))).sort(), [normNodes]);
  // a column layout needs about 30px per row; shrinking it to fit instead made the labels unreadable
  const drawHeight = useMemo(() => {
    const columns = layered ? columnPositions(normNodes, focusId) : null;
    if (!columns) return height;
    const sides = Array.from(columns.values());
    const rows = Math.max(sides.filter((p) => p.side === "left").length, sides.filter((p) => p.side === "right").length);
    return Math.max(height, Math.min(900, rows * 34 + 80));
  }, [normNodes, focusId, layered, height]);

  useEffect(() => {
    if (!hostRef.current) return;
    const normEdges = edges.map((raw, i) => {
      const d = raw?.data ? raw.data : raw;
      return { id: d.id || d.edge_id || `e-${i}`, source: d.source ?? d.src, target: d.target ?? d.dst, rel: d.rel || "", disputed: Boolean(d.disputed), count: Number(d.count) || 1 };
    });
    const ids = new Set(normNodes.map((n) => n.id));
    const columns = layered ? columnPositions(normNodes, focusId) : null;
    // narrow panels bring the columns closer, so the picture is not zoomed out to fit
    const spread = columns ? Math.min(1, Math.max(0.55, hostRef.current.clientWidth / 900)) : 1;
    columns?.forEach((p) => (p.x = p.x * spread));
    const elements: cytoscape.ElementDefinition[] = [
      ...normNodes.map((n) => ({
        data: {
          id: n.id,
          // names first; the id is shown in the inspector
          label: String(n.label || n.id).slice(0, 30),
          grouped: n.props?.grouped ? 1 : 0,
          count: n.props?.count || 1,
          color: NODE_COLORS[n.node_type] || "#475569",
          raw: n,
          focus: n.id === focusId ? 1 : 0,
          side: columns?.get(n.id)?.side || "",
        },
        position: columns ? { x: columns.get(n.id)!.x, y: columns.get(n.id)!.y } : undefined,
      })),
      ...normEdges
        .filter((e) => ids.has(e.source) && ids.has(e.target))
        .map((e) => ({
          data: {
            id: e.id,
            source: e.source,
            target: e.target,
            label: e.count > 1 ? `${relName(e.rel)} ×${e.count}` : relName(e.rel),
            rel: e.rel,
            disputed: e.disputed ? 1 : 0,
            width: Math.min(5, 1.4 + Math.log2(e.count) * 0.7),
          },
        })),
    ];

    const cy = cytoscape({
      container: hostRef.current,
      elements,
      minZoom: 0.2,
      maxZoom: 3,
      wheelSensitivity: 0.25,
      style: [
        {
          selector: "node",
          style: {
            "background-color": "data(color)",
            label: "data(label)",
            "font-size": layered ? "12px" : "9px",
            "font-family": "Inter, system-ui, sans-serif",
            "text-wrap": "wrap",
            "text-max-width": layered ? "130px" : "90px",
            "text-valign": "bottom",
            "text-margin-y": 5,
            color: "#1E293B",
            "text-background-color": "#FFFFFF",
            "text-background-opacity": 0.85,
            "text-background-padding": "2px",
            "text-background-shape": "roundrectangle",
            width: 22,
            height: 22,
            "border-width": 2,
            "border-color": "#FFFFFF",
            "min-zoomed-font-size": layered ? 0 : 7,
            "transition-property": "opacity",
            "transition-duration": 150,
          } as any,
        },
        { selector: "node[grouped = 1]", style: { shape: "round-rectangle", width: 34, height: 26 } as any },
        { selector: "node[focus = 1]", style: { width: 32, height: 32, "border-color": "#0F172A", "border-width": 3, "font-weight": "bold" } as any },
        { selector: "node[side = 'left']", style: { "text-halign": "left", "text-valign": "center", "text-margin-x": -6, "text-margin-y": 0, "text-max-width": "150px" } as any },
        { selector: "node[side = 'right']", style: { "text-halign": "right", "text-valign": "center", "text-margin-x": 6, "text-margin-y": 0, "text-max-width": "150px" } as any },
        {
          selector: "edge",
          style: {
            width: "data(width)",
            "line-color": "#CBD5E1",
            "target-arrow-color": "#CBD5E1",
            "target-arrow-shape": "triangle",
            "arrow-scale": 0.8,
            "curve-style": "bezier",
            "font-size": "7px",
            color: "#475569",
            "text-rotation": "autorotate",
            "text-background-color": "#FFFFFF",
            "text-background-opacity": 0.9,
            "text-background-padding": "1px",
          } as any,
        },
        { selector: "edge[rel='EXPLAINED_BY']", style: { "line-style": "dashed", "line-color": "#2563EB", "target-arrow-color": "#2563EB" } },
        { selector: "edge[rel='CONTRADICTS']", style: { "line-style": "dotted", "line-color": "#D97706", "target-arrow-color": "#D97706", width: 2 } },
        { selector: "edge[disputed = 1]", style: { "line-color": "#E11D48", "target-arrow-color": "#E11D48" } },
        { selector: ".faded", style: { opacity: 0.15 } },
        { selector: "node.hl", style: { "border-color": "#0F172A", "border-width": 3 } as any },
        { selector: "edge.hl", style: { label: "data(label)", width: 2.2, "line-color": "#1F4E7F", "target-arrow-color": "#1F4E7F" } as any },
      ],
      layout: (columns
        ? { name: "preset", padding: 30 }
        : layered || normNodes.length <= 40
        ? { name: "dagre", rankDir: "LR", nodeSep: layered ? 18 : 30, rankSep: layered ? 110 : 60, padding: 20 }
        : {
            name: "concentric",
            padding: 24,
            minNodeSpacing: 18,
            avoidOverlap: true,
            concentric: (n: any) => (n.data("focus") ? 1000 : n.degree(false)),
            levelWidth: (nodes: any) => Math.max(1, nodes.maxDegree(false) / 4),
          }) as any,
    });
    cyRef.current = cy;

    const clear = () => cy.elements().removeClass("faded hl");
    cy.on("tap", "node", (evt) => {
      const n = evt.target;
      clear();
      const hood = n.closedNeighborhood();
      cy.elements().not(hood).addClass("faded");
      n.addClass("hl");
      hood.edges().addClass("hl");
      selectRef.current?.(n.data("raw"));
    });
    cy.on("tap", (evt) => {
      if (evt.target === cy) {
        clear();
        selectRef.current?.(null);
      }
    });
    cy.on("mouseover", "node", () => hostRef.current && (hostRef.current.style.cursor = "pointer"));
    cy.on("mouseout", "node", () => hostRef.current && (hostRef.current.style.cursor = "default"));

    return () => {
      cy.destroy();
      cyRef.current = null;
    };
  }, [normNodes, edges, focusId, layered, drawHeight]);

  const zoom = (f: number) => {
    const cy = cyRef.current;
    if (!cy) return;
    cy.zoom({ level: cy.zoom() * f, renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 } });
  };

  return (
    <div className="relative">
      <div
        ref={hostRef}
        style={{ height: drawHeight }}
        className="w-full rounded-lg border border-slate-200 bg-white"
      />
      {normNodes.length === 0 && (
        <div className="absolute inset-0 flex items-center justify-center text-xs text-slate-500 pointer-events-none">
          No graph elements for this view yet.
        </div>
      )}
      <div className="absolute top-2 right-2 flex flex-col gap-1 rounded-lg bg-white/90 backdrop-blur border border-slate-200 p-1 shadow-card">
        <button className="btn-ghost btn-icon !p-1.5" onClick={() => zoom(1.25)} aria-label="Zoom in" title="Zoom in">
          <ZoomIn className="w-3.5 h-3.5" />
        </button>
        <button className="btn-ghost btn-icon !p-1.5" onClick={() => zoom(0.8)} aria-label="Zoom out" title="Zoom out">
          <ZoomOut className="w-3.5 h-3.5" />
        </button>
        <button className="btn-ghost btn-icon !p-1.5" onClick={() => cyRef.current?.fit(undefined, 20)} aria-label="Fit to view" title="Fit to view">
          <Maximize2 className="w-3.5 h-3.5" />
        </button>
      </div>
      {typesPresent.length > 0 && (
        <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1 rounded-lg border border-slate-200 px-2.5 py-1.5 text-[11px] text-slate-600">
          {typesPresent.map((t) => (
            <span key={t} className="inline-flex items-center gap-1">
              <span className="w-2 h-2 rounded-full" style={{ background: NODE_COLORS[t] || "#475569" }} />
              {nodeTypeName(t)}
            </span>
          ))}
          <span className="inline-flex items-center gap-1 text-slate-500">· click a node to trace and label its links</span>
        </div>
      )}
    </div>
  );
}
