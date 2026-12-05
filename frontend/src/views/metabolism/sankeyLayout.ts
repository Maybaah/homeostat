import type { Carrier, FlowGraph, FlowNodeKind } from "@hackathon418/shared";
import { sankey, sankeyJustify, type SankeyGraph } from "d3-sankey";

export type CarrierGroup = "electricity" | "heat" | "water";

export const CARRIER_GROUP: Record<Carrier, CarrierGroup> = {
  electricity: "electricity",
  gas: "heat",
  heat: "heat",
  water: "water",
};

export const WATER_KW_PER_LPM = 0.35;

export type LaidNode = {
  id: string;
  label: string;
  kind: FlowNodeKind;
  group: CarrierGroup | null;
  column: number;
  x0: number;
  x1: number;
  y0: number;
  y1: number;
  totals: Partial<Record<string, number>>;
};

export type LaidLink = {
  key: string;
  source: string;
  target: string;
  sourceLabel: string;
  targetLabel: string;
  group: CarrierGroup;
  value: number;
  unit: string;
  width: number;
  x0: number;
  x1: number;
  y0: number;
  y1: number;
};

export type Layout = { nodes: LaidNode[]; links: LaidLink[]; pxPerKw: number };

type NodeDatum = { id: string; label: string; kind: FlowNodeKind; group: CarrierGroup | null; column: number; rank: number };
type LinkDatum = { source: string; target: string; value: number; real: number; unit: string; group: CarrierGroup };

function columnOf(id: string, kind: FlowNodeKind): number {
  if (kind === "source") return 0;
  if (kind === "person" || kind === "sink") return 3;
  if (kind === "room" || id.startsWith("use:")) return 2;
  return 1;
}

const SINK_ORDER = ["sink:nobody", "sink:fabric", "sink:flue", "drain"];

function rankOf(id: string, kind: FlowNodeKind, group: CarrierGroup | null): number {
  const carrier = group === "electricity" ? 0 : group === "heat" ? 1 : group === "water" ? 2 : 0;
  if (kind === "source") return carrier;
  if (kind === "person") return 0;
  if (kind === "sink") return 10 + Math.max(0, SINK_ORDER.indexOf(id));
  if (kind === "room") return id === "room:shared" ? 5 : 1;
  if (id.startsWith("use:")) return 20;
  if (id === "appl:other") return 4;
  return carrier * 10;
}

export function simplify(graph: FlowGraph, enabled: Record<CarrierGroup, boolean>): { nodes: NodeDatum[]; links: LinkDatum[] } {
  const byId = new Map(graph.nodes.map((node) => [node.id, node]));
  const passthrough = new Set(graph.nodes.filter((node) => node.id.startsWith("rad:")).map((node) => node.id));
  const incoming = new Map<string, string>();
  for (const link of graph.links) if (passthrough.has(link.target)) incoming.set(link.target, link.source);

  const merged = new Map<string, LinkDatum>();
  for (const link of graph.links) {
    if (passthrough.has(link.target)) continue;
    const source = passthrough.has(link.source) ? incoming.get(link.source) : link.source;
    if (!source || !byId.has(source) || !byId.has(link.target) || !(link.value > 0)) continue;
    const group = CARRIER_GROUP[link.carrier] ?? "electricity";
    if (!enabled[group]) continue;
    const key = `${source}>${link.target}>${group}`;
    const watts = link.unit === "W";
    const real = watts ? link.value / 1000 : link.value;
    const unit = watts ? "kW" : link.unit;
    const scaled = unit === "kW" ? real : real * WATER_KW_PER_LPM;
    const existing = merged.get(key);
    if (existing) {
      existing.value += scaled;
      existing.real += real;
    } else {
      merged.set(key, { source, target: link.target, value: scaled, real, unit, group });
    }
  }

  const links = [...merged.values()];
  const used = new Set(links.flatMap((link) => [link.source, link.target]));
  const nodes: NodeDatum[] = [];
  for (const node of graph.nodes) {
    if (!used.has(node.id)) continue;
    const group = node.carrier ? CARRIER_GROUP[node.carrier] : null;
    nodes.push({
      id: node.id,
      label: node.label,
      kind: node.kind,
      group,
      column: columnOf(node.id, node.kind),
      rank: rankOf(node.id, node.kind, group),
    });
  }
  return { nodes, links };
}

export function layoutFlows(
  graph: FlowGraph,
  enabled: Record<CarrierGroup, boolean>,
  box: { left: number; right: number; top: number; bottom: number },
  nodeWidth: number,
  padding: number,
): Layout {
  const { nodes, links } = simplify(graph, enabled);
  if (nodes.length === 0 || box.right - box.left < 40 || box.bottom - box.top < 40) return { nodes: [], links: [], pxPerKw: 0 };

  const columns = new Map(nodes.map((node) => [node.id, node.column]));
  const layered = links.every((link) => (columns.get(link.source) ?? 0) < (columns.get(link.target) ?? 0));
  const generator = sankey<NodeDatum, LinkDatum>()
    .nodeId((node) => node.id)
    .nodeAlign(layered ? (node) => (node as unknown as NodeDatum).column : sankeyJustify)
    .nodeSort((a, b) => a.rank - b.rank || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0))
    .nodeWidth(nodeWidth)
    .nodePadding(padding)
    .extent([
      [box.left, box.top],
      [box.right, box.bottom],
    ]);

  let result: SankeyGraph<NodeDatum, LinkDatum>;
  try {
    result = generator({ nodes: nodes.map((node) => ({ ...node })), links: links.map((link) => ({ ...link })) });
  } catch {
    return { nodes: [], links: [], pxPerKw: 0 };
  }

  const laidNodes: LaidNode[] = result.nodes.map((node) => {
    const totals: Partial<Record<string, number>> = {};
    const through = (node.targetLinks?.length ? node.targetLinks : node.sourceLinks) ?? [];
    for (const link of through) totals[link.unit] = (totals[link.unit] ?? 0) + link.real;
    return {
      id: node.id,
      label: node.label,
      kind: node.kind,
      group: node.group,
      column: (node as { layer?: number }).layer ?? node.column,
      x0: node.x0 ?? 0,
      x1: node.x1 ?? 0,
      y0: node.y0 ?? 0,
      y1: node.y1 ?? 0,
      totals,
    };
  });

  const laidLinks: LaidLink[] = result.links.map((link) => {
    const source = link.source as unknown as NodeDatum & { x1?: number };
    const target = link.target as unknown as NodeDatum & { x0?: number };
    return {
      key: `${source.id}>${target.id}>${link.group}`,
      source: source.id,
      target: target.id,
      sourceLabel: source.label,
      targetLabel: target.label,
      group: link.group,
      value: link.real,
      unit: link.unit,
      width: link.width ?? 0,
      x0: source.x1 ?? 0,
      x1: target.x0 ?? 0,
      y0: link.y0 ?? 0,
      y1: link.y1 ?? 0,
    };
  });

  const reference = result.nodes.find((node) => (node.value ?? 0) > 0);
  const pxPerKw = reference ? ((reference.y1 ?? 0) - (reference.y0 ?? 0)) / (reference.value ?? 1) : 0;
  return { nodes: laidNodes, links: laidLinks, pxPerKw };
}
