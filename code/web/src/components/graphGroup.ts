/**
 * Readable view of the knowledge graph (PLAN.md §22): records of the same kind are folded into one counted node,
 * so the shape "which kinds of evidence point at which applications, controls and risks" is visible. Display only.
 */

export const NODE_TYPE_NAMES: Record<string, string> = {
  FailureMode: "Risk type",
  RiskTheme: "Risk theme",
  Application: "Application",
  Control: "Control",
  KRIDefinition: "Indicator",
  Vendor: "Vendor",
  Process: "Process",
  BusinessProcess: "Process",
  OrgUnit: "Team",
  AnomalyEpisode: "Telemetry anomalies",
  BurstEpisode: "Volume bursts",
  ControlTest: "Control tests",
  ORE: "Loss events",
  Incident: "Incidents",
  Issue: "Issues",
  Defect: "Defects",
  KRI: "KRI readings",
  KRIObservation: "KRI readings",
  Complaint: "Complaints",
  SecurityAlert: "Security alerts",
  Change: "Changes",
  BusinessEvent: "Business events",
  Unresolved: "Unknown reference",
};

export const nodeTypeName = (t: string) => NODE_TYPE_NAMES[t] || t;

const REL_NAMES: Record<string, string> = {
  INDICATES: "points to",
  AFFECTS: "affects",
  MITIGATES: "protects against",
  DEPENDS_ON: "depends on",
  OBSERVES: "measures",
  EXPLAINED_BY: "explained by",
  CONTRADICTS: "contradicts",
  PRECEDES: "happened before",
  RELATED_TO: "related to",
  INTRODUCED_BY: "introduced by",
};

export const relName = (rel: string) => REL_NAMES[rel] || rel.toLowerCase().replace(/_/g, " ");

const STRUCTURE = new Set(["FailureMode", "RiskTheme", "Application", "Control", "KRIDefinition", "Vendor", "Process", "BusinessProcess", "OrgUnit"]);

export const GROUP_PREFIX = "group:";

/**
 * Three-column positions: evidence on the left, the focus in the middle, systems, controls and processes on the
 * right. Returns null (use the automatic layout) when there is no focus node or a column would be too tall.
 */
export function columnPositions(nodes: { id: string; node_type: string }[], focusId?: string) {
  if (!focusId || !nodes.some((n) => n.id === focusId)) return null;
  const others = nodes.filter((n) => n.id !== focusId).sort((a, b) => a.node_type.localeCompare(b.node_type) || a.id.localeCompare(b.id));
  const left = others.filter((n) => !STRUCTURE.has(n.node_type));
  const right = others.filter((n) => STRUCTURE.has(n.node_type));
  if (Math.max(left.length, right.length) > 24) return null;
  const out = new Map<string, { x: number; y: number; side: "left" | "right" | "center" }>();
  out.set(focusId, { x: 0, y: 0, side: "center" });
  const column = (list: typeof others, x: number, side: "left" | "right") =>
    list.forEach((n, i) => out.set(n.id, { x, y: (i - (list.length - 1) / 2) * 44, side }));
  column(left, -260, "left");
  column(right, 260, "right");
  return out;
}

const unwrap = (raw: any) => (raw?.data ? raw.data : raw);

/**
 * Fold evidence records into one node per type. Record-to-record links are left out of this view; links between a
 * group and a structural node are merged and carry a count (drawn as a thicker line).
 */
export function groupEvidence(nodes: any[], edges: any[]): { nodes: any[]; edges: any[]; records: number } {
  const all = nodes.map(unwrap);
  const members = new Map<string, any[]>();
  for (const n of all) {
    const type = n.node_type || n.type || "Entity";
    if (!STRUCTURE.has(type)) members.set(type, [...(members.get(type) || []), n]);
  }

  const idMap = new Map<string, string>();
  const outNodes: any[] = all.filter((n) => STRUCTURE.has(n.node_type || n.type || "Entity"));
  let records = 0;
  for (const [type, list] of [...members.entries()].sort((a, b) => a[0].localeCompare(b[0]))) {
    records += list.length;
    if (list.length === 1) {
      outNodes.push(list[0]);
      continue;
    }
    const id = `${GROUP_PREFIX}${type}`;
    for (const n of list) idMap.set(n.id, id);
    outNodes.push({
      id,
      node_type: type,
      label: `${nodeTypeName(type)} ×${list.length}`,
      props: { grouped: true, count: list.length, members: list.map((n) => ({ id: n.id, label: n.label || n.id })) },
    });
  }

  const evidenceIds = new Set<string>([...members.values()].flat().map((n) => idMap.get(n.id) || n.id));
  const merged = new Map<string, any>();
  for (const raw of edges) {
    const e = unwrap(raw);
    const source = idMap.get(e.source ?? e.src) || e.source || e.src;
    const target = idMap.get(e.target ?? e.dst) || e.target || e.dst;
    if (source === target || (evidenceIds.has(source) && evidenceIds.has(target))) continue;
    const key = `${source}|${target}|${e.rel || ""}`;
    const cur = merged.get(key);
    if (cur) {
      cur.count += 1;
      cur.disputed = cur.disputed || Boolean(e.disputed);
    } else {
      merged.set(key, { id: `g-${merged.size}`, source, target, rel: e.rel || "", disputed: Boolean(e.disputed), count: 1 });
    }
  }
  return { nodes: outNodes, edges: [...merged.values()], records };
}
