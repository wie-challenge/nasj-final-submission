'use client';
import { useT } from '@/i18n/client';

// SiteFooter is used by server and client pages alike; this small part reads the language.
export function FooterTagline() {
  return <>{useT()('Weaving Connections. Creating Impact.')}</>;
}
