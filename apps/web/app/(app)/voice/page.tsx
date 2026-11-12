'use client';
import { AssistantConsole } from '@/components/AssistantConsole';
import { PageHeader } from '@/components/ui';

export default function VoicePage() {
  return (
    <>
      <PageHeader title="Voice Console" subtitle="Speak to SecondSeat, or type. Replies cite the tools and evidence they used." />
      <AssistantConsole mode="voice" />
    </>
  );
}
