import React from "react";
import type { BacktestPoint, ForecastPoint } from "../types/api";

interface Props {
  backtest: BacktestPoint[];
  forecast: ForecastPoint[];
  unit: string;
}

export const ForecastChartSvg: React.FC<Props> = ({ backtest, forecast, unit }) => {
  const totalLen = backtest.length + forecast.length;
  if (totalLen === 0) {
    return (
      <div className="rounded-lg border border-slate-200 bg-slate-50 p-6 text-center text-xs text-slate-500">
        Zero historical demand recorded for this facility-medicine pair (ZeroDemandPolicy).
      </div>
    );
  }

  const W = 720;
  const H = 250;
  const padL = 44;
  const padR = 16;
  const padT = 18;
  const padB = 30;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;

  const allDemandValues = [
    ...backtest.flatMap((b) => [b.actual, b.selected_pred, b.baseline_pred]),
    ...forecast.flatMap((f) => [f.predicted_demand, f.upper_95, f.lower_95]),
  ];
  const maxY = Math.max(5, ...allDemandValues) * 1.1;

  const xAt = (idx: number) =>
    totalLen <= 1 ? padL : padL + (idx / (totalLen - 1)) * plotW;
  const yAt = (val: number) => padT + plotH - (Math.max(0, val) / maxY) * plotH;

  const splitX = backtest.length > 0 ? xAt(backtest.length - 1) : padL;

  const actualPath = backtest
    .map((b, i) => `${i === 0 ? "M" : "L"} ${xAt(i).toFixed(1)} ${yAt(b.actual).toFixed(1)}`)
    .join(" ");
  const btPredPath = backtest
    .map((b, i) => `${i === 0 ? "M" : "L"} ${xAt(i).toFixed(1)} ${yAt(b.selected_pred).toFixed(1)}`)
    .join(" ");
  const btBasePath = backtest
    .map((b, i) => `${i === 0 ? "M" : "L"} ${xAt(i).toFixed(1)} ${yAt(b.baseline_pred).toFixed(1)}`)
    .join(" ");

  const fcOffset = backtest.length;
  const fcMeanPath = forecast
    .map(
      (f, i) =>
        `${i === 0 ? "M" : "L"} ${xAt(fcOffset + i).toFixed(1)} ${yAt(f.predicted_demand).toFixed(1)}`,
    )
    .join(" ");

  const band95Path =
    forecast.length > 0
      ? [
          ...forecast.map(
            (f, i) =>
              `${i === 0 ? "M" : "L"} ${xAt(fcOffset + i).toFixed(1)} ${yAt(f.upper_95).toFixed(1)}`,
          ),
          ...[...forecast]
            .reverse()
            .map(
              (f, revIdx) =>
                `L ${xAt(fcOffset + (forecast.length - 1 - revIdx)).toFixed(1)} ${yAt(f.lower_95).toFixed(1)}`,
            ),
          "Z",
        ].join(" ")
      : "";

  const band80Path =
    forecast.length > 0
      ? [
          ...forecast.map(
            (f, i) =>
              `${i === 0 ? "M" : "L"} ${xAt(fcOffset + i).toFixed(1)} ${yAt(f.upper_80).toFixed(1)}`,
          ),
          ...[...forecast]
            .reverse()
            .map(
              (f, revIdx) =>
                `L ${xAt(fcOffset + (forecast.length - 1 - revIdx)).toFixed(1)} ${yAt(f.lower_80).toFixed(1)}`,
            ),
          "Z",
        ].join(" ")
      : "";

  const yTicks = [0, 0.25, 0.5, 0.75, 1].map((t) => Math.round(maxY * t));

  return (
    <div className="space-y-2">
      <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full rounded-lg border border-slate-200 bg-white">
        {yTicks.map((tick) => {
          const y = yAt(tick);
          return (
            <g key={tick}>
              <line x1={padL} y1={y} x2={W - padR} y2={y} stroke="#f1f5f9" strokeWidth="1" />
              <text x={padL - 6} y={y + 3} textAnchor="end" fontSize="9.5" fill="#64748b">
                {tick}
              </text>
            </g>
          );
        })}

        {/* Forecast horizon shading */}
        <rect
          x={splitX}
          y={padT}
          width={W - padR - splitX}
          height={plotH}
          fill="#f0fdfa"
          opacity="0.55"
        />
        <line
          x1={splitX}
          y1={padT}
          x2={splitX}
          y2={padT + plotH}
          stroke="#0f766e"
          strokeDasharray="4 3"
          strokeWidth="1.2"
        />

        {/* Uncertainty bands */}
        {band95Path && <path d={band95Path} fill="#14b8a6" opacity="0.14" />}
        {band80Path && <path d={band80Path} fill="#0d9488" opacity="0.22" />}

        {/* Backtest baseline, selected, actual */}
        {btBasePath && (
          <path d={btBasePath} fill="none" stroke="#94a3b8" strokeWidth="1.3" strokeDasharray="3 3" />
        )}
        {btPredPath && (
          <path d={btPredPath} fill="none" stroke="#0d9488" strokeWidth="1.8" strokeDasharray="4 2" />
        )}
        {actualPath && <path d={actualPath} fill="none" stroke="#0b1f3a" strokeWidth="2.2" />}

        {/* Forecast mean */}
        {fcMeanPath && <path d={fcMeanPath} fill="none" stroke="#0d9488" strokeWidth="2.4" />}

        {/* Axis labels */}
        <text x={padL + 6} y={padT + 12} fontSize="9.5" fontWeight="600" fill="#0b1f3a">
          14d Walk-Forward Backtest ({unit}/d)
        </text>
        <text x={splitX + 8} y={padT + 12} fontSize="9.5" fontWeight="600" fill="#0f766e">
          {forecast.length}d Forecast + 80%/95% PI
        </text>
        {backtest[0] && (
          <text x={padL} y={H - 8} fontSize="9" fill="#64748b">
            {backtest[0].date}
          </text>
        )}
        {forecast[forecast.length - 1] && (
          <text x={W - padR} y={H - 8} textAnchor="end" fontSize="9" fill="#64748b">
            {forecast[forecast.length - 1].date}
          </text>
        )}
      </svg>

      <div className="flex flex-wrap items-center gap-4 text-[11px] text-slate-600">
        <span className="inline-flex items-center gap-1.5">
          <span className="h-0.5 w-4 bg-navy-900" /> Actual demand
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-0.5 w-4 bg-teal-600" /> Selected model forecast
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-0.5 w-4 border-t border-dashed border-slate-400" /> 7d MA baseline
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-4 rounded-xs bg-teal-500/25" /> 80% / 95% Prediction Interval
        </span>
      </div>
    </div>
  );
};
