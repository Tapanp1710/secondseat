// Typed fetchers for the SecondSeat API (see docs/API_CONTRACT.md).
// All calls are same-origin (/api/*) and rely on the httpOnly session cookie.

export type Evidence = { table: string; id?: string | number; label: string; value?: string | number; query?: string };
export type Severity = 'high' | 'medium' | 'low';
export type Entity = { type: string; id: string | number; name: string };
export type Role = 'executive' | 'manager' | 'analyst' | 'viewer';

export type User = { id: string | number; email: string; display_name: string; role: Role };
export type DemoAccount = { email: string; role: Role; display_name: string };
export type Meta = {
  org: { name: string; tagline?: string; synthetic: boolean; banner: string };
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
                 best_baseline?: string; skill_vs_best_baseline: number | null };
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

// ── Employee workspace (/api/me/*) ──
export type WorkPrivacy = 'private' | 'team' | 'project' | 'organisation';
export type WeeklyBasis = 'verified' | 'recorded statement' | 'inference' | 'unverified';
export type WeeklySectionKey = 'completed' | 'in_progress' | 'outstanding' | 'commitments' | 'blockers' | 'decisions'
  | 'upcoming_deadlines' | 'notes';
export type Id = number | string;
export type MeProfile = {
  employee: { id: Id; name: string; title: string | null; department: string | null; active: boolean; [k: string]: unknown };
  manager: { id: Id; name: string } | null;
  teams: { id: Id; name: string; role: string | null }[];
  direct_reports: { id: Id; name: string; title: string | null }[];
};
export type MeProject = {
  id: Id; code: string; name: string; status: string; starts_on: string | null; due_on: string | null; role: string | null;
  owner: string | null; my_open_tasks: number;
};
export type WaitingOn = { id: Id; title: string; status: string; owner: string | null; kind: string };
export type MeTask = {
  id: Id; title: string; status: string; priority: string | null; due_on: string | null; completed_at: string | null;
  project: string; project_code: string; waiting_on: WaitingOn[]; evidence: Evidence[];
};
export type MeCommitment = { id: Id; description: string; due_on: string | null; status: 'open' | 'done' | 'missed'; overdue_days: number; evidence: Evidence[] };
export type JournalEntry = {
  id: Id; event_type: string; occurred_at: string; summary: string; source_type: string; source_id: string | null;
  evidence: Evidence[] | null; epistemic_status: Epistemic; privacy: WorkPrivacy; project_code: string | null; superseded_by: Id | null;
};
export type MeBlocker = {
  task: { id: Id; title: string; status: string; due_on: string | null; project: string; project_code: string };
  reason: string; waiting_on: WaitingOn[]; evidence: Evidence[];
};
export type MeDeadline = { kind: 'task' | 'commitment' | 'project' | string; id: Id; title: string; due_on: string; project: string | null; overdue: boolean; evidence: Evidence[] };
export type ClientRequest = {
  id: Id; client: string; project: string; description: string; requested_at: string; source_type: string | null; status: string;
  approval_status: string; in_approved_scope: boolean; evidence: Evidence[]; client_id?: Id; project_id?: Id;
};
export type WeeklyItem = { text: string; basis: WeeklyBasis; evidence: Evidence[] };
export type WeeklySummary = {
  employee_id: Id; period: { from: string; to: string }; sections: Partial<Record<WeeklySectionKey, WeeklyItem[]>>;
  not_recorded: WeeklySectionKey[]; basis_note: string;
};
export type Handover = {
  as_of: string; active_projects: MeProject[]; open_tasks: MeTask[]; commitments: MeCommitment[]; blockers: MeBlocker[];
  others_waiting_on_this_work: { id: Id; title: string; status: string; owner: string | null; my_task_id: Id; my_task: string }[];
  decisions: { id: Id; decided_at: string; title: string; outcome_status?: string | null; evidence?: Evidence[] }[];
  client_requests: ClientRequest[];
  unverified_or_inferred_notes: { summary: string; epistemic_status: Epistemic; occurred_at: string; id: Id }[];
};
export type JournalNoteInput = { summary: string; privacy: WorkPrivacy; project_id: number | null; client_key: string };

// ── Manager console (/api/team/*) ──
export type TeamBasis = 'verified' | 'inference (stated rule)';
export type Health = 'red' | 'amber' | 'green';
export type TeamPerson = {
  employee: { id: Id; name: string; title: string | null; department: string | null; direct_report: boolean };
  open_tasks: number; blocked_tasks: number; overdue_tasks: number; due_within_7_days: number;
  open_commitments: number; overdue_commitments: number; blocking_others: { task_id: Id; title: string }[];
  bottleneck: boolean; evidence: Evidence[];
};
export type TeamOverview = { as_of: string; scope: string; people: TeamPerson[]; rules: { bottleneck: string } };
export type TeamTaskRef = { id: Id; title: string; assignee: string | null; due_on?: string };
export type TeamProject = {
  project: { id: Id; code: string; name: string; status: string; starts_on: string | null; due_on: string | null; owner: string | null; days_to_due: number | null };
  tasks: { total: number; done: number; open: number; overdue: number; blocked: number };
  health: Health; blocked_tasks: TeamTaskRef[]; overdue_tasks: TeamTaskRef[];
  waiting_on_blocked: { task_id: Id; depends_on_task_id: Id }[];
  pending_client_requests: { id: Id; description: string }[]; evidence: Evidence[];
};
export type TeamProjects = { as_of: string; items: TeamProject[]; rules: { health: string } };
export type TeamRisk = { severity: Severity; title: string; detail: string; evidence: Evidence[] };
export type TeamRisks = { as_of: string; items: TeamRisk[]; rules: Record<string, string> };
export type TeamClientRequest = {
  id: Id; description: string; requested_at: string; source_type: string | null; source_ref: string | null; status: string;
  client: string; project: string; project_id: Id; you_can_decide: boolean; why: string; evidence: Evidence[];
};
export type TeamApprovals = {
  client_requests: TeamClientRequest[];
  decision_reviews_without_final_decision: { id: string; created_at: string; proposal: string; author: string }[];
};
export type TeamSummary = {
  as_of: string; lines: { text: string; basis: TeamBasis; evidence: Evidence[] }[]; rules: Record<string, string>; not_included: string;
};
export type TeamDecision = { request_id: Id; decision: 'approved' | 'rejected'; scope_item_id: Id | null; authority: string; note: string };

// ── Meeting companion (/api/meetings/*) ──
export type MeetingMode = 'internal' | 'client' | 'confidential' | 'off';
export type MeetingSource = 'transcript' | 'browser_companion' | 'meet_transcript_import';
export type IdentityStatus = 'verified' | 'claimed' | 'unverified';
export type InsightKind = 'ANSWER' | 'CORRECTION' | 'WARNING' | 'INSIGHT' | 'EVIDENCE' | 'SUGGESTED_RESPONSE' | 'CLARIFY' | 'INJECTION_IGNORED';
export type InsightBasis = 'verified' | 'inferred';
export type CaptureKind = 'commitment' | 'decision' | 'client_request' | 'blocker' | 'follow_up' | 'commitment_change';
/** Where a transcript line came from. dev_fixture is a development adapter: NOT recognised from audio. */
export type TranscriptOrigin = 'typed' | 'meet_import' | 'live_stt' | 'dev_fixture';
export type EpistemicStatus = 'verified' | 'inferred' | 'unresolved' | 'ignored';
/** How an insight reached the organiser: said to the room, pushed privately, or recorded quietly. */
export type InsightSurface = 'room' | 'private_alert' | 'private_quiet';
export type AttributionSource = 'organiser_selected' | 'device_owner_declared' | 'unknown' | 'meet_import' | 'organiser_confirmed';
export type CaptureStatus = 'proposed' | 'confirmed' | 'discarded';
export type MeetingEvidence = { table: string; id?: Id | null; label?: string };
export type MeetingParticipantIn = { display_name?: string; employee_id?: number; external: boolean };
export type MeetingParticipant = { id: number; display_name: string; employee_id: number | null; external: boolean; identity_status: IdentityStatus };
export type MeetingSessionIn = {
  title: string; mode: MeetingMode; consent_confirmed: boolean; consent_note?: string; project_id?: number; client_id?: number;
  source?: MeetingSource; participants: MeetingParticipantIn[];
};
export type MeetingSession = {
  id: string; title: string; mode: MeetingMode; status: 'active' | 'ended' | string; source: MeetingSource | string;
  project_id: number | null; client_id: number | null; consent_confirmed: boolean; started_at: string; ended_at: string | null;
  is_organiser: boolean; participants: MeetingParticipant[]; utterances: number;
  occurred_at: string | null; recorded_at: string | null; time_basis: 'event' | 'recorded'; timezone: string;
};
export type MeetingListItem = {
  id: string; title: string; mode: MeetingMode; status: string; started_at: string; is_organiser: boolean;
  occurred_at: string | null; recorded_at: string | null; time_basis: 'event' | 'recorded'; timezone: string;
};
export type MeetingInsight = {
  id: number; kind: InsightKind; audience: 'meeting' | 'private'; title: string; detail: string; evidence: MeetingEvidence[] | null;
  confidence: number; basis: InsightBasis; suggested_action: string | null; policy_rule: string | null; created_at: string;
  speaker_label: string | null; utterance: string | null;
  room_decision?: string | null; room_explanation?: string | null; occurred_at?: string | null; time_basis?: string;
  session_id?: string; utterance_id?: number | null;
  epistemic_status?: EpistemicStatus | null; surface?: InsightSurface | null; transcript_origin?: TranscriptOrigin | null;
};
export type MeetingSharedItem = { kind: InsightKind; title: string; detail: string; basis: InsightBasis };
export type MeetingTurn = {
  id: number; speaker_label: string; text: string; spoken_at: string; attribution_confidence: number;
  identity_status: IdentityStatus | null; external: boolean | null;
  occurred_at: string | null; recorded_at: string | null; time_basis: 'event' | 'recorded';
  participant_id?: number | null; transcript_origin?: TranscriptOrigin; attribution_source?: AttributionSource;
  original_speaker_label?: string; stream_id?: string | null; audio_start_ms?: number | null; audio_end_ms?: number | null;
  stt_confidence?: number | null; language?: string | null;
};
export type MeetingCapture = {
  id: number; kind: CaptureKind; text: string; owner_employee_id: number | null; owner_name: string | null; due_on: string | null;
  status: CaptureStatus; linked_table: string | null; linked_id: string | null; related_commitment_id?: number | null;
  transcript_origin?: TranscriptOrigin;
};

// ── Live meeting audio (/api/meetings/live/*, /api/meetings/{id}/live/streams/*) ──
export type LiveSourceKind = 'microphone' | 'tab_audio';
export type LiveSpeakerPolicy = 'organiser_only' | 'unknown';
export type LiveProviderInfo = { provider: string; kind: 'local_stt' | 'development' | null; origin?: TranscriptOrigin; ready: boolean; detail: string };
export type LiveCapabilities = {
  server_transcription: LiveProviderInfo;
  audio_format: { encoding: 'pcm_s16le'; sample_rate: number; channels: number };
  chunk_ms: number; max_chunk_bytes: number; retention: string; max_streams: number;
  sources: { kind: LiveSourceKind; speaker_policies: LiveSpeakerPolicy[]; note?: string }[];
};
export type LiveStreamStatus = {
  stream_id: string; state: 'active' | 'paused' | 'stopped'; stop_reason: string | null; expected_seq: number; expected_offset_ms: number;
  held: number[]; pending_jobs: number; buffered_audio_bytes: number; last_event_id: number;
  counters: { received: number; duplicate: number; missing: number; final: number; partials: number; failed: number; no_speech: number; overflow?: number };
  latency_ms: { p50: number | null; max: number | null; n: number };
  provider: LiveProviderInfo; source_kind: LiveSourceKind; speaker_policy: LiveSpeakerPolicy;
};
type LiveSeg = { segment: number; start_ms: number; end_ms: number; language: string | null; stt_confidence: number | null; origin: TranscriptOrigin; latency_ms: number };
export type LiveEvent = { id: number; at: string } & (
  | { type: 'state'; state: 'active' | 'paused' | 'stopped'; reason?: string }
  | ({ type: 'partial'; text: string } & LiveSeg)
  | ({ type: 'final'; text: string; utterance_id: number; duplicate: boolean; speaker: string; attribution_source: AttributionSource;
       attribution_confidence: number } & LiveSeg)
  | ({ type: 'no_speech' } & LiveSeg)
  | { type: 'insight'; insight: MeetingInsight }
  | { type: 'capture'; capture: MeetingCapture }
  | { type: 'gap'; from_seq: number; to_seq: number; missing: number }
  | { type: 'error'; code: string; message: string; segment?: number }
);
export type LiveChunkResult = { ack: { seq: number; status: 'accepted' | 'duplicate' | 'held' }; expected_seq: number; state: string; events: LiveEvent[] };
export type MeetingCommitment = {
  commitment_id: number; description: string; due_on: string; status: string; overdue_days: number; owner_id: number; owner_name: string;
  session_id: string | null; meeting_title: string; mode: MeetingMode; evidence: MeetingEvidence[];
};
export type PendingCapture = {
  id: number; kind: CaptureKind; text: string; due_on: string | null; owner_employee_id: number | null; session_id: string; title: string;
  evidence: MeetingEvidence[];
};
export type ReassignmentNotice = {
  reassignment_id: number; commitment_id: number; reason: string; created_at: string; description: string; due_on: string; status: string;
  actor: string; from_owner: string; to_owner: string; acknowledged: boolean; authorised_by: 'manager'; evidence: MeetingEvidence[];
};
export type FollowThrough = {
  as_of: string; pending_captures: PendingCapture[]; commitments: MeetingCommitment[]; overdue: MeetingCommitment[]; closed: MeetingCommitment[];
  reassigned_to_me?: ReassignmentNotice[]; reassigned_from_me?: ReassignmentNotice[];
};
export type PrepPoint = { text: string; basis: 'record' | 'policy'; evidence: MeetingEvidence[] };
export type MeetingPrep = {
  as_of: string; mode: 'internal' | 'client'; talking_points: PrepPoint[];
  project: { id: number; code: string; name: string; status: string; due_on: string | null };
  scope: { id: number; description: string; approved_at: string; evidence: MeetingEvidence[] }[];
  open_client_requests: {
    id: number; description: string; requested_at: string; approval_status: string; status: string; in_approved_scope: boolean; evidence: MeetingEvidence[];
  }[];
  attention_tasks: {
    id: number; title: string; status: string; due_on: string | null; assignee: string | null; overdue: boolean; reason: string;
    waiting_on: { id: number; title: string; status: string }[]; evidence: MeetingEvidence[];
  }[];
  open_commitments: MeetingCommitment[];
  my_earlier_notes: {
    id: number; kind: InsightKind; title: string; basis: InsightBasis; created_at: string; meeting_title: string; evidence: MeetingEvidence[];
    occurred_at: string; time_basis: 'event' | 'recorded';
  }[];
};
export type UtteranceResult = { utterance_id: number; duplicate: boolean; insights: MeetingInsight[]; captures: MeetingCapture[] };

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

/** Outcome of the server half of signing out. Local state is cleared either way; only a confirmed revocation (or a session
 * the server already considers gone: 401) counts as signed out. Anything else is reported, never shown as success. */
export type SignOutResult = { ok: true } | { ok: false; message: string };
export async function serverSignOut(call: () => Promise<unknown>): Promise<SignOutResult> {
  try {
    await call();
    return { ok: true };
  } catch (e) {
    if (e instanceof ApiError && e.status === 401) return { ok: true };
    const why = e instanceof ApiError && e.status === 0
      ? 'The server could not be reached'
      : `The server did not confirm the sign-out${e instanceof ApiError && e.status ? ` (${e.status})` : ''}`;
    return { ok: false, message: `${why}, so your session may still be active. Sign out again to end it.` };
  }
}

export function qs(params: Record<string, string | number | undefined | null>): string {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== '') p.set(k, String(v));
  const s = p.toString();
  return s ? `?${s}` : '';
}

export const api = {
  meta: () => json<Meta>('/api/meta'),
  demoAccounts: () => json<DemoAccount[]>('/api/auth/demo-accounts'),
  me: () => json<{ user: User }>('/api/auth/me'),
  login: (email: string, password: string) => post<{ user: User }>('/api/auth/login', { email, password }),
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
  meProfile: () => json<MeProfile>('/api/me/profile'),
  meProjects: () => json<{ items: MeProject[] }>('/api/me/projects'),
  meTasks: (status: 'open' | 'done' | 'all' = 'open') => json<{ items: MeTask[] }>(`/api/me/tasks${qs({ status })}`),
  meCommitments: (status: 'open' | 'done' | 'missed' | 'all' = 'open') => json<{ items: MeCommitment[] }>(`/api/me/commitments${qs({ status })}`),
  meJournal: (limit?: number) => json<{ items: JournalEntry[] }>(`/api/me/journal${qs({ limit })}`),
  meAddNote: (body: JournalNoteInput) =>
    post<{ id: Id; created: boolean; epistemic_status: Epistemic; privacy: WorkPrivacy }>('/api/me/journal', body),
  meBlockers: () => json<{ items: MeBlocker[] }>('/api/me/blockers'),
  meDeadlines: () => json<{ as_of: string; items: MeDeadline[] }>('/api/me/deadlines'),
  meClientRequests: () => json<{ items: ClientRequest[] }>('/api/me/client-requests'),
  meWeeklySummary: () => json<WeeklySummary>('/api/me/weekly-summary'),
  meHandover: () => json<Handover>('/api/me/handover'),
  teamOverview: () => json<TeamOverview>('/api/team/overview'),
  teamProjects: () => json<TeamProjects>('/api/team/projects'),
  teamRisks: () => json<TeamRisks>('/api/team/risks'),
  teamApprovals: () => json<TeamApprovals>('/api/team/approvals'),
  teamSummary: () => json<TeamSummary>('/api/team/summary'),
  teamDecideClientRequest: (id: Id, decision: 'approve' | 'reject', reason: string) =>
    post<TeamDecision>(`/api/team/client-requests/${encodeURIComponent(String(id))}/${decision}`, { reason }),
  meetings: () => json<{ items: MeetingListItem[] }>('/api/meetings'),
  liveCapabilities: () => json<LiveCapabilities>('/api/meetings/live/capabilities'),
  liveStart: (id: string, body: { source_kind: LiveSourceKind; speaker_policy: LiveSpeakerPolicy; capture_consent: boolean; language?: string }) =>
    post<LiveStreamStatus>(`/api/meetings/${encodeURIComponent(id)}/live/streams`, body),
  /** One ordered chunk of 16 kHz mono PCM16. Never retried here: the uploader owns retries and resequencing. */
  liveChunk: (id: string, stream: string, seq: number, offsetMs: number, pcm: ArrayBuffer, after: number) =>
    json<LiveChunkResult>(`/api/meetings/${encodeURIComponent(id)}/live/streams/${encodeURIComponent(stream)}/chunks${qs({ seq, offset_ms: offsetMs, after })}`,
      { method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: pcm }),
  liveEvents: (id: string, stream: string, after: number, waitMs = 0) =>
    json<LiveStreamStatus & { events: LiveEvent[] }>(`/api/meetings/${encodeURIComponent(id)}/live/streams/${encodeURIComponent(stream)}/events${qs({ after, wait_ms: waitMs })}`),
  liveControl: (id: string, stream: string, action: 'pause' | 'resume' | 'stop') =>
    post<LiveStreamStatus>(`/api/meetings/${encodeURIComponent(id)}/live/streams/${encodeURIComponent(stream)}/${action}`),
  mapSpeaker: (id: string, utteranceId: number, participantId: number) =>
    post<MeetingTurn>(`/api/meetings/${encodeURIComponent(id)}/utterances/${utteranceId}/speaker`, { participant_id: participantId }),
  meetingFollowThrough: () => json<FollowThrough>('/api/meetings/follow-through'),
  acknowledgeReassignment: (id: number) =>
    post<{ acknowledged: boolean; meaning: string }>(`/api/me/commitments/${encodeURIComponent(String(id))}/acknowledge`),
  completeCommitment: (id: number, note = '') =>
    post<{ id: number; status: string; resolved_at: string }>(`/api/me/commitments/${encodeURIComponent(String(id))}/complete`, { note }),
  meetingPrep: (projectId: number, mode: 'internal' | 'client') =>
    json<MeetingPrep>(`/api/meetings/prep?project_id=${encodeURIComponent(String(projectId))}&mode=${mode}`),
  startMeeting: (body: MeetingSessionIn) => post<MeetingSession>('/api/meetings', body),
  meeting: (id: string) => json<MeetingSession>(`/api/meetings/${encodeURIComponent(id)}`),
  meetingSay: (id: string, body: { text: string; participant_id?: number; speaker_label?: string; client_key: string }) =>
    post<UtteranceResult>(`/api/meetings/${encodeURIComponent(id)}/utterances`, body),
  meetingInsights: (id: string) => json<{ items: MeetingInsight[] }>(`/api/meetings/${encodeURIComponent(id)}/insights`),
  meetingSharedView: (id: string) => json<{ items: MeetingSharedItem[]; note: string }>(`/api/meetings/${encodeURIComponent(id)}/shared-view`),
  meetingTranscript: (id: string) => json<{ items: MeetingTurn[] }>(`/api/meetings/${encodeURIComponent(id)}/transcript`),
  meetingCaptures: (id: string) => json<{ items: MeetingCapture[] }>(`/api/meetings/${encodeURIComponent(id)}/captures`),
  meetingDecideCapture: (id: string, captureId: number, decision: 'confirm' | 'discard') =>
    post<MeetingCapture>(`/api/meetings/${encodeURIComponent(id)}/captures/${captureId}/${decision}`),
  endMeeting: (id: string) => post<MeetingSession>(`/api/meetings/${encodeURIComponent(id)}/end`),
  importMeetTranscript: (id: string, transcript: Record<string, unknown>) =>
    post<{ imported: number; duplicates: number; insights: number; captures: number }>(`/api/meetings/${encodeURIComponent(id)}/import-meet-transcript`, { transcript }),
  adminAudit: (limit = 100) => json<{ items: Record<string, unknown>[] }>(`/api/admin/audit${qs({ limit })}`),
  adminToolCalls: (limit = 100) => json<{ items: Record<string, unknown>[] }>(`/api/admin/tool-calls${qs({ limit })}`),
};
