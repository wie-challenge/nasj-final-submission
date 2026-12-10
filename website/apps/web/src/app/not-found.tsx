import Link from 'next/link';
import { getT } from '@/i18n/server';
export default async function NotFound() {
  const t = await getT();
  return (
    <main className="workspace" id="main-content">
      <p className="eyebrow">404</p>
      <h1>{t('This page isn’t here.')}</h1>
      <Link className="button" href="/">
        {t('Back to NASJ')}
      </Link>
    </main>
  );
}
