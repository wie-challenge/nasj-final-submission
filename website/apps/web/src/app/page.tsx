import { getLocale, getT } from '@/i18n/server';
import type { Metadata } from 'next';
import { LandingNasouj } from '@/components/landing/landing-nasouj';
import { LandingPartners } from '@/components/landing/landing-partners';
import { LandingAudiences } from '@/components/landing-v2/audiences';
import { LandingCapabilities } from '@/components/landing-v2/capabilities';
import { LandingClosing, LandingFooter } from '@/components/landing-v2/closing';
import { LandingCrafts } from '@/components/landing-v2/crafts';
import { LandingHero } from '@/components/landing-v2/hero';
import styles from '@/components/landing-v2/landing-v2.module.css';
import { PageMotion } from '@/components/landing-v2/motion/page-motion';
import { LandingNav } from '@/components/landing-v2/nav';
import { LandingPlayground } from '@/components/landing-v2/playground/playground';
import { LandingStory } from '@/components/landing-v2/story';
import { LandingTransformation } from '@/components/landing-v2/transformation';
import { LandingFaq, LandingTrust } from '@/components/landing-v2/trust-faq';
import legacy from './landing.module.css';

// robots stays as set in layout.tsx (noindex while NASJ is a prototype).
export const metadata: Metadata = {
  title: { absolute: 'NASJ | نسج · Meaningful gifts, made by hand in Tunisia' },
  description:
    'NASJ connects companies with rural women artisans and the associations and cooperatives that support them, turning corporate gifts into work and visibility for handmade craft.',
  openGraph: {
    title: 'NASJ | نسج',
    description: 'Meaningful gifts. Greater impact. Handmade in Tunisia by rural women artisans.',
    images: [{ url: '/brand/nasj-logo.png', width: 960, height: 219, alt: 'NASJ | نسج' }],
    type: 'website',
  },
};

export default async function Home() {
  const [t, locale] = await Promise.all([getT(), getLocale()]);
  return (
    // `legacy.page` keeps the tokens the reused Nasouj and Partners sections depend on.
    <div className={`${legacy.page} ${styles.page}`} data-landing-v2>
      <PageMotion />
      <LandingNav />
      <main id="main-content">
        <LandingHero />
        <LandingStory />
        <LandingCapabilities />
        <LandingCrafts />
        <LandingTransformation />
        <LandingPlayground />
        <LandingAudiences />
        <section id="nasouj" className={legacy.nasouj} aria-labelledby="nasouj-title">
          <div className={legacy.frame}>
            <div className={legacy.nasoujHead} data-reveal>
              <h2 id="nasouj-title" className={legacy.heading}>
                {t('Meet Nasouj')}
              </h2>
              <p className={legacy.nasoujArabic} lang="ar" dir="rtl">
                نسوج
              </p>
            </div>
            <p className={legacy.lead} data-reveal>
              {t(
                'Your guide inside NASJ. Pick who you are and see how Nasouj helps with your next step.',
              )}
            </p>
            <LandingNasouj />
          </div>
        </section>
        <LandingPartners initialLocale={locale} />
        <LandingTrust />
        <LandingFaq />
        <LandingClosing />
      </main>
      <LandingFooter />
    </div>
  );
}
