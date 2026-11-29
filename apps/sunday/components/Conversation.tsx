'use client';
import { Fragment, useState } from 'react';
import { Badge } from './ui';
import type { Txn, Utterance } from '@/lib/api';
import { evidenceTime, formatPaiseShort, formatQty } from '@/lib/format';
import { displaySpeaker, transcriptWindow } from '@/lib/sunday';
import { isAmbiguous, offerWho, originInfo, speakerExplain } from '@/lib/transcript';

const ROLE_LABEL = { shopkeeper: 'Shopkeeper', customer: 'Customer', unknown: 'Unknown', participant: 'Participant' } as const;
// Speakers are told apart by a quiet tint only; the name is always written out.
const ROLE_TEXT_CLS = { shopkeeper: 'text-glow-soft', customer: 'text-fog-100', unknown: 'text-fog-500 italic', participant: 'text-fog-100' } as const;

/** Lines rendered at once; earlier ones stay behind a button so a long meeting does not freeze the page. */
export const TRANSCRIPT_LIMIT = 200;

export function TranscriptList({ items, partial, emptyHint, showRoleLabels = true, limit = TRANSCRIPT_LIMIT }: { items: Utterance[]; partial?: string; emptyHint: string; showRoleLabels?: boolean; limit?: number }) {
  const [expanded, setExpanded] = useState(false);
  const win = transcriptWindow(items.length, limit, expanded);
  return (
    <div role="log" aria-live="polite" aria-label="Live transcript" className="-mx-1 max-h-96 overflow-y-auto px-1">
      {items.length === 0 && !partial && <p className="py-2 text-sm text-fog-500">{emptyHint}</p>}
      {win.hidden > 0 && <button type="button" className="mb-1 text-xs text-glow-soft hover:underline" onClick={() => setExpanded(true)}>Show {win.hidden} earlier line{win.hidden === 1 ? '' : 's'}</button>}
      <div className="k-rows">
        {items.slice(win.start).map((u) => {
          const o = originInfo(u.transcript_origin);
          const label = showRoleLabels ? ROLE_LABEL[u.speaker_role] ?? 'Unknown' : displaySpeaker(u.speaker_label);
          const unknown = showRoleLabels && u.speaker_role === 'unknown';
          // a voice match only means something for heard lines; a typed line carries the role the person chose
          const conf = o.heard && u.speaker_confidence !== null && u.speaker_confidence !== undefined ? Math.round(u.speaker_confidence * 100) : null;
          const tint = showRoleLabels ? ROLE_TEXT_CLS[u.speaker_role] ?? 'text-fog-100' : 'text-fog-100';
          return (
            <div key={u.id} className="py-2.5">
              <div className="flex flex-wrap items-baseline gap-x-2 text-xs">
                <span className={`font-medium ${tint}`} title={showRoleLabels ? speakerExplain(u.speaker_role, u.speaker_confidence) : undefined}>{label}</span>
                {conf !== null && <span className="text-fog-600" title="Speaker match confidence (demo-grade)">{conf}% match</span>}
                <span className="k-num text-fog-500">{evidenceTime(u.start_ms, u.created_at)}</span>
                <span className="ml-auto text-2xs text-fog-600" title={o.hint}>{o.label}</span>
              </div>
              <p className="mt-0.5 break-words text-sm leading-relaxed text-fog-100">{u.text}</p>
              {unknown && <p className="mt-1 text-xs text-fog-500">Unknown: voice not confidently matched, so Kaira does not guess who spoke.</p>}
            </div>
          );
        })}
      </div>
      {partial && <p className="py-2 text-sm italic text-fog-500">{partial}…</p>}
    </div>
  );
}

// One state label per negotiation. Green only once the price is agreed; anything still open is amber.
const TXN_STATE: Record<string, { label: string; tone: 'amber' | 'green' | 'red' | 'slate' }> = {
  NEGOTIATING: { label: 'Negotiating', tone: 'amber' }, PENDING: { label: 'Not agreed yet', tone: 'amber' },
  AGREED: { label: 'Agreed', tone: 'green' }, COMPLETED: { label: 'Agreed', tone: 'green' },
  REJECTED: { label: 'Rejected', tone: 'red' }, CANCELLED: { label: 'Cancelled', tone: 'red' },
};
const isAgreed = (t: Txn) => t.state === 'AGREED' || t.state === 'COMPLETED';

export function TxnCards({ txns }: { txns: Txn[] }) {
  if (!txns.length) return <p className="py-2 text-sm text-fog-500">No negotiation detected yet.</p>;
  return (
    <ul className="k-rows">
      {txns.map((t) => {
        const amb = isAmbiguous(t);
        const st = TXN_STATE[t.state] ?? { label: t.state, tone: 'slate' as const };
        const agreed = isAgreed(t);
        const closed = t.state === 'REJECTED' || t.state === 'CANCELLED';
        const basis = (b: string | null | undefined) => (b === 'total' ? ' total' : `/${t.unit}`);
        return (
          <li key={t.id} className="py-3.5 first:pt-1" data-ambiguous={amb || undefined}>
            <div className="flex items-start justify-between gap-3">
              <h3 className="min-w-0 break-words text-sm font-medium text-fog-100">
                {t.product_name} <span className="k-num font-normal text-fog-300">· {formatQty(t.qty_milli, t.unit)}</span>
              </h3>
              <Badge tone={st.tone}>{st.label}</Badge>
            </div>

            {t.offers.length > 0 && (
              <ol className="mt-2.5 flex flex-wrap items-center gap-x-1.5 gap-y-2" aria-label="Offers timeline">
                {t.offers.map((o, i) => {
                  const open = i === t.offers.length - 1 && !agreed && !closed;
                  return (
                    <Fragment key={i}>
                      {i > 0 && <li aria-hidden className="text-xs text-fog-600">→</li>}
                      <li className={`rounded-md border px-2 py-1 ${open ? 'border-amberx/30 bg-amberx/[0.06]' : 'border-white/[0.07] bg-white/[0.025]'}`}>
                        <span className="block text-2xs text-fog-500">{offerWho(o)} offered</span>
                        <span className="k-num text-sm text-fog-100">{formatPaiseShort(o.price_paise)}<span className="text-xs text-fog-500">{basis(o.basis)}</span></span>
                        {open && <span className="ml-1.5 text-2xs text-amberx">latest, not agreed</span>}
                      </li>
                    </Fragment>
                  );
                })}
              </ol>
            )}

            {t.agreed_price_paise !== null && (
              <p className={`mt-2.5 flex items-center gap-1.5 text-sm font-medium ${agreed ? 'text-okx' : 'text-amberx'}`}>
                <span aria-hidden className={`h-1.5 w-1.5 shrink-0 rounded-full ${agreed ? 'bg-okx' : 'bg-amberx'}`} />
                <span className="k-num">Agreed {formatPaiseShort(t.agreed_price_paise)}{t.price_basis ? basis(t.price_basis) : ''}{agreed ? '' : ' · not final yet'}</span>
              </p>
            )}

            {t.uncertainty.length > 0 && (
              <ul className="mt-2.5 space-y-0.5 border-l-2 border-amberx/35 pl-2.5 text-xs text-amberx/90" aria-label={amb ? 'Needs your decision' : 'Notes'}>
                {t.uncertainty.map((u, i) => <li key={i}>{u}</li>)}
              </ul>
            )}
            {t.confidence !== null && t.confidence !== undefined && <p className="mt-2 text-2xs text-fog-600">Kaira is {Math.round(t.confidence * 100)}% sure of this reading</p>}
          </li>
        );
      })}
    </ul>
  );
}
