import React, { useMemo, useState } from "react";
import { ArrowRight, Snowflake } from "lucide-react";
import type { ActiveTransferArc, CommandCenterEdge, CommandCenterNode } from "../types/api";

interface Props {
  nodes: CommandCenterNode[];
  edges: CommandCenterEdge[];
  activeArcs: ActiveTransferArc[];
}

export const NetworkTopologySvg: React.FC<Props> = ({ nodes, edges, activeArcs }) => {
  const [selectedNodeId, setSelectedNodeId] = useState<number | null>(null);

  const positions = useMemo(() => {
    if (nodes.length === 0) return new Map<number, { x: number; y: number }>();
    const lats = nodes.map((n) => n.latitude);
    const lons = nodes.map((n) => n.longitude);
    const minLat = Math.min(...lats);
    const maxLat = Math.max(...lats);
    const minLon = Math.min(...lons);
    const maxLon = Math.max(...lons);
    const latSpan = Math.max(0.05, maxLat - minLat);
    const lonSpan = Math.max(0.05, maxLon - minLon);

    const width = 680;
    const height = 340;
    const padX = 95;
    const padY = 65;

    const map = new Map<number, { x: number; y: number }>();
    nodes.forEach((n, idx) => {
      const normX = (n.longitude - minLon) / lonSpan;
      const normY = 1 - (n.latitude - minLat) / latSpan;
      const x = nodes.length === 1 ? width / 2 : padX + normX * (width - padX * 2);
      const y =
        nodes.length === 1
          ? height / 2
          : padY + normY * (height - padY * 2) + (idx % 2 === 0 ? -4 : 4);
      map.set(n.id, { x, y });
    });
    return map;
  }, [nodes]);

  const nodeMap = useMemo(() => new Map(nodes.map((n) => [n.id, n])), [nodes]);
  const selectedNode = selectedNodeId ? nodeMap.get(selectedNodeId) : null;

  return (
    <div className="space-y-3">
      <div className="relative overflow-hidden rounded-xl border border-slate-200 bg-gradient-to-br from-slate-50 via-white to-teal-50/40">
        <svg viewBox="0 0 680 340" className="h-auto w-full select-none">
          <defs>
            <marker
              id="transfer-arrow"
              viewBox="0 0 10 10"
              refX="8"
              refY="5"
              markerWidth="6"
              markerHeight="6"
              orient="auto-start-reverse"
            >
              <path d="M 0 1 L 10 5 L 0 9 z" fill="#0d9488" />
            </marker>
          </defs>

          {/* Subtle grid backdrop */}
          <pattern id="grid" width="34" height="34" patternUnits="userSpaceOnUse">
            <path d="M 34 0 L 0 0 0 34" fill="none" stroke="#e2e8f0" strokeWidth="0.6" />
          </pattern>
          <rect width="680" height="340" fill="url(#grid)" opacity="0.65" />

          {/* Undirected distance edges */}
          {edges.map((e) => {
            const p1 = positions.get(e.from_facility_id);
            const p2 = positions.get(e.to_facility_id);
            if (!p1 || !p2) return null;
            const highlighted =
              selectedNodeId === e.from_facility_id || selectedNodeId === e.to_facility_id;
            const mx = (p1.x + p2.x) / 2;
            const my = (p1.y + p2.y) / 2;
            return (
              <g key={`${e.from_facility_id}-${e.to_facility_id}`}>
                <line
                  x1={p1.x}
                  y1={p1.y}
                  x2={p2.x}
                  y2={p2.y}
                  stroke={highlighted ? "#1b3b64" : "#cbd5e1"}
                  strokeWidth={highlighted ? 2 : 1.2}
                  strokeDasharray={e.cold_chain_capable_route ? undefined : "4 4"}
                  opacity={selectedNodeId && !highlighted ? 0.35 : 0.9}
                />
                {highlighted && (
                  <g transform={`translate(${mx}, ${my})`}>
                    <rect
                      x="-26"
                      y="-9"
                      width="52"
                      height="18"
                      rx="4"
                      fill="#ffffff"
                      stroke="#cbd5e1"
                      strokeWidth="0.8"
                    />
                    <text
                      textAnchor="middle"
                      y="3.5"
                      fontSize="9"
                      fontWeight="600"
                      fill="#0b1f3a"
                    >
                      {e.transit_hours}h · {Math.round(e.distance_km)}km
                    </text>
                  </g>
                )}
              </g>
            );
          })}

          {/* Active transfer arcs */}
          {activeArcs.map((arc, idx) => {
            const p1 = positions.get(arc.from_facility_id);
            const p2 = positions.get(arc.to_facility_id);
            if (!p1 || !p2) return null;
            const dx = p2.x - p1.x;
            const dy = p2.y - p1.y;
            const len = Math.hypot(dx, dy) || 1;
            const offset = 28;
            const sx = p1.x + (dx / len) * offset;
            const sy = p1.y + (dy / len) * offset;
            const ex = p2.x - (dx / len) * offset;
            const ey = p2.y - (dy / len) * offset;
            const cx = (sx + ex) / 2 - (dy / len) * (18 + (idx % 3) * 8);
            const cy = (sy + ey) / 2 + (dx / len) * (18 + (idx % 3) * 8);

            return (
              <g key={arc.proposal_id}>
                <path
                  d={`M ${sx} ${sy} Q ${cx} ${cy} ${ex} ${ey}`}
                  fill="none"
                  stroke="#0d9488"
                  strokeWidth="2.5"
                  markerEnd="url(#transfer-arrow)"
                />
                <rect
                  x={cx - 22}
                  y={cy - 9}
                  width="44"
                  height="16"
                  rx="8"
                  fill="#0d9488"
                />
                <text
                  x={cx}
                  y={cy + 2.5}
                  textAnchor="middle"
                  fontSize="9"
                  fontWeight="700"
                  fill="#ffffff"
                >
                  {arc.proposed_qty}u
                </text>
              </g>
            );
          })}

          {/* Facility nodes */}
          {nodes.map((node) => {
            const pos = positions.get(node.id);
            if (!pos) return null;
            const isSelected = selectedNodeId === node.id;
            const hasCritical = node.critical_count > 0;
            const hasHigh = node.high_count > 0;
            const ringColor = hasCritical
              ? "#e11d48"
              : hasHigh
                ? "#d97706"
                : node.wastage_risk_units > 0
                  ? "#0d9488"
                  : "#0b1f3a";

            return (
              <g
                key={node.id}
                transform={`translate(${pos.x}, ${pos.y})`}
                onClick={() => setSelectedNodeId(isSelected ? null : node.id)}
                className="cursor-pointer"
              >
                {isSelected && (
                  <circle r="33" fill="none" stroke="#0d9488" strokeWidth="2.5" opacity="0.4" />
                )}
                <circle
                  r="25"
                  fill="#0b1f3a"
                  stroke={ringColor}
                  strokeWidth="3.5"
                />
                <text
                  textAnchor="middle"
                  y="-2"
                  fontSize="10.5"
                  fontWeight="700"
                  fill="#ffffff"
                >
                  {node.code}
                </text>
                <text
                  textAnchor="middle"
                  y="11"
                  fontSize="8.5"
                  fontWeight="600"
                  fill="#99f6e4"
                >
                  {node.total_available_units}u
                </text>

                {/* Alert badge */}
                {(node.critical_count > 0 || node.high_count > 0) && (
                  <g transform="translate(19, -19)">
                    <circle
                      r="9.5"
                      fill={hasCritical ? "#e11d48" : "#d97706"}
                      stroke="#ffffff"
                      strokeWidth="1.5"
                    />
                    <text
                      textAnchor="middle"
                      y="3"
                      fontSize="9"
                      fontWeight="700"
                      fill="#ffffff"
                    >
                      {node.critical_count + node.high_count}
                    </text>
                  </g>
                )}

                {/* Facility name pill */}
                <g transform="translate(0, 38)">
                  <rect
                    x="-62"
                    y="-9"
                    width="124"
                    height="18"
                    rx="4"
                    fill="#ffffff"
                    fillOpacity="0.92"
                    stroke="#cbd5e1"
                    strokeWidth="0.8"
                  />
                  <text
                    textAnchor="middle"
                    y="3.5"
                    fontSize="9.5"
                    fontWeight="600"
                    fill="#0f172a"
                  >
                    {node.name.length > 21 ? `${node.name.slice(0, 19)}…` : node.name}
                  </text>
                </g>
              </g>
            );
          })}
        </svg>
      </div>

      {/* Legend & selected node bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 text-xs text-slate-600">
        <div className="flex flex-wrap items-center gap-4">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-rose-600" /> Critical alert
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-amber-600" /> High alert
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-0.5 w-4 bg-teal-600" /> Active transfer arc
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-0.5 w-4 border-t border-dashed border-slate-400" /> Non-cold-chain route
          </span>
        </div>
        <span className="text-[11px] text-slate-500">Click any facility node to inspect routes</span>
      </div>

      {selectedNode && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-teal-200 bg-teal-50/70 px-3.5 py-2.5 text-xs">
          <div className="flex items-center gap-2">
            <span className="font-bold text-navy-900">{selectedNode.name}</span>
            <span className="rounded bg-white px-1.5 py-0.5 font-mono text-[11px] text-slate-700">
              {selectedNode.facility_type}
            </span>
            {selectedNode.has_cold_storage && (
              <span className="inline-flex items-center gap-1 rounded bg-sky-100 px-1.5 py-0.5 font-medium text-sky-800">
                <Snowflake className="h-3 w-3" /> Cold Storage
              </span>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-4 font-medium text-slate-700">
            <span>Available: {selectedNode.total_available_units.toLocaleString()} units</span>
            <span className="text-rose-700">Critical: {selectedNode.critical_count}</span>
            <span className="text-amber-700">High: {selectedNode.high_count}</span>
            <span className="text-teal-800">
              Wastage Risk: {selectedNode.wastage_risk_units} units
            </span>
          </div>
        </div>
      )}

      {activeArcs.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {activeArcs.map((arc) => (
            <div
              key={arc.proposal_id}
              className="inline-flex items-center gap-1.5 rounded-lg border border-teal-200 bg-teal-50 px-2.5 py-1 text-xs font-medium text-teal-900"
            >
              <span className="font-mono font-bold">{arc.proposal_code}</span>
              <span>{nodeMap.get(arc.from_facility_id)?.code ?? arc.from_facility_id}</span>
              <ArrowRight className="h-3 w-3 text-teal-600" />
              <span>{nodeMap.get(arc.to_facility_id)?.code ?? arc.to_facility_id}</span>
              <span className="tabular-nums font-semibold">({arc.proposed_qty}u · {arc.status})</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
