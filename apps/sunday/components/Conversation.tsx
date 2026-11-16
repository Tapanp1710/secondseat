'use client';
import { useState } from 'react';
import { Badge } from './ui';
import type { Txn, Utterance } from '@/lib/api';
import { evidenceTime, formatPaiseShort, formatQty } from '@/lib/format';
import { displaySpeaker, transcriptWindow } from '@/lib/sunday';
import { isAmbiguous, offerWho, originInfo, speakerExplain } from '@/lib/transcript';

const ROLE_LABEL = { shopkeeper: 'Shopkeeper', customer: 'Customer', unknown: 'Unknown', participant: 'Participant' } as const;
const ROLE_TONE = { shopkeeper: 'blue', customer: 'green', unknown: 'slate', participant: 'slate' } as const;

/** Lines rendered at once; earlier ones stay behind a button so a long meeting does not freeze the page. */
export const TRANSCRIPT_LIMIT = 200;

export function TranscriptList({ items, partial, emptyHint, showRoleLabels = true, limit = TRANSCRIPT_LIMIT }: { items: Utterance[]; partial?: string; emptyHint: string; showRoleLabels?: boolean; limit?: number }) {
  const [expanded, setExpanded] = useState(false);
  const win = transcriptWindow(items.length, limit, expanded);
  return (
    <div role="log" aria-live="polite" aria-label="Live transcript" className="max-h-96 space-y-2 overflow-y-auto">
      {items.length === 0 && !partial && <p className="text-sm text-fog-500">{emptyHint}</p>}
      {win.hidden > 0 && <button type="button" className="text-xs text-glow-soft hover:underline" onClick={() => setExpanded(true)}>Show {win.hidden} earlier line{win.hidden === 1 ? '' : 's'}</button>}
      {items.slice(win.start).map((u) => {
        const o = originInfo(u.transcript_origin);
        const label = showRoleLabels ? ROLE_LABEL[u.speaker_role] ?? 'Unknown' : displaySpeaker(u.speaker_label);
        const unknown = showRoleLabels && u.speaker_role === 'unknown';
        const conf = u.speaker_confidence !== null && u.speaker_confidence !== undefined ? Math.round(u.speaker_confidence * 100) : null;
        return (
          <div key={u.id} className="rounded-lg bg-ink-900 px-3 py-2 text-sm">
            <div className="mb-1 flex flex-wrap items-center gap-2 text-xs text-fog-500">
              <Badge tone={ROLE_TONE[u.speaker_role] ?? 'slate'} title={showRoleLabels ? speakerExplain(u.speaker_role, u.speaker_confidence) : undefined}>{label}{showRoleLabels && conf !== null ? ` · ${conf}%` : ''}</Badge>
              {conf !== null && <span title="Speaker match confidence (demo-grade)">{conf}% sure</span>}
              <span>{evidenceTime(u.start_ms, u.created_at)}</span>
              <Badge tone={o.tone} title={o.hint}>{o.label}</Badge>
            </div>
            <p className="break-words">{u.text}</p>
            {unknown && <p className="mt-1 text-xs text-fog-500">Unknown: voice not confidently matched, so Sunday does not guess who spoke.</p>}
          </div>
        );
      })}
      {partial && <p className="px-3 text-sm italic text-fog-500">{partial}…</p>}
    </div>
  );
}

const TXN_TONE: Record<string, 'amber' | 'green' | 'red' | 'slate' | 'blue'> = {
  NEGOTIATING: 'amber', AGREED: 'green', COMPLETED: 'green', REJECTED: 'red', CANCELLED: 'red', PENDING: 'slate',
};

export function TxnCards({ txns }: { txns: Txn[] }) {
  if (!txns.length) return <p className="text-sm text-fog-500">No negotiation detected yet.</p>;
  return (
    <ul className="space-y-3">
      {txns.map((t) => {
        const amb = isAmbiguous(t);
        return (
          <li key={t.id} className={`rounded-lg border p-3 ${amb ? 'border-dashed border-amberx/60 bg-amberx/5' : 'border-ink-700 bg-ink-900'}`} data-ambiguous={amb || undefined}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-sm text-fog-100">{t.product_name} · {formatQty(t.qty_milli, t.unit)}</span>
              <span className="flex flex-wrap items-center gap-2">
                {amb && <Badge tone="amber" title="Sunday is not sure about some details. A person must decide.">Ambiguous: needs your decision</Badge>}
                <Badge tone={TXN_TONE[t.state] ?? 'slate'}>{t.state}</Badge>
              </span>
            </div>
            {t.offers.length > 0 && (
              <ol className="mt-2 space-y-1 text-sm" aria-label="Offers timeline">
                {t.offers.map((o, i) => (
                  <li key={i} className="flex flex-wrap items-baseline gap-x-2">
                    <span className={`w-24 shrink-0 text-xs ${o.by === 'customer' ? 'text-okx' : 'text-glow-soft'}`}>{offerWho(o)} offered</span>
                    <span className="text-fog-100">{formatPaiseShort(o.price_paise)}</span>
                    <span className="text-xs text-fog-500">{o.basis === 'total' ? 'total' : 'per unit'}{i === t.offers.length - 1 && t.state === 'NEGOTIATING' ? ' · latest, not agreed' : ''}</span>
                  </li>
                ))}
              </ol>
            )}
            {t.agreed_price_paise !== null && <p className="mt-1 text-xs text-fog-300">Agreed {formatPaiseShort(t.agreed_price_paise)} {t.price_basis ? `(${t.price_basis.replace('_', ' ')})` : ''}</p>}
            {t.confidence !== null && t.confidence !== undefined && <p className="mt-1 text-xs text-fog-500">Confidence {Math.round(t.confidence * 100)}%</p>}
            {t.uncertainty.length > 0 && (
              <ul className="mt-2 list-inside list-disc text-xs text-amberx">{t.uncertainty.map((u, i) => <li key={i}>{u}</li>)}</ul>
            )}
          </li>
        );
      })}
    </ul>
  );
}
