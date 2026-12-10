import React, { useCallback, useEffect, useState } from "react";
import { BookOpenCheck, ChevronDown, ChevronRight, RefreshCw, ShieldCheck } from "lucide-react";
import { api } from "../api/client";
import {
  Card,
  EmptyState,
  ErrorBanner,
  LoadingState,
  RiskBadge,
  SectionHeader,
  SimulatedBadge,
  formatErrorMessage,
} from "../components/ui";
import type { AuditLogOut, XaiDecisionCard } from "../types/api";

export const XaiAuditView: React.FC = () => {
  const [tab, setTab] = useState<"decisions" | "audit">("decisions");
  const [cards, setCards] = useState<XaiDecisionCard[]>([]);
  const [logs, setLogs] = useState<AuditLogOut[]>([]);
  const [actionFilter, setActionFilter] = useState("");
  const [entityFilter, setEntityFilter] = useState("");
  const [expandedLogId, setExpandedLogId] = useState<number | null>(null);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<{ code?: string; message: string } | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [xaiRes, auditRes] = await Promise.all([
        api.getXaiDecisions(),
        api.getAuditLogs({
          action_type: actionFilter || undefined,
          entity_type: entityFilter || undefined,
          limit: 150,
        }),
      ]);
      setCards(xaiRes.items);
      setLogs(auditRes);
    } catch (err) {
      setError(formatErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [actionFilter, entityFilter]);

  useEffect(() => {
    void load();
  }, [load]);

  const uniqueActions = Array.from(new Set(logs.map((l) => l.action_type))).sort();
  const uniqueEntities = Array.from(new Set(logs.map((l) => l.entity_type))).sort();

  return (
    <div className="space-y-6">
      <SectionHeader
        title="Explainable AI & Audit Centre"
        subtitle="Structured causal decision cards with safety limitations and immutable SQLite audit trail across every transfer, batch, policy, and PO action."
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

      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-3">
        <div className="flex gap-2">
          <button
            type="button"
            onClick={() => setTab("decisions")}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-semibold ${
              tab === "decisions"
                ? "bg-navy-900 text-white"
                : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
            }`}
          >
            <BookOpenCheck className="h-3.5 w-3.5" />
            XAI Decision Cards ({cards.length})
          </button>
          <button
            type="button"
            onClick={() => setTab("audit")}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-semibold ${
              tab === "audit"
                ? "bg-navy-900 text-white"
                : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
            }`}
          >
            <ShieldCheck className="h-3.5 w-3.5" />
            Immutable Audit Log ({logs.length})
          </button>
        </div>

        {tab === "audit" && (
          <div className="flex flex-wrap gap-2">
            <select
              value={actionFilter}
              onChange={(e) => setActionFilter(e.target.value)}
              className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-navy-900"
            >
              <option value="">All Actions</option>
              {uniqueActions.map((a) => (
                <option key={a} value={a}>
                  {a}
                </option>
              ))}
            </select>
            <select
              value={entityFilter}
              onChange={(e) => setEntityFilter(e.target.value)}
              className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-navy-900"
            >
              <option value="">All Entities</option>
              {uniqueEntities.map((en) => (
                <option key={en} value={en}>
                  {en}
                </option>
              ))}
            </select>
          </div>
        )}
      </div>

      {loading && cards.length === 0 && logs.length === 0 ? (
        <LoadingState label="Assembling Explainable AI decision cards and audit history..." />
      ) : tab === "decisions" ? (
        cards.length === 0 ? (
          <EmptyState
            title="No XAI shortage cards"
            description="No CRITICAL or HIGH shortage scenarios currently require decision explanations."
          />
        ) : (
          <div className="space-y-5">
            {cards.map((card) => (
              <Card key={`${card.facility_id}-${card.medicine_id}`} className="p-5">
                <div className="flex flex-wrap items-start justify-between gap-2 border-b border-slate-100 pb-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <RiskBadge risk={card.stockout_risk} />
                      <span className="text-sm font-bold text-navy-900">
                        {card.what_happened}
                      </span>
                    </div>
                    <p className="mt-1 text-xs text-slate-500">
                      Tier: <strong>{card.criticality_tier}</strong> · Priority Score:{" "}
                      <strong>{card.priority_score}</strong> · Model:{" "}
                      <strong>{card.influencing_data.forecast_evaluation.selected_model}</strong> (MAE{" "}
                      {card.influencing_data.forecast_evaluation.model_mae}, RMSE{" "}
                      {card.influencing_data.forecast_evaluation.model_rmse})
                    </p>
                  </div>
                  <SimulatedBadge label={card.expected_impact.label} />
                </div>

                <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-2">
                  <div className="space-y-3 text-xs">
                    <div className="rounded-lg bg-slate-50 p-3">
                      <div className="font-bold text-navy-900 uppercase">Why It Happened</div>
                      <p className="mt-1 text-slate-700">{card.why_it_happened}</p>
                    </div>
                    <div className="rounded-lg bg-teal-50/70 p-3">
                      <div className="font-bold text-teal-900 uppercase">Recommended Action</div>
                      <p className="mt-1 font-medium text-teal-950">{card.recommended_action}</p>
                    </div>
                    <div className="rounded-lg border border-slate-200 p-3">
                      <div className="font-bold text-navy-900 uppercase">
                        Transfer & Procurement Reasoning
                      </div>
                      <p className="mt-1 text-slate-700">
                        {card.influencing_data.why_transfer_recommended}
                      </p>
                      <p className="mt-1.5 text-slate-600">
                        {card.influencing_data.why_procurement_necessary}
                      </p>
                    </div>
                  </div>

                  <div className="space-y-3 text-xs">
                    <div className="rounded-lg border border-teal-200 bg-teal-50/40 p-3">
                      <div className="flex items-center justify-between">
                        <span className="font-bold text-navy-900 uppercase">Expected Impact</span>
                        <SimulatedBadge label={card.expected_impact.label} />
                      </div>
                      <p className="mt-1 text-slate-700">{card.expected_impact.summary}</p>
                    </div>

                    {card.why_donors_rejected.length > 0 && (
                      <div className="rounded-lg border border-rose-200 bg-rose-50/50 p-3">
                        <div className="font-bold text-rose-900 uppercase">
                          Rejected Candidate Donors ({card.why_donors_rejected.length})
                        </div>
                        <ul className="mt-1.5 space-y-1 text-rose-900">
                          {card.why_donors_rejected.slice(0, 3).map((rej, idx) => (
                            <li key={idx}>
                              <span className="font-mono font-semibold">{rej.rejection_code}</span> (
                              {rej.candidate_donor_name}): {rej.explanation}
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}

                    <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                      <div className="font-bold text-slate-700 uppercase">
                        Limitations & Safety Restrictions
                      </div>
                      <ul className="mt-1 list-disc space-y-0.5 pl-4 text-slate-600">
                        {card.limitations_and_safety_restrictions.map((lim, i) => (
                          <li key={i}>{lim}</li>
                        ))}
                      </ul>
                    </div>
                  </div>
                </div>
              </Card>
            ))}
          </div>
        )
      ) : logs.length === 0 ? (
        <EmptyState
          title="No audit log entries match filters"
          description="Try clearing the action or entity filter."
        />
      ) : (
        <Card className="overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-200 bg-slate-50 text-slate-600">
                <tr>
                  <th className="px-4 py-3 font-semibold">Timestamp (UTC)</th>
                  <th className="px-4 py-3 font-semibold">Actor</th>
                  <th className="px-4 py-3 font-semibold">Action</th>
                  <th className="px-4 py-3 font-semibold">Entity</th>
                  <th className="px-4 py-3 font-semibold">Summary</th>
                  <th className="px-4 py-3 text-right font-semibold">State Diff</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {logs.map((log) => {
                  const open = expandedLogId === log.id;
                  return (
                    <React.Fragment key={log.id}>
                      <tr className="hover:bg-slate-50">
                        <td className="whitespace-nowrap px-4 py-2.5 font-mono text-[11px] text-slate-500">
                          {log.timestamp.replace("T", " ").slice(0, 19)}
                        </td>
                        <td className="px-4 py-2.5">
                          <div className="font-semibold text-navy-900">{log.actor_name}</div>
                          <div className="text-[10px] text-slate-500">{log.actor_role}</div>
                        </td>
                        <td className="px-4 py-2.5">
                          <span className="rounded bg-navy-900/5 px-2 py-0.5 font-mono text-[11px] font-semibold text-navy-900">
                            {log.action_type}
                          </span>
                        </td>
                        <td className="px-4 py-2.5 text-slate-600">
                          {log.entity_type} #{log.entity_id}
                        </td>
                        <td className="px-4 py-2.5 text-slate-700">{log.summary}</td>
                        <td className="px-4 py-2.5 text-right">
                          {(log.previous_state || log.new_state) && (
                            <button
                              type="button"
                              onClick={() => setExpandedLogId(open ? null : log.id)}
                              className="inline-flex items-center gap-1 rounded border border-slate-200 px-2 py-1 text-[11px] font-semibold text-navy-900 hover:bg-slate-100"
                            >
                              {open ? (
                                <ChevronDown className="h-3 w-3" />
                              ) : (
                                <ChevronRight className="h-3 w-3" />
                              )}
                              JSON
                            </button>
                          )}
                        </td>
                      </tr>
                      {open && (
                        <tr className="bg-slate-50">
                          <td colSpan={6} className="px-4 py-3">
                            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                              <div>
                                <div className="mb-1 text-[11px] font-bold text-slate-600">
                                  Previous State
                                </div>
                                <pre className="overflow-x-auto rounded-lg border border-slate-200 bg-white p-2.5 font-mono text-[11px] text-slate-700">
                                  {JSON.stringify(log.previous_state, null, 2)}
                                </pre>
                              </div>
                              <div>
                                <div className="mb-1 text-[11px] font-bold text-teal-800">
                                  New State
                                </div>
                                <pre className="overflow-x-auto rounded-lg border border-teal-200 bg-white p-2.5 font-mono text-[11px] text-teal-950">
                                  {JSON.stringify(log.new_state, null, 2)}
                                </pre>
                              </div>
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
      )}
    </div>
  );
};
