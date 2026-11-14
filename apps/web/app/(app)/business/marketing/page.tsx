'use client';
import { AlertTriangle } from 'lucide-react';
import { api, type BizCampaign, type BizChannel, type BizMarketing } from '@/lib/api';
import { useAsync } from '@/lib/hooks';
import { Async, Card, EvidenceChips } from '@/components/ui';
import { BizKpi, FlagBadges, FlagRules, MissingSources, SortableTable, SourceTables, type Column } from '@/components/business';
import { formatDate, formatInr, formatInrCompact, formatNum, formatPct } from '@/lib/format';
import { formatMultiple, maybe } from '@/lib/business';

function Body({ d }: { d: BizMarketing }) {
  const t = d.totals;
  const none = d.campaigns.length === 0;
  const campCols: Column<BizCampaign>[] = [
    { key: 'name', label: 'Campaign', render: (c) => <span className="block min-w-[11rem]"><span className="font-medium">{c.name}</span><span className="block text-xs text-slate-400">{c.code} · {c.channel} · {formatDate(c.starts_on)}–{formatDate(c.ends_on)}{c.owner ? ` · ${c.owner}` : ''}</span></span> },
    { key: 'spend', label: 'Spend', numeric: true, render: (c) => `${formatInrCompact(c.spend)} / ${formatInrCompact(c.budget)}` },
    { key: 'ctr_pct', label: 'CTR', numeric: true, render: (c) => formatPct(c.ctr_pct) },
    { key: 'cpc', label: 'CPC', numeric: true, render: (c) => (c.cpc == null ? '—' : formatInr(c.cpc)) },
    { key: 'conversion_rate_pct', label: 'Conv.', numeric: true, render: (c) => formatPct(c.conversion_rate_pct) },
    { key: 'attributed_net_sales', label: 'Attributed sales', numeric: true, render: (c) => formatInrCompact(c.attributed_net_sales) },
    { key: 'roas', label: 'ROAS', numeric: true, render: (c) => formatMultiple(c.roas) },
    { key: 'cac', label: 'CAC', numeric: true, render: (c) => (c.cac == null ? '—' : formatInr(c.cac)) },
    { key: 'flags', label: 'Flags', sortable: false, render: (c) => <FlagBadges flags={c.flags} rules={d.flag_rules} /> },
  ];
  const chCols: Column<BizChannel>[] = [
    { key: 'channel', label: 'Channel' },
    { key: 'campaigns', label: 'Campaigns', numeric: true, render: (c) => formatNum(c.campaigns) },
    { key: 'spend', label: 'Spend', numeric: true, render: (c) => formatInrCompact(c.spend) },
    { key: 'clicks', label: 'Clicks', numeric: true, render: (c) => formatNum(c.clicks) },
    { key: 'conversion_rate_pct', label: 'Conv.', numeric: true, render: (c) => formatPct(c.conversion_rate_pct) },
    { key: 'attributed_net_sales', label: 'Attributed sales', numeric: true, render: (c) => formatInrCompact(c.attributed_net_sales) },
    { key: 'roas', label: 'ROAS', numeric: true, render: (c) => formatMultiple(c.roas) },
    { key: 'cac', label: 'CAC', numeric: true, render: (c) => (c.cac == null ? '—' : formatInr(c.cac)) },
  ];
  return (
    <div className="space-y-5">
      <p role="note" className="flex gap-2 rounded-md border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900" data-testid="attribution-note">
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden /> <span><span className="font-semibold">Attribution:</span> {d.attribution_note}</span>
      </p>
      {none && <MissingSources missing={['campaigns', 'campaign_daily']} />}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        <BizKpi id="mk-spend" label="Spend" value={none ? null : formatInrCompact(t.spend)} missing={['campaign_daily']} />
        <BizKpi id="mk-sales" label="Attributed net sales" value={none ? null : formatInrCompact(t.attributed_net_sales)} sub="last-touch, not accounting revenue" missing={['orders.campaign_id']} />
        <BizKpi id="mk-roas" label="ROAS" value={none ? null : maybe(t.roas, formatMultiple)} missing={['campaign_daily']} />
        <BizKpi id="mk-cac" label="CAC" value={none ? null : maybe(t.cac, formatInr)} missing={['campaign_daily']} />
        <BizKpi id="mk-conv" label="Conversion" value={none ? null : maybe(t.conversion_rate_pct, formatPct)} missing={['campaign_daily']} />
        <BizKpi id="mk-new" label="New customers" value={none ? null : formatNum(t.new_customers)} missing={['orders.campaign_id']} />
      </div>
      {!none && (
        <>
          <Card title={`Campaigns (${d.campaigns.length})`} testId="biz-campaigns">
            <SortableTable rows={d.campaigns} columns={campCols} rowKey={(c) => c.campaign_id} initialSort="spend" caption="Campaign performance" />
            <FlagRules rules={d.flag_rules} />
            <EvidenceChips evidence={d.evidence} />
          </Card>
          <Card title="Channel totals" testId="biz-channels">
            <SortableTable rows={d.channels} columns={chCols} rowKey={(c) => c.channel} initialSort="spend" caption="Channel totals" />
          </Card>
        </>
      )}
      <SourceTables sources={d.sources} />
    </div>
  );
}

export default function MarketingPage() {
  const state = useAsync(() => api.business.marketing(), []);
  return (
    <>
      <h2 className="mb-4 text-base font-semibold">Marketing{state.data ? <span className="ml-2 text-xs font-normal text-slate-500">as of {formatDate(state.data.as_of)}</span> : null}</h2>
      <Async state={state}>{(d) => <Body d={d} />}</Async>
    </>
  );
}
