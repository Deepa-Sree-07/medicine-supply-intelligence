import React, { useCallback, useEffect, useState } from "react";
import { ArrowRight, ChevronDown, ChevronRight, Clock, RefreshCw, ShieldAlert } from "lucide-react";
import { api } from "../api/client";
import {
  Card,
  EmptyState,
  ErrorBanner,
  KpiCard,
  LoadingState,
  RiskBadge,
  SectionHeader,
  StatusBadge,
  formatErrorMessage,
} from "../components/ui";
import type { ExpiryBatchesResponse, FacilityOut, MedicineOut } from "../types/api";

export const ExpiryView: React.FC = () => {
  const [data, setData] = useState<ExpiryBatchesResponse | null>(null);
  const [facilities, setFacilities] = useState<FacilityOut[]>([]);
  const [medicines, setMedicines] = useState<MedicineOut[]>([]);

  const [facilityId, setFacilityId] = useState("");
  const [medicineId, setMedicineId] = useState("");
  const [expiryStatus, setExpiryStatus] = useState("");
  const [eligibleOnly, setEligibleOnly] = useState<"" | "true" | "false">("");
  const [expandedBatchId, setExpandedBatchId] = useState<number | null>(null);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<{ code?: string; message: string } | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [expRes, facs, meds] = await Promise.all([
        api.getExpiryBatches({
          facility_id: facilityId ? Number(facilityId) : undefined,
          medicine_id: medicineId ? Number(medicineId) : undefined,
          expiry_status: expiryStatus || undefined,
          transfer_eligible:
            eligibleOnly === "" ? "" : eligibleOnly === "true",
        }),
        api.getFacilities(),
        api.getMedicines(),
      ]);
      setData(expRes);
      setFacilities(facs);
      setMedicines(meds);
    } catch (err) {
      setError(formatErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [facilityId, medicineId, expiryStatus, eligibleOnly]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <div className="space-y-6">
      <SectionHeader
        title="Expiry Rescue"
        subtitle="Batch-level First-Expired-First-Out (FEFO) consumption allocation, projected unused wastage, and matched rescue recipient facilities."
        actions={
          <button
            type="button"
            onClick={() => void load()}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-navy-900 hover:bg-slate-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh FEFO Analysis
          </button>
        }
      />

      <ErrorBanner error={error} onRetry={() => void load()} onDismiss={() => setError(null)} />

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
          value={expiryStatus}
          onChange={(e) => setExpiryStatus(e.target.value)}
          className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs text-navy-900"
        >
          <option value="">All Expiry Statuses</option>
          <option value="CRITICAL_EXPIRY">CRITICAL_EXPIRY</option>
          <option value="WATCH">WATCH</option>
          <option value="HEALTHY">HEALTHY</option>
          <option value="EXPIRED">EXPIRED</option>
          <option value="QUARANTINED">QUARANTINED</option>
          <option value="DEPLETED">DEPLETED</option>
        </select>
        <select
          value={eligibleOnly}
          onChange={(e) => setEligibleOnly(e.target.value as "" | "true" | "false")}
          className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs text-navy-900"
        >
          <option value="">All Eligibility</option>
          <option value="true">Transfer Eligible Only</option>
          <option value="false">Ineligible Only</option>
        </select>
      </Card>

      {loading && !data ? (
        <LoadingState label="Computing batch-level FEFO consumption schedules..." />
      ) : !data || data.items.length === 0 ? (
        <EmptyState
          title="No batches match current expiry filters"
          description="Adjust the facility, medicine, or expiry status filters above."
        />
      ) : (
        <>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            <KpiCard
              label="Active Projected Unused"
              value={`${data.total_active_projected_unused_units.toLocaleString()} units`}
              helper="Surplus unconsumed before expiry across ACTIVE batches"
              accent="amber"
              icon={<Clock className="h-4 w-4 text-amber-500" />}
            />
            <KpiCard
              label="Projected Wastage Value"
              value={`$${data.total_active_projected_wastage_usd.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`}
              helper="Estimated financial exposure without redistribution"
              accent="red"
              icon={<ShieldAlert className="h-4 w-4 text-rose-500" />}
            />
            <KpiCard
              label="Batches Evaluated"
              value={data.count}
              helper={Object.entries(data.status_summary)
                .map(([k, v]) => `${k}: ${v}`)
                .join(" · ")}
              accent="teal"
            />
          </div>

          <Card className="overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-200 bg-slate-50 text-slate-600">
                  <tr>
                    <th className="px-4 py-3 font-semibold">Batch / Medicine</th>
                    <th className="px-4 py-3 font-semibold">Facility</th>
                    <th className="px-4 py-3 text-center font-semibold">FEFO</th>
                    <th className="px-4 py-3 text-right font-semibold">Days Left</th>
                    <th className="px-4 py-3 text-right font-semibold">Avail.</th>
                    <th className="px-4 py-3 text-right font-semibold">Consumed</th>
                    <th className="px-4 py-3 text-right font-semibold">Unused Risk</th>
                    <th className="px-4 py-3 font-semibold">Status</th>
                    <th className="px-4 py-3 font-semibold">Rescue Match</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {data.items.map((item) => {
                    const expanded = expandedBatchId === item.batch_id;
                    return (
                      <React.Fragment key={item.batch_id}>
                        <tr className="hover:bg-slate-50/80">
                          <td className="px-4 py-3">
                            <div className="font-mono font-semibold text-navy-900">
                              {item.batch_number}
                            </div>
                            <div className="text-[11px] text-slate-600">
                              {item.medicine_name} ({item.sku_code})
                            </div>
                          </td>
                          <td className="px-4 py-3 font-medium text-navy-900">{item.facility_code}</td>
                          <td className="tabular-nums px-4 py-3 text-center font-semibold">
                            {item.fefo_rank > 0 ? `#${item.fefo_rank}` : "—"}
                          </td>
                          <td className="tabular-nums px-4 py-3 text-right font-semibold">
                            {item.days_to_expiry}d
                          </td>
                          <td className="tabular-nums px-4 py-3 text-right">{item.available_qty}</td>
                          <td className="tabular-nums px-4 py-3 text-right text-emerald-700">
                            {item.projected_consumed_before_expiry}
                          </td>
                          <td className="tabular-nums px-4 py-3 text-right font-bold text-rose-700">
                            {item.projected_unused_at_expiry}
                          </td>
                          <td className="px-4 py-3">
                            <RiskBadge risk={item.expiry_status} />
                          </td>
                          <td className="px-4 py-3">
                            {item.candidate_recipients.length > 0 ? (
                              <button
                                type="button"
                                onClick={() =>
                                  setExpandedBatchId(expanded ? null : item.batch_id)
                                }
                                className="inline-flex items-center gap-1 rounded-md border border-teal-200 bg-teal-50 px-2.5 py-1 text-[11px] font-semibold text-teal-800 hover:bg-teal-100"
                              >
                                {expanded ? (
                                  <ChevronDown className="h-3 w-3" />
                                ) : (
                                  <ChevronRight className="h-3 w-3" />
                                )}
                                {item.candidate_recipients.length} recipient(s)
                              </button>
                            ) : item.transfer_eligible ? (
                              <span className="text-[11px] text-slate-500">No deficit match</span>
                            ) : (
                              <span className="text-[11px] text-rose-700" title={item.ineligible_reason ?? ""}>
                                Blocked
                              </span>
                            )}
                          </td>
                        </tr>
                        {expanded && (
                          <tr className="bg-teal-50/40">
                            <td colSpan={9} className="px-6 py-3">
                              <div className="text-xs font-semibold text-navy-900">
                                Eligible Rescue Recipients (Transit + Min Usable Margin Validated)
                              </div>
                              <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
                                {item.candidate_recipients.map((rec) => (
                                  <div
                                    key={rec.facility_id}
                                    className="rounded-lg border border-teal-200 bg-white p-2.5 text-xs"
                                  >
                                    <div className="flex items-center justify-between">
                                      <span className="inline-flex items-center gap-1 font-bold text-navy-900">
                                        {item.facility_code} <ArrowRight className="h-3 w-3 text-teal-600" />{" "}
                                        {rec.facility_code}
                                      </span>
                                      <StatusBadge status={rec.stockout_risk} />
                                    </div>
                                    <div className="mt-1 text-[11px] text-slate-600">
                                      {rec.facility_name} · {rec.transit_hours}h ({rec.distance_km}km)
                                    </div>
                                    <div className="mt-1 font-semibold text-teal-800">
                                      Max Absorbable: {rec.max_absorbable_before_expiry} {item.unit}s · DOSR{" "}
                                      {rec.days_of_stock_remaining}d
                                    </div>
                                  </div>
                                ))}
                              </div>
                            </td>
                          </tr>
                        )}
                      </React.Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </Card>
        </>
      )}
    </div>
  );
};
