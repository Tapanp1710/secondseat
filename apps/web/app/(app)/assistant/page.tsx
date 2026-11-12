'use client';
import { AssistantConsole } from '@/components/AssistantConsole';
import { PageHeader } from '@/components/ui';

export default function AssistantPage() {
  return (
    <>
      <PageHeader title="Assistant" subtitle="Text chat with the same pipeline as the Voice Console." />
      <AssistantConsole mode="text" />
    </>
  );
}
