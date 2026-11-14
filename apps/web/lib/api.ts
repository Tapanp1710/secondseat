// Typed fetchers for the SecondSeat API (see docs/API_CONTRACT.md).
// All calls are same-origin (/api/*) and rely on the httpOnly session cookie.

export type Evidence = { table: string; id?: string | number; label: string; value?: string | number; query?: string };
export type Severity = 'high' | 'medium' | 'low';
export type Entity = { type: string; id: string | number; name: string };
export type Role = 'executive' | 'manager' | 'analyst' | 'viewer';

export type User = { id: string | number; email: string; display_name: string; role: Role };
export type DemoAccount = { email: string; role: Role; display_name: string };
export type OrgRef = { key: string; name: string };
export type OrgList = { default: string; orgs: OrgRef[] };
export type Meta = {
  /** `key` and `orgs` were added in v1.5; older APIs omit them (treated as the single default org). */
  org: { key?: string; name: string; tagline?: string; synthetic: boolean; banner: string };
  orgs?: OrgRef[];
  sim_start: string;
  sim_as_of: string;
  llm: { provider: string; model: string; configured: boolean; chain?: string[] };
  stt: { provider: string };
  tts: { provider: string };
};

export type Risk = { id: string | number; severity: Severity; title: string; detail: string; entity: Entity; evidence: Evidence[] };
export type ForecastAlert = {
  prediction_id: string | number; domain: string; entity: Entity; summary: string;
  target_start: string; target_end: string; predicted_value?: number | null; predicted_prob?: number | null;
};
export type Decision = {
  id: string | number; decided_at: string; title: string; department: string;
  owner: { id: string | number; name: string; title: string }; rationale: string; alternatives: unknown;
  expected_outcome: string | null; actual_outcome: string | null; outcome_status: string | null; meeting_id: string | number | null;
};
export type Overview = {
  as_of: string;
  kpis: {
    revenue_30d: number; revenue_prev_30d: number; orders_30d: number; aov_30d: number; gross_margin_pct_30d: number;
    return_rate_30d: number; late_delivery_rate_30d: number; stockout_skus: number; open_pos_delayed: number;
    [k: string]: number | undefined;
  };
  revenue_series: { date: string; revenue: number; orders: number }[];
  risks: Risk[]; supplier_risks: Risk[]; recent_decisions: Decision[]; forecast_alerts: ForecastAlert[];
  observations: { text: string; evidence: Evidence[] }[];
};

export type ProductPerf = { product_id: number | string; sku: string; name: string; category: string; units: number; revenue: number; margin_pct: number; return_rate: number };
export type PromoPerf = {
  promotion_id: number | string; code: string; name: string; starts_on: string; ends_on: string; discount_pct: number;
  revenue: number; units: number; uplift_pct: number; margin_pct: number; outcome_summary: string;
};
export type Sales = {
  series: { date: string; revenue: number; orders: number; units: number }[];
  by_category: { category: string; revenue: number; units: number; margin_pct: number }[];
  top_products: ProductPerf[]; bottom_products: ProductPerf[]; promotions: PromoPerf[];
  totals: { revenue: number; returns_adjusted_revenue: number; orders: number; aov: number; gross_margin_pct: number; growth_pct: number };
};
export type InventoryStatus = 'stockout' | 'at_risk' | 'healthy' | 'excess';
export type InventoryRow = {
  product_id: number | string; sku: string; name: string; category: string; on_hand: number; reserved: number; available: number;
  inbound: number; avg_daily_demand_28d: number; days_of_cover: number | null; reorder_point: number; status: InventoryStatus;
  next_receipt: { po_no: string; promised_on: string } | null;
};
export type Inventory = { items: InventoryRow[]; summary: { skus: number; stockout_skus: number; below_reorder: number; excess_skus: number; capital_tied_inr: number } };
export type PO = Record<string, string | number | null | undefined>;
export type InventoryDetail = {
  product: Record<string, unknown> & { name?: string; sku?: string };
  history: { date: string; on_hand: number; available: number; inbound: number }[];
  demand: { date: string; units: number }[]; open_pos: PO[]; evidence: Evidence[];
};
export type SupplierRow = {
  supplier_id: number | string; code: string; name: string; city: string; speciality: string; base_lead_days: number;
  pos_total: number; pos_open: number; pos_late_open: number; on_time_rate_90d: number; avg_delay_days_90d: number;
  avg_lead_days_90d: number; trend: 'improving' | 'stable' | 'deteriorating'; skus_supplied: number; revenue_dependency_pct: number;
};
export type RootCauseFactor = { type: string; title: string; detail: string; evidence: Evidence[] };
export type RootCause = {
  product: { id: number; sku: string; name: string; category: string; supplier: { id: number; name: string } };
  stockout_episodes_total: number;
  stockout_days_total: number;
  episodes: { start: string; end: string; days: number; primary_cause: string; causes: RootCauseFactor[];
              consequences: { title: string; detail: string; evidence: Evidence[] }[]; memory: MemoryItem[] }[];
  method: string;
};

export type Epistemic = 'stated' | 'observed' | 'inferred' | 'unverified';
export type MemoryItem = {
  id: number | string; kind: string; occurred_at: string; department: string | null; title: string; description: string;
  entities: unknown; evidence: unknown; outcome: string | null; source_table: string; source_id: string | number;
  category?: string | null; epistemic_status?: Epistemic | null; confidence?: number | null; author?: string | null;
  valid_from?: string | null; valid_until?: string | null; supersedes?: string | null; superseded?: boolean; retracted?: boolean;
  min_role?: Role; source?: string; source_ref?: string | null;
};
export type MemoryDetail = {
  item: MemoryItem; linked: MemoryItem[]; history?: MemoryItem[]; current_id?: string;
  possible_conflicts?: { id: string; title: string; kind: string; epistemic_status?: string | null }[];
};
export type NoteInput = {
  category: string; epistemic_status: Epistemic; confidence: number; title: string; body: string; department?: string;
  entities?: { type: string; id: string | number; name?: string }[]; evidence?: { table: string; id: string | number; label?: string }[];
  valid_from?: string; valid_until?: string; min_role?: Role; conversation_id?: string;
};
export type AlertItem = {
  id: string; dedup_key: string; domain: string; severity: Severity; title: string; description: string; entity: Entity;
  evidence: Evidence[]; impact: string | null; recommended_response: string | null; confidence: string | null;
  basis: 'observed' | 'forecast'; status: 'open' | 'acknowledged' | 'resolved'; first_detected_at: string; last_detected_at: string;
  data_as_of: string; occurrences: number; cooldown_until: string | null; stale: boolean; needs_escalation: boolean;
  history?: { at: string; actor: string; action: string; note: string | null }[];
};
export type AlertList = { as_of: string; items: AlertItem[]; counts: Record<string, number> };
export type SupplierDetail = {
  supplier: Record<string, unknown> & { name?: string };
  monthly: { month: string; on_time_rate: number; avg_delay_days: number; pos: number }[];
  purchase_orders: PO[]; memory: MemoryItem[]; evidence: Evidence[];
};
export type Fulfilment = {
  series: { date: string; shipped: number; delivered: number; late: number; failed: number }[];
  awaiting_shipment: number; late_rate: number; delivery_success_rate: number; avg_fulfilment_days: number;
  by_carrier: { carrier: string; shipments: number; late_rate: number; failed_rate: number }[];
  returns: { reason: string; count: number; refund_inr: number }[]; refunds_total_inr: number;
};

export type Commitment = {
  id: number | string; made_at: string; owner: { id: number | string; name: string; title: string }; department: string;
  description: string; due_on: string | null; status: 'open' | 'done' | 'missed'; overdue_days: number;
  decision_id: number | string | null; meeting_id: number | string | null;
};

export type PredictionDomain = {
  domain: string; label: string; metric_names: string[]; predictions: number; evaluated: number; awaiting_outcome: number;
  evaluation_period: { from: string; to: string } | null; model: Record<string, number>; baselines: Record<string, Record<string, number>>;
  calibration?: { bin_low: number; bin_high: number; mean_predicted: number; observed_rate: number; n: number }[];
  error_trend: { week: string; model: number; best_baseline: number }[];
  calibration_error?: number | null;
  best_baseline?: string | null;
  by_model_version?: { model_version: string; evaluated: number; metric: string; model: number | null; best_baseline: string | null;
    baseline: number | null; from: string; to: string }[];
  sample_note?: string;
  assessment?: { verdict: 'model_better' | 'baseline_better' | 'no_material_difference' | 'insufficient_data'; metric: string;
                 best_baseline?: string; skill_vs_best_baseline: number | null; small_sample?: boolean };
  drift?: { earlier: DriftHalf; later: DriftHalf; status: 'degrading' | 'improving' | 'stable' | 'insufficient_data' } | null;
};
export type DriftHalf = { from: string; to: string; n: number; model: number | null; baseline: number | null; skill: number | null };
export type TournamentRow = {
  forecaster: string; domain: string; metric: string; forecasts: number; evaluated_head_to_head: number;
  human: number | null; model: number | null; awaiting_outcome: number;
};
export type PredictionSummary = {
  domains: PredictionDomain[];
  tournament?: TournamentRow[];
  ledger: { predictions: number; evaluations: number; chain_verified: boolean; verified_at: string | null; problems: number };
  disclaimer: string;
};
export type PredictionRow = {
  id: number | string; seq: number; domain: string; entity: Entity; origin: string; issued_as_of: string; data_cutoff: string;
  target_start: string; target_end: string; model_version: string; predicted_value: number | null; predicted_prob: number | null;
  interval_low: number | null; interval_high: number | null; interval_level: number | null; baselines: unknown;
  evaluation_status: string; actual_value: number | null; actual_outcome: unknown; metrics: unknown; hash: string; prev_hash: string | null; recorded_at: string;
};
export type PredictionDetail = { prediction: PredictionRow; evidence: Evidence[]; supersedes: PredictionRow | null; superseded_by: PredictionRow[] };
export type VerifyResult = { verified: boolean; problems: { ledger: string; seq: number; problem: string }[]; predictions: number; evaluations: number };

export type Verdict = 'proceed' | 'proceed_with_conditions' | 'advise_against' | 'insufficient_information';
export type Review = {
  id: number | string; proposal: string;
  parsed: { intent: string; category?: string; category_label?: string; product?: { id: number | string; sku: string; name: string }; supplier?: { id: number | string; name: string }; quantity?: number; horizon_days?: number };
  verdict: Verdict; recommendation: string; risks: { severity: Severity; title: string; detail: string }[]; alternatives: string[];
  facts: { label: string; value: string | number; evidence: Evidence; basis?: 'record' | 'calculation' | 'simulation' | 'user_claim' }[];
  memory: MemoryItem[]; uncertainty: string[]; missing_information: string[];
  created_at: string;
  final_decision?: string | null; final_note?: string | null; outcome?: string | null;
  final_decided_by?: string | null; final_decided_at?: string | null;
  expected_outcome?: string | null; follow_up_on?: string | null;
  precedents?: Precedent[];
  assumptions?: string[];
  challenges?: Challenge[];
  options?: DecisionOption[];
  sensitivity?: { horizon_days: number; robust: boolean; note: string; cases: { case: string; p_shortfall_pct: number; extra_unmet_units: number }[] } | null;
  notes?: { id: number; at: string; author: string; kind: 'outcome' | 'lesson' | 'follow_up' | 'note'; body: string; follow_up_on: string | null }[];
};
export type Challenge = {
  claim: string; verdict: 'supported' | 'partly_supported' | 'not_supported' | 'contradicted' | 'unverifiable';
  detail: string; evidence: Evidence[];
};
export type DecisionOption = { label: string; recommended: boolean } & Record<string, string | number | boolean | null>;
export type Precedent = {
  type: 'decision' | 'review'; id: string | number; date: string; title: string; owner?: string; rationale?: string;
  expected_outcome?: string | null; actual_outcome?: string | null; outcome_status: string; verdict?: string; final_decision?: string | null;
  memory_id?: string; source_ref?: string;
};

export type ScenarioKind = 'order_quantity' | 'promotion' | 'supplier_change' | 'reorder_point' | 'delivery_commitment' | 'demand_supply_shock'
  | 'price_change' | 'order_cancellation' | 'supplier_outage';
export type ScenarioRun = {
  id: number | string; kind: ScenarioKind; hypothetical: true; inputs: Record<string, unknown>; created_at?: string;
  results: {
    summary: string; metrics: { label: string; baseline: number | string; scenario: number | string; unit: string }[];
    series?: { day: number | string; baseline: number; scenario: number }[]; risks: string[]; assumptions: string[];
    reproducibility?: { engine_version: string; data_as_of: string; fingerprint: string };
  };
};
export type ScenarioComparison = {
  kind: ScenarioKind; hypothetical: true; note: string; selection_rule: string; recommended_index: number | null;
  variants: { label: string; run_id: string; inputs: Record<string, unknown>; results: ScenarioRun['results'] }[];
  table: { label: string; unit: string; baseline: number | string; values: (number | string | null)[] }[];
};

export type ToolCall = { tool: string; args: unknown; summary: string; duration_ms: number };
export type ConversationSummary = { id: string; channel: 'text' | 'voice'; created_at: string; last_at: string | null; messages: number; title: string };
export type ChatReply = { conversation_id: string | number; reply: string; tool_calls: ToolCall[]; evidence: Evidence[]; provider: string };

// ───────── Business intelligence (v1.5) ─────────
// Figures whose source table has no rows for an organisation are `null` (listed in `missing_sources`), never 0.
export type BizFin = {
  start: string; end: string; gross_revenue: number; discounts: number; net_sales: number; refunds: number;
  refund_source: 'payments' | 'returns'; net_revenue: number; shipping_fees_collected: number; cogs: number; gross_profit: number;
  gross_margin_pct: number | null; marketing_spend: number | null; courier_cost: number | null; gateway_fees: number | null;
  contribution_margin: number | null; contribution_margin_pct: number | null; operating_expenses: number | null;
  operating_profit: number | null; orders: number; cancelled_orders: number; aov: number | null; refund_rate_pct: number | null;
  return_rate_units_pct: number | null; new_customers: number; cac: number | null; repeat_customer_share_pct: number | null;
};
export type BizOverview = {
  as_of: string; days: number; current: BizFin; previous: BizFin; change_pct: Record<string, number | null>;
  weekly: { week_start: string; week_end: string; net_revenue: number; gross_margin_pct: number | null; marketing_spend: number | null; orders: number }[];
  missing_sources: string[]; notes: string[]; definitions: Record<string, string>; sources: Record<string, string[]>; evidence: Evidence[];
};
export type BizProductSort = 'profit' | 'revenue' | 'margin' | 'returns';
export type BizProduct = {
  product_id: number; sku: string; name: string; category: string; supplier: string; lifecycle: string | null; status: string | null;
  season: string | null; rating: number | null; review_count: number | null; units: number; net_sales: number; cogs: number;
  gross_profit: number; margin_pct: number | null; returned_units: number; return_rate_pct: number | null; units_last_28d: number;
  units_prior_28d: number; available: number | null;
  variants: { variant_sku: string; size: string | null; colour: string | null; stock_on_hand: number | null; is_active: boolean }[];
  flags: string[];
};
export type BizProducts = {
  as_of: string; days: number; start: string; end: string; sort: string;
  totals: { products: number; products_sold: number; net_sales: number; gross_profit: number; margin_pct: number | null };
  items: BizProduct[]; flag_rules: Record<string, string>; sources: string[]; evidence: Evidence[];
};
export type BizCustomers = {
  as_of: string; customers: number; customers_with_orders: number; segments: Record<string, number>;
  inactivity_by_segment: { segment: string; customers: number; inactive_now: number; inactive_30d_ago: number; inactive_pct_now: number | null;
    inactive_pct_30d_ago: number | null; change_pts: number | null }[];
  monthly_repeat_rate: { month: string; ordering_customers: number; returning_customers: number; repeat_purchase_rate_pct: number | null }[];
  high_value_at_risk: { code: string; segment: string; loyalty_tier: string | null; orders: number; net_sales: number; last_order: string;
    days_since_last_order: number; reasons: string[] }[];
  rules: Record<string, string>; sources: string[]; evidence: Evidence[];
};
export type BizCampaign = {
  campaign_id: number; code: string; name: string; channel: string; starts_on: string; ends_on: string; owner: string | null;
  budget: number; spend: number; impressions: number; clicks: number; ctr_pct: number | null; cpc: number | null; attributed_orders: number;
  conversion_rate_pct: number | null; attributed_net_sales: number; roas: number | null; new_customers: number; cac: number | null;
  cac_first_half: number | null; cac_second_half: number | null; flags: string[];
};
export type BizChannel = {
  channel: string; campaigns: number; spend: number; impressions: number; clicks: number; attributed_orders: number;
  attributed_net_sales: number; new_customers: number; roas: number | null; cac: number | null; conversion_rate_pct: number | null;
};
export type BizMarketing = {
  as_of: string; campaigns: BizCampaign[]; channels: BizChannel[];
  totals: { campaigns: number; spend: number; attributed_orders: number; attributed_net_sales: number; roas: number | null;
    new_customers: number; cac: number | null; conversion_rate_pct: number | null };
  attribution_note: string; flag_rules: Record<string, string>; sources: string[]; evidence: Evidence[];
};
export type BizCarrier = {
  carrier: string; shipments: number; late: number; late_rate_pct: number | null; failed_or_rto: number; failed_rto_rate_pct: number | null;
  avg_attempts: number | null; avg_cost: number | null; total_cost: number | null; late_delivery_tickets: number;
  refunds_on_affected_orders: number; underperforming: boolean;
};
export type BizCouriers = {
  as_of: string; days: number; start: string; end: string; overall_late_rate_pct: number | null; carriers: BizCarrier[];
  weekly: { week_end: string; carrier: string; shipments: number; late_rate_pct: number | null }[];
  missing_sources: string[]; definitions: Record<string, string>; sources: string[]; evidence: Evidence[];
};
export type BizSupportCategory = { category: string; tickets: number; previous: number; change: number; change_pct: number | null };
export type BizSupport = {
  as_of: string; days: number; start: string; end: string;
  totals: { tickets: number; previous_tickets: number; change_pct: number | null; median_first_response_hours: number | null;
    median_resolution_hours: number | null; csat_avg: number | null; csat_responses: number; escalated: number; open_backlog: number };
  by_category: BizSupportCategory[]; biggest_increases: BizSupportCategory[];
  weekly: { week_end: string; category: string; tickets: number }[];
  backlog_by_department: { department: string; open: number; escalated: number; oldest_days: number | null }[];
  backlog_by_assignee: { assignee: string; department: string | null; open: number }[];
  root_causes: { root_cause: string; tickets: number }[];
  escalations: { id: number; opened_on: string; category: string; priority: string | null; department: string | null; summary: string | null }[];
  sources: string[]; evidence: Evidence[];
};
export type BizIncident = {
  id: number; opened_at: string; resolved_at: string | null; kind: string; severity: string; department: string | null; title: string;
  description: string | null; root_cause: string | null; impact: string | null; status: string; owner: string | null;
  duration_hours: number | null; entities: unknown; evidence: unknown;
};
export type BizIncidents = {
  as_of: string; count: number; items: BizIncident[]; counts: { kind: string; severity: string; status: string; n: number }[];
  sources?: string[]; evidence: Evidence[];
};
export type BizDecision = {
  id: number; decided_at: string; date: string; title: string; department: string; category: string;
  owner: { id: number; name: string; title: string }; recommended_by: string[]; opposed_by: string[]; rationale: string | null;
  problem: string | null; alternatives: unknown; chosen: unknown; rejected: unknown; evidence: unknown; assumptions: unknown; risks: unknown;
  expected_outcome: string | null; actual_outcome: string | null; outcome_status: string | null; outcome_class: string | null;
  variance: unknown; lessons: unknown; confidence: number | string | null; review_date: string | null; meeting_id: number | null;
  source_ref: string | null; entities: unknown; discussion_posts: number;
};
export type BizDecisions = { as_of: string; count: number; items: BizDecision[]; sources?: string[]; evidence: Evidence[] };
export type Verification = 'verified' | 'unverified' | 'contradicted';
export type Discussion = {
  id: number; thread_id: string | number | null; posted_at: string; author: { id: number; name: string; title: string };
  department: string | null; channel: string | null; subject: string; body: string; stance: string | null; confidence: number | null;
  verification: string | null; entities: unknown; evidence: unknown; decision_id: number | null; meeting_id: number | null;
};
export type DiscussionList = { total: number; items: Discussion[]; note: string; evidence: Evidence[] };
export type BizDecisionDetail = {
  decision: BizDecision; details: Record<string, unknown>; discussions: Discussion[];
  meeting: { id: number; held_at: string; title: string; department: string | null; summary: string | null; source_ref: string | null } | null;
  memory: { id: number | string; kind: string; occurred_at: string; title: string; description: string | null; outcome: string | null }[];
  commitments: { id: number; description: string; due_on: string; status: string; owner: string }[];
  evidence: Evidence[];
};

export class ApiError extends Error {
  status: number;
  code: string;
  constructor(status: number, code: string, message: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

let unauthorizedHandler: (() => void) | null = null;
export function setUnauthorizedHandler(fn: (() => void) | null) { unauthorizedHandler = fn; }

async function parseError(res: Response): Promise<ApiError> {
  let code = 'error';
  let message = `Request failed (${res.status})`;
  try {
    const body = await res.json();
    if (body?.error) { code = body.error.code ?? code; message = body.error.message ?? message; }
    else if (body?.detail) { message = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail); }
  } catch { /* non-JSON body */ }
  return new ApiError(res.status, code, message);
}

async function raw(path: string, init: RequestInit = {}): Promise<Response> {
  let res: Response;
  try {
    res = await fetch(path, { credentials: 'include', ...init });
  } catch {
    throw new ApiError(0, 'network', 'Cannot reach the SecondSeat API. Check that the backend is running.');
  }
  if (!res.ok) {
    const err = await parseError(res);
    if (res.status === 401 && !path.startsWith('/api/auth/login') && !path.startsWith('/api/auth/me')) unauthorizedHandler?.();
    throw err;
  }
  return res;
}

async function json<T>(path: string, init: RequestInit = {}): Promise<T> {
  const res = await raw(path, init);
  return (await res.json()) as T;
}

function post<T>(path: string, body?: unknown): Promise<T> {
  return json<T>(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

export function qs(params: Record<string, string | number | undefined | null>): string {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== '') p.set(k, String(v));
  const s = p.toString();
  return s ? `?${s}` : '';
}

export const api = {
  meta: () => json<Meta>('/api/meta'),
  orgs: () => json<OrgList>('/api/auth/orgs'),
  demoAccounts: (org?: string) => json<DemoAccount[]>(`/api/auth/demo-accounts${qs({ org })}`),
  me: () => json<{ user: User; org?: string }>('/api/auth/me'),
  /** `org` is omitted when not chosen, so a single-org deployment sends exactly the v1.4 body. */
  login: (email: string, password: string, org?: string) =>
    post<{ user: User; org?: string }>('/api/auth/login', org ? { email, password, org } : { email, password }),
  logout: () => post<{ ok: boolean }>('/api/auth/logout'),
  overview: () => json<Overview>('/api/overview'),
  sales: (days: number) => json<Sales>(`/api/ops/sales${qs({ days })}`),
  inventory: (p: { q?: string; category?: string; status?: string }) => json<Inventory>(`/api/ops/inventory${qs(p)}`),
  inventoryDetail: (id: string | number) => json<InventoryDetail>(`/api/ops/inventory/${id}`),
  rootCause: (id: string | number) => json<RootCause>(`/api/insights/root-cause/${id}`),
  suppliers: () => json<{ items: SupplierRow[] }>('/api/ops/suppliers'),
  supplierDetail: (id: string | number) => json<SupplierDetail>(`/api/ops/suppliers/${id}`),
  fulfilment: (days: number) => json<Fulfilment>(`/api/ops/fulfilment${qs({ days })}`),
  risks: (days: number) => json<{ items: Risk[] }>(`/api/ops/risks${qs({ days })}`),
  memory: (p: { q?: string; kind?: string; department?: string; from?: string; to?: string; limit?: number; offset?: number;
                 category?: string; epistemic_status?: string; include_stale?: string }) =>
    json<{ items: MemoryItem[]; total: number }>(`/api/memory${qs(p)}`),
  memoryItem: (id: string | number) => json<MemoryDetail>(`/api/memory/${id}`),
  createNote: (body: NoteInput) => post<MemoryDetail>('/api/memory/notes', body),
  correctNote: (id: string, body: Partial<NoteInput> & { reason: string }) => post<MemoryDetail>(`/api/memory/notes/${id}/correct`, body),
  retractNote: (id: string, reason: string) => post<MemoryDetail>(`/api/memory/notes/${id}/retract`, { reason }),
  alerts: (p: { status?: string; min_severity?: string; domain?: string }) => json<AlertList>(`/api/alerts${qs(p)}`),
  alert: (id: string) => json<AlertItem>(`/api/alerts/${id}`),
  alertAction: (id: string, action: 'acknowledge' | 'resolve' | 'reopen' | 'note', note?: string) =>
    post<AlertItem>(`/api/alerts/${id}/${action}`, { note }),
  scanAlerts: () => post<Record<string, number | string>>('/api/alerts/scan'),
  commitments: (status?: string) => json<{ items: Commitment[] }>(`/api/memory/commitments${qs({ status })}`),
  decisions: () => json<{ items: Decision[] }>('/api/memory/decisions'),
  predictionSummary: () => json<PredictionSummary>('/api/predictions/summary'),
  challengePrediction: (id: string | number, body: { predicted_value?: number; predicted_prob?: number; rationale: string }) =>
    post<{ id: string; seq: number; hash: string; challenges: string }>(`/api/predictions/${id}/challenge`, body),
  predictions: (p: { domain?: string; status?: string; entity_id?: string; limit?: number; offset?: number }) =>
    json<{ items: PredictionRow[]; total: number }>(`/api/predictions${qs(p)}`),
  prediction: (id: string | number) => json<PredictionDetail>(`/api/predictions/${id}`),
  runPredictions: (domain: string) => post<{ created: number }>('/api/predictions/run', { domain }),
  verifyLedger: () => json<VerifyResult>('/api/predictions/verify'),
  reviewDecision: (proposal: string) => post<Review>('/api/decisions/review', { proposal }),
  reviews: () => json<{ items: Review[] }>('/api/decisions/reviews'),
  review: (id: string | number) => json<Review>(`/api/decisions/reviews/${id}`),
  finalDecision: (id: string | number, final_decision: string, note?: string) =>
    post<Review>(`/api/decisions/reviews/${id}/final`, { final_decision, note }),
  recordOutcome: (id: string | number, outcome: string) => post<Review>(`/api/decisions/reviews/${id}/outcome`, { outcome }),
  addReviewNote: (id: string | number, kind: 'lesson' | 'follow_up' | 'note', body: string, follow_up_on?: string) =>
    post<Review>(`/api/decisions/reviews/${id}/notes`, { kind, body, follow_up_on: follow_up_on || undefined }),
  followUps: () => json<{ items: { id: string; proposal: string; final_decision: string; follow_up_on: string }[] }>('/api/decisions/follow-ups'),
  compareScenarios: (kind: ScenarioKind, variants: { label?: string; inputs: Record<string, unknown> }[]) =>
    post<ScenarioComparison>('/api/scenarios/compare', { kind, variants }),
  runScenario: (kind: ScenarioKind, inputs: Record<string, unknown>) => post<ScenarioRun>('/api/scenarios/run', { kind, inputs }),
  scenarios: () => json<{ items: ScenarioRun[] }>('/api/scenarios'),
  chat: (message: string, channel: 'text' | 'voice', conversation_id?: string | number) =>
    post<ChatReply>('/api/assistant/chat', { message, channel, conversation_id }),
  conversations: () => json<{ items: ConversationSummary[] }>('/api/assistant/conversations'),
  conversation: (id: string) => json<{ messages: { role: 'user' | 'assistant'; content: string; created_at: string; provider: string | null }[] }>(
    `/api/assistant/conversations/${encodeURIComponent(id)}`),
  transcribe: async (blob: Blob): Promise<{ text: string }> => {
    const fd = new FormData();
    fd.append('audio', blob, 'speech.webm');
    return json<{ text: string }>('/api/voice/transcribe', { method: 'POST', body: fd });
  },
  speak: async (text: string): Promise<Blob> => {
    const res = await raw('/api/voice/speak', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text }),
    });
    return res.blob();
  },
  business: {
    overview: (days = 30) => json<BizOverview>(`/api/business/overview${qs({ days })}`),
    products: (days = 90, sort: BizProductSort = 'profit') => json<BizProducts>(`/api/business/products${qs({ days, sort })}`),
    customers: () => json<BizCustomers>('/api/business/customers'),
    marketing: () => json<BizMarketing>('/api/business/marketing'),
    couriers: (days = 90) => json<BizCouriers>(`/api/business/couriers${qs({ days })}`),
    support: (days = 60) => json<BizSupport>(`/api/business/support${qs({ days })}`),
    incidents: (status?: 'open' | 'mitigated' | 'resolved') => json<BizIncidents>(`/api/business/incidents${qs({ status })}`),
    decisions: (p: { q?: string; outcome_class?: string; category?: string; limit?: number } = {}) =>
      json<BizDecisions>(`/api/business/decisions${qs(p)}`),
    decision: (id: string | number) => json<BizDecisionDetail>(`/api/business/decisions/${encodeURIComponent(String(id))}`),
  },
  discussions: (p: { q?: string; decision_id?: string | number; verification?: Verification; limit?: number; offset?: number } = {}) =>
    json<DiscussionList>(`/api/memory/discussions${qs(p)}`),
  adminAudit: (limit = 100) => json<{ items: Record<string, unknown>[] }>(`/api/admin/audit${qs({ limit })}`),
  adminToolCalls: (limit = 100) => json<{ items: Record<string, unknown>[] }>(`/api/admin/tool-calls${qs({ limit })}`),
};
