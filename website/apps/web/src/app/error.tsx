'use client';
import Link from 'next/link';
import { useT } from '@/i18n/client';
export default function ErrorPage({
  retry,
}: {
  error: Error & { digest?: string };
  retry: () => void;
}) {
  const t = useT();
  return (
    <main className="workspace" id="main-content">
      <h1>{t('A little interruption.')}</h1>
      <p>{t('The service is temporarily unavailable. Please try again.')}</p>
      <button type="button" className="button" onClick={() => retry()}>
        {t('Try again')}
      </button>{' '}
      <Link href="/auth/login">{t('Back to sign in')}</Link>
    </main>
  );
}
