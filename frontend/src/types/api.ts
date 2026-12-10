export interface ApiErrorPayload {
  error?: {
    code?: string;
    message?: string;
    details?: Record<string, unknown>;
  };
  detail?: string;
}

export interface HealthResponse {
  status: string;
  service: string;
  mode: string;
}

export interface DemoResetResponse {
  status: string;
  disclaimer: string;
  counts: Record<string, number>;
}

export interface FacilityOut {
  id: number;
  code: string;
  name: string;
  facility_type: string;
  region: string;
  latitude: number;
  longitude: number;
  has_cold_storage: boolean;
  default_safety_days: number;
  active_batches_count: number;
  total_available_units: number;
  critical_alerts_count: number;
}

export interface MedicineOut {
  id: number;
  sku_code: string;
  generic_name: string;
  category: string;
  dosage_form: string;
  unit: string;
  storage_requirement: string;
  default_criticality: string;
  unit_cost_usd: number;
}

export interface BatchOut {
  id: number;
  batch_number: string;
  facility_id: number;
  facility_code: string;
  facility_name: string;
  medicine_id: number;
  sku_code: string;
  medicine_name: string;
  unit: string;
  storage_requirement: string;
  supplier_id: number | null;
  supplier_name: string | null;
  origin_batch_id: number | null;
  quantity_on_hand: number;
  reserved_qty: number;
  available_qty: number;
  received_date: string;
  expiry_date: string;
  days_to_expiry: number;
  status: "ACTIVE" | "QUARANTINED" | "EXPIRED" | "DEPLETED" | string;
}

export interface BatchLineageNode {
  batch_id: number;
  batch_number: string;
  facility_id: number;
  facility_name: string;
  medicine_name: string;
  supplier_id: number | null;
  supplier_name: string | null;
  origin_batch_id: number | null;
  quantity_on_hand: number;
  reserved_qty: number;
  received_date: string;
  expiry_date: string;
  status: string;
  depth: number;
}

export interface BatchLineageResponse {
  requested_batch_id: number;
  root_batch_id: number;
  preserved_expiry_date: string;
  preserved_supplier_id: number | null;
  ancestors: BatchLineageNode[];
  current: BatchLineageNode;
  descendants: BatchLineageNode[];
}

export interface CriticalityConfigOut {
  id: number;
  facility_id: number;
  facility_code: string;
  facility_name: string;
  medicine_id: number;
  sku_code: string;
  medicine_name: string;
  criticality_tier: "LIFE_SAVING" | "ESSENTIAL" | "STANDARD";
  criticality_weight: number;
  min_safety_days: number;
  reorder_point_days: number;
  configured_by: string;
  updated_at: string;
}

export interface BacktestPoint {
  date: string;
  actual: number;
  baseline_pred: number;
  holt_pred: number;
  ridge_pred: number;
  selected_pred: number;
}

export interface ForecastPoint {
  day_index: number;
  date: string;
  predicted_demand: number;
  lower_80: number;
  upper_80: number;
  lower_95: number;
  upper_95: number;
  projected_available_stock: number;
}

export interface ForecastItem {
  facility_id: number;
  facility_code: string;
  facility_name: string;
  medicine_id: number;
  sku_code: string;
  medicine_name: string;
  unit: string;
  storage_requirement: string;
  criticality_tier: string;
  criticality_weight: number;
  min_safety_days: number;
  reorder_point_days: number;
  avg_daily_consumption: number;
  forecasted_daily_demand: number;
  forecasted_14d_demand: number;
  total_on_hand: number;
  total_reserved: number;
  total_available: number;
  days_of_stock_remaining: number;
  predicted_stockout_date: string | null;
  supplier_lead_time_days: number;
  earliest_po_arrival_date: string | null;
  open_po_qty: number;
  stockout_before_po_arrival: boolean;
  stockout_risk: "CRITICAL" | "HIGH" | "MODERATE" | "LOW";
  priority_score: number;
  selected_model: string;
  model_mae: number;
  model_rmse: number;
  baseline_mae: number;
  baseline_rmse: number;
  holt_mae: number;
  holt_rmse: number;
  ridge_mae: number;
  ridge_rmse: number;
  mae_vs_baseline_pct: number;
  residual_std: number;
  backtest_series: BacktestPoint[];
  forecast_series: ForecastPoint[];
}

export interface ForecastsResponse {
  reference_date: string;
  horizon_days: number;
  count: number;
  model_selection_summary: Record<string, number>;
  risk_summary: Record<string, number>;
  note: string;
  items: ForecastItem[];
}

export interface CandidateRecipient {
  facility_id: number;
  facility_code: string;
  facility_name: string;
  stockout_risk: string;
  days_of_stock_remaining: number;
  transit_hours: number;
  distance_km: number;
  max_absorbable_before_expiry: number;
}

export interface ExpiryBatchItem {
  batch_id: number;
  batch_number: string;
  facility_id: number;
  facility_code: string;
  facility_name: string;
  medicine_id: number;
  sku_code: string;
  medicine_name: string;
  unit: string;
  storage_requirement: string;
  quantity_on_hand: number;
  reserved_qty: number;
  available_qty: number;
  expiry_date: string;
  days_to_expiry: number;
  fefo_rank: number;
  batch_status: string;
  expiry_status: string;
  facility_forecasted_daily_demand: number;
  projected_consumed_before_expiry: number;
  projected_unused_at_expiry: number;
  estimated_wastage_value_usd: number;
  transfer_eligible: boolean;
  ineligible_reason: string | null;
  candidate_recipients: CandidateRecipient[];
}

export interface ExpiryBatchesResponse {
  reference_date: string;
  count: number;
  status_summary: Record<string, number>;
  total_active_projected_unused_units: number;
  total_active_projected_wastage_usd: number;
  items: ExpiryBatchItem[];
}

export interface TransferProposalOut {
  id: number;
  proposal_code: string;
  from_facility_id: number;
  from_facility_name: string;
  to_facility_id: number;
  to_facility_name: string;
  medicine_id: number;
  sku_code: string;
  medicine_name: string;
  unit: string;
  batch_id: number;
  batch_number: string;
  batch_expiry_date: string;
  proposed_qty: number;
  feasibility_score: number;
  priority_score: number;
  status: "PROPOSED" | "APPROVED" | "REJECTED" | "INVALIDATED" | "EXECUTED" | string;
  donor_dosr_before: number;
  donor_dosr_after: number;
  recipient_dosr_before: number;
  recipient_dosr_after: number;
  transit_hours: number;
  wastage_prevented_units: number;
  reviewed_by: string | null;
  reviewed_at: string | null;
  executed_by: string | null;
  executed_at: string | null;
  invalidated_by: string | null;
  invalidated_at: string | null;
  invalidation_reason: string | null;
  review_notes: string | null;
  explanation_json: Record<string, unknown>;
  created_at: string;
}

export interface TransferRejectionOut {
  id: number;
  run_id: string;
  medicine_id: number;
  medicine_name: string;
  candidate_donor_id: number;
  candidate_donor_name: string;
  target_recipient_id: number;
  target_recipient_name: string;
  batch_id: number | null;
  batch_number: string | null;
  rejection_code: string;
  explanation: string;
  metrics_json: Record<string, unknown>;
  created_at: string;
}

export interface GenerateProposalsResponse {
  run_id: string;
  solver_status: string;
  proposals_generated: number;
  rejections_logged: number;
  proposals: Record<string, unknown>[];
  rejections: Record<string, unknown>[];
}

export interface ExecuteTransferResponse {
  proposal: TransferProposalOut;
  created_recipient_batch: BatchOut;
  lineage_preserved: boolean;
}

export interface SweepStaleResponse {
  checked_count: number;
  invalidated_count: number;
  released_reserved_units: number;
  invalidated_proposal_codes: string[];
}

export interface CounterfactualComparison {
  facility_id: number;
  facility_name: string;
  medicine_id: number;
  sku_code: string;
  medicine_name: string;
  criticality_tier: string;
  stockout_risk: string;
  days_of_stock_remaining: number;
  is_simulated_estimate: boolean;
  disclaimer: string;
  arms: {
    no_intervention: {
      stockout_events: number;
      unmet_demand_units: number;
      estimated_wastage_units: number;
      supply_response_time_hours: number | null;
    };
    ai_redistribution: {
      stockout_events: number;
      unmet_demand_units: number;
      estimated_wastage_units: number;
      supply_response_time_hours: number | null;
      transferred_units: number;
    };
    procurement_intervention: {
      stockout_events: number;
      unmet_demand_units: number;
      estimated_wastage_units: number;
      supply_response_time_hours: number | null;
    };
  };
  deltas: {
    stockouts_prevented_by_rescue: number;
    wastage_avoided_units: number;
  };
}

export interface CounterfactualsResponse {
  simulation_label: string;
  is_simulated_estimate: boolean;
  disclaimer: string;
  horizon_days: number;
  count: number;
  items: CounterfactualComparison[];
}

export type TwinScenarioType =
  | "NONE"
  | "SUPPLIER_DELAY"
  | "DEMAND_SURGE"
  | "SUDDEN_SHORTAGE"
  | "BATCH_EXPIRY"
  | "FACILITY_DISRUPTION";

export interface TwinSimulationRequest {
  scenario_type: TwinScenarioType;
  horizon_days: number;
  target_facility_id: number | null;
  target_medicine_id: number | null;
  delay_days: number;
  demand_multiplier: number;
  shortage_loss_pct: number;
  accelerated_expiry_days: number;
  disruption_days: number;
  shock_start_day: number;
  shock_end_day: number;
}

export interface TwinArmOutcome {
  arm_name: string;
  label: string;
  is_simulated_estimate: boolean;
  stockout_events: number;
  affected_facility_medicines: number;
  unmet_demand_units: number;
  estimated_wastage_units: number;
  supply_response_time_hours: number | null;
  daily_trajectory: Array<{
    day: number;
    date: string;
    total_network_stock: number;
    stockout_events: number;
    unmet_demand_units: number;
    wastage_units: number;
  }>;
  facility_breakdown: Array<{
    facility_id: number;
    facility_name: string;
    stockout_events: number;
    unmet_demand_units: number;
    wastage_units: number;
  }>;
}

export interface TwinSimulationResponse {
  simulation_label: string;
  is_simulated_estimate: boolean;
  disclaimer: string;
  shock_config: TwinSimulationRequest;
  arms: {
    no_intervention: TwinArmOutcome;
    ai_redistribution: TwinArmOutcome;
    procurement_intervention: TwinArmOutcome;
  };
  impact_deltas: {
    is_simulated_estimate: boolean;
    stockout_events_prevented_by_rescue: number;
    stockout_events_prevented_by_procurement: number;
    wastage_avoided_by_rescue_units: number;
    unmet_demand_reduced_by_rescue: number;
    rescue_response_hours: number | null;
    procurement_response_hours: number | null;
  };
}

export interface ProcurementRecommendation {
  facility_id: number;
  facility_code: string;
  facility_name: string;
  medicine_id: number;
  sku_code: string;
  medicine_name: string;
  unit: string;
  criticality_tier: string;
  stockout_risk: string;
  supplier_id: number;
  supplier_name: string;
  supplier_lead_time_days: number;
  current_available_qty: number;
  open_po_qty: number;
  planned_inbound_transfer_qty: number;
  forecasted_daily_demand: number;
  target_horizon_days: number;
  net_deficit_qty: number;
  recommended_order_qty: number;
  estimated_cost_usd: number;
  order_by_date: string;
  expected_arrival_date: string;
  urgency: "IMMEDIATE" | "HIGH" | "ROUTINE";
  ai_rationale: string;
  impact_of_no_action: {
    is_simulated_estimate: boolean;
    estimated_14d_unmet_units_without_po_or_rescue: number;
    predicted_stockout_date: string | null;
  };
}

export interface ProcurementOrderOut {
  id: number;
  po_number: string;
  facility_id: number;
  facility_name: string;
  medicine_id: number;
  sku_code: string;
  medicine_name: string;
  supplier_id: number;
  supplier_name: string;
  quantity_ordered: number;
  order_date: string;
  expected_arrival_date: string;
  status: "PROPOSED" | "APPROVED" | "REJECTED" | "IN_TRANSIT" | "RECEIVED" | string;
  urgency: string;
  reviewed_by: string | null;
  reviewed_at: string | null;
  ai_rationale: string;
}

export interface ProcurementRecommendationsResponse {
  reference_date: string;
  recommendation_count: number;
  recommendations: ProcurementRecommendation[];
  existing_orders: ProcurementOrderOut[];
}

export interface XaiDecisionCard {
  facility_id: number;
  facility_name: string;
  medicine_id: number;
  sku_code: string;
  medicine_name: string;
  criticality_tier: string;
  stockout_risk: string;
  priority_score: number;
  what_happened: string;
  why_it_happened: string;
  affected_facility_and_medicine: {
    facility_id: number;
    facility_name: string;
    medicine_id: number;
    sku_code: string;
    medicine_name: string;
    criticality_tier: string;
  };
  influencing_data: {
    forecast_evaluation: {
      selected_model: string;
      model_mae: number;
      model_rmse: number;
      baseline_mae: number;
      baseline_rmse: number;
      mae_vs_baseline_pct: number;
    };
    rejected_donors_count: number;
    why_transfer_recommended: string;
    why_procurement_necessary: string;
  };
  recommended_action: string;
  expected_impact: {
    label: string;
    is_simulated_estimate: boolean;
    summary: string;
    counterfactual: CounterfactualComparison | null;
  };
  limitations_and_safety_restrictions: string[];
  why_donors_rejected: Array<{
    medicine_id: number;
    candidate_donor_id: number;
    candidate_donor_name: string;
    target_recipient_id: number;
    batch_id: number | null;
    rejection_code: string;
    explanation: string;
    metrics_json: Record<string, unknown>;
  }>;
  recommended_transfers: Array<Record<string, unknown>>;
  recommended_procurement: ProcurementRecommendation | null;
  is_simulated_estimate: boolean;
  disclaimer: string;
}

export interface XaiDecisionsResponse {
  reference_date: string;
  count: number;
  items: XaiDecisionCard[];
}

export interface AuditLogOut {
  id: number;
  timestamp: string;
  actor_name: string;
  actor_role: string;
  action_type: string;
  entity_type: string;
  entity_id: number;
  previous_state: Record<string, unknown> | null;
  new_state: Record<string, unknown> | null;
  summary: string;
}

export interface CommandCenterNode {
  id: number;
  code: string;
  name: string;
  facility_type: string;
  region: string;
  latitude: number;
  longitude: number;
  has_cold_storage: boolean;
  total_available_units: number;
  critical_count: number;
  high_count: number;
  wastage_risk_units: number;
}

export interface CommandCenterEdge {
  from_facility_id: number;
  to_facility_id: number;
  distance_km: number;
  transit_hours: number;
  cold_chain_capable_route: boolean;
}

export interface ActiveTransferArc {
  proposal_id: number;
  proposal_code: string;
  from_facility_id: number;
  to_facility_id: number;
  proposed_qty: number;
  status: string;
  wastage_prevented_units: number;
}

export interface CommandCenterResponse {
  reference_date: string;
  system_disclaimer: string;
  simulation_disclaimer: string;
  kpis: {
    facilities_connected: number;
    critical_stockout_alerts: number;
    high_stockout_alerts: number;
    expiring_at_risk_units: number;
    expiring_at_risk_value_usd: number;
    active_transfer_proposals: number;
    open_procurement_orders: number;
    simulated_stockout_events_prevented: number;
    simulated_wastage_avoided_units: number;
    is_simulated_estimate: boolean;
  };
  network_topology: {
    nodes: CommandCenterNode[];
    edges: CommandCenterEdge[];
    active_transfer_arcs: ActiveTransferArc[];
  };
  priority_alerts: ForecastItem[];
  expiry_rescue_highlights: ExpiryBatchItem[];
  counterfactual_highlights: CounterfactualComparison[];
}
