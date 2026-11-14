'use client';
import Link from 'next/link';
import { useParams, useRouter } from 'next/navigation';
import { useState } from 'react';
import { useAuth } from '@/components/AuthProvider';
import { ArrowLeft } from 'lucide-react';
import { api, type PredictionRow } from '@/lib/api';
import { useAsync } from '@/lib/hooks';
import { Async, Badge, Card, Disclaimer, EvidenceChips, PageHeader } from '@/components/ui';
import { formatDate, formatDateTime, formatNum, titleCase } from '@/lib/format';

function Row({ k, v, mono }: { k: string; v: React.ReactNode; mono?: boolean }) {
  return (
    <div className="grid gap-1 py-2 sm:grid-cols-[180px_1fr]">
      <dt className="text-xs font-medium text-slate-500">{k}</dt>
      <dd className={`min-w-0 break-words text-sm ${mono ? 'font-mono text-xs' : ''}`}>{v}</dd>
    </div>
  );
}

function Json({ v }: { v: unknown }) {
  if (v == null || (typeof v === 'object' && Object.keys(v as object).length === 0)) return <>—</>;
  if (typeof v !== 'object') return <>{String(v)}</>;
  return <pre className="overflow-x-auto rounded bg-slate-50 p-2 text-xs">{JSON.stringify(v, null, 2)}</pre>;
}

function Link2({ p, label }: { p: PredictionRow; label: string }) {
  return <Link href={`/predictions/${p.id}`} className="text-indigo-700 hover:underline">{label} #{p.seq} ({titleCase(p.domain)}, issued {formatDate(p.issued_as_of)})</Link>;
}

/** Manager+: record a human forecast for the same target (prediction tournament). */
function ChallengeForm({ p }: { p: PredictionRow }) {
  const { user } = useAuth();
  const router = useRouter();
  const [value, setValue] = useState('');
  const [rationale, setRationale] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const isHuman = p.model_version.startsWith('human:');
  const canChallenge = user && ['manager', 'executive'].includes(user.role) && p.origin === 'live' && !isHuman
    && p.evaluation_status === 'awaiting_outcome';
  if (!canChallenge) return null;
  const isProb = p.domain !== 'demand' && p.domain !== 'revenue';
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true); setError(null);
    try {
      const n = Number(value);
      const body = isProb ? { predicted_prob: n / 100, rationale } : { predicted_value: n, rationale };
      const res = await api.challengePrediction(p.id, body);
      router.push(`/predictions/${res.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not record the forecast.');
    } finally { setBusy(false); }
  }
  return (
    <Card title="Challenge this forecast" testId="pred-challenge">
      <form onSubmit={submit} className="space-y-3">
        <p className="text-sm text-slate-600">
          Record your own forecast for the same target ({formatDate(p.target_start)} – {formatDate(p.target_end)}). It is written to the same
          append-only ledger and scored by the same evaluator, head-to-head with the model. It cannot be edited afterwards.
        </p>
        <label className="block text-sm font-medium">
          {isProb ? 'Your probability (%)' : p.domain === 'revenue' ? 'Your forecast (INR)' : 'Your forecast (units)'}
          <input type="number" required min={0} max={isProb ? 100 : p.domain === 'revenue' ? 1000000000 : 1000000} step="any" value={value} onChange={(e) => setValue(e.target.value)}
            className="mt-1 block w-48 rounded-md border border-slate-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500" />
        </label>
        <label className="block text-sm font-medium">
          Rationale
          <textarea required minLength={5} maxLength={500} value={rationale} onChange={(e) => setRationale(e.target.value)} rows={2}
            className="mt-1 block w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500" />
        </label>
        {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
        <button type="submit" disabled={busy} className="rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50">
          {busy ? 'Recording…' : 'Record my forecast'}
        </button>
      </form>
    </Card>
  );
}

export default function PredictionDetailPage() {
  const { id } = useParams<{ id: string }>();
  const state = useAsync(() => api.prediction(id), [id]);
  const summary = useAsync(() => api.predictionSummary(), []);
  return (
    <>
      <Link href="/predictions" className="mb-3 inline-flex items-center gap-1 text-sm text-indigo-700 hover:underline"><ArrowLeft className="h-4 w-4" aria-hidden /> Predictive accountability</Link>
      <Async state={state}>
        {({ prediction: p, evidence, supersedes, superseded_by }) => (
          <div className="space-y-5">
            <PageHeader title={`Prediction #${p.seq}`} subtitle={`${titleCase(p.domain)} · ${p.entity.name}`} actions={<Badge tone={p.evaluation_status === 'evaluated' ? 'emerald' : 'amber'}>{titleCase(p.evaluation_status)}</Badge>} />
            <div className="grid gap-5 lg:grid-cols-2">
              <Card title="What was predicted" testId="pred-what">
                <dl className="divide-y divide-slate-100">
                  <Row k="Entity" v={`${p.entity.type}: ${p.entity.name}`} />
                  <Row k="Target window" v={`${formatDate(p.target_start)} – ${formatDate(p.target_end)}`} />
                  <Row k="Predicted value" v={p.predicted_value != null ? formatNum(p.predicted_value) : '—'} />
                  <Row k="Predicted probability" v={p.predicted_prob != null ? `${(p.predicted_prob * 100).toFixed(1)}%` : '—'} />
                  <Row k="Interval" v={p.interval_low != null && p.interval_high != null ? `${formatNum(p.interval_low)} – ${formatNum(p.interval_high)}${p.interval_level ? ` (${(p.interval_level * 100).toFixed(0)}%)` : ''}` : '—'} />
                  <Row k="Model version" v={p.model_version} />
                  <Row k="Origin" v={p.origin} />
                </dl>
              </Card>
              <Card title="When it was recorded" testId="pred-when">
                <dl className="divide-y divide-slate-100">
                  <Row k="Issued as of" v={formatDate(p.issued_as_of)} />
                  <Row k="Data cutoff" v={formatDate(p.data_cutoff)} />
                  <Row k="Recorded at" v={formatDateTime(p.recorded_at)} />
                </dl>
                <p className="mt-2 text-xs text-slate-500">Only data up to the cutoff was available to the model.</p>
              </Card>
            </div>

            <Card title="Outcome and score" testId="pred-outcome">
              <dl className="divide-y divide-slate-100">
                <Row k="Actual value" v={p.actual_value != null ? formatNum(p.actual_value) : 'Not yet known'} />
                <Row k="Actual outcome" v={<Json v={p.actual_outcome} />} />
                <Row k="Score (metrics)" v={<Json v={p.metrics} />} />
                <Row k="Baseline comparison" v={<Json v={p.baselines} />} />
              </dl>
            </Card>

            <ChallengeForm p={p} />

            <Card title="Evidence"><EvidenceChips evidence={evidence} />{!evidence.length && <p className="text-sm text-slate-500">No evidence attached.</p>}</Card>

            <Card title="Ledger record" testId="pred-hash">
              <dl className="divide-y divide-slate-100">
                <Row k="Hash" v={p.hash} mono />
                <Row k="Previous hash" v={p.prev_hash ?? '(genesis)'} mono />
                <Row k="Supersedes" v={supersedes ? <Link2 p={supersedes} label="Supersedes" /> : 'None'} />
                <Row k="Superseded by" v={superseded_by.length ? <ul className="space-y-1">{superseded_by.map((s) => <li key={s.id}><Link2 p={s} label="Superseded by" /></li>)}</ul> : 'None'} />
              </dl>
            </Card>
            {summary.data && <Disclaimer>{summary.data.disclaimer}</Disclaimer>}
          </div>
        )}
      </Async>
    </>
  );
}
