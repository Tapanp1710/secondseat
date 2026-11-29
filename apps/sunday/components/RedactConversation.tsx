'use client';
import { useRef, useState } from 'react';
import { api, errorText, newKey, type RedactResult } from '@/lib/api';
import { formatDateTime } from '@/lib/format';
import { DEFAULT_REDACT_REASON, redactRequest } from '@/lib/privacy';
import { Button, Field, inputCls } from './ui';

/** Owner-only "consent withdrawn" removal of one conversation. Asks first (it cannot be undone), sends one stable
 * idempotency key per conversation (a retry never removes twice), and reports success only after the API confirms. */
export function RedactConversation({ biz, cid, before, onRedacted }: {
  biz: string; cid: string; before?: () => Promise<void>; onRedacted: (r: RedactResult) => void;
}) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState(DEFAULT_REDACT_REASON);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const key = useRef<string>(newKey()); // one intent per conversation; the server replays the first result

  async function go() {
    if (busy) return;
    const req = redactRequest(reason, key.current);
    if (!req.body) { setErr(req.error); return; }
    setBusy(true); setErr('');
    try {
      if (before) await before();
      onRedacted(await api.redactConversation(biz, cid, req.body));
      setOpen(false);
    } catch (e) { setErr(errorText(e, 'The conversation could not be removed.')); }
    finally { setBusy(false); }
  }

  if (!open) return <Button variant="ghost" className="!px-2 text-xs !text-redx/80 hover:!bg-redx/10 hover:!text-redx" onClick={() => setOpen(true)}>Remove this conversation (consent withdrawn)</Button>;
  return (
    <div role="alertdialog" aria-modal="false" aria-labelledby={`redact-h-${cid}`} aria-describedby={`redact-d-${cid}`}
      className="space-y-3 rounded-k-sm border border-redx/30 bg-redx/[0.05] p-4 text-sm">
      <p id={`redact-h-${cid}`} className="font-medium text-redx">Remove this conversation?</p>
      <div id={`redact-d-${cid}`} className="space-y-1 text-fog-200">
        <p>This cannot be undone. Every word Kaira captured from it (transcript, quotes in decisions, meeting notes and memories) is replaced with a removal marker, and live listening stops.</p>
        <p>Sales that were already recorded stay exactly as they are. Sales still waiting for your approval are rejected; nothing is sold.</p>
      </div>
      <Field label="Reason (kept in the audit log)"><input className={inputCls} maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
      <div className="flex flex-wrap gap-2">
        <Button variant="danger" disabled={busy} aria-busy={busy} onClick={() => void go()}>{busy ? 'Removing…' : 'Yes, remove it permanently'}</Button>
        <Button variant="ghost" disabled={busy} onClick={() => { setOpen(false); setErr(''); }}>Keep it</Button>
      </div>
      {err && <p role="alert" className="text-redx">{err}</p>}
    </div>
  );
}

export function RemovedNotice({ at }: { at: string | null | undefined }) {
  return (
    <p role="status" data-testid="redacted-notice" className="k-inset px-3.5 py-2.5 text-sm text-fog-300">
      Removed at the owner&apos;s request{at ? ` on ${formatDateTime(at)}` : ''}. Its words were replaced and it can no longer be analysed or recorded.
    </p>
  );
}
