'use client';
import { BizNav } from '@/components/business';
import { PageHeader } from '@/components/ui';
import { useAuth } from '@/components/AuthProvider';

export default function BusinessLayout({ children }: { children: React.ReactNode }) {
  const { meta } = useAuth();
  return (
    <>
      <PageHeader title="Business" subtitle={`Finance, products, customers, marketing, logistics and decision history${meta?.org.name ? ` — ${meta.org.name}` : ''}. Every figure is computed from the records listed under each page.`} />
      <BizNav />
      {children}
    </>
  );
}
