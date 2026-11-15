'use client';
import { useState } from 'react';
import { Search } from 'lucide-react';
import { useBiz } from '@/components/BizContext';
import { Badge, Button, Empty, ErrorBox, PageTitle, SkeletonList, inputCls } from '@/components/ui';
import { api, errorText, type MemoryItem } from '@/lib/api';
import { formatDateTime } from '@/lib/format';

export default function Memory() {
  const { id } = useBiz();
  const [q, setQ] = useState('');
  const [items, setItems] = useState<MemoryItem[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [asked, setAsked] = useState('');

  async function search(e?: React.FormEvent) {
    e?.preventDefault();
    if (!q.trim()) return;
    setBusy(true); setError('');
    try { const r = await api.memory(id, q.trim()); setItems(r.items); setAsked(q.trim()); }
    catch (err) { setError(errorText(err)); }
    finally { setBusy(false); }
  }
  return (
    <div>
      <PageTitle title="Memory" sub="Search what was said and decided in this business" />
      <form onSubmit={search} className="mb-6 flex gap-2" role="search">
        <input aria-label="Search memory" className={inputCls} placeholder="e.g. potatoes, price, invoice" value={q} onChange={(e) => setQ(e.target.value)} />
        <Button type="submit" variant="primary" disabled={busy || !q.trim()}><Search size={14} aria-hidden /> Search</Button>
      </form>
      {busy && <SkeletonList rows={3} />}
      {error && <ErrorBox message={error} onRetry={() => void search()} />}
      {!busy && items === null && !error && <Empty title="Ask your business memory" hint="Search conversations, decisions, action items and summaries." />}
      {!busy && items && items.length === 0 && <Empty title={`Nothing found for "${asked}"`} hint="Try a product name, or record a conversation first." />}
      <ul className="space-y-2" aria-live="polite">
        {!busy && items?.map((m, i) => (
          <li key={i} className="rounded-xl border border-ink-700 bg-ink-850 px-4 py-3">
            <div className="mb-1 flex flex-wrap items-center gap-2 text-xs text-fog-500">
              <Badge tone="blue">{m.kind.replace('_', ' ')}</Badge>
              <span>{m.title}</span><span>{formatDateTime(m.at)}</span>
            </div>
            <p className="text-sm">{m.text}</p>
          </li>
        ))}
      </ul>
    </div>
  );
}
