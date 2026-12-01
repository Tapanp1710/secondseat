import { conflictMessage, decisionErrorMessage } from './transcript';
// Typed fetchers for the Sunday API (docs/sunday/API.md). Same-origin /api/* via the Next rewrite; cookie auth.

export type User = { id: string | number; email: string; display_name?: string; role?: string };
export type Business = { id: string; name: string; kind: 'kirana' | 'fashion'; role: 'owner' | 'staff'; tagline: string; demo_data?: boolean };
export type Unit = 'kg' | 'g' | 'l' | 'ml' | 'piece' | 'pack';
export type Product = {
  id: number; sku: string; name: string; category: string; unit: Unit; price_paise: number; stock_milli: number;
  low_stock_milli: number; low_stock: boolean; aliases: string[]; description: string; image_hint: string | null; active?: boolean;
};
/** GET/PATCH of one product also carry its reorder overrides (null = the business rule / no pack) and the values in effect. */
export type ProductReorder = {
  reorder_cover_days: number | null; reorder_level_multiplier: number | null; pack_size_milli: number | null;
  reorder_rule_in_effect: { cover_days: number; level_multiplier: number; pack_size_milli: number | null; source: string };
};
export type ProductDetail = Product & ProductReorder;
export type ProductReorderPatch = { reorder_cover_days?: number | null; reorder_level_multiplier?: number | null; pack_size_milli?: number | null };
/** The one shared reorder calculation (analytics.reorder_calc): every input behind a suggested quantity, in milli-units. */
export type ReorderCalc = {
  daily_rate_milli: number; window_days: number; history_days: number; first_record: string | null; sold_milli: number;
  basis: string; cover_days: number; demand_milli: number; low_stock_milli: number; level_multiplier: number;
  level_target_milli: number; target_milli: number; stock_milli: number; reserved_milli: number; usable_stock_milli: number;
  incoming_milli: number; draft_po_milli: number; draft_po_count: number; need_milli: number; pack_size_milli: number | null;
  rounding: string; unit: Unit; suggested_qty_milli: number; notes: string[]; explanation: string; rule: string;
};
export type Summary = {
  revenue_today_paise: number; revenue_7d_paise: number; orders_today: number; pending_decisions: number;
  low_stock: Product[];
  top_products: { product_id: number; name: string; qty_milli: number; revenue_paise: number }[];
  revenue_by_day: { day: string; revenue_paise: number }[];
  demo_data: boolean;
};
export type OrderLine = { product_id: number; name: string; qty_milli: number; unit: Unit; unit_price_paise: number; line_paise: number };
export type Order = {
  id: number; channel: 'storefront' | 'counter'; status: string; total_paise: number; created_at: string;
  customer_name: string | null; items: OrderLine[]; decision_id: number | null;
};
export type Movement = { id: number; product_id: number; name: string; unit?: Unit; delta_milli: number; reason: string; ref: string | null; actor: string | null; at: string };
export type AgentApplied = { decision_id: number; order_id: number | null; product: string; qty_milli: number; unit: Unit; unit_price_paise: number; total_paise: number; stock_milli: number; say: string };
export type AgentAsk = { decision_id?: number; version?: number; utterance_id?: number; say: string };
export type AgentResult = { applied: AgentApplied[]; asks: AgentAsk[] };
export type SpeakerRole = 'shopkeeper' | 'customer' | 'unknown' | 'participant';
export type ConvState = 'IDLE' | 'CUSTOMER_SPEAKING' | 'SHOPKEEPER_DETECTED' | 'CONVERSATION_ACTIVE' | 'CONVERSATION_ENDED' | 'UNCERTAIN';
export type Conversation = {
  id: string; kind: 'counter' | 'meeting'; title: string; status: 'active' | 'ended'; state: ConvState;
  started_at: string; ended_at: string | null; source: string;
  /** set once the owner removed the conversation (consent withdrawn); its words are then the redaction marker */
  redacted_at?: string | null;
};
export type RedactResult = {
  conversation_id: string; redacted: true; redacted_at: string; redacted_by: string | null; reason: string;
  counts: Record<string, number>; marker: string; replayed: boolean;
};
export type Utterance = {
  id: number; speaker_role: SpeakerRole; speaker_label: string; speaker_confidence: number | null; text: string;
  start_ms: number; end_ms: number; transcript_origin: string; created_at: string;
};
export type Offer = { by: 'customer' | 'shopkeeper'; price_paise: number; basis: 'per_unit' | 'total'; utterance_id: number };
export type Txn = {
  id: number | string; state: 'PENDING' | 'NEGOTIATING' | 'AGREED' | 'COMPLETED' | 'REJECTED' | 'CANCELLED'; product_id: number;
  product_name: string; qty_milli: number; unit: Unit; offers: Offer[]; agreed_price_paise: number | null;
  price_basis: string | null; confidence: number | null; uncertainty: string[]; evidence: number[];
};
export type DecisionStatus = 'pending' | 'deferred' | 'needs_clarification' | 'confirmed' | 'rejected' | 'stale';
/** sd.decision_events row as the API returns it: `action` (created, price_revised, confirmed, ...) and free-form `detail`. */
export type DecisionEvent = { action: string; detail: Record<string, unknown> | null; at: string; actor: string | null };
/** Did the customer accept these terms? Anything but "agreed" needs the owner to approve the exact terms (owner decisions 1, 2). */
export type Agreement = 'agreed' | 'not_agreed' | 'revised_unaccepted';
/** A price change heard after an agreement (price_revised), or the customer's acceptance of it (revision_accepted). */
export type PriceChange = {
  action: string; at: string; by?: string | null; from_price_paise?: number | null; to_price_paise?: number | null;
  from_basis?: string | null; to_basis?: string | null; utterance_id?: number | null; from_utterance_id?: number | null;
  accepted_utterance_id?: number | null;
};
/** A price revision heard after the sale was already recorded: an open question for the owner; nothing was changed. */
export type DecisionClarification = {
  at: string; utterance_id?: number; text?: string; recorded_unit_price_paise?: number; recorded_total_paise?: number;
  heard_price_paise?: number | null; heard_basis?: string | null; by?: string | null; note?: string;
};
export type DecisionTerms = { product_id: number; product_name: string; qty_milli: number; unit: Unit; unit_price_paise: number; total_paise: number };
export type Decision = {
  id: number; kind: 'record_sale'; status: DecisionStatus; version: number;
  proposal: DecisionTerms;
  confidence: number | null; uncertainty: string[]; question: string;
  evidence: { utterance_id: number; speaker_role: SpeakerRole; text: string; start_ms: number | null }[];
  conversation_id: string | null; created_at: string; decided_by: string | null; decided_at: string | null; note: string | null;
  applied_order_id: number | null; transaction_id?: number | null; stale_reason?: string | null;
  agreement: Agreement; requires_explicit_terms: boolean;
  history: DecisionEvent[]; price_history: PriceChange[]; clarifications: DecisionClarification[];
};
export type ConversationDetail = Conversation & { utterances: Utterance[]; transactions: Txn[]; decisions: Decision[] };
export type ProviderInfo = { provider: string; kind: string; ready: boolean; detail?: string };
export type LiveEvent = { id: number; type: string; [k: string]: unknown };
export type LiveChunkResult = { pending_jobs?: number; ack: number; expected_seq: number; state: string; events: LiveEvent[] };
export type SpeakerProfile = { enrolled: boolean; samples: number; updated_at: string | null; method: string; thresholds?: unknown };
// Decision lifecycle (migration 0034): only `accepted` decisions are current; the rest is history, never a fact.
export type MeetingDecisionStatus = 'proposed' | 'accepted' | 'rejected' | 'withdrawn' | 'superseded' | 'needs_clarification'
  | 'conditional' | 'condition_failed';
export type MeetingEvidence = { utterance_id: number; start_ms: number | null; at: string | null; speaker: string | null };
/** A related transcript line, possibly in another meeting of the same business (same_meeting false). */
export type MeetingLineRef = {
  utterance_id: number; conversation_id: string | null; meeting_title?: string | null; meeting_at?: string;
  same_meeting: boolean | null; text?: string; speaker?: string | null;
};
/** A conditional decision (migration 0038): decided only IF the condition holds; never current on its own. */
export type MeetingConditional = {
  text: string; utterance_id: number; speaker: string; status: MeetingDecisionStatus;
  /** verbatim from the line */
  condition: string; consequence?: string | null; alternative?: string | null; current?: false;
  evidence?: MeetingEvidence[]; ratified_by_utterance_id?: number | null;
  /** the line stating the condition met / failed, and the line that settled it (possibly in a later meeting) */
  condition_evidence?: MeetingLineRef | null; resolved_by?: MeetingLineRef | null; by_later_meeting?: boolean;
  clarification?: string | null; blocked_actions?: number[];
};
export type MeetingInsights = {
  summary: string[];
  decisions: {
    text: string; utterance_id: number; speaker: string; ratified_by_utterance_id?: number | null;
    status?: MeetingDecisionStatus; current?: boolean; evidence?: MeetingEvidence[]; supersedes?: MeetingLineRef | null;
    /** a conditional decision whose condition was confirmed */
    condition_met?: { condition: string; condition_evidence: MeetingLineRef | null; confirmed_by: MeetingLineRef | null } | null;
  }[];
  action_items: {
    text: string; owner: string | null; due: string | null; utterance_id: number; status: string; cancelled_by_utterance_id?: number | null;
    /** status 'blocked': waits on this conditional decision (never open or overdue before its condition is confirmed) */
    depends_on?: (MeetingLineRef & { condition: string | null }) | null;
    /** a vague deadline as said ("next week"): due stays null, so it is never overdue */
    due_text?: string | null;
    /** status 'blocked': held by a blocker / dependency line (never open or overdue) */
    blocked_by?: (MeetingLineRef & { waits_on: string | null }) | null;
  }[];
  /** lines saying a task or decision cannot proceed until something happens, with what it blocks */
  blockers?: { text: string; utterance_id: number; speaker: string; waits_on: string | null; blocks: MeetingLineRef | null }[];
  conditional_decisions?: MeetingConditional[];
  condition_resolutions?: { text: string; utterance_id: number; speaker: string; status: MeetingDecisionStatus; settles: MeetingLineRef | null; condition_evidence: MeetingLineRef | null; clarification: string | null }[];
  open_questions: { text: string; utterance_id: number }[]; method: string;
  // suggested but not agreed (open or rejected), withdrawn / superseded, and disputed: never shown as decisions
  proposals?: { text: string; utterance_id: number; speaker: string; status?: MeetingDecisionStatus; rejected_by_utterance_id?: number | null; corrects_utterance_id?: number | null }[];
  withdrawn_decisions?: {
    text: string; utterance_id: number; speaker: string; withdrawn_by_utterance_id: number | null;
    status?: MeetingDecisionStatus; superseded_by?: MeetingLineRef | null; by_later_meeting?: boolean; evidence?: MeetingEvidence[];
  }[];
  disputed_decisions?: { text: string; utterance_id: number; speaker: string; status: MeetingDecisionStatus; disputed_by_utterance_id: number | null; evidence?: MeetingEvidence[] }[];
  withdrawals?: { text: string; utterance_id: number; speaker: string; withdraws: MeetingLineRef | null }[];
};
export type MemoryItem = {
  conversation_id: string; title: string; kind: 'utterance' | 'decision' | 'action_item' | 'summary' | 'open_question' | 'conditional_decision';
  text: string; at: string;
  /** conditional_decision only: the verbatim condition and its status (never a fact) */
  condition?: string | null; conditional_status?: string | null;
};

type InsightProduct = { product_id: number; name: string; unit: Unit; stock_milli: number; sold_milli?: number; revenue_paise?: number; days_of_cover?: number | null };
export type BizInsights = {
  window_days: number; label: string; demo_data: boolean;
  basis: { orders: number; days_with_sales: number; revenue_paise: number };
  headline: string[]; best_sellers: InsightProduct[]; slow_movers: InsightProduct[]; low_stock: InsightProduct[];
  reorder: { product_id: number; name: string; unit: Unit; stock_milli: number; daily_rate_milli: number; suggested_qty_milli: number; days_of_cover: number | null; reason: string; reorder?: ReorderCalc; evidence?: EvidenceRef[] }[];
  inventory_trend: { day: string; sold_milli: number; restocked_milli: number }[];
  channels: { channel: string; orders: number; revenue_paise: number }[];
  decisions: { open: number; confirmed: number; rejected: number; stale: number };
  rules: { reorder: string; daily_rate: string };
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

/** "Request validation failed." alone does not tell the person what to fix: append the field messages the API sends. */
export function withValidationDetails(message: string, details: unknown): string {
  if (!Array.isArray(details) || !details.length) return message;
  const parts = details.slice(0, 3).map((x) => {
    const e = (x ?? {}) as { loc?: unknown; msg?: unknown };
    const field = typeof e.loc === 'string' ? e.loc.split('.').filter((s) => s !== 'body' && s !== 'query' && s !== 'path').join('.') : '';
    const msg = typeof e.msg === 'string' ? e.msg : '';
    return field && msg ? `${field.replace(/_/g, ' ')}: ${msg}` : msg;
  }).filter(Boolean);
  return parts.length ? `${message} ${parts.join('; ')}` : message;
}

async function parseError(res: Response): Promise<ApiError> {
  let code = 'error';
  let message = `Request failed (${res.status})`;
  try {
    const body = await res.json();
    if (body?.error) {
      code = body.error.code ?? code; message = body.error.message ?? message;
      message = withValidationDetails(message, body.error.details);
    }
    else if (body?.detail) { message = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail); }
  } catch { /* non-JSON */ }
  return new ApiError(res.status, code, message);
}

async function raw(path: string, init: RequestInit = {}): Promise<Response> {
  let res: Response;
  try {
    res = await fetch(path, { credentials: 'include', ...init });
  } catch {
    throw new ApiError(0, 'network', 'Cannot reach the Kaira API. Check that the backend is running.');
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
  const text = await res.text();
  return (text ? JSON.parse(text) : {}) as T;
}
function post<T>(path: string, body?: unknown): Promise<T> {
  return json<T>(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: body === undefined ? undefined : JSON.stringify(body) });
}
function patch<T>(path: string, body: unknown): Promise<T> {
  return json<T>(path, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
}
function binary<T>(path: string, data: BodyInit): Promise<T> {
  return json<T>(path, { method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: data });
}
export function qs(params: Record<string, string | number | undefined | null>): string {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== '') p.set(k, String(v));
  const s = p.toString();
  return s ? `?${s}` : '';
}

/** The server half of signing out. A confirmed revocation, or a session the server already considers gone (401), counts
 * as signed out; anything else (network failure, 5xx, 403) is reported, never shown as success. */
export type SignOutResult = { ok: true } | { ok: false; message: string };
export async function serverSignOut(call: () => Promise<unknown>): Promise<SignOutResult> {
  try { await call(); return { ok: true }; }
  catch (e) {
    if (e instanceof ApiError && e.status === 401) return { ok: true };
    const why = e instanceof ApiError && e.status === 0 ? 'The server could not be reached' : 'The server did not confirm the sign-out';
    return { ok: false, message: `${why}, so your session may still be active. Sign out again to end it.` };
  }
}

/** Random idempotency key. Create one per user intent and reuse it on retry. */
export function newKey(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') return crypto.randomUUID();
  return 'k-' + Math.random().toString(16).slice(2) + Date.now().toString(16);
}

const b = (biz: string) => `/api/sunday/b/${encodeURIComponent(biz)}`;
const c = (biz: string, cid: string) => `${b(biz)}/conversations/${encodeURIComponent(cid)}`;
const d = (biz: string, id: number) => `${b(biz)}/decisions/${encodeURIComponent(id)}`;

export const api = {
  login: (email: string, password: string) => post<{ user: User }>('/api/auth/login', { email, password }),
  me: () => json<{ user: User }>('/api/auth/me'),
  logout: () => post<unknown>('/api/auth/logout'),
  businesses: () => json<{ items: Business[] }>('/api/sunday/businesses'),
  summary: (biz: string) => json<Summary>(`${b(biz)}/summary`),
  bizInsights: (biz: string, days = 14) => json<BizInsights>(`${b(biz)}/insights${qs({ window_days: days })}`),
  categories: (biz: string) => json<{ items: { name: string; count: number }[] }>(`${b(biz)}/categories`),
  products: (biz: string, q?: string, category?: string) => json<{ items: Product[] }>(`${b(biz)}/products${qs({ q, category })}`),
  product: (biz: string, id: number) => json<ProductDetail>(`${b(biz)}/products/${encodeURIComponent(id)}`),
  patchProduct: (biz: string, id: number, body: { price_paise?: number; low_stock_milli?: number; active?: boolean; reason?: string } & ProductReorderPatch) =>
    patch<ProductDetail>(`${b(biz)}/products/${encodeURIComponent(id)}`, body),
  restock: (biz: string, id: number, qty_milli: number, idempotency_key: string) =>
    post<Product>(`${b(biz)}/products/${encodeURIComponent(id)}/restock`, { qty_milli, idempotency_key }),
  createOrder: (biz: string, items: { product_id: number; qty_milli: number }[], idempotency_key: string, customer_name?: string) =>
    post<Order>(`${b(biz)}/orders`, { items, idempotency_key, customer_name: customer_name || undefined }),
  orders: (biz: string) => json<{ items: Order[] }>(`${b(biz)}/orders`),
  movements: (biz: string) => json<{ items: Movement[] }>(`${b(biz)}/inventory/movements`),

  createConversation: (biz: string, kind: 'counter' | 'meeting', title?: string) =>
    post<Conversation>(`${b(biz)}/conversations`, { kind, title, consent: true }),
  conversations: (biz: string, kind?: string) => json<{ items: Conversation[] }>(`${b(biz)}/conversations${qs({ kind })}`),
  conversation: (biz: string, cid: string) => json<ConversationDetail>(c(biz, cid)),
  utterance: (biz: string, cid: string, body: { text: string; speaker_role: SpeakerRole; client_key: string; speaker_confidence?: number; speaker_label?: string; origin?: 'typed' | 'demo_script' }) =>
    post<{ utterance: Utterance; transactions: Txn[]; decisions: Decision[]; conversation_state: ConvState }>(`${c(biz, cid)}/utterances`, body),
  endConversation: (biz: string, cid: string) => post<Conversation>(`${c(biz, cid)}/end`),
  /** KAIRA voice agent: the speaker is guessed on the server; agreed sales are recorded on their own; `agent` says what to speak. */
  agentUtterance: (biz: string, cid: string, body: { text: string; client_key: string }) =>
    post<{ utterance: Utterance; duplicate: boolean; decisions: Decision[]; agent?: AgentResult }>(`${c(biz, cid)}/utterances`,
      { ...body, speaker_role: 'unknown', agent: true }),
  agentEnd: (biz: string, cid: string) => post<Conversation & { agent?: AgentResult }>(`${c(biz, cid)}/end?agent=true`),
  /** KAIRA's spoken reply as WAV from the server (Sarvam AI); fails with 503 when the server has no voice configured. */
  speak: async (biz: string, text: string, lang: 'en-IN' | 'hi-IN' | 'te-IN') =>
    (await raw(`${b(biz)}/speak`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text, lang }) })).blob(),
  /** Owner only. Removes the conversation's words everywhere (cannot be undone); recorded sales are untouched. */
  redactConversation: (biz: string, cid: string, body: { reason: string; idempotency_key: string; confirm: true }) =>
    post<RedactResult>(`${c(biz, cid)}/redact`, body),
  uploadWav: (biz: string, cid: string, data: ArrayBuffer | Blob) => binary<{ utterances: Utterance[] }>(`${c(biz, cid)}/upload`, data),
  analyse: (biz: string, cid: string) => post<MeetingInsights>(`${c(biz, cid)}/analyse`),
  insights: (biz: string, cid: string) => json<MeetingInsights>(`${c(biz, cid)}/insights`),

  liveProvider: () => json<ProviderInfo>('/api/sunday/live/provider'),
  /** One spoken question (16 kHz mono PCM16) to text with the server's speech provider; 503 when not configured. */
  transcribe: (biz: string, pcm: Int16Array, lang: 'hi-IN' | 'te-IN' | 'en-IN' | 'auto' = 'auto') =>
    binary<{ text: string; language: string | null; skipped?: string }>(`${b(biz)}/transcribe${qs({ lang })}`, new Blob([pcm.buffer as ArrayBuffer])),
  liveStart: (biz: string, cid: string) =>
    post<{ stream_id: string; provider: ProviderInfo }>(`${c(biz, cid)}/live`, { consent: true }),
  liveChunk: (biz: string, cid: string, sid: string, seq: number, offsetMs: number, after: number, pcm: ArrayBuffer) =>
    binary<LiveChunkResult>(`${c(biz, cid)}/live/${encodeURIComponent(sid)}/chunks${qs({ seq, offset_ms: offsetMs, after })}`, pcm),
  liveEvents: (biz: string, cid: string, sid: string, after: number, waitMs = 0) =>
    json<{ events: LiveEvent[]; state: string; pending_jobs?: number }>(`${c(biz, cid)}/live/${encodeURIComponent(sid)}/events${qs({ after, wait_ms: waitMs })}`),
  liveStop: (biz: string, cid: string, sid: string) => post<unknown>(`${c(biz, cid)}/live/${encodeURIComponent(sid)}/stop`),

  speaker: (biz: string) => json<SpeakerProfile>(`${b(biz)}/speaker`),
  uploadAudio: (biz: string, cid: string, data: ArrayBuffer) => binary<{ utterances: Utterance[] }>(`${c(biz, cid)}/upload`, data),
  speakerEnrol: (biz: string, pcm: ArrayBuffer) => binary<SpeakerProfile>(`${b(biz)}/speaker/enrol`, pcm),

  decisions: (biz: string, status = 'all') => json<{ items: Decision[] }>(`${b(biz)}/decisions${qs({ status })}`),
  /** `shown` binds the approval to exactly the terms on screen and is ALWAYS sent: the server refuses (409 terms_mismatch) if
   * they differ, and requires them (422 terms_required) for a decision the customer did not agree to. */
  confirm: (biz: string, id: number, key: string, expected_version: number, shown: DecisionTerms) =>
    post<{ decision: Decision; order: Order }>(`${d(biz, id)}/confirm`, confirmBody(key, expected_version, shown)),
  reject: (biz: string, id: number, key: string, reason?: string) =>
    post<{ decision: Decision }>(`${d(biz, id)}/reject`, { idempotency_key: key, reason }),
  defer: (biz: string, id: number, key: string) => post<{ decision: Decision }>(`${d(biz, id)}/defer`, { idempotency_key: key }),
  clarify: (biz: string, id: number, key: string, note: string) =>
    post<{ decision: Decision }>(`${d(biz, id)}/clarify`, { idempotency_key: key, note }),
  edit: (biz: string, id: number, key: string, expected_version: number, body: { qty_milli?: number; unit_price_paise?: number }) =>
    post<{ decision: Decision }>(`${d(biz, id)}/edit`, { idempotency_key: key, expected_version, ...body }),

  memory: (biz: string, q: string) => json<{ items: MemoryItem[] }>(`${b(biz)}/memory${qs({ q })}`),
};

/** The confirm request body: the version AND the exact terms shown, always. */
export function confirmBody(key: string, expected_version: number, shown: DecisionTerms) {
  return {
    idempotency_key: key, expected_version, expected_product_id: shown.product_id, expected_qty_milli: shown.qty_milli,
    expected_unit_price_paise: shown.unit_price_paise, expected_total_paise: shown.total_paise,
  };
}

/** Human message for an ApiError, with friendly text for the decision conflict cases (by error code first). */
export function errorText(e: unknown, fallback = 'Something went wrong.'): string {
  if (e instanceof ApiError) {
    return decisionErrorMessage(e.code) ?? conflictMessage(e.status, e.message) ?? (e.message || fallback);
  }
  return e instanceof Error ? e.message : fallback;
}

// ---------- Sunday v2: ask, memories, operations, notifications, analytics ----------
export type EvidenceRef = { type: string; id: string | number; label?: string };
export type DataLabel = 'synthetic_demo' | 'live' | string;
export type MemoryStatus = 'verified' | 'user_provided' | 'inferred' | 'hypothesis' | 'outdated' | string;
export type AskMemory = { id: number | string; kind: string; subject: string; content: string; status: MemoryStatus; confidence: number | null; source_type: string | null; source_id: string | number | null };
export type AskOption = { intent: string; label: string; question: string };
export type AskLanguage = { script: string; language: string; confidence: number; reply_family: string };
export type AskResult = {
  question?: string; answer: string; intent: string; subject?: { product_id: number; name: string } | null;
  figures: { label: string; value: string | number; unit?: string | null }[];
  evidence: EvidenceRef[]; memories: AskMemory[]; uncertainty: string | null; method: string; data_label: DataLabel;
  /** intent "clarify": Sunday did not guess; each option carries a question that routes to one reading. */
  clarification?: { options: AskOption[]; reason: string } | null;
  language?: AskLanguage | null;
};
export type BizMemory = AskMemory & {
  source_label?: string | null; observed_at?: string | null; valid_until?: string | null; times_seen?: number; created_at?: string; updated_at?: string;
};
export type OperationItem = {
  id: number; kind: string; status: string; title: string; rationale: string | null; evidence: EvidenceRef[]; payload: Record<string, unknown> | null;
  payload_hash: string; version: number; verified?: boolean | null; created_by: string | null; created_at: string; updated_at: string; result: unknown; due_at: string | null; expires_at: string | null;
};
export type OperationEvent = { event: string; actor: string | null; actor_label?: string | null; at?: string; created_at?: string; detail?: unknown };
export type OperationDetail = OperationItem & { events: OperationEvent[] };
export type ReportItem = { id: number; kind?: string; title?: string; report_date?: string; created_at?: string; body?: unknown; data_label?: DataLabel; [k: string]: unknown };
export type PurchaseOrder = { id: number; status?: string; supplier?: string | null; supplier_name?: string | null; sent?: boolean; lines?: unknown[]; total_paise?: number; created_at?: string; [k: string]: unknown };
export type NotificationItem = { id: number; kind: string; severity: string; title: string; body: string | null; link: string | null; created_at: string; read_at: string | null };
export type AlertSettings = Record<string, number | boolean | string | null>;

const bz = (biz: string) => `/api/sunday/b/${encodeURIComponent(biz)}`;

export const apiV2 = {
  ask: (biz: string, question: string) => post<AskResult>(`${bz(biz)}/ask`, { question }),
  memories: (biz: string, p: { q?: string; kind?: string; status?: string; limit?: number }) =>
    json<{ items: BizMemory[]; data_label?: DataLabel }>(`${bz(biz)}/memories${qs(p)}`),
  verifyMemory: (biz: string, id: number | string) => post<unknown>(`${bz(biz)}/memories/${encodeURIComponent(id)}/verify`),
  outdateMemory: (biz: string, id: number | string) => post<unknown>(`${bz(biz)}/memories/${encodeURIComponent(id)}/outdated`),
  addNote: (biz: string, subject: string, content: string) => post<unknown>(`${bz(biz)}/memories`, { kind: 'note', subject, content }),
  extractMemories: (biz: string) => post<{ written: number }>(`${bz(biz)}/memories/extract`),

  operations: (biz: string, status?: string) => json<{ items: OperationItem[] }>(`${bz(biz)}/operations${qs({ status })}`),
  operation: (biz: string, id: number) => json<OperationDetail>(`${bz(biz)}/operations/${encodeURIComponent(id)}`),
  approveOperation: (biz: string, op: Pick<OperationItem, 'id' | 'version' | 'payload_hash'>, idempotency_key: string) =>
    post<unknown>(`${bz(biz)}/operations/${encodeURIComponent(op.id)}/approve`, { expected_version: op.version, idempotency_key, expected_payload_hash: op.payload_hash }),
  rejectOperation: (biz: string, id: number, idempotency_key: string = crypto.randomUUID()) =>
    post<unknown>(`${bz(biz)}/operations/${encodeURIComponent(id)}/reject`, { idempotency_key }),
  cancelOperation: (biz: string, id: number, idempotency_key: string = crypto.randomUUID()) =>
    post<unknown>(`${bz(biz)}/operations/${encodeURIComponent(id)}/cancel`, { idempotency_key }),
  /** reminder: `text` (and optional due_at); purchase_order_draft without lines is filled from the reorder rule by the server. */
  createOperation: (biz: string, body: { kind: 'daily_report' | 'purchase_order_draft' | 'reminder'; text?: string; due_at?: string }, idempotency_key: string = crypto.randomUUID()) =>
    post<unknown>(`${bz(biz)}/operations`, { ...body, idempotency_key }),
  reports: (biz: string, kind = 'daily') => json<{ items: ReportItem[] }>(`${bz(biz)}/reports${qs({ kind })}`),
  report: (biz: string, id: number) => json<ReportItem>(`${bz(biz)}/reports/${encodeURIComponent(id)}`),
  purchaseOrders: (biz: string) => json<{ items: PurchaseOrder[] }>(`${bz(biz)}/purchase-orders`),

  notifications: (biz: string, unread = true) => json<{ items: NotificationItem[]; unread_count: number }>(`${bz(biz)}/notifications${qs({ unread: unread ? 1 : undefined })}`),
  markRead: (biz: string, id: number) => post<unknown>(`${bz(biz)}/notifications/${encodeURIComponent(id)}/read`),
  markAllRead: (biz: string) => post<unknown>(`${bz(biz)}/notifications/read-all`),
  alertSettings: (biz: string) => json<AlertSettings | { settings: AlertSettings }>(`${bz(biz)}/alert-settings`),
  saveAlertSettings: (biz: string, s: AlertSettings) => post<unknown>(`${bz(biz)}/alert-settings`, s),

  analytics: (biz: string, days: 7 | 14 | 30) => json<unknown>(`${bz(biz)}/analytics${qs({ days })}`),
};
