import { redirect } from 'next/navigation';
import { ArtisaneHelp } from '@/components/women/help';
import { getIdentityContext } from '@/lib/server-api';

export const dynamic = 'force-dynamic';

// The artisane's simple help page; everyone else uses the support cases page.
export default async function HelpPage() {
  const context = await getIdentityContext();
  if (!context?.personas.includes('ARTISAN')) redirect('/support/cases');
  return <ArtisaneHelp />;
}
