import React, { useState } from "react";
import type { TwinArmOutcome } from "../types/api";

interface Props {
  arms: {
    no_intervention: TwinArmOutcome;
    ai_redistribution: TwinArmOutcome;
    procurement_intervention: TwinArmOutcome;
  };
}

export const TwinTrajectorySvg: React.FC<Props> = ({ arms }) => {
  const [metric, setMetric] = useState<"total_network_stock" | "unmet_demand_units">(
    "total_network_stock",
  );

  const len = arms.no_intervention.daily_trajectory.length;
  if (len === 0) return null;

  const W = 720;
  const H = 240;
  const padL = 52;
  const padR = 16;
  const padT = 18;
  const padB = 28;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;

  const seriesList = [
    { key: "no_intervention", label: "No Intervention", color: "#e11d48", data: arms.no_intervention.daily_trajectory },
    { key: "ai_redistribution", label: "AI Redistribution", color: "#0d9488", data: arms.ai_redistribution.daily_trajectory },
    { key: "procurement_intervention", label: "Procurement", color: "#0b1f3a", data: arms.procurement_intervention.daily_trajectory },
  ];

  const maxVal = Math.max(
    10,
    ...seriesList.flatMap((s) => s.data.map((d) => d[metric])),
  ) * 1.08;

  const xAt = (idx: number) => (len <= 1 ? padL : padL + (idx / (len - 1)) * plotW);
  const yAt = (val: number) => padT + plotH - (Math.max(0, val) / maxVal) * plotH;

  const yTicks = [0, 0.25, 0.5, 0.75, 1].map((t) => Math.round(maxVal * t));

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex gap-2">
          <button
            type="button"
            onClick={() => setMetric("total_network_stock")}
            className={`rounded-lg px-3 py-1 text-xs font-semibold ${
              metric === "total_network_stock"
                ? "bg-navy-900 text-white"
                : "border border-slate-200 bg-white text-slate-700"
            }`}
          >
            Total Network Stock
          </button>
          <button
            type="button"
            onClick={() => setMetric("unmet_demand_units")}
            className={`rounded-lg px-3 py-1 text-xs font-semibold ${
              metric === "unmet_demand_units"
                ? "bg-navy-900 text-white"
                : "border border-slate-200 bg-white text-slate-700"
            }`}
          >
            Daily Unmet Demand
          </button>
        </div>
        <div className="flex flex-wrap items-center gap-4 text-xs text-slate-600">
          {seriesList.map((s) => (
            <span key={s.key} className="inline-flex items-center gap-1.5 font-medium">
              <span className="h-0.5 w-4" style={{ backgroundColor: s.color }} />
              {s.label}
            </span>
          ))}
        </div>
      </div>

      <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full rounded-lg border border-slate-200 bg-white">
        {yTicks.map((tick) => {
          const y = yAt(tick);
          return (
            <g key={tick}>
              <line x1={padL} y1={y} x2={W - padR} y2={y} stroke="#f1f5f9" strokeWidth="1" />
              <text x={padL - 6} y={y + 3} textAnchor="end" fontSize="9.5" fill="#64748b">
                {tick.toLocaleString()}
              </text>
            </g>
          );
        })}

        {seriesList.map((s) => {
          const path = s.data
            .map((pt, i) => `${i === 0 ? "M" : "L"} ${xAt(i).toFixed(1)} ${yAt(pt[metric]).toFixed(1)}`)
            .join(" ");
          return (
            <path
              key={s.key}
              d={path}
              fill="none"
              stroke={s.color}
              strokeWidth={s.key === "ai_redistribution" ? "2.6" : "2"}
            />
          );
        })}

        <text x={padL} y={H - 8} fontSize="9" fill="#64748b">
          Day 1 ({arms.no_intervention.daily_trajectory[0]?.date})
        </text>
        <text x={W - padR} y={H - 8} textAnchor="end" fontSize="9" fill="#64748b">
          Day {len} ({arms.no_intervention.daily_trajectory[len - 1]?.date})
        </text>
      </svg>
    </div>
  );
};
