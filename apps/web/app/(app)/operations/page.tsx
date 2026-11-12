'use client';
import { Suspense, useState } from 'react';
import { useSearchParams } from 'next/navigation';
import { DaysSelector, Loading, PageHeader, Tabs } from '@/components/ui';
import { FulfilmentTab, InventoryTab, RisksTab, SalesTab, SuppliersTab } from '@/components/ops';

type Tab = 'sales' | 'inventory' | 'suppliers' | 'fulfilment' | 'risks';
const TABS: { id: Tab; label: string }[] = [
  { id: 'sales', label: 'Sales' }, { id: 'inventory', label: 'Inventory' }, { id: 'suppliers', label: 'Suppliers' },
  { id: 'fulfilment', label: 'Fulfilment' }, { id: 'risks', label: 'Risks' },
];

function Inner() {
  const params = useSearchParams();
  const initial = params.get('tab') as Tab | null;
  const [tab, setTab] = useState<Tab>(initial && TABS.some((t) => t.id === initial) ? initial : 'sales');
  const [days, setDays] = useState(30);
  const focus = params.get('focus') ?? undefined;
  return (
    <>
      <PageHeader title="Operations" subtitle="Sales, inventory, suppliers, fulfilment and risks"
        actions={tab !== 'inventory' && tab !== 'suppliers' ? <DaysSelector value={days} onChange={setDays} /> : undefined} />
      <Tabs label="Operations sections" tabs={TABS} value={tab} onChange={setTab} />
      <div role="tabpanel" aria-labelledby={`tab-${tab}`}>
        {tab === 'sales' && <SalesTab days={days} />}
        {tab === 'inventory' && <InventoryTab />}
        {tab === 'suppliers' && <SuppliersTab focus={focus} />}
        {tab === 'fulfilment' && <FulfilmentTab days={days} />}
        {tab === 'risks' && <RisksTab days={days} />}
      </div>
    </>
  );
}

export default function OperationsPage() {
  return <Suspense fallback={<Loading />}><Inner /></Suspense>;
}
