import { getT } from '@/i18n/server';
import { redirect } from 'next/navigation';
import { getIdentityContext } from '@/lib/server-api';
export default async function Page() {
  const context = await getIdentityContext();
  const t = await getT();
  if (!context)
    return (
      <>
        <h1>{t('Access unavailable')}</h1>
        <a href="/settings/security">{t('Review security settings')}</a>
      </>
    );
  if (context.landingPath !== '/dashboard') redirect(context.landingPath);
  redirect('/welcome');
}
