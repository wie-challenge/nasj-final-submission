import { getT } from '@/i18n/server';
import Image from 'next/image';
import Link from 'next/link';
import { nasoujArt } from '@/components/assistant/nasouj-assets';
import { Weave } from '@/components/brand';
import { NAV_LINKS } from './content';
import styles from './landing-v2.module.css';
import { Magnetic } from './motion/magnetic';

/** Closing call to action. No decorative thread drawing: the journey above carries the story. */
export async function LandingClosing() {
  const t = await getT();
  return (
    <section className={styles.closing} aria-labelledby="closing-title">
      <div className={`${styles.frame} ${styles.closingInner}`}>
        <div data-reveal>
          {/* Existing NASJ line, also used on the sign-in page. */}
          <h2 id="closing-title" className={styles.closingTitle}>
            {t('Every thread')}
            <br />
            {t('tells a story.')}
          </h2>
          <p className={styles.leadLight}>
            {t('NASJ is a working prototype, shown with fictional organizations and sample data.')}
          </p>
        </div>
        <div className={styles.actions} data-reveal>
          <Magnetic>
            <Link className={styles.btnGold} href="/auth/register">
              {t('Create an account')}
            </Link>
          </Magnetic>
          <Link className={styles.textLinkLight} href="/catalog">
            {t('Browse the catalog')}
          </Link>
        </div>
      </div>
    </section>
  );
}

export async function LandingFooter() {
  const t = await getT();
  return (
    <footer className={styles.footer}>
      <Weave />
      <div className={`${styles.frame} ${styles.footerInner}`}>
        <div className={styles.footerBrand}>
          <Image src={nasoujArt.avatar} alt="" width={64} height={64} loading="lazy" />
          <p>
            {t('Weaving Connections. Creating Impact.')} <span lang="ar">نسج</span>
          </p>
        </div>
        <nav aria-label={t('Footer')}>
          {NAV_LINKS.map((link) => (
            <a key={link.id} href={`#${link.id}`}>
              {t(link.label)}
            </a>
          ))}
          <a href="#faq">{t('FAQ')}</a>
          <Link href="/catalog">{t('Catalog')}</Link>
          <Link href="/auth/login">{t('Sign in')}</Link>
          <Link href="/auth/register">{t('Create an account')}</Link>
        </nav>
      </div>
    </footer>
  );
}
