import React, { useCallback, useEffect, useState } from "react";
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  Building2,
  PackageCheck,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  TrendingDown,
} from "lucide-react";
import { api } from "../api/client";
import { NetworkTopologySvg } from "../components/NetworkTopologySvg";
import {
  Card,
  EmptyState,
  ErrorBanner,
  KpiCard,
  LoadingState,
  RiskBadge,
  SectionHeader,
  SimulatedBadge,
  SuccessToast,
  formatErrorMessage,
} from "../components/ui";
import type { CommandCenterResponse } from "../types/api";

export type NavSection =
  | "command-center"
  | "inventory"
  | "forecasts"
  | "expiry"
  | "redistribution"
  | "digital-twin"
  | "procurement"
  | "xai";

interface Props {
  onNavigate: (section: NavSection) => void;
}

export const CommandCenterView: React.FC<Props> = ({ onNavigate }) => {
  const [data, setData] = useState<CommandCenterResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [resetting, setResetting] = useState(false);
  const [error, setError] = useState<{ code?: string; message: string } | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getCommandCenter();
      setData(res);
    } catch (err) {
      setError(formatErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const handleResetDemo = async () => {
    setResetting(true);
    setError(null);
    setToast(null);
    try {
      const res = await api.resetDemo();
      setToast(
        `Demo baseline restored (${res.counts.facilities ?? 5} facilities, ${res.counts.batches ?? 0} batches).`,
      );
      await load();
    } catch (err) {
      setError(formatErrorMessage(err));
    } finally {
      setResetting(false);
    }
  };

  if (loading && !data) return <LoadingState label="Loading Command Center network telemetry..." />;

  return (
    <div className="space-y-6">
      <SectionHeader
        title="Command Center"
        subtitle="Real-time regional medicine supply topology, stockout risk posture, FEFO expiry rescue, and simulated counterfactual impact."
        actions={
          <>
            <button
              type="button"
              onClick={() => void load()}
              disabled={loading}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-navy-900 hover:bg-slate-50 disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
              Refresh
            </button>
            <button
              type="button"
              onClick={() => void handleResetDemo()}
              disabled={resetting}
              className="inline-flex items-center gap-1.5 rounded-lg bg-navy-900 px-3.5 py-2 text-xs font-semibold text-white hover:bg-navy-800 disabled:opacity-50"
            >
              <RotateCcw className={`h-3.5 w-3.5 ${resetting ? "animate-spin" : ""}`} />
              {resetting ? "Resetting..." : "Reset Demo Baseline"}
            </button>
          </>
        }
      />

      <ErrorBanner error={error} onRetry={() => void load()} onDismiss={() => setError(null)} />
      <SuccessToast message={toast} onDismiss={() => setToast(null)} />

      {!data ? (
        <EmptyState
          title="Command Center unavailable"
          description="Could not load network KPIs or topology from the backend."
        />
      ) : (
        <>
          {/* KPI Grid */}
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <KpiCard
              label="Facilities Connected"
              value={data.kpis.facilities_connected}
              helper={`Reference date: ${data.reference_date}`}
              accent="navy"
              icon={<Building2 className="h-4 w-4" />}
            />
            <KpiCard
              label="Critical / High Alerts"
              value={`${data.kpis.critical_stockout_alerts} / ${data.kpis.high_stockout_alerts}`}
              helper="Facility-medicine pairs at elevated stockout risk"
              accent="red"
              icon={<ShieldAlert className="h-4 w-4 text-rose-500" />}
            />
            <KpiCard
              label="Expiring At-Risk Stock"
              value={`${data.kpis.expiring_at_risk_units.toLocaleString()} u`}
              helper={`$${data.kpis.expiring_at_risk_value_usd.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })} potential wastage`}
              accent="amber"
              icon={<TrendingDown className="h-4 w-4 text-amber-500" />}
            />
            <KpiCard
              label="Active Proposals & POs"
              value={`${data.kpis.active_transfer_proposals} / ${data.kpis.open_procurement_orders}`}
              helper={`${data.kpis.simulated_stockout_events_prevented} stockout events & ${data.kpis.simulated_wastage_avoided_units}u wastage avoided`}
              accent="teal"
              badge={<SimulatedBadge label="SIMULATED" />}
              icon={<PackageCheck className="h-4 w-4 text-teal-600" />}
            />
          </div>

          {/* Topology + Priority Alerts */}
          <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
            <Card className="p-5 xl:col-span-7">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="text-base font-bold text-navy-900">Regional Supply Topology</h2>
                  <p className="text-xs text-slate-500">
                    5 healthcare facilities, transport corridors, and active lateral transfer arcs.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => onNavigate("redistribution")}
                  className="inline-flex items-center gap-1 text-xs font-semibold text-teal-700 hover:text-teal-800"
                >
                  Manage Transfers <ArrowRight className="h-3.5 w-3.5" />
                </button>
              </div>
              <NetworkTopologySvg
                nodes={data.network_topology.nodes}
                edges={data.network_topology.edges}
                activeArcs={data.network_topology.active_transfer_arcs}
              />
            </Card>

            <Card className="flex flex-col p-5 xl:col-span-5">
              <div className="mb-3 flex items-center justify-between gap-2">
                <div>
                  <h2 className="text-base font-bold text-navy-900">Priority Stockout Alerts</h2>
                  <p className="text-xs text-slate-500">Top CRITICAL & HIGH risk pairs ranked by priority score.</p>
                </div>
                <button
                  type="button"
                  onClick={() => onNavigate("forecasts")}
                  className="inline-flex items-center gap-1 text-xs font-semibold text-teal-700 hover:text-teal-800"
                >
                  Full Forecasts <ArrowRight className="h-3.5 w-3.5" />
                </button>
              </div>

              {data.priority_alerts.length === 0 ? (
                <EmptyState
                  title="No critical or high alerts"
                  description="All monitored facility-medicine pairs are currently within safe coverage thresholds."
                />
              ) : (
                <div className="divide-y divide-slate-100 overflow-y-auto">
                  {data.priority_alerts.map((alert) => (
                    <div
                      key={`${alert.facility_id}-${alert.medicine_id}`}
                      className="flex items-center justify-between gap-3 py-2.5"
                    >
                      <div className="min-w-0">
                        <div className="flex items-center gap-2">
                          <span className="truncate text-sm font-semibold text-navy-900">
                            {alert.medicine_name}
                          </span>
                          <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-slate-600">
                            {alert.sku_code}
                          </span>
                        </div>
                        <p className="truncate text-xs text-slate-500">
                          {alert.facility_name} · {alert.total_available} {alert.unit}s avail ·{" "}
                          {alert.forecasted_daily_demand}/d
                        </p>
                      </div>
                      <div className="flex shrink-0 flex-col items-end gap-1">
                        <RiskBadge risk={alert.stockout_risk} />
                        <span className="tabular-nums text-[11px] font-semibold text-slate-600">
                          {alert.days_of_stock_remaining}d left
                        </span>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </Card>
          </div>

          {/* Expiry Rescue Highlights & Counterfactual Highlights */}
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <Card className="p-5">
              <div className="mb-3 flex items-center justify-between">
                <div>
                  <h2 className="text-base font-bold text-navy-900">FEFO Expiry Rescue Highlights</h2>
                  <p className="text-xs text-slate-500">
                    Transfer-eligible batches with projected unused surplus before expiry.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => onNavigate("expiry")}
                  className="inline-flex items-center gap-1 text-xs font-semibold text-teal-700 hover:text-teal-800"
                >
                  Open Expiry Rescue <ArrowRight className="h-3.5 w-3.5" />
                </button>
              </div>
              {data.expiry_rescue_highlights.length === 0 ? (
                <EmptyState
                  title="No urgent rescue candidates"
                  description="No transfer-eligible batches currently have projected unused units."
                />
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-slate-200 text-slate-500">
                        <th className="pb-2 font-semibold">Batch / Medicine</th>
                        <th className="pb-2 font-semibold">Facility</th>
                        <th className="pb-2 text-right font-semibold">Days Left</th>
                        <th className="pb-2 text-right font-semibold">At Risk</th>
                        <th className="pb-2 text-right font-semibold">Value</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {data.expiry_rescue_highlights.map((item) => (
                        <tr key={item.batch_id}>
                          <td className="py-2.5 pr-2">
                            <div className="font-semibold text-navy-900">{item.medicine_name}</div>
                            <div className="font-mono text-[11px] text-slate-500">{item.batch_number}</div>
                          </td>
                          <td className="py-2.5 pr-2 text-slate-700">{item.facility_code}</td>
                          <td className="tabular-nums py-2.5 text-right font-semibold text-amber-700">
                            {item.days_to_expiry}d
                          </td>
                          <td className="tabular-nums py-2.5 text-right font-bold text-rose-700">
                            {item.projected_unused_at_expiry} {item.unit}s
                          </td>
                          <td className="tabular-nums py-2.5 text-right text-slate-700">
                            ${item.estimated_wastage_value_usd.toFixed(2)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>

            <Card className="p-5">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <h2 className="text-base font-bold text-navy-900">Counterfactual Impact Summary</h2>
                  <SimulatedBadge />
                </div>
                <button
                  type="button"
                  onClick={() => onNavigate("digital-twin")}
                  className="inline-flex items-center gap-1 text-xs font-semibold text-teal-700 hover:text-teal-800"
                >
                  Open Digital Twin <ArrowRight className="h-3.5 w-3.5" />
                </button>
              </div>
              <p className="mb-3 rounded-lg bg-slate-50 px-3 py-2 text-[11px] text-slate-600">
                <Activity className="mr-1 inline h-3.5 w-3.5 text-teal-600" />
                {data.simulation_disclaimer}
              </p>
              {data.counterfactual_highlights.length === 0 ? (
                <EmptyState
                  title="No counterfactual scenarios"
                  description="No major shortage pairs required counterfactual simulation."
                />
              ) : (
                <div className="space-y-2.5">
                  {data.counterfactual_highlights.slice(0, 4).map((cf) => (
                    <div
                      key={`${cf.facility_id}-${cf.medicine_id}`}
                      className="rounded-lg border border-slate-200 p-3"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div className="text-xs font-bold text-navy-900">
                          {cf.medicine_name} · <span className="font-medium text-slate-600">{cf.facility_name}</span>
                        </div>
                        <RiskBadge risk={cf.stockout_risk} />
                      </div>
                      <div className="mt-2 grid grid-cols-3 gap-2 text-[11px]">
                        <div className="rounded bg-rose-50 px-2 py-1 text-rose-800">
                          No Action: <strong>{cf.arms.no_intervention.stockout_events}</strong> stockout days
                        </div>
                        <div className="rounded bg-teal-50 px-2 py-1 text-teal-800">
                          AI Rescue: <strong>{cf.arms.ai_redistribution.stockout_events}</strong> stockout days
                        </div>
                        <div className="rounded bg-navy-900/5 px-2 py-1 text-navy-900">
                          Avoided: <strong>{cf.deltas.stockouts_prevented_by_rescue}d / {cf.deltas.wastage_avoided_units}u</strong>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </Card>
          </div>

          <div className="flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-xs text-slate-600">
            <AlertTriangle className="h-4 w-4 shrink-0 text-amber-500" />
            <span>{data.system_disclaimer}</span>
          </div>
        </>
      )}
    </div>
  );
};
