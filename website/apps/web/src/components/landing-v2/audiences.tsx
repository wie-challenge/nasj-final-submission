import { getT } from '@/i18n/server';
import Image from 'next/image';
import Link from 'next/link';
import styles from './landing-v2.module.css';

/** Two doors into the same ecosystem. Destinations are existing routes only. */
export async function LandingAudiences() {
  const t = await getT();
  return (
    <section className={styles.audiences} aria-labelledby="audiences-title">
      <h2 id="audiences-title" className={styles.srOnly}>
        {t('Who NASJ is for')}
      </h2>
      <div className={styles.audienceGrid}>
        <article className={styles.audienceCompany} data-reveal>
          <p className={styles.eyebrow}>{t('For companies')}</p>
          <h3>{t('Gifts that mean something.')}</h3>
          <ul>
            <li>{t('Source employee gifts, event gifts and CSR projects.')}</li>
            <li>{t('Send a brief and review a clear quotation in dinars.')}</li>
            <li>{t('Follow production and confirm what arrived.')}</li>
          </ul>
          <div className={styles.actions}>
            <Link className={styles.btn} href="/auth/register">
              {t('Register your company')}
            </Link>
            <Link className={styles.textLink} href="/catalog">
              {t('Browse the catalog')}
            </Link>
          </div>
        </article>
        <div className={styles.audienceThread} aria-hidden="true">
          <Image src="/brand/nasj-weave.png" alt="" fill sizes="20vw" loading="lazy" />
        </div>
        <article className={styles.audienceArtisan} data-reveal>
          <p className={styles.eyebrow}>{t('For associations and artisanes')}</p>
          <h3>{t('Work that respects her choice.')}</h3>
          <ul>
            <li>{t('Associations bring requests to their artisanes, within consent.')}</li>
            <li>{t('Artisanes declare their own capacity and accept or decline each offer.')}</li>
            <li>{t('Production and quality are recorded for everyone involved.')}</li>
          </ul>
          <div className={styles.actions}>
            <Link className={styles.btnGold} href="/auth/register">
              {t('Register your association')}
            </Link>
          </div>
        </article>
      </div>
    </section>
  );
}
