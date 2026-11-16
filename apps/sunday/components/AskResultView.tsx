'use client';
import { EvidenceChips } from '@/components/EvidenceChips';
import { MemoryBadge } from '@/components/MemoryBadge';
import { Badge, Card } from '@/components/ui';
import type { AskResult } from '@/lib/api';
import { dataLabelText, methodLabel } from '@/lib/sunday';

export function AskResultView({ r }: { r: AskResult }) {
  const synth = dataLabelText(r.data_label);
  return (
    <Card className="space-y-4">
      {synth && <p className="rounded-lg border border-amberx/40 bg-amberx/10 px-3 py-2 text-xs text-amberx">{synth}</p>}
      <p className="whitespace-pre-line break-words text-fog-100">{r.answer}</p>
      {r.figures?.length > 0 && (
        <dl className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {r.figures.map((f, i) => (
            <div key={i} className="rounded-lg bg-ink-900 px-3 py-2">
              <dt className="text-xs text-fog-500">{f.label}</dt>
              <dd className="text-lg text-fog-100">{String(f.value)}{f.unit ? <span className="ml-1 text-xs text-fog-500">{f.unit}</span> : null}</dd>
            </div>
          ))}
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
        {r.intent && <span>Intent: {r.intent.replace(/_/g, ' ')}</span>}
      </div>
    </Card>
  );
}
