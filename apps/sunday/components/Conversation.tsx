'use client';
import { Badge } from './ui';
import type { Txn, Utterance } from '@/lib/api';
import { formatMs, formatPaiseShort, formatQty } from '@/lib/format';

const ROLE_LABEL = { shopkeeper: 'Shopkeeper', customer: 'Customer', unknown: 'Unknown', participant: 'Participant' } as const;
const ROLE_TONE = { shopkeeper: 'blue', customer: 'green', unknown: 'slate', participant: 'slate' } as const;

export function TranscriptList({ items, partial, emptyHint, showRoleLabels = true }: { items: Utterance[]; partial?: string; emptyHint: string; showRoleLabels?: boolean }) {
  return (
    <div role="log" aria-live="polite" aria-label="Live transcript" className="max-h-96 space-y-2 overflow-y-auto">
      {items.length === 0 && !partial && <p className="text-sm text-fog-500">{emptyHint}</p>}
      {items.map((u) => {
        const scripted = u.transcript_origin === 'typed' || u.transcript_origin === 'demo_script';
        const label = showRoleLabels ? ROLE_LABEL[u.speaker_role] ?? 'Unknown' : u.speaker_label;
        return (
          <div key={u.id} className="rounded-lg bg-ink-900 px-3 py-2 text-sm">
            <div className="mb-1 flex flex-wrap items-center gap-2 text-xs text-fog-500">
              <Badge tone={ROLE_TONE[u.speaker_role] ?? 'slate'}>{label}</Badge>
              {u.speaker_confidence !== null && u.speaker_confidence !== undefined && <span title="Speaker match confidence (demo-grade)">{Math.round(u.speaker_confidence * 100)}% sure</span>}
              <span>{formatMs(u.start_ms)}</span>
              {scripted && <Badge tone="amber" title="This line was typed, not heard">typed</Badge>}
            </div>
            <p>{u.text}</p>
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
      {txns.map((t) => (
        <li key={t.id} className="rounded-lg border border-ink-700 bg-ink-900 p-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-sm text-fog-100">{t.product_name} · {formatQty(t.qty_milli, t.unit)}</span>
            <Badge tone={TXN_TONE[t.state] ?? 'slate'}>{t.state}</Badge>
          </div>
          {t.offers.length > 0 && (
            <p className="mt-2 text-sm" aria-label="Offers timeline">
              {t.offers.map((o, i) => (
                <span key={i}>
                  {i > 0 && <span className="px-1.5 text-fog-600" aria-hidden>→</span>}
                  <span className={o.by === 'customer' ? 'text-okx' : 'text-glow-soft'} title={`${o.by}, ${o.basis === 'total' ? 'total' : 'per unit'}`}>{formatPaiseShort(o.price_paise)}</span>
                </span>
              ))}
            </p>
          )}
          {t.agreed_price_paise !== null && <p className="mt-1 text-xs text-fog-500">Agreed {formatPaiseShort(t.agreed_price_paise)} {t.price_basis ? `(${t.price_basis.replace('_', ' ')})` : ''}</p>}
          {t.uncertainty.length > 0 && (
            <ul className="mt-2 list-inside list-disc text-xs text-amberx">{t.uncertainty.map((u, i) => <li key={i}>{u}</li>)}</ul>
          )}
        </li>
      ))}
    </ul>
  );
}
