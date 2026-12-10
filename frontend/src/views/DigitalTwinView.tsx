import React, { useCallback, useEffect, useState } from "react";
import { Cpu, Play, RefreshCw } from "lucide-react";
import { api } from "../api/client";
import { TwinTrajectorySvg } from "../components/TwinTrajectorySvg";
import {
  Card,
  EmptyState,
  ErrorBanner,
  KpiCard,
  LoadingState,
  RiskBadge,
  SectionHeader,
  SimulatedBadge,
  formatErrorMessage,
} from "../components/ui";
import type {
  CounterfactualsResponse,
  FacilityOut,
  MedicineOut,
  TwinScenarioType,
  TwinSimulationRequest,
  TwinSimulationResponse,
} from "../types/api";

export const DigitalTwinView: React.FC = () => {
  const [counterfactuals, setCounterfactuals] = useState<CounterfactualsResponse | null>(null);
  const [facilities, setFacilities] = useState<FacilityOut[]>([]);
  const [medicines, setMedicines] = useState<MedicineOut[]>([]);
  const [simResult, setSimResult] = useState<TwinSimulationResponse | null>(null);

  const [scenario, setScenario] = useState<TwinScenarioType>("SUPPLIER_DELAY");
  const [horizonDays, setHorizonDays] = useState(30);
  const [targetFacilityId, setTargetFacilityId] = useState<string>("");
  const [targetMedicineId, setTargetMedicineId] = useState<string>("");
  const [delayDays, setDelayDays] = useState(7);
  const [demandMultiplier, setDemandMultiplier] = useState(1.8);
  const [shortageLossPct, setShortageLossPct] = useState(0.6);
  const [acceleratedExpiryDays, setAcceleratedExpiryDays] = useState(3);
  const [disruptionDays, setDisruptionDays] = useState(12);
  const [shockStartDay, setShockStartDay] = useState(1);
  const [shockEndDay, setShockEndDay] = useState(14);

  const [loading, setLoading] = useState(true);
  const [simulating, setSimulating] = useState(false);
  const [error, setError] = useState<{ code?: string; message: string } | null>(null);

  const loadBaseline = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [cfRes, facs, meds] = await Promise.all([
        api.getCounterfactuals(horizonDays),
        api.getFacilities(),
        api.getMedicines(),
      ]);
      setCounterfactuals(cfRes);
      setFacilities(facs);
      setMedicines(meds);
    } catch (err) {
      setError(formatErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [horizonDays]);

  useEffect(() => {
    void loadBaseline();
  }, [loadBaseline]);

  const runSimulation = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    setSimulating(true);
    setError(null);
    try {
      const payload: TwinSimulationRequest = {
        scenario_type: scenario,
        horizon_days: horizonDays,
        target_facility_id: targetFacilityId ? Number(targetFacilityId) : null,
        target_medicine_id: targetMedicineId ? Number(targetMedicineId) : null,
        delay_days: delayDays,
        demand_multiplier: demandMultiplier,
        shortage_loss_pct: shortageLossPct,
        accelerated_expiry_days: acceleratedExpiryDays,
        disruption_days: disruptionDays,
        shock_start_day: shockStartDay,
        shock_end_day: shockEndDay,
      };
      const res = await api.runTwinSimulation(payload);
      setSimResult(res);
    } catch (err) {
      setError(formatErrorMessage(err));
    } finally {
      setSimulating(false);
    }
  };

  useEffect(() => {
    void runSimulation();
    // Run initial baseline simulation once on mount
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <div className="space-y-6">
      <SectionHeader
        title="Supply Chain Digital Twin"
        subtitle="Non-mutating 3-arm counterfactual simulation comparing No Intervention vs. AI Redistribution vs. Procurement Intervention."
        actions={
          <button
            type="button"
            onClick={() => void loadBaseline()}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-navy-900 hover:bg-slate-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh Counterfactuals
          </button>
        }
      />

      <ErrorBanner error={error} onRetry={() => void loadBaseline()} onDismiss={() => setError(null)} />

      {/* Interactive Shock Simulator Form */}
      <Card className="p-5">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Cpu className="h-4 w-4 text-teal-600" />
            <h2 className="text-base font-bold text-navy-900">Interactive Shock Stress-Test</h2>
            <SimulatedBadge />
          </div>
          <span className="text-xs text-slate-500">Executes deterministic FEFO day-by-day twin without mutating SQLite</span>
        </div>

        <form onSubmit={(e) => void runSimulation(e)} className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <div>
            <label className="block text-xs font-semibold text-slate-700">Shock Scenario</label>
            <select
              value={scenario}
              onChange={(e) => setScenario(e.target.value as TwinScenarioType)}
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs text-navy-900"
            >
              <option value="SUPPLIER_DELAY">SUPPLIER_DELAY</option>
              <option value="DEMAND_SURGE">DEMAND_SURGE</option>
              <option value="SUDDEN_SHORTAGE">SUDDEN_SHORTAGE</option>
              <option value="BATCH_EXPIRY">BATCH_EXPIRY</option>
              <option value="FACILITY_DISRUPTION">FACILITY_DISRUPTION</option>
              <option value="NONE">NONE (Baseline)</option>
            </select>
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700">Target Facility</label>
            <select
              value={targetFacilityId}
              onChange={(e) => setTargetFacilityId(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs text-navy-900"
            >
              <option value="">Network-Wide (All Facilities)</option>
              {facilities.map((f) => (
                <option key={f.id} value={f.id}>
                  {f.code} — {f.name}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700">Target Medicine</label>
            <select
              value={targetMedicineId}
              onChange={(e) => setTargetMedicineId(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs text-navy-900"
            >
              <option value="">All Medicines</option>
              {medicines.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.sku_code} — {m.generic_name}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700">Horizon (Days)</label>
            <input
              type="number"
              min={7}
              max={90}
              value={horizonDays}
              onChange={(e) => setHorizonDays(Number(e.target.value))}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs text-navy-900"
            />
          </div>

          {scenario === "SUPPLIER_DELAY" && (
            <div>
              <label className="block text-xs font-semibold text-slate-700">Supplier Delay (Days)</label>
              <input
                type="number"
                min={1}
                max={30}
                value={delayDays}
                onChange={(e) => setDelayDays(Number(e.target.value))}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs text-navy-900"
              />
            </div>
          )}

          {scenario === "DEMAND_SURGE" && (
            <>
              <div>
                <label className="block text-xs font-semibold text-slate-700">Demand Multiplier</label>
                <input
                  type="number"
                  step="0.1"
                  min={1.0}
                  max={5.0}
                  value={demandMultiplier}
                  onChange={(e) => setDemandMultiplier(Number(e.target.value))}
                  className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs text-navy-900"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-700">Surge Start / End Day</label>
                <div className="mt-1 flex gap-2">
                  <input
                    type="number"
                    min={1}
                    max={30}
                    value={shockStartDay}
                    onChange={(e) => setShockStartDay(Number(e.target.value))}
                    className="w-1/2 rounded-lg border border-slate-300 px-2.5 py-2 text-xs"
                  />
                  <input
                    type="number"
                    min={1}
                    max={60}
                    value={shockEndDay}
                    onChange={(e) => setShockEndDay(Number(e.target.value))}
                    className="w-1/2 rounded-lg border border-slate-300 px-2.5 py-2 text-xs"
                  />
                </div>
              </div>
            </>
          )}

          {scenario === "SUDDEN_SHORTAGE" && (
            <div>
              <label className="block text-xs font-semibold text-slate-700">Stock Loss Fraction (0.05–0.95)</label>
              <input
                type="number"
                step="0.05"
                min={0.05}
                max={0.95}
                value={shortageLossPct}
                onChange={(e) => setShortageLossPct(Number(e.target.value))}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs text-navy-900"
              />
            </div>
          )}

          {scenario === "BATCH_EXPIRY" && (
            <div>
              <label className="block text-xs font-semibold text-slate-700">Accelerated Expiry (Days)</label>
              <input
                type="number"
                min={1}
                max={21}
                value={acceleratedExpiryDays}
                onChange={(e) => setAcceleratedExpiryDays(Number(e.target.value))}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs text-navy-900"
              />
            </div>
          )}

          {scenario === "FACILITY_DISRUPTION" && (
            <div>
              <label className="block text-xs font-semibold text-slate-700">Disruption Window (Days)</label>
              <input
                type="number"
                min={1}
                max={30}
                value={disruptionDays}
                onChange={(e) => setDisruptionDays(Number(e.target.value))}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs text-navy-900"
              />
            </div>
          )}

          <div className="flex items-end">
            <button
              type="submit"
              disabled={simulating}
              className="inline-flex w-full items-center justify-center gap-1.5 rounded-lg bg-teal-600 px-4 py-2 text-xs font-semibold text-white hover:bg-teal-700 disabled:opacity-50"
            >
              <Play className={`h-3.5 w-3.5 ${simulating ? "animate-spin" : ""}`} />
              {simulating ? "Simulating..." : "Run 3-Arm Simulation"}
            </button>
          </div>
        </form>
      </Card>

      {/* Simulation Output */}
      {simulating && !simResult ? (
        <LoadingState label="Running 3-arm Digital Twin simulation..." />
      ) : (
        simResult && (
          <Card className="space-y-5 p-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <div className="flex items-center gap-2">
                  <h2 className="text-base font-bold text-navy-900">
                    Simulation Results — {simResult.shock_config.scenario_type}
                  </h2>
                  <SimulatedBadge label={simResult.simulation_label} />
                </div>
                <p className="mt-0.5 text-xs text-slate-500">{simResult.disclaimer}</p>
              </div>
            </div>

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <KpiCard
                label="Stockout Days Prevented (AI)"
                value={simResult.impact_deltas.stockout_events_prevented_by_rescue}
                helper={`Procurement prevented: ${simResult.impact_deltas.stockout_events_prevented_by_procurement}`}
                accent="teal"
              />
              <KpiCard
                label="Wastage Avoided (AI)"
                value={`${simResult.impact_deltas.wastage_avoided_by_rescue_units} u`}
                accent="emerald"
              />
              <KpiCard
                label="Unmet Demand Reduced"
                value={`${simResult.impact_deltas.unmet_demand_reduced_by_rescue} u`}
                accent="navy"
              />
              <KpiCard
                label="Response Time (AI vs PO)"
                value={`${simResult.impact_deltas.rescue_response_hours ?? "—"}h`}
                helper={`Procurement avg: ${simResult.impact_deltas.procurement_response_hours ?? "—"}h`}
                accent="amber"
              />
            </div>

            <TwinTrajectorySvg arms={simResult.arms} />

            {/* 3-Arm Comparison Table */}
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-200 bg-slate-50 text-slate-600">
                  <tr>
                    <th className="px-4 py-2.5 font-semibold">Intervention Arm</th>
                    <th className="px-4 py-2.5 text-right font-semibold">Stockout Events</th>
                    <th className="px-4 py-2.5 text-right font-semibold">Affected Pairs</th>
                    <th className="px-4 py-2.5 text-right font-semibold">Unmet Demand</th>
                    <th className="px-4 py-2.5 text-right font-semibold">Est. Wastage</th>
                    <th className="px-4 py-2.5 text-right font-semibold">Response Time</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {[
                    simResult.arms.no_intervention,
                    simResult.arms.ai_redistribution,
                    simResult.arms.procurement_intervention,
                  ].map((arm) => (
                    <tr key={arm.arm_name}>
                      <td className="px-4 py-2.5 font-semibold text-navy-900">{arm.label}</td>
                      <td className="tabular-nums px-4 py-2.5 text-right font-bold">
                        {arm.stockout_events}
                      </td>
                      <td className="tabular-nums px-4 py-2.5 text-right">
                        {arm.affected_facility_medicines}
                      </td>
                      <td className="tabular-nums px-4 py-2.5 text-right">
                        {arm.unmet_demand_units} u
                      </td>
                      <td className="tabular-nums px-4 py-2.5 text-right">
                        {arm.estimated_wastage_units} u
                      </td>
                      <td className="tabular-nums px-4 py-2.5 text-right">
                        {arm.supply_response_time_hours !== null
                          ? `${arm.supply_response_time_hours}h`
                          : "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        )
      )}

      {/* Per-Shortage Counterfactuals */}
      <Card className="p-5">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-bold text-navy-900">Per-Shortage Counterfactual Matrix</h2>
            <p className="text-xs text-slate-500">
              Evaluated for every CRITICAL and HIGH stockout pair over {horizonDays} days.
            </p>
          </div>
          <SimulatedBadge />
        </div>

        {loading && !counterfactuals ? (
          <LoadingState label="Evaluating shortage counterfactuals..." />
        ) : !counterfactuals || counterfactuals.items.length === 0 ? (
          <EmptyState
            title="No major shortage counterfactuals"
            description="No CRITICAL or HIGH shortage scenarios require counterfactual modeling."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-200 bg-slate-50 text-slate-600">
                <tr>
                  <th className="px-4 py-2.5 font-semibold">Facility / Medicine</th>
                  <th className="px-4 py-2.5 font-semibold">Risk</th>
                  <th className="px-4 py-2.5 text-right font-semibold">No Action (Stockouts / Unmet)</th>
                  <th className="px-4 py-2.5 text-right font-semibold">AI Redistribution</th>
                  <th className="px-4 py-2.5 text-right font-semibold">Procurement</th>
                  <th className="px-4 py-2.5 text-right font-semibold">Rescue Delta</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {counterfactuals.items.map((c) => (
                  <tr key={`${c.facility_id}-${c.medicine_id}`}>
                    <td className="px-4 py-2.5">
                      <div className="font-semibold text-navy-900">
                        {c.medicine_name} ({c.sku_code})
                      </div>
                      <div className="text-[11px] text-slate-500">{c.facility_name}</div>
                    </td>
                    <td className="px-4 py-2.5">
                      <RiskBadge risk={c.stockout_risk} />
                    </td>
                    <td className="tabular-nums px-4 py-2.5 text-right text-rose-700">
                      {c.arms.no_intervention.stockout_events}d /{" "}
                      {c.arms.no_intervention.unmet_demand_units}u
                    </td>
                    <td className="tabular-nums px-4 py-2.5 text-right font-semibold text-teal-700">
                      {c.arms.ai_redistribution.stockout_events}d /{" "}
                      {c.arms.ai_redistribution.unmet_demand_units}u (
                      {c.arms.ai_redistribution.transferred_units}u sent)
                    </td>
                    <td className="tabular-nums px-4 py-2.5 text-right text-navy-900">
                      {c.arms.procurement_intervention.stockout_events}d /{" "}
                      {c.arms.procurement_intervention.unmet_demand_units}u
                    </td>
                    <td className="tabular-nums px-4 py-2.5 text-right font-bold text-emerald-700">
                      -{c.deltas.stockouts_prevented_by_rescue}d · {c.deltas.wastage_avoided_units}u saved
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
};
