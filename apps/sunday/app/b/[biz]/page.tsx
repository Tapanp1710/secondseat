import { redirect } from 'next/navigation';

export default async function BizIndex({ params }: { params: Promise<{ biz: string }> }) {
  const { biz } = await params;
  redirect(`/b/${biz}/dashboard`);
}
