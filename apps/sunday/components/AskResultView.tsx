'use client';
import { useState } from 'react';
import { DataTable } from '@/components/AnalyticsPanel';
import { EvidenceChips } from '@/components/EvidenceChips';
import { MemoryBadge } from '@/components/MemoryBadge';
import { Badge, Card } from '@/components/ui';
import type { AskResult } from '@/lib/api';
import { answerLines, pivotFigures, sentenceCase, type Fig } from '@/lib/display';
import { dataLabelText, formatFigure, languageLabel, methodLabel } from '@/lib/sunday';

const EVIDENCE_SHOWN = 8;

function FigValue({ f, big = false }: { f: Fig; big?: boolean }) {
  const v = formatFigure(f);
  const tight = v.unit === '%';
  return (
    <span className={`k-num ${big ? 'text-base font-semibold tracking-tight text-fog-100' : ''}`}>
      {v.value}{v.unit ? <span className={`${tight ? '' : 'ml-1'} text-xs font-normal text-fog-500`}>{v.unit}</span> : null}
    </span>
  );
}

/** One answer. For a "clarify" answer (Kaira did not guess) each reading is a button that asks its own question again. */
export function AskResultView({ r, onAsk, disabled = false }: { r: AskResult; onAsk?: (question: string) => void; disabled?: boolean }) {
  const [allEvidence, setAllEvidence] = useState(false);
  const synth = dataLabelText(r.data_label);
  const lang = languageLabel(r.language);
  const options = r.intent === 'clarify' ? r.clarification?.options ?? [] : [];
  const { lead, rest } = answerLines(r.answer);
  const figs = pivotFigures(r.figures ?? []);
  const evidence = r.evidence ?? [];
  const shownEvidence = allEvidence ? evidence : evidence.slice(0, EVIDENCE_SHOWN);
  return (
    <Card className="space-y-5 sm:p-6">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 text-xs text-fog-500">
        <Badge tone={r.method === 'deterministic' ? 'green' : 'blue'}>{methodLabel(r.method)}</Badge>
        {r.intent && <span>Intent: {r.intent === 'clarify' ? 'needs clarification' : r.intent.replace(/_/g, ' ')}</span>}
        {lang && <span data-testid="ask-language">Question read as {lang}</span>}
      </div>

      <div className="space-y-2 break-words">
        {lead && <p className="text-[0.975rem] font-medium leading-relaxed text-fog-100">{lead}</p>}
        {rest.map((l, i) => <p key={i} className="text-sm leading-relaxed text-fog-300">{l}</p>)}
      </div>

      {options.length > 0 && (
        <div role="group" aria-label="Which did you mean?" className="space-y-2" data-testid="clarify-options">
          <p className="text-xs text-fog-500">Which did you mean? Choose one to ask it.</p>
          <div className="grid gap-2 sm:grid-cols-2">
            {options.map((o) => (
              <button key={`${o.intent}-${o.question}`} type="button" disabled={disabled || !onAsk} onClick={() => onAsk?.(o.question)}
                className="k-inset k-trans px-3.5 py-2.5 text-left text-sm text-fog-100 hover:border-glow/45 hover:bg-glow/[0.06] disabled:opacity-50">
                <span className="block font-medium">{o.label}</span>
                <span className="mt-0.5 block text-xs text-fog-500">&ldquo;{o.question}&rdquo;</span>
              </button>
            ))}
          </div>
        </div>
      )}

      {figs.plain.length > 0 && (
        <dl className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-4">
          {figs.plain.map((f, i) => (
            <div key={i} className="k-inset min-w-0 px-3 py-2.5">
              <dt className="break-words text-xs text-fog-500">{sentenceCase(f.label)}</dt>
              <dd className="mt-0.5"><FigValue f={f} big /></dd>
            </div>
          ))}
        </dl>
      )}
      {figs.table && (
        <div className="k-inset px-3.5 py-3">
          <DataTable caption="Figures by item" cols={[{ header: 'Item' }, ...figs.table.metrics.map((m) => ({ header: sentenceCase(m), right: true }))]}
            rows={figs.table.rows.map((row) => ({ key: row.subject, cells: [row.subject, ...row.cells.map((c, i) => (c ? <FigValue key={i} f={c} /> : <span key={i} className="text-fog-600">—</span>))] }))} />
        </div>
      )}

      {r.uncertainty && (
        <p className="rounded-r-k-sm border-l-2 border-amberx/60 bg-amberx/[0.05] px-3.5 py-2.5 text-sm leading-relaxed text-amberx">Not certain: {r.uncertainty}</p>
      )}

      {r.memories?.length > 0 && (
        <div>
          <h3 className="k-label mb-2">Remembered facts used</h3>
          <ul className="k-inset k-rows px-3.5">
            {r.memories.map((m) => (
              <li key={m.id} className="py-2.5 text-sm">
                <div className="mb-1 flex flex-wrap items-center gap-2"><MemoryBadge status={m.status} /><span className="text-xs text-fog-500">{m.subject}</span></div>
                <p className="break-words text-fog-200">{m.content}</p>
              </li>
            ))}
          </ul>
        </div>
      )}

      {evidence.length > 0 && (
        <div>
          <h3 className="k-label mb-2">Evidence</h3>
          <EvidenceChips items={shownEvidence} />
          {evidence.length > EVIDENCE_SHOWN && (
            <button type="button" onClick={() => setAllEvidence((v) => !v)} aria-expanded={allEvidence}
              className="k-trans -ml-2 mt-2 rounded-k-sm px-2 py-1 text-xs text-glow-soft hover:bg-white/[0.05]">
              {allEvidence ? 'Show fewer' : `Show all ${evidence.length} records`}
            </button>
          )}
        </div>
      )}

      {synth && <p className="border-t border-white/[0.07] pt-4 text-xs text-fog-500">{synth}</p>}
    </Card>
  );
}
