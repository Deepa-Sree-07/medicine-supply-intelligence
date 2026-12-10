import React from "react";
import { AlertCircle, CheckCircle2, Info, Loader2, RefreshCw, Sparkles, X } from "lucide-react";
import { ApiClientError } from "../api/client";

export function formatErrorMessage(err: unknown): { code?: string; message: string } {
  if (err instanceof ApiClientError) {
    return { code: err.code, message: err.message };
  }
  if (err instanceof Error) {
    return { message: err.message };
  }
  return { message: "An unexpected error occurred." };
}

export const Card: React.FC<{
  children: React.ReactNode;
  className?: string;
}> = ({ children, className = "" }) => (
  <div className={`rounded-xl border border-slate-200/90 bg-white shadow-xs ${className}`}>
    {children}
  </div>
);

export const SectionHeader: React.FC<{
  title: string;
  subtitle: string;
  actions?: React.ReactNode;
}> = ({ title, subtitle, actions }) => (
  <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
    <div>
      <h1 className="text-xl font-bold tracking-tight text-navy-900 sm:text-2xl">{title}</h1>
      <p className="mt-0.5 text-sm text-slate-600">{subtitle}</p>
    </div>
    {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
  </div>
);

export const KpiCard: React.FC<{
  label: string;
  value: string | number;
  helper?: string;
  accent?: "navy" | "teal" | "red" | "amber" | "emerald";
  badge?: React.ReactNode;
  icon?: React.ReactNode;
}> = ({ label, value, helper, accent = "navy", badge, icon }) => {
  const accentStyles: Record<string, string> = {
    navy: "border-l-navy-800",
    teal: "border-l-teal-600",
    red: "border-l-rose-600",
    amber: "border-l-amber-500",
    emerald: "border-l-emerald-600",
  };

  return (
    <Card className={`border-l-4 p-4 ${accentStyles[accent]}`}>
      <div className="flex items-start justify-between gap-2">
        <span className="text-xs font-semibold tracking-wide text-slate-500 uppercase">{label}</span>
        {icon && <span className="text-slate-400">{icon}</span>}
      </div>
      <div className="mt-2 flex items-baseline gap-2">
        <span className="tabular-nums text-2xl font-bold text-navy-900">{value}</span>
        {badge}
      </div>
      {helper && <p className="mt-1 text-xs text-slate-500">{helper}</p>}
    </Card>
  );
};

export const RiskBadge: React.FC<{ risk: string }> = ({ risk }) => {
  const map: Record<string, string> = {
    CRITICAL: "bg-rose-50 text-rose-700 border-rose-200",
    CRITICAL_EXPIRY: "bg-rose-50 text-rose-700 border-rose-200",
    IMMEDIATE: "bg-rose-50 text-rose-700 border-rose-200",
    HIGH: "bg-amber-50 text-amber-800 border-amber-200",
    WATCH: "bg-amber-50 text-amber-800 border-amber-200",
    MODERATE: "bg-sky-50 text-sky-800 border-sky-200",
    ROUTINE: "bg-slate-100 text-slate-700 border-slate-200",
    LOW: "bg-emerald-50 text-emerald-700 border-emerald-200",
    HEALTHY: "bg-emerald-50 text-emerald-700 border-emerald-200",
  };
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-semibold ${
        map[risk] ?? "bg-slate-100 text-slate-700 border-slate-200"
      }`}
    >
      {risk.replaceAll("_", " ")}
    </span>
  );
};

export const StatusBadge: React.FC<{ status: string }> = ({ status }) => {
  const map: Record<string, string> = {
    PROPOSED: "bg-sky-50 text-sky-800 border-sky-200",
    APPROVED: "bg-teal-50 text-teal-800 border-teal-200",
    EXECUTED: "bg-emerald-50 text-emerald-800 border-emerald-200",
    ACTIVE: "bg-emerald-50 text-emerald-800 border-emerald-200",
    IN_TRANSIT: "bg-indigo-50 text-indigo-800 border-indigo-200",
    REJECTED: "bg-slate-100 text-slate-600 border-slate-300",
    INVALIDATED: "bg-amber-50 text-amber-800 border-amber-200",
    QUARANTINED: "bg-amber-50 text-amber-800 border-amber-200",
    EXPIRED: "bg-rose-50 text-rose-700 border-rose-200",
    DEPLETED: "bg-slate-100 text-slate-500 border-slate-200",
  };
  return (
    <span
      className={`inline-flex items-center rounded-md border px-2 py-0.5 text-xs font-semibold ${
        map[status] ?? "bg-slate-100 text-slate-700 border-slate-200"
      }`}
    >
      {status}
    </span>
  );
};

export const SimulatedBadge: React.FC<{ label?: string }> = ({ label = "SIMULATED ESTIMATE" }) => (
  <span className="inline-flex items-center gap-1 rounded-md border border-teal-200 bg-teal-50 px-2 py-0.5 text-[11px] font-semibold tracking-wide text-teal-800 uppercase">
    <Sparkles className="h-3 w-3" />
    {label}
  </span>
);

export const LoadingState: React.FC<{ label?: string }> = ({ label = "Loading live supply intelligence..." }) => (
  <Card className="flex flex-col items-center justify-center gap-3 p-12 text-center">
    <Loader2 className="h-8 w-8 animate-spin text-teal-600" />
    <p className="text-sm font-medium text-slate-600">{label}</p>
  </Card>
);

export const ErrorBanner: React.FC<{
  error: { code?: string; message: string } | null;
  onRetry?: () => void;
  onDismiss?: () => void;
}> = ({ error, onRetry, onDismiss }) => {
  if (!error) return null;
  return (
    <div
      role="alert"
      className="flex flex-col gap-3 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-rose-900 sm:flex-row sm:items-center sm:justify-between"
    >
      <div className="flex items-start gap-2.5">
        <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-rose-600" />
        <div className="text-sm">
          {error.code && (
            <span className="mr-2 rounded bg-rose-100 px-1.5 py-0.5 font-mono text-xs font-semibold text-rose-800">
              {error.code}
            </span>
          )}
          <span className="font-medium">{error.message}</span>
        </div>
      </div>
      <div className="flex items-center gap-2 self-end sm:self-center">
        {onRetry && (
          <button
            type="button"
            onClick={onRetry}
            className="inline-flex items-center gap-1.5 rounded-lg border border-rose-300 bg-white px-3 py-1.5 text-xs font-semibold text-rose-700 hover:bg-rose-100"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Retry
          </button>
        )}
        {onDismiss && (
          <button
            type="button"
            onClick={onDismiss}
            aria-label="Dismiss error"
            className="rounded-lg p-1 text-rose-600 hover:bg-rose-100"
          >
            <X className="h-4 w-4" />
          </button>
        )}
      </div>
    </div>
  );
};

export const SuccessToast: React.FC<{ message: string | null; onDismiss: () => void }> = ({
  message,
  onDismiss,
}) => {
  if (!message) return null;
  return (
    <div className="flex items-center justify-between gap-3 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-900">
      <div className="flex items-center gap-2">
        <CheckCircle2 className="h-5 w-5 shrink-0 text-emerald-600" />
        <span className="font-medium">{message}</span>
      </div>
      <button
        type="button"
        onClick={onDismiss}
        aria-label="Dismiss notification"
        className="rounded-lg p-1 text-emerald-700 hover:bg-emerald-100"
      >
        <X className="h-4 w-4" />
      </button>
    </div>
  );
};

export const EmptyState: React.FC<{
  title: string;
  description: string;
  action?: React.ReactNode;
}> = ({ title, description, action }) => (
  <Card className="flex flex-col items-center justify-center gap-2 p-10 text-center">
    <Info className="h-8 w-8 text-slate-400" />
    <h3 className="text-sm font-semibold text-navy-900">{title}</h3>
    <p className="max-w-md text-xs text-slate-500">{description}</p>
    {action && <div className="mt-2">{action}</div>}
  </Card>
);

export const ActionModal: React.FC<{
  open: boolean;
  title: string;
  description: string;
  confirmLabel: string;
  confirmTone?: "teal" | "navy" | "rose" | "amber";
  actorLabel?: string;
  actorValue: string;
  onActorChange: (val: string) => void;
  reasonLabel?: string;
  reasonRequired?: boolean;
  reasonValue?: string;
  onReasonChange?: (val: string) => void;
  submitting: boolean;
  error?: { code?: string; message: string } | null;
  onClose: () => void;
  onConfirm: () => void;
  children?: React.ReactNode;
}> = ({
  open,
  title,
  description,
  confirmLabel,
  confirmTone = "teal",
  actorLabel = "Authorized Operator",
  actorValue,
  onActorChange,
  reasonLabel,
  reasonRequired = false,
  reasonValue = "",
  onReasonChange,
  submitting,
  error,
  onClose,
  onConfirm,
  children,
}) => {
  if (!open) return null;
  const toneClass: Record<string, string> = {
    teal: "bg-teal-600 hover:bg-teal-700 text-white",
    navy: "bg-navy-900 hover:bg-navy-800 text-white",
    rose: "bg-rose-600 hover:bg-rose-700 text-white",
    amber: "bg-amber-600 hover:bg-amber-700 text-white",
  };
  const invalid =
    actorValue.trim().length < 2 || (reasonRequired && reasonValue.trim().length < 3);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-navy-950/50 p-4 backdrop-blur-[1px]">
      <div className="w-full max-w-lg rounded-2xl border border-slate-200 bg-white shadow-xl">
        <div className="flex items-start justify-between border-b border-slate-100 px-5 py-4">
          <div>
            <h3 className="text-base font-bold text-navy-900">{title}</h3>
            <p className="mt-0.5 text-xs text-slate-600">{description}</p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-600"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="space-y-4 px-5 py-4">
          {children}
          <div>
            <label className="block text-xs font-semibold text-slate-700">{actorLabel}</label>
            <input
              type="text"
              value={actorValue}
              onChange={(e) => onActorChange(e.target.value)}
              placeholder="e.g., Dr. A. Nair"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-navy-900 focus:border-teal-600 focus:outline-none"
            />
          </div>

          {reasonLabel && onReasonChange && (
            <div>
              <label className="block text-xs font-semibold text-slate-700">
                {reasonLabel} {reasonRequired && <span className="text-rose-600">*</span>}
              </label>
              <textarea
                rows={2}
                value={reasonValue}
                onChange={(e) => onReasonChange(e.target.value)}
                placeholder={reasonRequired ? "Required justification (min 3 characters)" : "Optional review notes"}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-navy-900 focus:border-teal-600 focus:outline-none"
              />
            </div>
          )}

          {error && <ErrorBanner error={error} />}
        </div>

        <div className="flex items-center justify-end gap-2 border-t border-slate-100 px-5 py-3.5">
          <button
            type="button"
            onClick={onClose}
            disabled={submitting}
            className="rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={onConfirm}
            disabled={submitting || invalid}
            className={`inline-flex items-center gap-1.5 rounded-lg px-4 py-2 text-xs font-semibold disabled:cursor-not-allowed disabled:opacity-50 ${toneClass[confirmTone]}`}
          >
            {submitting && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
            {confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
};
