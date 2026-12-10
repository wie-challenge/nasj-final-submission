import { getT } from '@/i18n/server';
export default async function Loading() {
  const t = await getT();
  return (
    <main className="workspace" id="main-content">
      <p className="eyebrow" role="status">
        {t('Loading your workspace…')}
      </p>
    </main>
  );
}
