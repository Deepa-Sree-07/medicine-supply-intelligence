import React, { useCallback, useEffect, useState } from "react";
import {
  ArrowRight,
  Ban,
  CheckCircle2,
  Play,
  RefreshCw,
  ShieldAlert,
  Sparkles,
  Trash2,
  XCircle,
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
  ExecuteTransferResponse,
  FacilityOut,
  MedicineOut,
  TransferProposalOut,
  TransferRejectionOut,
} from "../types/api";

interface Props {
  operatorName: string;
}

type ModalMode = "approve" | "reject" | "invalidate" | "execute";

export const RedistributionView: React.FC<Props> = ({ operatorName }) => {
  const [subTab, setSubTab] = useState<"proposals" | "rejections">("proposals");
  const [proposals, setProposals] = useState<TransferProposalOut[]>([]);
  const [rejections, setRejections] = useState<TransferRejectionOut[]>([]);
  const [facilities, setFacilities] = useState<FacilityOut[]>([]);
  const [medicines, setMedicines] = useState<MedicineOut[]>([]);

  const [statusFilter, setStatusFilter] = useState("");
  const [medicineFilter, setMedicineFilter] = useState("");

  const [loading, setLoading] = useState(true);
  const [runningOpt, setRunningOpt] = useState(false);
  const [sweeping, setSweeping] = useState(false);
  const [error, setError] = useState<{ code?: string; message: string } | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [lastExecution, setLastExecution] = useState<ExecuteTransferResponse | null>(null);

  // Action modal state
  const [modalMode, setModalMode] = useState<ModalMode | null>(null);
  const [activeProposal, setActiveProposal] = useState<TransferProposalOut | null>(null);
  const [actorInput, setActorInput] = useState(operatorName);
  const [notesOrReason, setNotesOrReason] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [modalError, setModalError] = useState<{ code?: string; message: string } | null>(null);

  useEffect(() => {
    setActorInput(operatorName);
  }, [operatorName]);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [propsList, rejList, facs, meds] = await Promise.all([
        api.getProposals({
          status: statusFilter || undefined,
          medicine_id: medicineFilter ? Number(medicineFilter) : undefined,
        }),
        api.getRejections({
          medicine_id: medicineFilter ? Number(medicineFilter) : undefined,
        }),
        api.getFacilities(),
        api.getMedicines(),
      ]);
      setProposals(propsList);
      setRejections(rejList);
      setFacilities(facs);
      setMedicines(meds);
    } catch (err) {
      setError(formatErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [statusFilter, medicineFilter]);

  useEffect(() => {
    void load();
  }, [load]);

  const handleGenerate = async () => {
    setRunningOpt(true);
    setError(null);
    setToast(null);
    try {
      const res = await api.generateProposals();
      setToast(
        `MILP Run ${res.run_id} (${res.solver_status}): ${res.proposals_generated} proposal(s) generated, ${res.rejections_logged} candidate(s) rejected by safety gates.`,
      );
      await load();
    } catch (err) {
      setError(formatErrorMessage(err));
    } finally {
      setRunningOpt(false);
    }
  };

  const handleSweepStale = async () => {
    setSweeping(true);
    setError(null);
    setToast(null);
    try {
      const res = await api.sweepStaleProposals();
      setToast(
        `Safety sweep checked ${res.checked_count} active proposal(s): ${res.invalidated_count} invalidated, ${res.released_reserved_units} reserved units released.`,
      );
      await load();
    } catch (err) {
      setError(formatErrorMessage(err));
    } finally {
      setSweeping(false);
    }
  };

  const openActionModal = (mode: ModalMode, prop: TransferProposalOut) => {
    setModalMode(mode);
    setActiveProposal(prop);
    setActorInput(operatorName);
    setNotesOrReason("");
    setModalError(null);
  };

  const submitAction = async () => {
    if (!modalMode || !activeProposal) return;
    setSubmitting(true);
    setModalError(null);
    try {
      if (modalMode === "approve") {
        const updated = await api.approveProposal(activeProposal.id, {
          reviewer_name: actorInput.trim(),
          notes: notesOrReason.trim() || undefined,
        });
        setToast(
          `Approved ${updated.proposal_code}: ${updated.proposed_qty} ${updated.unit}s reserved on batch ${updated.batch_number}.`,
        );
      } else if (modalMode === "reject") {
        const updated = await api.rejectProposal(activeProposal.id, {
          reviewer_name: actorInput.trim(),
          notes: notesOrReason.trim() || undefined,
        });
        setToast(`Rejected ${updated.proposal_code}.`);
      } else if (modalMode === "invalidate") {
        const updated = await api.invalidateProposal(activeProposal.id, {
          actor_name: actorInput.trim(),
          reason: notesOrReason.trim(),
        });
        setToast(`Invalidated ${updated.proposal_code} and released any reserved donor stock.`);
      } else if (modalMode === "execute") {
        const execRes = await api.executeProposal(activeProposal.id, {
          executor_name: actorInput.trim(),
        });
        setLastExecution(execRes);
        setToast(
          `Executed ${execRes.proposal.proposal_code}! Created child batch ${execRes.created_recipient_batch.batch_number} (lineage preserved: ${execRes.lineage_preserved ? "YES" : "NO"}).`,
        );
      }
      setModalMode(null);
      await load();
    } catch (err) {
      setModalError(formatErrorMessage(err));
    } finally {
      setSubmitting(false);
    }
  };

  const facCodeMap = new Map(facilities.map((f) => [f.id, f.code]));

  const modalConfig: Record<
    ModalMode,
    {
      title: string;
      description: string;
      confirmLabel: string;
      tone: "teal" | "navy" | "rose" | "amber";
      actorLabel: string;
      reasonLabel?: string;
      reasonRequired?: boolean;
    }
  > = {
    approve: {
      title: `Approve Proposal ${activeProposal?.proposal_code ?? ""}`,
      description: `Atomically reserves ${activeProposal?.proposed_qty ?? 0} ${activeProposal?.unit ?? ""}s on donor batch ${activeProposal?.batch_number ?? ""}.`,
      confirmLabel: "Approve & Reserve Stock",
      tone: "teal",
      actorLabel: "Reviewer Name",
      reasonLabel: "Review Notes",
      reasonRequired: false,
    },
    reject: {
      title: `Reject Proposal ${activeProposal?.proposal_code ?? ""}`,
      description: "Marks the PROPOSED transfer as REJECTED without modifying batch inventory.",
      confirmLabel: "Confirm Rejection",
      tone: "rose",
      actorLabel: "Reviewer Name",
      reasonLabel: "Rejection Notes",
      reasonRequired: false,
    },
    invalidate: {
      title: `Safely Invalidate ${activeProposal?.proposal_code ?? ""}`,
      description: "Transitions PROPOSED or APPROVED proposal to INVALIDATED and releases any reserved donor stock atomically.",
      confirmLabel: "Invalidate & Release Stock",
      tone: "amber",
      actorLabel: "Actor Name",
      reasonLabel: "Invalidation Reason",
      reasonRequired: true,
    },
    execute: {
      title: `Execute Approved Transfer ${activeProposal?.proposal_code ?? ""}`,
      description: `Transfers ${activeProposal?.proposed_qty ?? 0} ${activeProposal?.unit ?? ""}s from ${activeProposal?.from_facility_name ?? ""} to ${activeProposal?.to_facility_name ?? ""}, preserving origin_batch_id & expiry date.`,
      confirmLabel: "Execute Transfer",
      tone: "navy",
      actorLabel: "Executor Name",
    },
  };

  return (
    <div className="space-y-6">
      <SectionHeader
        title="Smart Redistribution"
        subtitle="Safety-constrained SciPy MILP lateral transfer optimizer with atomic reservation, human-in-the-loop approval, invalidation, execution, and rejection audit logs."
        actions={
          <>
            <button
              type="button"
              onClick={() => void handleSweepStale()}
              disabled={sweeping}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-navy-900 hover:bg-slate-50 disabled:opacity-50"
            >
              <ShieldAlert className={`h-3.5 w-3.5 text-amber-600 ${sweeping ? "animate-spin" : ""}`} />
              {sweeping ? "Sweeping..." : "Sweep Stale"}
            </button>
            <button
              type="button"
              onClick={() => void handleGenerate()}
              disabled={runningOpt}
              className="inline-flex items-center gap-1.5 rounded-lg bg-teal-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-teal-700 disabled:opacity-50"
            >
              <Sparkles className={`h-3.5 w-3.5 ${runningOpt ? "animate-spin" : ""}`} />
              {runningOpt ? "Solving MILP..." : "Run MILP Optimizer"}
            </button>
          </>
        }
      />

      <ErrorBanner error={error} onRetry={() => void load()} onDismiss={() => setError(null)} />
      <SuccessToast message={toast} onDismiss={() => setToast(null)} />

      {lastExecution && (
        <Card className="border-emerald-200 bg-emerald-50/70 p-4 text-xs text-emerald-950">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <strong>Transfer Executed:</strong> {lastExecution.proposal.proposal_code} → Created recipient
              child batch{" "}
              <span className="font-mono font-bold">
                {lastExecution.created_recipient_batch.batch_number}
              </span>{" "}
              ({lastExecution.created_recipient_batch.quantity_on_hand}{" "}
              {lastExecution.created_recipient_batch.unit}s, expiry{" "}
              {lastExecution.created_recipient_batch.expiry_date}, origin_batch_id=#
              {lastExecution.created_recipient_batch.origin_batch_id}, lineage preserved:{" "}
              <strong>{lastExecution.lineage_preserved ? "TRUE" : "FALSE"}</strong>)
            </div>
            <button
              type="button"
              onClick={() => setLastExecution(null)}
              className="font-semibold text-emerald-800 underline"
            >
              Dismiss
            </button>
          </div>
        </Card>
      )}

      {/* Subtabs & filters */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-3">
        <div className="flex gap-2">
          <button
            type="button"
            onClick={() => setSubTab("proposals")}
            className={`rounded-lg px-3.5 py-2 text-xs font-semibold ${
              subTab === "proposals"
                ? "bg-navy-900 text-white"
                : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
            }`}
          >
            Transfer Proposals ({proposals.length})
          </button>
          <button
            type="button"
            onClick={() => setSubTab("rejections")}
            className={`rounded-lg px-3.5 py-2 text-xs font-semibold ${
              subTab === "rejections"
                ? "bg-navy-900 text-white"
                : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
            }`}
          >
            Safety Gate Rejections ({rejections.length})
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-2">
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
          {subTab === "proposals" && (
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-navy-900"
            >
              <option value="">All Statuses</option>
              <option value="PROPOSED">PROPOSED</option>
              <option value="APPROVED">APPROVED</option>
              <option value="EXECUTED">EXECUTED</option>
              <option value="REJECTED">REJECTED</option>
              <option value="INVALIDATED">INVALIDATED</option>
            </select>
          )}
          <button
            type="button"
            onClick={() => void load()}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          </button>
        </div>
      </div>

      {loading && proposals.length === 0 && rejections.length === 0 ? (
        <LoadingState label="Loading redistribution proposals and safety logs..." />
      ) : subTab === "proposals" ? (
        proposals.length === 0 ? (
          <EmptyState
            title="No transfer proposals found"
            description="Click 'Run MILP Optimizer' to generate safety-constrained redistribution proposals, or clear active status filters."
            action={
              <button
                type="button"
                onClick={() => void handleGenerate()}
                className="rounded-lg bg-teal-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-teal-700"
              >
                Run MILP Optimizer
              </button>
            }
          />
        ) : (
          <div className="space-y-4">
            {proposals.map((p) => {
              const whyTransfer =
                typeof p.explanation_json?.why_transfer === "string"
                  ? p.explanation_json.why_transfer
                  : null;
              return (
                <Card key={p.id} className="p-5">
                  <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
                    <div className="space-y-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-xs font-bold text-navy-900">
                          {p.proposal_code}
                        </span>
                        <StatusBadge status={p.status} />
                        <span className="rounded bg-slate-100 px-2 py-0.5 text-[11px] font-semibold text-slate-700">
                          Priority {p.priority_score.toFixed(1)}
                        </span>
                        <span className="rounded bg-teal-50 px-2 py-0.5 text-[11px] font-semibold text-teal-800">
                          Feasibility {p.feasibility_score.toFixed(2)}
                        </span>
                      </div>

                      <div className="flex flex-wrap items-center gap-2 text-sm font-bold text-navy-900">
                        <span>{p.medicine_name}</span>
                        <span className="font-mono text-xs font-normal text-slate-500">
                          ({p.sku_code})
                        </span>
                        <span className="text-slate-300">·</span>
                        <span className="inline-flex items-center gap-1.5 text-teal-800">
                          {facCodeMap.get(p.from_facility_id) ?? p.from_facility_name}
                          <ArrowRight className="h-3.5 w-3.5" />
                          {facCodeMap.get(p.to_facility_id) ?? p.to_facility_name}
                        </span>
                      </div>

                      <div className="grid grid-cols-2 gap-x-6 gap-y-1 text-xs text-slate-600 sm:grid-cols-4">
                        <div>
                          Quantity: <strong className="text-navy-900">{p.proposed_qty} {p.unit}s</strong>
                        </div>
                        <div>
                          Batch: <strong className="font-mono text-navy-900">{p.batch_number}</strong> (Exp{" "}
                          {p.batch_expiry_date})
                        </div>
                        <div>
                          Donor DOSR:{" "}
                          <strong className="text-navy-900">
                            {p.donor_dosr_before}d → {p.donor_dosr_after}d
                          </strong>
                        </div>
                        <div>
                          Recipient DOSR:{" "}
                          <strong className="text-teal-700">
                            {p.recipient_dosr_before}d → {p.recipient_dosr_after}d
                          </strong>
                        </div>
                        <div>
                          Transit: <strong>{p.transit_hours}h</strong>
                        </div>
                        <div>
                          Wastage Prevented: <strong className="text-emerald-700">{p.wastage_prevented_units} u</strong>
                        </div>
                        {p.reviewed_by && (
                          <div>
                            Reviewed by: <strong>{p.reviewed_by}</strong>
                          </div>
                        )}
                        {p.executed_by && (
                          <div>
                            Executed by: <strong>{p.executed_by}</strong>
                          </div>
                        )}
                      </div>

                      {whyTransfer && (
                        <p className="rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-700">
                          {whyTransfer}
                        </p>
                      )}
                      {p.invalidation_reason && (
                        <p className="rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-900">
                          <strong>Invalidation Reason:</strong> {p.invalidation_reason}
                        </p>
                      )}
                    </div>

                    {/* Lifecycle action controls */}
                    <div className="flex shrink-0 flex-wrap items-center gap-2">
                      {p.status === "PROPOSED" && (
                        <>
                          <button
                            type="button"
                            onClick={() => openActionModal("approve", p)}
                            className="inline-flex items-center gap-1 rounded-lg bg-teal-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-teal-700"
                          >
                            <CheckCircle2 className="h-3.5 w-3.5" />
                            Approve
                          </button>
                          <button
                            type="button"
                            onClick={() => openActionModal("reject", p)}
                            className="inline-flex items-center gap-1 rounded-lg border border-rose-200 bg-rose-50 px-3 py-1.5 text-xs font-semibold text-rose-700 hover:bg-rose-100"
                          >
                            <XCircle className="h-3.5 w-3.5" />
                            Reject
                          </button>
                          <button
                            type="button"
                            onClick={() => openActionModal("invalidate", p)}
                            className="inline-flex items-center gap-1 rounded-lg border border-amber-200 bg-amber-50 px-3 py-1.5 text-xs font-semibold text-amber-800 hover:bg-amber-100"
                          >
                            <Ban className="h-3.5 w-3.5" />
                            Invalidate
                          </button>
                        </>
                      )}
                      {p.status === "APPROVED" && (
                        <>
                          <button
                            type="button"
                            onClick={() => openActionModal("execute", p)}
                            className="inline-flex items-center gap-1 rounded-lg bg-navy-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-navy-800"
                          >
                            <Play className="h-3.5 w-3.5" />
                            Execute
                          </button>
                          <button
                            type="button"
                            onClick={() => openActionModal("invalidate", p)}
                            className="inline-flex items-center gap-1 rounded-lg border border-amber-200 bg-amber-50 px-3 py-1.5 text-xs font-semibold text-amber-800 hover:bg-amber-100"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                            Invalidate
                          </button>
                        </>
                      )}
                    </div>
                  </div>
                </Card>
              );
            })}
          </div>
        )
      ) : rejections.length === 0 ? (
        <EmptyState
          title="No persisted rejection records"
          description="Run the MILP optimizer to inspect candidate donor routes rejected by safety floors, cold-chain, or expiry gates."
        />
      ) : (
        <Card className="overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-200 bg-slate-50 text-slate-600">
                <tr>
                  <th className="px-4 py-3 font-semibold">Run / Code</th>
                  <th className="px-4 py-3 font-semibold">Medicine</th>
                  <th className="px-4 py-3 font-semibold">Candidate Route</th>
                  <th className="px-4 py-3 font-semibold">Batch</th>
                  <th className="px-4 py-3 font-semibold">Safety Gate Explanation</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {rejections.map((r) => (
                  <tr key={r.id} className="hover:bg-slate-50">
                    <td className="px-4 py-3">
                      <span className="rounded bg-rose-50 px-2 py-0.5 font-mono text-[11px] font-semibold text-rose-800">
                        {r.rejection_code}
                      </span>
                      <div className="mt-1 font-mono text-[10px] text-slate-400">{r.run_id}</div>
                    </td>
                    <td className="px-4 py-3 font-semibold text-navy-900">{r.medicine_name}</td>
                    <td className="px-4 py-3 text-slate-700">
                      {r.candidate_donor_name} → {r.target_recipient_name}
                    </td>
                    <td className="px-4 py-3 font-mono text-slate-600">{r.batch_number ?? "—"}</td>
                    <td className="px-4 py-3 text-slate-600">{r.explanation}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {modalMode && (
        <ActionModal
          open={Boolean(modalMode)}
          title={modalConfig[modalMode].title}
          description={modalConfig[modalMode].description}
          confirmLabel={modalConfig[modalMode].confirmLabel}
          confirmTone={modalConfig[modalMode].tone}
          actorLabel={modalConfig[modalMode].actorLabel}
          actorValue={actorInput}
          onActorChange={setActorInput}
          reasonLabel={modalConfig[modalMode].reasonLabel}
          reasonRequired={modalConfig[modalMode].reasonRequired}
          reasonValue={notesOrReason}
          onReasonChange={setNotesOrReason}
          submitting={submitting}
          error={modalError}
          onClose={() => setModalMode(null)}
          onConfirm={() => void submitAction()}
        />
      )}
    </div>
  );
};
