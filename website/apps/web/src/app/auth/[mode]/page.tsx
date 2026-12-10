import { notFound } from 'next/navigation';
import { AuthForm, type AuthMode } from '@/components/auth-form';
import { AuthLayout } from '@/components/auth-layout';
import { safeNext } from '@/lib/navigation';
export default async function AuthPage({
  params,
  searchParams,
}: {
  params: Promise<{ mode: string }>;
  searchParams: Promise<{ next?: string }>;
}) {
  const { mode } = await params;
  if (!['login', 'register', 'forgot-password', 'reset-password', 'verify-email'].includes(mode))
    notFound();
  const query = await searchParams;
  return (
    <AuthLayout mode={mode}>
      <AuthForm mode={mode as AuthMode} next={safeNext(query.next)} />
    </AuthLayout>
  );
}
