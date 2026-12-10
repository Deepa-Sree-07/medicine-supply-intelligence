import React, { useCallback, useEffect, useState } from "react";
import { LineChart, RefreshCw, TrendingUp } from "lucide-react";
import { api } from "../api/client";
import { ForecastChartSvg } from "../components/ForecastChartSvg";
import {
  Card,
  EmptyState,
  ErrorBanner,
  KpiCard,
  LoadingState,
  RiskBadge,
  SectionHeader,
  formatErrorMessage,
} from "../components/ui";
import type { FacilityOut, ForecastItem, ForecastsResponse, MedicineOut } from "../types/api";

export const ForecastsView: React.FC = () => {
  const [data, setData] = useState<ForecastsResponse | null>(null);
  const [facilities, setFacilities] = useState<FacilityOut[]>([]);
  const [medicines, setMedicines] = useState<MedicineOut[]>([]);

  const [facilityId, setFacilityId] = useState("");
  const [medicineId, setMedicineId] = useState("");
  const [riskFilter, setRiskFilter] = useState("");
  const [horizonDays, setHorizonDays] = useState(30);
  const [selected, setSelected] = useState<ForecastItem | null>(null);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<{ code?: string; message: string } | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [fcRes, facs, meds] = await Promise.all([
        api.getForecasts({
          facility_id: facilityId ? Number(facilityId) : undefined,
          medicine_id: medicineId ? Number(medicineId) : undefined,
          stockout_risk: riskFilter || undefined,
          horizon_days: horizonDays,
        }),
        api.getFacilities(),
        api.getMedicines(),
      ]);
      setData(fcRes);
      setFacilities(facs);
      setMedicines(meds);
      setSelected((prev) => {
        if (fcRes.items.length === 0) return null;
        if (prev) {
          const match = fcRes.items.find(
            (i) => i.facility_id === prev.facility_id && i.medicine_id === prev.medicine_id,
          );
          if (match) return match;
        }
        return fcRes.items[0];
      });
    } catch (err) {
      setError(formatErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [facilityId, medicineId, riskFilter, horizonDays]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <div className="space-y-6">
      <SectionHeader
        title="Predictive Stockouts"
        subtitle="Walk-forward historical backtesting (7d MA vs Holt Linear Trend vs Ridge Lag Forecaster) with FEFO stock depletion & uncertainty intervals."
        actions={
          <button
            type="button"
            onClick={() => void load()}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-navy-900 hover:bg-slate-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Recalculate
          </button>
        }
      />

      <ErrorBanner error={error} onRetry={() => void load()} onDismiss={() => setError(null)} />

      {/* Filter Bar */}
      <Card className="flex flex-wrap items-center gap-3 p-4">
        <select
          value={facilityId}
          onChange={(e) => setFacilityId(e.target.value)}
          className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs text-navy-900"
        >
          <option value="">All Facilities</option>
          {facilities.map((f) => (
            <option key={f.id} value={f.id}>
              {f.code} — {f.name}
            </option>
          ))}
        </select>
        <select
          value={medicineId}
          onChange={(e) => setMedicineId(e.target.value)}
          className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs text-navy-900"
        >
          <option value="">All Medicines</option>
          {medicines.map((m) => (
            <option key={m.id} value={m.id}>
              {m.sku_code} — {m.generic_name}
            </option>
          ))}
        </select>
        <select
          value={riskFilter}
          onChange={(e) => setRiskFilter(e.target.value)}
          className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs text-navy-900"
        >
          <option value="">All Risk Levels</option>
          <option value="CRITICAL">CRITICAL</option>
          <option value="HIGH">HIGH</option>
          <option value="MODERATE">MODERATE</option>
          <option value="LOW">LOW</option>
        </select>
        <label className="flex items-center gap-2 text-xs font-medium text-slate-700">
          Horizon:
          <select
            value={horizonDays}
            onChange={(e) => setHorizonDays(Number(e.target.value))}
            className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-navy-900"
          >
            <option value={14}>14 days</option>
            <option value={30}>30 days</option>
            <option value={60}>60 days</option>
          </select>
        </label>
      </Card>

      {loading && !data ? (
        <LoadingState label="Running walk-forward backtests and demand forecasts..." />
      ) : !data || data.items.length === 0 ? (
        <EmptyState
          title="No forecasts match current filters"
          description="Try broadening the facility, medicine, or stockout risk filter."
        />
      ) : (
        <>
          <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
            <KpiCard
              label="Critical Risk Pairs"
              value={data.risk_summary.CRITICAL ?? 0}
              accent="red"
            />
            <KpiCard label="High Risk Pairs" value={data.risk_summary.HIGH ?? 0} accent="amber" />
            <KpiCard
              label="Moderate / Low"
              value={`${data.risk_summary.MODERATE ?? 0} / ${data.risk_summary.LOW ?? 0}`}
              accent="teal"
            />
            <KpiCard
              label="Total Evaluated"
              value={data.count}
              helper={Object.entries(data.model_selection_summary)
                .map(([k, v]) => `${k}: ${v}`)
                .join(" · ")}
              accent="navy"
              icon={<TrendingUp className="h-4 w-4" />}
            />
          </div>

          {selected && (
            <Card className="p-5">
              <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2">
                    <LineChart className="h-4 w-4 text-teal-600" />
                    <h2 className="text-base font-bold text-navy-900">
                      {selected.medicine_name} ({selected.sku_code}) at {selected.facility_name}
                    </h2>
                    <RiskBadge risk={selected.stockout_risk} />
                  </div>
                  <p className="mt-1 text-xs text-slate-600">
                    Selected Model: <strong>{selected.selected_model}</strong> · Backtest MAE:{" "}
                    <strong>{selected.model_mae}</strong> (vs 7d baseline {selected.baseline_mae},{" "}
                    {selected.mae_vs_baseline_pct >= 0
                      ? `${selected.mae_vs_baseline_pct}% better`
                      : `${Math.abs(selected.mae_vs_baseline_pct)}% higher`}
                    ) · RMSE: <strong>{selected.model_rmse}</strong>
                  </p>
                </div>
                <div className="flex flex-wrap gap-3 text-xs">
                  <div className="rounded-lg bg-slate-50 px-3 py-1.5">
                    Available: <strong>{selected.total_available} {selected.unit}s</strong>
                  </div>
                  <div className="rounded-lg bg-slate-50 px-3 py-1.5">
                    DOSR: <strong>{selected.days_of_stock_remaining}d</strong>
                  </div>
                  <div className="rounded-lg bg-slate-50 px-3 py-1.5">
                    Stockout Date: <strong>{selected.predicted_stockout_date ?? "None in horizon"}</strong>
                  </div>
                </div>
              </div>

              <ForecastChartSvg
                backtest={selected.backtest_series}
                forecast={selected.forecast_series}
                unit={selected.unit}
              />

              <div className="mt-4 grid grid-cols-1 gap-3 border-t border-slate-100 pt-3 text-xs sm:grid-cols-3">
                <div className="rounded-lg border border-slate-200 p-2.5">
                  <div className="text-slate-500">Baseline 7d MA</div>
                  <div className="tabular-nums font-semibold text-navy-900">
                    MAE {selected.baseline_mae} · RMSE {selected.baseline_rmse}
                  </div>
                </div>
                <div className="rounded-lg border border-slate-200 p-2.5">
                  <div className="text-slate-500">Holt Linear Trend</div>
                  <div className="tabular-nums font-semibold text-navy-900">
                    MAE {selected.holt_mae} · RMSE {selected.holt_rmse}
                  </div>
                </div>
                <div className="rounded-lg border border-slate-200 p-2.5">
                  <div className="text-slate-500">Ridge Lag Forecaster</div>
                  <div className="tabular-nums font-semibold text-navy-900">
                    MAE {selected.ridge_mae} · RMSE {selected.ridge_rmse}
                  </div>
                </div>
              </div>
            </Card>
          )}

          <Card className="overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-200 bg-slate-50 text-slate-600">
                  <tr>
                    <th className="px-4 py-3 font-semibold">Facility / Medicine</th>
                    <th className="px-4 py-3 font-semibold">Risk</th>
                    <th className="px-4 py-3 text-right font-semibold">Avail.</th>
                    <th className="px-4 py-3 text-right font-semibold">Fcst / Day</th>
                    <th className="px-4 py-3 text-right font-semibold">DOSR</th>
                    <th className="px-4 py-3 font-semibold">Stockout Date</th>
                    <th className="px-4 py-3 font-semibold">Selected Model</th>
                    <th className="px-4 py-3 text-right font-semibold">MAE / RMSE</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {data.items.map((item) => {
                    const isSel =
                      selected?.facility_id === item.facility_id &&
                      selected?.medicine_id === item.medicine_id;
                    return (
                      <tr
                        key={`${item.facility_id}-${item.medicine_id}`}
                        onClick={() => setSelected(item)}
                        className={`cursor-pointer transition ${
                          isSel ? "bg-teal-50/70" : "hover:bg-slate-50"
                        }`}
                      >
                        <td className="px-4 py-2.5">
                          <div className="font-semibold text-navy-900">
                            {item.medicine_name}{" "}
                            <span className="font-mono text-[11px] font-normal text-slate-500">
                              {item.sku_code}
                            </span>
                          </div>
                          <div className="text-[11px] text-slate-500">
                            {item.facility_name} · {item.criticality_tier}
                          </div>
                        </td>
                        <td className="px-4 py-2.5">
                          <RiskBadge risk={item.stockout_risk} />
                        </td>
                        <td className="tabular-nums px-4 py-2.5 text-right font-medium">
                          {item.total_available}
                        </td>
                        <td className="tabular-nums px-4 py-2.5 text-right">
                          {item.forecasted_daily_demand}
                        </td>
                        <td className="tabular-nums px-4 py-2.5 text-right font-bold text-navy-900">
                          {item.days_of_stock_remaining}d
                        </td>
                        <td className="px-4 py-2.5 text-slate-600">
                          {item.predicted_stockout_date ?? "—"}
                        </td>
                        <td className="px-4 py-2.5 font-medium text-teal-800">{item.selected_model}</td>
                        <td className="tabular-nums px-4 py-2.5 text-right text-slate-700">
                          {item.model_mae} / {item.model_rmse}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </Card>

          <p className="text-xs text-slate-500">{data.note}</p>
        </>
      )}
    </div>
  );
};
