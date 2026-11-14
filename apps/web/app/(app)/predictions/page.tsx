'use client';
import Link from 'next/link';
import { useEffect, useState } from 'react';
import { CheckCircle2, ShieldAlert } from 'lucide-react';
import { api, type PredictionDomain, type PredictionSummary, type VerifyResult } from '@/lib/api';
import { useAsync } from '@/lib/hooks';
import { useAuth } from '@/components/AuthProvider';
import { Async, Badge, Card, Disclaimer, ErrorBox, Pager, PageHeader, Select, TableWrap } from '@/components/ui';
import { CalibrationChart, LineSeries } from '@/components/charts';
import { formatDate, formatDateTime, formatNum, titleCase } from '@/lib/format';

function num(v: number | undefined): string {
  if (v === undefined || v === null) return '—';
  // Large values (e.g. revenue errors in INR) read better grouped and without spurious decimals.
  if (Math.abs(v) >= 1000) return Math.round(v).toLocaleString('en-IN');
  return Number.isInteger(v) ? String(v) : v.toFixed(3);
}

const VERDICT: Record<string, { text: string; cls: string }> = {
  model_better: { text: 'Model beats the best simple baseline', cls: 'border-emerald-200 bg-emerald-50 text-emerald-900' },
  baseline_better: { text: 'A simple baseline beats the model', cls: 'border-red-200 bg-red-50 text-red-900' },
  no_material_difference: { text: 'No material difference from the best baseline', cls: 'border-amber-200 bg-amber-50 text-amber-900' },
  insufficient_data: { text: 'Not enough evaluated forecasts to judge', cls: 'border-slate-200 bg-slate-50 text-slate-700' },
};

function Assessment({ d }: { d: PredictionDomain }) {
  const a = d.assessment;
  if (!a) return null;
  const v = VERDICT[a.verdict] ?? VERDICT.insufficient_data;
  const skill = a.skill_vs_best_baseline;
  return (
    <div className={`mb-3 rounded-md border p-3 text-sm ${v.cls}`} data-testid={`assessment-${d.domain}`} data-verdict={a.verdict}>
      <p className="font-medium">
        {v.text}
        {a.small_sample && (
          <span className="ml-2 rounded border border-slate-300 bg-white px-1.5 py-0.5 text-xs font-medium text-slate-700" data-testid={`small-sample-${d.domain}`}>
            Insufficient evidence: small sample
          </span>
        )}
      </p>
      <p className="text-xs opacity-80">
        On {a.metric.toUpperCase()}{a.best_baseline ? ` vs ${titleCase(a.best_baseline)}` : ''}
        {skill != null ? ` · skill ${(skill * 100).toFixed(1)}% (positive = model better)` : ''}
        {d.sample_note ? ` · ${d.sample_note}` : ''}
      </p>
      {d.drift && d.drift.status !== 'insufficient_data' && (
        <p className="mt-1 text-xs" data-testid={`drift-${d.domain}`}>
          Drift check: skill {d.drift.earlier.skill != null ? `${(d.drift.earlier.skill * 100).toFixed(1)}%` : '—'} (n={d.drift.earlier.n}, to {formatDate(d.drift.earlier.to)})
          {' → '}{d.drift.later.skill != null ? `${(d.drift.later.skill * 100).toFixed(1)}%` : '—'} (n={d.drift.later.n}) · <strong>{titleCase(d.drift.status)}</strong>
        </p>
      )}
      {d.calibration_error != null && <p className="mt-1 text-xs">Expected calibration error: {(d.calibration_error * 100).toFixed(1)} percentage points.</p>}
    </div>
  );
}

function DomainCard({ d }: { d: PredictionDomain }) {
  const baselineNames = Object.keys(d.baselines);
  const metrics = d.metric_names.length ? d.metric_names : Object.keys(d.model);
  return (
    <Card title={d.label} testId={`domain-${d.domain}`}>
      <dl className="mb-4 grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
        <div><dt className="text-xs text-slate-500">Predictions</dt><dd className="font-semibold">{formatNum(d.predictions)}</dd></div>
        <div><dt className="text-xs text-slate-500">Evaluated</dt><dd className="font-semibold">{formatNum(d.evaluated)}</dd></div>
        <div><dt className="text-xs text-slate-500">Awaiting outcome</dt><dd className="font-semibold">{formatNum(d.awaiting_outcome)}</dd></div>
        <div><dt className="text-xs text-slate-500">Sample size</dt><dd className="font-semibold">n = {formatNum(d.evaluated)}</dd></div>
      </dl>
      <Assessment d={d} />
      {d.by_model_version && d.by_model_version.length > 1 && (
        <div className="mb-3 overflow-x-auto" data-testid={`versions-${d.domain}`}>
          <p className="mb-1 text-xs font-medium text-slate-600">By model version (each scored against the same best baseline; earlier versions are never rewritten)</p>
          <table className="min-w-full text-xs">
            <thead><tr><th className="th">Version</th><th className="th text-right">Evaluated</th><th className="th text-right">Model {d.by_model_version[0].metric.toUpperCase()}</th>
              <th className="th text-right">{titleCase(d.by_model_version[0].best_baseline ?? 'baseline')}</th><th className="th">Targets</th></tr></thead>
            <tbody className="divide-y divide-slate-100">
              {d.by_model_version.map((v) => (
                <tr key={v.model_version}><td className="td font-mono">{v.model_version}</td><td className="td text-right">{formatNum(v.evaluated)}</td>
                  <td className="td text-right tabular-nums">{v.model ?? '—'}</td><td className="td text-right tabular-nums">{v.baseline ?? '—'}</td>
                  <td className="td whitespace-nowrap">{formatDate(v.from)} – {formatDate(v.to)}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="mb-3 text-xs text-slate-500">
        Evaluation period: {d.evaluation_period ? `${formatDate(d.evaluation_period.from)} – ${formatDate(d.evaluation_period.to)}` : 'no evaluated predictions yet'}
      </p>
      {metrics.length > 0 ? (
        <TableWrap>
          <thead><tr><th className="th">Metric</th><th className="th">Model</th>{baselineNames.map((b) => <th key={b} className="th">{titleCase(b)}</th>)}</tr></thead>
          <tbody className="divide-y divide-slate-100">
            {metrics.map((m) => (
              <tr key={m}><td className="td font-medium">{titleCase(m)}</td><td className="td font-semibold text-indigo-700">{num(d.model[m])}</td>{baselineNames.map((b) => <td key={b} className="td">{num(d.baselines[b]?.[m])}</td>)}</tr>
            ))}
          </tbody>
        </TableWrap>
      ) : <p className="text-sm text-slate-500">No metrics yet — nothing has been evaluated.</p>}
      <div className="mt-5 grid gap-5 lg:grid-cols-2">
        {d.calibration && d.calibration.length > 0 && (
          <div><h3 className="mb-1 text-xs font-semibold uppercase text-slate-500">Calibration (predicted vs observed)</h3><CalibrationChart bins={d.calibration} /></div>
        )}
        {d.error_trend.length > 0 && (
          <div><h3 className="mb-1 text-xs font-semibold uppercase text-slate-500">Weekly error: model vs best baseline</h3>
            <LineSeries label={`${d.label} weekly error trend`} data={d.error_trend} xKey="week" height={260} series={[{ key: 'model', name: 'Model' }, { key: 'best_baseline', name: 'Best baseline', color: '#94a3b8' }]} />
          </div>
        )}
      </div>
    </Card>
  );
}

function Integrity({ s }: { s: PredictionSummary }) {
  const [result, setResult] = useState<VerifyResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const ok = result ? result.verified : s.ledger.chain_verified;
  const problems = result ? result.problems.length : s.ledger.problems;
  async function verify() {
    setBusy(true); setErr(null);
    try { setResult(await api.verifyLedger()); } catch (e) { setErr(e instanceof Error ? e.message : 'Verification failed'); } finally { setBusy(false); }
  }
  return (
    <Card title="Ledger integrity" testId="ledger">
      <div className="flex flex-wrap items-center gap-3">
        <span data-testid="chain-badge" className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-sm font-medium ring-1 ring-inset ${ok ? 'bg-emerald-50 text-emerald-800 ring-emerald-200' : 'bg-red-50 text-red-800 ring-red-200'}`}>
          {ok ? <CheckCircle2 className="h-4 w-4" aria-hidden /> : <ShieldAlert className="h-4 w-4" aria-hidden />}
          {ok ? 'Chain verified' : `Chain broken (${problems} problem${problems === 1 ? '' : 's'})`}
        </span>
        <span className="text-sm text-slate-600">{formatNum(result?.predictions ?? s.ledger.predictions)} predictions · {formatNum(result?.evaluations ?? s.ledger.evaluations)} evaluations</span>
        <span className="text-xs text-slate-400">{result ? 'Just re-verified' : s.ledger.verified_at ? `Last verified ${formatDateTime(s.ledger.verified_at)}` : 'Not yet verified'}</span>
        <button className="btn-secondary ml-auto" onClick={verify} disabled={busy}>{busy ? 'Verifying…' : 'Verify now'}</button>
      </div>
      <p className="mt-2 text-xs text-slate-500">The ledger is append-only and hash-chained: each record includes the hash of the one before it.</p>
      {result && result.problems.length > 0 && (
        <ul className="mt-3 list-disc pl-5 text-sm text-red-700">{result.problems.map((p, i) => <li key={i}>{p.ledger} #{p.seq}: {p.problem}</li>)}</ul>
      )}
      {err && <div className="mt-3"><ErrorBox error={{ message: err }} /></div>}
    </Card>
  );
}

const LIMIT = 25;
function History({ domains }: { domains: PredictionDomain[] }) {
  const [domain, setDomain] = useState('');
  const [status, setStatus] = useState('');
  const [offset, setOffset] = useState(0);
  useEffect(() => setOffset(0), [domain, status]);
  const state = useAsync(() => api.predictions({ domain, status, limit: LIMIT, offset }), [domain, status, offset]);
  return (
    <Card title="Prediction history" testId="history">
      <div className="mb-4 grid max-w-lg gap-3 sm:grid-cols-2">
        <Select label="Domain" value={domain} onChange={setDomain} options={[{ value: '', label: 'All domains' }, ...domains.map((d) => ({ value: d.domain, label: d.label }))]} />
        <Select label="Status" value={status} onChange={setStatus} options={[{ value: '', label: 'All statuses' }, { value: 'evaluated', label: 'Evaluated' }, { value: 'awaiting_outcome', label: 'Awaiting outcome' }, { value: 'awaiting_evaluation', label: 'Awaiting evaluation' }]} />
      </div>
      <Async state={state} isEmpty={(d) => d.items.length === 0}>
        {(d) => (
          <>
            <TableWrap>
              <thead><tr><th className="th">#</th><th className="th">Domain</th><th className="th">Entity</th><th className="th">Issued as of</th><th className="th">Target window</th><th className="th">Predicted</th><th className="th">Actual</th><th className="th">Status</th></tr></thead>
              <tbody className="divide-y divide-slate-100">
                {d.items.map((p) => (
                  <tr key={p.id} data-testid="prediction-row" className="hover:bg-slate-50">
                    <td className="td"><Link href={`/predictions/${p.id}`} className="font-medium text-indigo-700 hover:underline">#{p.seq}</Link></td>
                    <td className="td">{titleCase(p.domain)}</td><td className="td">{p.entity.name}</td>
                    <td className="td whitespace-nowrap">{formatDate(p.issued_as_of)}</td>
                    <td className="td whitespace-nowrap">{formatDate(p.target_start)} – {formatDate(p.target_end)}</td>
                    <td className="td">{p.predicted_prob != null ? `${(p.predicted_prob * 100).toFixed(0)}%` : formatNum(p.predicted_value)}</td>
                    <td className="td">{p.actual_value != null ? formatNum(p.actual_value) : '—'}</td>
                    <td className="td"><Badge tone={p.evaluation_status === 'evaluated' ? 'emerald' : 'amber'}>{titleCase(p.evaluation_status)}</Badge></td>
                  </tr>
                ))}
              </tbody>
            </TableWrap>
            <Pager offset={offset} limit={LIMIT} total={d.total} onChange={setOffset} />
          </>
        )}
      </Async>
    </Card>
  );
}

export default function PredictionsPage() {
  const state = useAsync(() => api.predictionSummary(), []);
  const { user } = useAuth();
  const [runMsg, setRunMsg] = useState<string | null>(null);
  async function run(domain: string) {
    try { const r = await api.runPredictions(domain); setRunMsg(`Issued ${r.created} live forecast(s) for ${titleCase(domain)}.`); state.reload(); }
    catch (e) { setRunMsg(e instanceof Error ? e.message : 'Failed'); }
  }
  return (
    <>
      <PageHeader title="Predictive accountability" subtitle="Forecasts are recorded before outcomes are known, then scored independently against simple baselines." />
      <Async state={state}>
        {(s) => (
          <div className="space-y-5">
            <Disclaimer>{s.disclaimer}</Disclaimer>
            <Integrity s={s} />
            {user?.role === 'executive' && s.domains.length > 0 && (
              <Card title="Issue live forecasts (executive)">
                <div className="flex flex-wrap items-center gap-2">
                  {s.domains.map((d) => <button key={d.domain} className="btn-secondary" onClick={() => run(d.domain)}>Run {d.label}</button>)}
                </div>
                {runMsg && <p role="status" className="mt-2 text-sm text-slate-600">{runMsg}</p>}
              </Card>
            )}
            {s.domains.length === 0 ? <Card><p className="text-sm text-slate-500">No prediction domains reported yet.</p></Card> : (
              <div className="space-y-5">{s.domains.map((d) => <DomainCard key={d.domain} d={d} />)}</div>
            )}
            <Card title="Prediction tournament: people vs the model" testId="tournament">
              <p className="mb-3 text-sm text-slate-600">
                Managers can challenge any open live forecast from its detail page. Both are scored on exactly the same target by the same
                evaluator; nobody can pick an easier target.
              </p>
              {!s.tournament?.length ? (
                <p className="text-sm text-slate-500">No human forecasts have been recorded yet.</p>
              ) : (
                <TableWrap>
                  <thead><tr><th className="th">Forecaster</th><th className="th">Domain</th><th className="th">Forecasts</th><th className="th">Scored head-to-head</th><th className="th">Human</th><th className="th">Model (same targets)</th><th className="th">Awaiting outcome</th></tr></thead>
                  <tbody className="divide-y divide-slate-100">
                    {s.tournament.map((t) => (
                      <tr key={`${t.forecaster}-${t.domain}`}>
                        <td className="td">{t.forecaster}</td><td className="td">{titleCase(t.domain)}</td><td className="td">{t.forecasts}</td>
                        <td className="td">{t.evaluated_head_to_head}</td>
                        <td className="td">{t.human == null ? '—' : `${t.metric} ${t.human}`}</td>
                        <td className="td">{t.model == null ? '—' : `${t.metric} ${t.model}`}</td>
                        <td className="td">{t.awaiting_outcome}</td>
                      </tr>
                    ))}
                  </tbody>
                </TableWrap>
              )}
            </Card>
            <History domains={s.domains} />
          </div>
        )}
      </Async>
    </>
  );
}
