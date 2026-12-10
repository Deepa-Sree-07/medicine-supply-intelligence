import React, { useCallback, useEffect, useState } from "react";
import { CheckCircle2, FilePlus2, RefreshCw, ShoppingCart, XCircle } from "lucide-react";
import { api } from "../api/client";
import {
  ActionModal,
  Card,
  EmptyState,
  ErrorBanner,
  KpiCard,
  LoadingState,
  RiskBadge,
  SectionHeader,
  SimulatedBadge,
  StatusBadge,
  SuccessToast,
  formatErrorMessage,
} from "../components/ui";
import type {
  ProcurementOrderOut,
  ProcurementRecommendation,
  ProcurementRecommendationsResponse,
} from "../types/api";

interface Props {
  operatorName: string;
}

export const ProcurementView: React.FC<Props> = ({ operatorName }) => {
  const [data, setData] = useState<ProcurementRecommendationsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<{ code?: string; message: string } | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  // Create PO modal
  const [createTarget, setCreateTarget] = useState<ProcurementRecommendation | null>(null);
  const [orderQty, setOrderQty] = useState(0);
  const [orderUrgency, setOrderUrgency] = useState<"IMMEDIATE" | "HIGH" | "ROUTINE">("HIGH");
  const [actorInput, setActorInput] = useState(operatorName);
  const [submitting, setSubmitting] = useState(false);
  const [modalError, setModalError] = useState<{ code?: string; message: string } | null>(null);

  // Approve/Reject PO modal
  const [poActionTarget, setPoActionTarget] = useState<{
    po: ProcurementOrderOut;
    action: "approve" | "reject";
  } | null>(null);
  const [poNotes, setPoNotes] = useState("");

  useEffect(() => {
    setActorInput(operatorName);
  }, [operatorName]);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getProcurementRecommendations();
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

  const openCreateModal = (rec: ProcurementRecommendation) => {
    setCreateTarget(rec);
    setOrderQty(rec.recommended_order_qty);
    setOrderUrgency(rec.urgency);
    setActorInput(operatorName);
    setModalError(null);
  };

  const submitCreatePo = async () => {
    if (!createTarget) return;
    setSubmitting(true);
    setModalError(null);
    try {
      const po = await api.createProcurementOrder({
        facility_id: createTarget.facility_id,
        medicine_id: createTarget.medicine_id,
        supplier_id: createTarget.supplier_id,
        quantity_ordered: Number(orderQty),
        urgency: orderUrgency,
        requested_by: actorInput.trim(),
        ai_rationale: createTarget.ai_rationale,
      });
      setToast(`Created PO ${po.po_number} (${po.quantity_ordered} units via ${po.supplier_name}).`);
      setCreateTarget(null);
      await load();
    } catch (err) {
      setModalError(formatErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  };

  const submitPoAction = async () => {
    if (!poActionTarget) return;
    setSubmitting(true);
    setModalError(null);
    try {
      const payload = {
        reviewer_name: actorInput.trim(),
        notes: poNotes.trim() || undefined,
      };
      const updated =
        poActionTarget.action === "approve"
          ? await api.approveProcurementOrder(poActionTarget.po.id, payload)
          : await api.rejectProcurementOrder(poActionTarget.po.id, payload);
      setToast(`Procurement order ${updated.po_number} marked ${updated.status}.`);
      setPoActionTarget(null);
      await load();
    } catch (err) {
      setModalError(formatErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  };

  if (loading && !data) return <LoadingState label="Computing net-deficit procurement recommendations..." />;

  const totalCost =
    data?.recommendations.reduce((acc, r) => acc + r.estimated_cost_usd, 0) ?? 0;

  return (
    <div className="space-y-6">
      <SectionHeader
        title="Procurement Intelligence"
        subtitle="Net-deficit supplier recommendations calculated after crediting open POs and planned lateral rescues, with full PO creation & approval controls."
        actions={
          <button
            type="button"
            onClick={() => void load()}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-navy-900 hover:bg-slate-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </button>
        }
      />

      <ErrorBanner error={error} onRetry={() => void load()} onDismiss={() => setError(null)} />
      <SuccessToast message={toast} onDismiss={() => setToast(null)} />

      {data && (
        <>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            <KpiCard
              label="Net-Deficit Recommendations"
              value={data.recommendation_count}
              accent="amber"
              icon={<ShoppingCart className="h-4 w-4 text-amber-500" />}
            />
            <KpiCard
              label="Estimated Order Spend"
              value={`$${totalCost.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`}
              accent="navy"
            />
            <KpiCard
              label="Purchase Orders Tracked"
              value={data.existing_orders.length}
              accent="teal"
            />
          </div>

          {/* AI Recommendations */}
          <Card className="p-5">
            <h2 className="mb-3 text-base font-bold text-navy-900">AI Net-Deficit Recommendations</h2>
            {data.recommendations.length === 0 ? (
              <EmptyState
                title="No net procurement deficits"
                description="Current inventory, open POs, and lateral rescue transfers cover reorder horizons."
              />
            ) : (
              <div className="space-y-3">
                {data.recommendations.map((rec) => (
                  <div
                    key={`${rec.facility_id}-${rec.medicine_id}`}
                    className="flex flex-col gap-3 rounded-xl border border-slate-200 p-4 lg:flex-row lg:items-center lg:justify-between"
                  >
                    <div className="space-y-1.5">
                      <div className="flex flex-wrap items-center gap-2">
                        <RiskBadge risk={rec.urgency} />
                        <span className="text-sm font-bold text-navy-900">
                          {rec.medicine_name} ({rec.sku_code})
                        </span>
                        <span className="text-xs font-medium text-slate-600">
                          @ {rec.facility_name}
                        </span>
                        <SimulatedBadge label="NET DEFICIT" />
                      </div>
                      <div className="grid grid-cols-2 gap-x-6 gap-y-1 text-xs text-slate-600 sm:grid-cols-4">
                        <div>
                          Recommended Qty:{" "}
                          <strong className="text-navy-900">
                            {rec.recommended_order_qty} {rec.unit}s
                          </strong>
                        </div>
                        <div>
                          Est. Cost: <strong>${rec.estimated_cost_usd.toFixed(2)}</strong>
                        </div>
                        <div>
                          Supplier: <strong>{rec.supplier_name}</strong> ({rec.supplier_lead_time_days}d)
                        </div>
                        <div>
                          Order By: <strong className="text-rose-700">{rec.order_by_date}</strong>
                        </div>
                      </div>
                      <p className="text-xs text-slate-600">{rec.ai_rationale}</p>
                    </div>
                    <button
                      type="button"
                      onClick={() => openCreateModal(rec)}
                      className="inline-flex shrink-0 items-center gap-1.5 rounded-lg bg-teal-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-teal-700"
                    >
                      <FilePlus2 className="h-3.5 w-3.5" />
                      Create PO
                    </button>
                  </div>
                ))}
              </div>
            )}
          </Card>

          {/* Existing POs */}
          <Card className="p-5">
            <h2 className="mb-3 text-base font-bold text-navy-900">Purchase Order Queue</h2>
            {data.existing_orders.length === 0 ? (
              <EmptyState
                title="No purchase orders recorded"
                description="Create a proposed purchase order from an AI recommendation above."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-slate-200 bg-slate-50 text-slate-600">
                    <tr>
                      <th className="px-4 py-2.5 font-semibold">PO Number</th>
                      <th className="px-4 py-2.5 font-semibold">Facility / Medicine</th>
                      <th className="px-4 py-2.5 font-semibold">Supplier</th>
                      <th className="px-4 py-2.5 text-right font-semibold">Qty</th>
                      <th className="px-4 py-2.5 font-semibold">Expected Arrival</th>
                      <th className="px-4 py-2.5 font-semibold">Urgency</th>
                      <th className="px-4 py-2.5 font-semibold">Status</th>
                      <th className="px-4 py-2.5 text-right font-semibold">Approval</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {data.existing_orders.map((po) => (
                      <tr key={po.id} className="hover:bg-slate-50">
                        <td className="px-4 py-2.5 font-mono font-bold text-navy-900">
                          {po.po_number}
                        </td>
                        <td className="px-4 py-2.5">
                          <div className="font-semibold text-navy-900">{po.medicine_name}</div>
                          <div className="text-[11px] text-slate-500">{po.facility_name}</div>
                        </td>
                        <td className="px-4 py-2.5 text-slate-700">{po.supplier_name}</td>
                        <td className="tabular-nums px-4 py-2.5 text-right font-semibold">
                          {po.quantity_ordered}
                        </td>
                        <td className="px-4 py-2.5 text-slate-600">{po.expected_arrival_date}</td>
                        <td className="px-4 py-2.5">
                          <RiskBadge risk={po.urgency} />
                        </td>
                        <td className="px-4 py-2.5">
                          <StatusBadge status={po.status} />
                        </td>
                        <td className="px-4 py-2.5 text-right">
                          {po.status === "PROPOSED" ? (
                            <div className="inline-flex gap-1.5">
                              <button
                                type="button"
                                onClick={() => {
                                  setPoActionTarget({ po, action: "approve" });
                                  setActorInput(operatorName);
                                  setPoNotes("");
                                  setModalError(null);
                                }}
                                className="inline-flex items-center gap-1 rounded-md bg-teal-600 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-teal-700"
                              >
                                <CheckCircle2 className="h-3 w-3" />
                                Approve
                              </button>
                              <button
                                type="button"
                                onClick={() => {
                                  setPoActionTarget({ po, action: "reject" });
                                  setActorInput(operatorName);
                                  setPoNotes("");
                                  setModalError(null);
                                }}
                                className="inline-flex items-center gap-1 rounded-md border border-rose-200 bg-rose-50 px-2.5 py-1 text-[11px] font-semibold text-rose-700 hover:bg-rose-100"
                              >
                                <XCircle className="h-3 w-3" />
                                Reject
                              </button>
                            </div>
                          ) : (
                            <span className="text-[11px] text-slate-500">
                              {po.reviewed_by ? `By ${po.reviewed_by}` : "—"}
                            </span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </>
      )}

      {/* Create PO Modal */}
      <ActionModal
        open={Boolean(createTarget)}
        title={`Create Purchase Order — ${createTarget?.medicine_name ?? ""}`}
        description={`Facility: ${createTarget?.facility_name ?? ""} · Supplier: ${createTarget?.supplier_name ?? ""}`}
        confirmLabel="Create PROPOSED PO"
        confirmTone="teal"
        actorLabel="Requested By"
        actorValue={actorInput}
        onActorChange={setActorInput}
        submitting={submitting}
        error={modalError}
        onClose={() => setCreateTarget(null)}
        onConfirm={() => void submitCreatePo()}
      >
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="block text-xs font-semibold text-slate-700">Order Quantity</label>
            <input
              type="number"
              min={1}
              max={100000}
              value={orderQty}
              onChange={(e) => setOrderQty(Number(e.target.value))}
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs text-navy-900"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-700">Urgency</label>
            <select
              value={orderUrgency}
              onChange={(e) => setOrderUrgency(e.target.value as "IMMEDIATE" | "HIGH" | "ROUTINE")}
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs text-navy-900"
            >
              <option value="IMMEDIATE">IMMEDIATE</option>
              <option value="HIGH">HIGH</option>
              <option value="ROUTINE">ROUTINE</option>
            </select>
          </div>
        </div>
      </ActionModal>

      {/* Approve/Reject PO Modal */}
      <ActionModal
        open={Boolean(poActionTarget)}
        title={`${poActionTarget?.action === "approve" ? "Approve" : "Reject"} PO ${poActionTarget?.po.po_number ?? ""}`}
        description={`${poActionTarget?.po.quantity_ordered ?? 0} units of ${poActionTarget?.po.medicine_name ?? ""} for ${poActionTarget?.po.facility_name ?? ""}`}
        confirmLabel={poActionTarget?.action === "approve" ? "Approve PO" : "Reject PO"}
        confirmTone={poActionTarget?.action === "approve" ? "teal" : "rose"}
        actorLabel="Reviewer Name"
        actorValue={actorInput}
        onActorChange={setActorInput}
        reasonLabel="Notes"
        reasonRequired={false}
        reasonValue={poNotes}
        onReasonChange={setPoNotes}
        submitting={submitting}
        error={modalError}
        onClose={() => setPoActionTarget(null)}
        onConfirm={() => void submitPoAction()}
      />
    </div>
  );
};
