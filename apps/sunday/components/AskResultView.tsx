'use client';
import { EvidenceChips } from '@/components/EvidenceChips';
import { MemoryBadge } from '@/components/MemoryBadge';
import { Badge, Card } from '@/components/ui';
import type { AskResult } from '@/lib/api';
import { dataLabelText, formatFigure, languageLabel, methodLabel } from '@/lib/sunday';

/** One answer. For a "clarify" answer (Sunday did not guess) each reading is a button that asks its own question again. */
export function AskResultView({ r, onAsk, disabled = false }: { r: AskResult; onAsk?: (question: string) => void; disabled?: boolean }) {
  const synth = dataLabelText(r.data_label);
  const lang = languageLabel(r.language);
  const options = r.intent === 'clarify' ? r.clarification?.options ?? [] : [];
  return (
    <Card className="space-y-4">
      {synth && <p className="rounded-lg border border-amberx/40 bg-amberx/10 px-3 py-2 text-xs text-amberx">{synth}</p>}
      <p className="whitespace-pre-line break-words text-fog-100">{r.answer}</p>
      {options.length > 0 && (
        <div role="group" aria-label="Which did you mean?" className="space-y-2" data-testid="clarify-options">
          <p className="text-xs text-fog-500">Which did you mean? Choose one to ask it.</p>
          <div className="flex flex-wrap gap-2">
            {options.map((o) => (
              <button key={`${o.intent}-${o.question}`} type="button" disabled={disabled || !onAsk} onClick={() => onAsk?.(o.question)}
                className="rounded-lg border border-glow/50 bg-ink-900 px-3 py-2 text-left text-sm text-fog-100 hover:bg-ink-800 disabled:opacity-50">
                <span className="block">{o.label}</span>
                <span className="block text-xs text-fog-500">&ldquo;{o.question}&rdquo;</span>
              </button>
            ))}
          </div>
        </div>
      )}
      {r.figures?.length > 0 && (
        <dl className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {r.figures.map((f, i) => {
            const v = formatFigure(f);
            return (
              <div key={i} className="min-w-0 rounded-lg bg-ink-900 px-3 py-2">
                <dt className="break-words text-xs text-fog-500">{f.label}</dt>
                <dd className="text-lg text-fog-100">{v.value}{v.unit ? <span className="ml-1 text-xs text-fog-500">{v.unit}</span> : null}</dd>
              </div>
            );
          })}
        </dl>
      )}
      {r.evidence?.length > 0 && <div><h3 className="mb-1 text-xs text-fog-500">Evidence</h3><EvidenceChips items={r.evidence} /></div>}
      {r.memories?.length > 0 && (
        <div>
          <h3 className="mb-1 text-xs text-fog-500">Remembered facts used</h3>
          <ul className="space-y-2">
            {r.memories.map((m) => (
              <li key={m.id} className="rounded-lg bg-ink-900 px-3 py-2 text-sm">
                <div className="mb-1 flex flex-wrap items-center gap-2"><MemoryBadge status={m.status} /><span className="text-xs text-fog-500">{m.subject}</span></div>
                <p className="break-words">{m.content}</p>
              </li>
            ))}
          </ul>
        </div>
      )}
      {r.uncertainty && <p className="rounded-lg border border-dashed border-amberx/60 px-3 py-2 text-sm text-amberx">Not certain: {r.uncertainty}</p>}
      <div className="flex flex-wrap items-center gap-2 text-xs text-fog-500">
        <Badge tone={r.method === 'deterministic' ? 'green' : 'blue'}>{methodLabel(r.method)}</Badge>
        {r.intent && <span>Intent: {r.intent === 'clarify' ? 'needs clarification' : r.intent.replace(/_/g, ' ')}</span>}
        {lang && <span data-testid="ask-language">Question read as {lang}</span>}
      </div>
    </Card>
  );
}
