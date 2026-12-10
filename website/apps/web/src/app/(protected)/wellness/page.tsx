import { redirect } from 'next/navigation';
import { MyHealth } from '@/components/women/my-health';
import { getIdentityContext } from '@/lib/server-api';

export const dynamic = 'force-dynamic';

// Personal wellness belongs to the women artisanes, from their bracelet. An association sees
// only each woman's state, on /association/wellbeing.
export default async function WellnessPage() {
  const context = await getIdentityContext();
  if (!context?.personas.includes('ARTISAN')) redirect(context?.landingPath ?? '/dashboard');
  return <MyHealth />;
}
