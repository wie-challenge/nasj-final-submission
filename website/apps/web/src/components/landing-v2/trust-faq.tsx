import { getT } from '@/i18n/server';
import { FAQ, TRUST } from './content';
import styles from './landing-v2.module.css';

/** Qualitative trust messaging only: the prototype has no verified impact statistics yet. */
export async function LandingTrust() {
  const t = await getT();
  return (
    <section className={styles.trust} aria-labelledby="trust-title">
      <div className={styles.frame}>
        <h2 id="trust-title" className={styles.heading} data-reveal>
          {t('Built on consent, not on clicks.')}
        </h2>
        <ul className={styles.trustGrid} data-reveal-group>
          {TRUST.map((item, index) => (
            <li key={item.title}>
              <span className={styles.trustNumber}>{String(index + 1).padStart(2, '0')}</span>
              <h3>{t(item.title)}</h3>
              <p>{t(item.text)}</p>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}

export async function LandingFaq() {
  const t = await getT();
  return (
    <section id="faq" className={styles.faq} aria-labelledby="faq-title">
      <div className={`${styles.frame} ${styles.faqGrid}`}>
        <h2 id="faq-title" className={styles.heading} data-reveal>
          {t('Questions, answered plainly.')}
        </h2>
        <div className={styles.faqList}>
          {FAQ.map((item, index) => (
            <details key={item.q} open={index === 0}>
              <summary>{t(item.q)}</summary>
              <p>{t(item.a)}</p>
            </details>
          ))}
        </div>
      </div>
    </section>
  );
}
