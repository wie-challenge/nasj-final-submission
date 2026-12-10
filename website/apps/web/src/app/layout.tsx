import type { Metadata } from 'next';
import { Inter, Manrope, Tajawal } from 'next/font/google';
import './globals.css';
import { Toaster } from '@/components/ui/toast';
import { I18nProvider } from '@/i18n/client';
import { dirOf, translate } from '@/i18n/config';
import { messagesFor } from '@/i18n/messages';
import { getLocale } from '@/i18n/server';
const manrope = Manrope({ subsets: ['latin'], variable: '--font-display', display: 'swap' });
const inter = Inter({ subsets: ['latin'], variable: '--font-body', display: 'swap' });
const tajawal = Tajawal({
  subsets: ['arabic'],
  weight: ['400', '500', '700'],
  variable: '--font-arabic',
  display: 'swap',
});
export const metadata: Metadata = {
  title: { default: 'NASJ | نسج', template: '%s · NASJ' },
  description:
    'NASJ connects companies with rural women artisans and the associations that support them.',
  robots: { index: false, follow: false },
  icons: { icon: '/brand/nasj-mark.png' },
};
export default async function RootLayout({ children }: { children: React.ReactNode }) {
  const locale = await getLocale();
  const messages = messagesFor(locale);
  const t = (text: string) => translate(messages, text);
  return (
    // Browser extensions (custom cursors, translators, password managers) inject attributes
    // into <html>/<body> before hydration; this only silences those two elements, not children.
    <html
      lang={locale}
      dir={dirOf(locale)}
      className={`${manrope.variable} ${inter.variable} ${tajawal.variable}`}
      suppressHydrationWarning
    >
      <body suppressHydrationWarning>
        <I18nProvider locale={locale} messages={messages}>
          <a className="skip-link" href="#main-content">
            {t('Skip to content')}
          </a>
          {children}
          <Toaster />
        </I18nProvider>
      </body>
    </html>
  );
}
