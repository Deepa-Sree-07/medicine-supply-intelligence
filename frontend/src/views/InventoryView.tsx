import React, { useCallback, useEffect, useState } from "react";
import {
  Building2,
  GitBranch,
  Layers,
  Package,
  RefreshCw,
  Settings2,
  ShieldCheck,
  Snowflake,
  X,
} from "lucide-react";
import { api } from "../api/client";
import {
  ActionModal,
  Card,
  EmptyState,
  ErrorBanner,
  LoadingState,
  SectionHeader,
  StatusBadge,
  SuccessToast,
  formatErrorMessage,
} from "../components/ui";
import type {
  BatchLineageResponse,
  BatchOut,
  CriticalityConfigOut,
  FacilityOut,
  MedicineOut,
} from "../types/api";

interface Props {
  operatorName: string;
}

type TabKey = "batches" | "facilities" | "medicines" | "criticality";

export const InventoryView: React.FC<Props> = ({ operatorName }) => {
  const [tab, setTab] = useState<TabKey>("batches");
  const [facilities, setFacilities] = useState<FacilityOut[]>([]);
  const [medicines, setMedicines] = useState<MedicineOut[]>([]);
  const [batches, setBatches] = useState<BatchOut[]>([]);
  const [configs, setConfigs] = useState<CriticalityConfigOut[]>([]);

  const [facilityFilter, setFacilityFilter] = useState<string>("");
  const [medicineFilter, setMedicineFilter] = useState<string>("");
  const [statusFilter, setStatusFilter] = useState<string>("");
  const [onlyAvailable, setOnlyAvailable] = useState(false);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<{ code?: string; message: string } | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  // Batch status modal state
  const [statusTarget, setStatusTarget] = useState<BatchOut | null>(null);
  const [newStatus, setNewStatus] = useState<"ACTIVE" | "QUARANTINED" | "EXPIRED" | "DEPLETED">("QUARANTINED");
  const [actorInput, setActorInput] = useState(operatorName);
  const [reasonInput, setReasonInput] = useState("");
  const [statusSubmitting, setStatusSubmitting] = useState(false);
  const [statusError, setStatusError] = useState<{ code?: string; message: string } | null>(null);

  // Batch lineage drawer/modal state
  const [lineage, setLineage] = useState<BatchLineageResponse | null>(null);
  const [lineageLoading, setLineageLoading] = useState(false);

  // Criticality edit modal state
  const [cfgTarget, setCfgTarget] = useState<CriticalityConfigOut | null>(null);
  const [cfgTier, setCfgTier] = useState<"LIFE_SAVING" | "ESSENTIAL" | "STANDARD">("ESSENTIAL");
  const [cfgSafetyDays, setCfgSafetyDays] = useState(7);
  const [cfgReorderDays, setCfgReorderDays] = useState(14);
  const [cfgSubmitting, setCfgSubmitting] = useState(false);
  const [cfgError, setCfgError] = useState<{ code?: string; message: string } | null>(null);

  useEffect(() => {
    setActorInput(operatorName);
  }, [operatorName]);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [facs, meds, batchRows, cfgRows] = await Promise.all([
        api.getFacilities(),
        api.getMedicines(),
        api.getBatches({
          facility_id: facilityFilter ? Number(facilityFilter) : undefined,
          medicine_id: medicineFilter ? Number(medicineFilter) : undefined,
          status: statusFilter || undefined,
          only_available: onlyAvailable,
        }),
        api.getCriticalityConfigs({
          facility_id: facilityFilter ? Number(facilityFilter) : undefined,
          medicine_id: medicineFilter ? Number(medicineFilter) : undefined,
        }),
      ]);
      setFacilities(facs);
      setMedicines(meds);
      setBatches(batchRows);
      setConfigs(cfgRows);
    } catch (err) {
      setError(formatErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [facilityFilter, medicineFilter, statusFilter, onlyAvailable]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const openStatusModal = (batch: BatchOut) => {
    setStatusTarget(batch);
    setNewStatus(batch.status === "ACTIVE" ? "QUARANTINED" : "ACTIVE");
    setActorInput(operatorName);
    setReasonInput("");
    setStatusError(null);
  };

  const submitBatchStatus = async () => {
    if (!statusTarget) return;
    setStatusSubmitting(true);
    setStatusError(null);
    try {
      const updated = await api.updateBatchStatus(statusTarget.id, {
        status: newStatus,
        actor_name: actorInput.trim(),
        reason: reasonInput.trim(),
      });
      setToast(
        `Batch ${updated.batch_number} updated to ${updated.status} (reserved=${updated.reserved_qty}).`,
      );
      setStatusTarget(null);
      await loadAll();
    } catch (err) {
      setStatusError(formatErrorMessage(err));
    } finally {
      setStatusSubmitting(false);
    }
  };

  const inspectLineage = async (batchId: number) => {
    setLineageLoading(true);
    setError(null);
    try {
      const res = await api.getBatchLineage(batchId);
      setLineage(res);
    } catch (err) {
      setError(formatErrorMessage(err));
    } finally {
      setLineageLoading(false);
    }
  };

  const openCfgModal = (cfg: CriticalityConfigOut) => {
    setCfgTarget(cfg);
    setCfgTier(cfg.criticality_tier);
    setCfgSafetyDays(cfg.min_safety_days);
    setCfgReorderDays(cfg.reorder_point_days);
    setActorInput(operatorName);
    setCfgError(null);
  };

  const submitCfgUpdate = async () => {
    if (!cfgTarget) return;
    setCfgSubmitting(true);
    setCfgError(null);
    try {
      const updated = await api.updateCriticalityConfig(cfgTarget.facility_id, cfgTarget.medicine_id, {
        criticality_tier: cfgTier,
        min_safety_days: Number(cfgSafetyDays),
        reorder_point_days: Number(cfgReorderDays),
        configured_by: actorInput.trim(),
      });
      setToast(
        `Policy updated for ${updated.medicine_name} at ${updated.facility_code}: ${updated.criticality_tier} (safety=${updated.min_safety_days}d).`,
      );
      setCfgTarget(null);
      await loadAll();
    } catch (err) {
      setCfgError(formatErrorMessage(err));
    } finally {
      setCfgSubmitting(false);
    }
  };

  return (
    <div className="space-y-6">
      <SectionHeader
        title="Inventory Intelligence"
        subtitle="Batch-level stock tracking, reservation locks, origin_batch_id lineage, QA status safeguards, and facility criticality policies."
        actions={
          <button
            type="button"
            onClick={() => void loadAll()}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-navy-900 hover:bg-slate-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh Inventory
          </button>
        }
      />

      <ErrorBanner error={error} onRetry={() => void loadAll()} onDismiss={() => setError(null)} />
      <SuccessToast message={toast} onDismiss={() => setToast(null)} />

      {/* Sub-navigation tabs */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-3">
        <div className="flex flex-wrap gap-2">
          {(
            [
              ["batches", `Batches (${batches.length})`, Package],
              ["facilities", `Facilities (${facilities.length})`, Building2],
              ["medicines", `Medicine Catalog (${medicines.length})`, Layers],
              ["criticality", `Criticality Policies (${configs.length})`, Settings2],
            ] as const
          ).map(([key, label, Icon]) => (
            <button
              key={key}
              type="button"
              onClick={() => setTab(key)}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-semibold transition ${
                tab === key
                  ? "bg-navy-900 text-white"
                  : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
              }`}
            >
              <Icon className="h-3.5 w-3.5" />
              {label}
            </button>
          ))}
        </div>

        {(tab === "batches" || tab === "criticality") && (
          <div className="flex flex-wrap items-center gap-2">
            <select
              value={facilityFilter}
              onChange={(e) => setFacilityFilter(e.target.value)}
              className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-navy-900"
            >
              <option value="">All Facilities</option>
              {facilities.map((f) => (
                <option key={f.id} value={f.id}>
                  {f.code} — {f.name}
                </option>
              ))}
            </select>
            <select
              value={medicineFilter}
              onChange={(e) => setMedicineFilter(e.target.value)}
              className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-navy-900"
            >
              <option value="">All Medicines</option>
              {medicines.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.sku_code} — {m.generic_name}
                </option>
              ))}
            </select>
            {tab === "batches" && (
              <>
                <select
                  value={statusFilter}
                  onChange={(e) => setStatusFilter(e.target.value)}
                  className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-navy-900"
                >
                  <option value="">All Statuses</option>
                  <option value="ACTIVE">ACTIVE</option>
                  <option value="QUARANTINED">QUARANTINED</option>
                  <option value="EXPIRED">EXPIRED</option>
                  <option value="DEPLETED">DEPLETED</option>
                </select>
                <label className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700">
                  <input
                    type="checkbox"
                    checked={onlyAvailable}
                    onChange={(e) => setOnlyAvailable(e.target.checked)}
                    className="accent-teal-600"
                  />
                  Available only
                </label>
              </>
            )}
          </div>
        )}
      </div>

      {loading && batches.length === 0 ? (
        <LoadingState label="Loading inventory records..." />
      ) : tab === "batches" ? (
        batches.length === 0 ? (
          <EmptyState
            title="No matching medicine batches"
            description="Adjust facility, medicine, or status filters to view batches."
          />
        ) : (
          <Card className="overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-200 bg-slate-50 text-slate-600">
                  <tr>
                    <th className="px-4 py-3 font-semibold">Batch / Lineage</th>
                    <th className="px-4 py-3 font-semibold">Facility</th>
                    <th className="px-4 py-3 font-semibold">Medicine</th>
                    <th className="px-4 py-3 text-right font-semibold">On Hand</th>
                    <th className="px-4 py-3 text-right font-semibold">Reserved</th>
                    <th className="px-4 py-3 text-right font-semibold">Available</th>
                    <th className="px-4 py-3 text-right font-semibold">Expiry</th>
                    <th className="px-4 py-3 font-semibold">Status</th>
                    <th className="px-4 py-3 text-right font-semibold">Controls</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {batches.map((b) => (
                    <tr key={b.id} className="hover:bg-slate-50/70">
                      <td className="px-4 py-3">
                        <div className="font-mono font-semibold text-navy-900">{b.batch_number}</div>
                        <div className="text-[11px] text-slate-500">
                          {b.supplier_name ?? "No supplier"}
                          {b.origin_batch_id ? ` · Child of #${b.origin_batch_id}` : ""}
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        <span className="font-semibold text-navy-900">{b.facility_code}</span>
                        <div className="text-[11px] text-slate-500">{b.facility_name}</div>
                      </td>
                      <td className="px-4 py-3">
                        <div className="font-medium text-navy-900">{b.medicine_name}</div>
                        <div className="flex items-center gap-1 text-[11px] text-slate-500">
                          <span>{b.sku_code}</span>
                          {b.storage_requirement === "COLD_CHAIN_2_8C" && (
                            <span className="inline-flex items-center gap-0.5 text-sky-700">
                              · <Snowflake className="h-3 w-3" /> 2–8°C
                            </span>
                          )}
                        </div>
                      </td>
                      <td className="tabular-nums px-4 py-3 text-right font-medium">{b.quantity_on_hand}</td>
                      <td className="tabular-nums px-4 py-3 text-right font-medium text-amber-700">
                        {b.reserved_qty}
                      </td>
                      <td className="tabular-nums px-4 py-3 text-right font-bold text-navy-900">
                        {b.available_qty} {b.unit}s
                      </td>
                      <td className="tabular-nums px-4 py-3 text-right">
                        <div>{b.expiry_date}</div>
                        <div
                          className={`text-[11px] font-semibold ${
                            b.days_to_expiry <= 0
                              ? "text-rose-700"
                              : b.days_to_expiry <= 30
                                ? "text-amber-700"
                                : "text-slate-500"
                          }`}
                        >
                          {b.days_to_expiry}d
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        <StatusBadge status={b.status} />
                      </td>
                      <td className="px-4 py-3 text-right">
                        <div className="inline-flex items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => void inspectLineage(b.id)}
                            className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-white px-2 py-1 text-[11px] font-semibold text-navy-900 hover:bg-slate-50"
                          >
                            <GitBranch className="h-3 w-3 text-teal-600" />
                            Lineage
                          </button>
                          <button
                            type="button"
                            onClick={() => openStatusModal(b)}
                            className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-white px-2 py-1 text-[11px] font-semibold text-navy-900 hover:bg-slate-50"
                          >
                            <ShieldCheck className="h-3 w-3 text-navy-800" />
                            Status
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        )
      ) : tab === "facilities" ? (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
          {facilities.map((fac) => (
            <Card key={fac.id} className="p-5">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <span className="rounded bg-navy-900 px-2 py-0.5 font-mono text-[11px] font-bold text-white">
                    {fac.code}
                  </span>
                  <h3 className="mt-2 text-base font-bold text-navy-900">{fac.name}</h3>
                  <p className="text-xs text-slate-500">
                    {fac.facility_type} · {fac.region}
                  </p>
                </div>
                {fac.has_cold_storage && (
                  <span className="inline-flex items-center gap-1 rounded-full border border-sky-200 bg-sky-50 px-2.5 py-0.5 text-[11px] font-semibold text-sky-800">
                    <Snowflake className="h-3 w-3" /> Cold Chain
                  </span>
                )}
              </div>
              <div className="mt-4 grid grid-cols-3 gap-2 border-t border-slate-100 pt-3 text-xs">
                <div>
                  <div className="text-slate-500">Active Batches</div>
                  <div className="tabular-nums font-bold text-navy-900">{fac.active_batches_count}</div>
                </div>
                <div>
                  <div className="text-slate-500">Avail. Units</div>
                  <div className="tabular-nums font-bold text-teal-700">
                    {fac.total_available_units.toLocaleString()}
                  </div>
                </div>
                <div>
                  <div className="text-slate-500">Crit/High Alerts</div>
                  <div className="tabular-nums font-bold text-rose-700">{fac.critical_alerts_count}</div>
                </div>
              </div>
            </Card>
          ))}
        </div>
      ) : tab === "medicines" ? (
        <Card className="overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-200 bg-slate-50 text-slate-600">
                <tr>
                  <th className="px-4 py-3 font-semibold">SKU</th>
                  <th className="px-4 py-3 font-semibold">Generic Name</th>
                  <th className="px-4 py-3 font-semibold">Category</th>
                  <th className="px-4 py-3 font-semibold">Dosage Form / Unit</th>
                  <th className="px-4 py-3 font-semibold">Storage</th>
                  <th className="px-4 py-3 font-semibold">Default Criticality</th>
                  <th className="px-4 py-3 text-right font-semibold">Unit Cost</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {medicines.map((m) => (
                  <tr key={m.id} className="hover:bg-slate-50/70">
                    <td className="px-4 py-3 font-mono font-semibold text-navy-900">{m.sku_code}</td>
                    <td className="px-4 py-3 font-semibold text-navy-900">{m.generic_name}</td>
                    <td className="px-4 py-3 text-slate-600">{m.category}</td>
                    <td className="px-4 py-3 text-slate-600">
                      {m.dosage_form} ({m.unit})
                    </td>
                    <td className="px-4 py-3">
                      {m.storage_requirement === "COLD_CHAIN_2_8C" ? (
                        <span className="inline-flex items-center gap-1 rounded bg-sky-50 px-2 py-0.5 font-semibold text-sky-800">
                          <Snowflake className="h-3 w-3" /> 2–8°C
                        </span>
                      ) : (
                        <span className="text-slate-600">{m.storage_requirement}</span>
                      )}
                    </td>
                    <td className="px-4 py-3">
                      <StatusBadge status={m.default_criticality} />
                    </td>
                    <td className="tabular-nums px-4 py-3 text-right font-semibold text-navy-900">
                      ${m.unit_cost_usd.toFixed(2)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      ) : (
        <Card className="overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-200 bg-slate-50 text-slate-600">
                <tr>
                  <th className="px-4 py-3 font-semibold">Facility</th>
                  <th className="px-4 py-3 font-semibold">Medicine</th>
                  <th className="px-4 py-3 font-semibold">Criticality Tier</th>
                  <th className="px-4 py-3 text-right font-semibold">Weight</th>
                  <th className="px-4 py-3 text-right font-semibold">Min Safety Days</th>
                  <th className="px-4 py-3 text-right font-semibold">Reorder Point Days</th>
                  <th className="px-4 py-3 font-semibold">Configured By</th>
                  <th className="px-4 py-3 text-right font-semibold">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {configs.map((c) => (
                  <tr key={c.id} className="hover:bg-slate-50/70">
                    <td className="px-4 py-3 font-semibold text-navy-900">{c.facility_code}</td>
                    <td className="px-4 py-3">
                      <span className="font-medium text-navy-900">{c.medicine_name}</span>
                      <span className="ml-1.5 font-mono text-[11px] text-slate-500">{c.sku_code}</span>
                    </td>
                    <td className="px-4 py-3">
                      <span className="rounded bg-teal-50 px-2 py-0.5 font-semibold text-teal-800">
                        {c.criticality_tier}
                      </span>
                    </td>
                    <td className="tabular-nums px-4 py-3 text-right">{c.criticality_weight}</td>
                    <td className="tabular-nums px-4 py-3 text-right font-semibold">{c.min_safety_days}d</td>
                    <td className="tabular-nums px-4 py-3 text-right font-semibold">{c.reorder_point_days}d</td>
                    <td className="px-4 py-3 text-slate-600">{c.configured_by}</td>
                    <td className="px-4 py-3 text-right">
                      <button
                        type="button"
                        onClick={() => openCfgModal(c)}
                        className="rounded-md border border-slate-200 bg-white px-2.5 py-1 text-[11px] font-semibold text-navy-900 hover:bg-slate-50"
                      >
                        Edit Policy
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {/* Batch Status Update Modal */}
      <ActionModal
        open={Boolean(statusTarget)}
        title={`Update Batch Status — ${statusTarget?.batch_number ?? ""}`}
        description="QA/Inventory status updates enforce backend safeguards (expired/quarantined batches cannot be reactivated; quarantining sweeps & releases approved transfer reservations)."
        confirmLabel="Update Batch Status"
        confirmTone="navy"
        actorLabel="QA / Authorized Actor"
        actorValue={actorInput}
        onActorChange={setActorInput}
        reasonLabel="Audit Reason"
        reasonRequired
        reasonValue={reasonInput}
        onReasonChange={setReasonInput}
        submitting={statusSubmitting}
        error={statusError}
        onClose={() => setStatusTarget(null)}
        onConfirm={() => void submitBatchStatus()}
      >
        <div>
          <label className="block text-xs font-semibold text-slate-700">Target Status</label>
          <select
            value={newStatus}
            onChange={(e) =>
              setNewStatus(e.target.value as "ACTIVE" | "QUARANTINED" | "EXPIRED" | "DEPLETED")
            }
            className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-navy-900"
          >
            <option value="ACTIVE">ACTIVE</option>
            <option value="QUARANTINED">QUARANTINED</option>
            <option value="EXPIRED">EXPIRED</option>
            <option value="DEPLETED">DEPLETED</option>
          </select>
        </div>
      </ActionModal>

      {/* Criticality Policy Edit Modal */}
      <ActionModal
        open={Boolean(cfgTarget)}
        title={`Edit Criticality Policy — ${cfgTarget?.medicine_name ?? ""}`}
        description={`Facility: ${cfgTarget?.facility_name ?? ""}`}
        confirmLabel="Save Policy"
        confirmTone="teal"
        actorLabel="Configured By"
        actorValue={actorInput}
        onActorChange={setActorInput}
        submitting={cfgSubmitting}
        error={cfgError}
        onClose={() => setCfgTarget(null)}
        onConfirm={() => void submitCfgUpdate()}
      >
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <div>
            <label className="block text-xs font-semibold text-slate-700">Tier</label>
            <select
              value={cfgTier}
              onChange={(e) =>
                setCfgTier(e.target.value as "LIFE_SAVING" | "ESSENTIAL" | "STANDARD")
              }
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-2.5 py-2 text-xs text-navy-900"
            >
              <option value="LIFE_SAVING">LIFE_SAVING</option>
              <option value="ESSENTIAL">ESSENTIAL</option>
              <option value="STANDARD">STANDARD</option>
            </select>
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-700">Min Safety Days</label>
            <input
              type="number"
              min={1}
              max={60}
              value={cfgSafetyDays}
              onChange={(e) => setCfgSafetyDays(Number(e.target.value))}
              className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-2 text-xs text-navy-900"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-700">Reorder Point Days</label>
            <input
              type="number"
              min={2}
              max={90}
              value={cfgReorderDays}
              onChange={(e) => setCfgReorderDays(Number(e.target.value))}
              className="mt-1 w-full rounded-lg border border-slate-300 px-2.5 py-2 text-xs text-navy-900"
            />
          </div>
        </div>
      </ActionModal>

      {/* Batch Lineage Modal */}
      {(lineage || lineageLoading) && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-navy-950/50 p-4 backdrop-blur-[1px]">
          <div className="max-h-[85vh] w-full max-w-2xl overflow-y-auto rounded-2xl border border-slate-200 bg-white p-5 shadow-xl">
            <div className="flex items-start justify-between border-b border-slate-100 pb-3">
              <div>
                <h3 className="text-base font-bold text-navy-900">
                  Batch Lineage Trace (`origin_batch_id`)
                </h3>
                {lineage && (
                  <p className="text-xs text-slate-500">
                    Root Batch #{lineage.root_batch_id} · Preserved Expiry:{" "}
                    <strong>{lineage.preserved_expiry_date}</strong> · Preserved Supplier ID:{" "}
                    <strong>{lineage.preserved_supplier_id ?? "N/A"}</strong>
                  </p>
                )}
              </div>
              <button
                type="button"
                onClick={() => setLineage(null)}
                className="rounded-lg p-1 text-slate-400 hover:bg-slate-100"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            {lineageLoading ? (
              <div className="py-8">
                <LoadingState label="Tracing batch ancestry and transferred children..." />
              </div>
            ) : (
              lineage && (
                <div className="mt-4 space-y-3">
                  {[
                    ...lineage.ancestors.map((n) => ({ ...n, role: "Ancestor" })),
                    { ...lineage.current, role: "Selected Batch" },
                    ...lineage.descendants.map((n) => ({ ...n, role: "Transferred Child" })),
                  ].map((node) => (
                    <div
                      key={`${node.role}-${node.batch_id}`}
                      className={`rounded-xl border p-3 text-xs ${
                        node.role === "Selected Batch"
                          ? "border-teal-400 bg-teal-50/70"
                          : "border-slate-200 bg-slate-50"
                      }`}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <span className="rounded bg-navy-900 px-1.5 py-0.5 text-[10px] font-bold text-white uppercase">
                            {node.role}
                          </span>
                          <span className="font-mono font-bold text-navy-900">{node.batch_number}</span>
                          <span className="text-slate-600">#{node.batch_id}</span>
                        </div>
                        <StatusBadge status={node.status} />
                      </div>
                      <div className="mt-2 grid grid-cols-2 gap-2 text-slate-600 sm:grid-cols-4">
                        <div>
                          Facility: <strong className="text-navy-900">{node.facility_name}</strong>
                        </div>
                        <div>
                          On Hand: <strong>{node.quantity_on_hand}</strong> (Res: {node.reserved_qty})
                        </div>
                        <div>
                          Expiry: <strong>{node.expiry_date}</strong>
                        </div>
                        <div>
                          Origin ID: <strong>{node.origin_batch_id ?? "Root"}</strong>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              )
            )}
          </div>
        </div>
      )}
    </div>
  );
};
