import type {
  ApiErrorPayload,
  AuditLogOut,
  BatchLineageResponse,
  BatchOut,
  CommandCenterResponse,
  CounterfactualsResponse,
  CriticalityConfigOut,
  DemoResetResponse,
  ExecuteTransferResponse,
  ExpiryBatchesResponse,
  FacilityOut,
  ForecastsResponse,
  GenerateProposalsResponse,
  HealthResponse,
  MedicineOut,
  ProcurementOrderOut,
  ProcurementRecommendationsResponse,
  SweepStaleResponse,
  TransferProposalOut,
  TransferRejectionOut,
  TwinSimulationRequest,
  TwinSimulationResponse,
  XaiDecisionsResponse,
} from "../types/api";

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, "") ?? "";

export class ApiClientError extends Error {
  status: number;
  code: string;
  details: Record<string, unknown>;

  constructor(status: number, code: string, message: string, details: Record<string, unknown> = {}) {
    super(message);
    this.name = "ApiClientError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

function buildQuery(params: Record<string, string | number | boolean | undefined | null>): string {
  const qs = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== "") {
      qs.set(key, String(value));
    }
  }
  const encoded = qs.toString();
  return encoded ? `?${encoded}` : "";
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const url = `${API_BASE}${path}`;
  let response: Response;
  try {
    response = await fetch(url, {
      ...init,
      headers: {
        "Content-Type": "application/json",
        ...(init?.headers ?? {}),
      },
    });
  } catch (err) {
    throw new ApiClientError(
      0,
      "NETWORK_UNREACHABLE",
      err instanceof Error
        ? `Unable to reach backend API (${err.message}). Verify FastAPI is running on port 8000.`
        : "Unable to reach backend API.",
    );
  }

  if (!response.ok) {
    let payload: ApiErrorPayload | null = null;
    try {
      payload = (await response.json()) as ApiErrorPayload;
    } catch {
      payload = null;
    }
    const code = payload?.error?.code ?? `HTTP_${response.status}`;
    const message =
      payload?.error?.message ?? payload?.detail ?? `Request failed with status ${response.status}.`;
    const details = payload?.error?.details ?? {};
    throw new ApiClientError(response.status, code, message, details);
  }

  return (await response.json()) as T;
}

export const api = {
  getHealth: () => request<HealthResponse>("/api/v1/health"),

  getCommandCenter: () => request<CommandCenterResponse>("/api/v1/command-center"),

  resetDemo: () =>
    request<DemoResetResponse>("/api/v1/command-center/demo/reset", {
      method: "POST",
    }),

  getFacilities: () => request<FacilityOut[]>("/api/v1/inventory/facilities"),

  getMedicines: () => request<MedicineOut[]>("/api/v1/inventory/medicines"),

  getBatches: (filters?: {
    facility_id?: number;
    medicine_id?: number;
    status?: string;
    only_available?: boolean;
  }) =>
    request<BatchOut[]>(
      `/api/v1/inventory/batches${buildQuery({
        facility_id: filters?.facility_id,
        medicine_id: filters?.medicine_id,
        status: filters?.status,
        only_available: filters?.only_available ? true : undefined,
      })}`,
    ),

  updateBatchStatus: (
    batchId: number,
    body: { status: "ACTIVE" | "QUARANTINED" | "EXPIRED" | "DEPLETED"; actor_name: string; reason: string },
  ) =>
    request<BatchOut>(`/api/v1/inventory/batches/${batchId}/status`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),

  getBatchLineage: (batchId: number) =>
    request<BatchLineageResponse>(`/api/v1/inventory/batches/${batchId}/lineage`),

  getCriticalityConfigs: (filters?: { facility_id?: number; medicine_id?: number }) =>
    request<CriticalityConfigOut[]>(
      `/api/v1/inventory/criticality-configs${buildQuery({
        facility_id: filters?.facility_id,
        medicine_id: filters?.medicine_id,
      })}`,
    ),

  updateCriticalityConfig: (
    facilityId: number,
    medicineId: number,
    body: {
      criticality_tier: "LIFE_SAVING" | "ESSENTIAL" | "STANDARD";
      min_safety_days: number;
      reorder_point_days: number;
      configured_by: string;
    },
  ) =>
    request<CriticalityConfigOut>(
      `/api/v1/inventory/criticality-configs/${facilityId}/${medicineId}`,
      {
        method: "PATCH",
        body: JSON.stringify(body),
      },
    ),

  getForecasts: (filters?: {
    facility_id?: number;
    medicine_id?: number;
    stockout_risk?: string;
    horizon_days?: number;
  }) =>
    request<ForecastsResponse>(
      `/api/v1/forecasts${buildQuery({
        facility_id: filters?.facility_id,
        medicine_id: filters?.medicine_id,
        stockout_risk: filters?.stockout_risk,
        horizon_days: filters?.horizon_days,
      })}`,
    ),

  getExpiryBatches: (filters?: {
    facility_id?: number;
    medicine_id?: number;
    expiry_status?: string;
    transfer_eligible?: boolean | "";
  }) =>
    request<ExpiryBatchesResponse>(
      `/api/v1/expiry/batches${buildQuery({
        facility_id: filters?.facility_id,
        medicine_id: filters?.medicine_id,
        expiry_status: filters?.expiry_status,
        transfer_eligible:
          filters?.transfer_eligible === "" || filters?.transfer_eligible === undefined
            ? undefined
            : filters.transfer_eligible,
      })}`,
    ),

  generateProposals: () =>
    request<GenerateProposalsResponse>("/api/v1/redistribution/proposals/generate", {
      method: "POST",
    }),

  sweepStaleProposals: () =>
    request<SweepStaleResponse>("/api/v1/redistribution/sweep-stale", {
      method: "POST",
    }),

  getProposals: (filters?: {
    status?: string;
    medicine_id?: number;
    from_facility_id?: number;
    to_facility_id?: number;
  }) =>
    request<TransferProposalOut[]>(
      `/api/v1/redistribution/proposals${buildQuery({
        status: filters?.status,
        medicine_id: filters?.medicine_id,
        from_facility_id: filters?.from_facility_id,
        to_facility_id: filters?.to_facility_id,
      })}`,
    ),

  getRejections: (filters?: { medicine_id?: number; rejection_code?: string; limit?: number }) =>
    request<TransferRejectionOut[]>(
      `/api/v1/redistribution/rejections${buildQuery({
        medicine_id: filters?.medicine_id,
        rejection_code: filters?.rejection_code,
        limit: filters?.limit ?? 100,
      })}`,
    ),

  approveProposal: (proposalId: number, body: { reviewer_name: string; notes?: string }) =>
    request<TransferProposalOut>(`/api/v1/redistribution/proposals/${proposalId}/approve`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  rejectProposal: (proposalId: number, body: { reviewer_name: string; notes?: string }) =>
    request<TransferProposalOut>(`/api/v1/redistribution/proposals/${proposalId}/reject`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  invalidateProposal: (proposalId: number, body: { actor_name: string; reason: string }) =>
    request<TransferProposalOut>(`/api/v1/redistribution/proposals/${proposalId}/invalidate`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  executeProposal: (proposalId: number, body: { executor_name: string }) =>
    request<ExecuteTransferResponse>(`/api/v1/redistribution/proposals/${proposalId}/execute`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  getCounterfactuals: (horizonDays = 30) =>
    request<CounterfactualsResponse>(`/api/v1/digital-twin/counterfactuals?horizon_days=${horizonDays}`),

  runTwinSimulation: (payload: TwinSimulationRequest) =>
    request<TwinSimulationResponse>("/api/v1/digital-twin/simulate", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getProcurementRecommendations: () =>
    request<ProcurementRecommendationsResponse>("/api/v1/procurement/recommendations"),

  createProcurementOrder: (payload: {
    facility_id: number;
    medicine_id: number;
    supplier_id: number;
    quantity_ordered: number;
    urgency: "IMMEDIATE" | "HIGH" | "ROUTINE";
    requested_by: string;
    ai_rationale: string;
  }) =>
    request<ProcurementOrderOut>("/api/v1/procurement/orders", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  approveProcurementOrder: (orderId: number, body: { reviewer_name: string; notes?: string }) =>
    request<ProcurementOrderOut>(`/api/v1/procurement/orders/${orderId}/approve`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  rejectProcurementOrder: (orderId: number, body: { reviewer_name: string; notes?: string }) =>
    request<ProcurementOrderOut>(`/api/v1/procurement/orders/${orderId}/reject`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  getXaiDecisions: () => request<XaiDecisionsResponse>("/api/v1/xai/decisions"),

  getAuditLogs: (filters?: { action_type?: string; entity_type?: string; limit?: number }) =>
    request<AuditLogOut[]>(
      `/api/v1/xai/audit-logs${buildQuery({
        action_type: filters?.action_type,
        entity_type: filters?.entity_type,
        limit: filters?.limit ?? 150,
      })}`,
    ),
};
