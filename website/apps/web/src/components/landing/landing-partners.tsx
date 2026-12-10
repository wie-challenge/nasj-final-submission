import { ArrowUpRight } from 'lucide-react';
import Image from 'next/image';
import styles from '@/app/landing.module.css';
import {
  getOrderedPartners,
  getPartnersCopy,
  PARTNERS,
  type PartnerEntry,
  type PartnerLocale,
} from '@/lib/partners';

export interface LandingPartnersProps {
  initialLocale?: PartnerLocale;
  partners?: readonly PartnerEntry[];
}

/**
 * Renders the "Our Partners" section for the NASJ public landing page.
 * Centers a single partner intentionally and automatically adapts to a
 * responsive grid when additional partners are registered.
 */
export function LandingPartners({
  initialLocale = 'en',
  partners = PARTNERS,
}: LandingPartnersProps) {
  // The page passes the site's language; the section has no language switch of its own.
  const locale = initialLocale;
  const orderedPartners = getOrderedPartners(partners);

  if (orderedPartners.length === 0) {
    return null;
  }

  const copy = getPartnersCopy(locale);
  const isSingle = orderedPartners.length === 1;

  return (
    <section
      id="partners"
      className={styles.partners}
      aria-labelledby="partners-title"
      lang={locale}
      dir={copy.dir}
    >
      <div className={styles.frame}>
        <div className={styles.partnersHead} data-reveal>
          <div className={styles.partnersCopy}>
            <h2 id="partners-title" className={styles.heading}>
              {copy.title}
            </h2>
            <p className={styles.lead}>{copy.subtitle}</p>
          </div>
        </div>

        <div
          className={isSingle ? styles.partnersSingle : styles.partnersGrid}
          data-partner-layout={isSingle ? 'single' : 'grid'}
        >
          {orderedPartners.map((partner) => {
            const description = partner.description?.[locale];
            return (
              <a
                key={partner.id}
                href={partner.url}
                target="_blank"
                rel="noopener noreferrer"
                className={styles.partnerCard}
                aria-label={`${partner.name} — ${copy.visitLabel}`}
                data-reveal
              >
                <div className={styles.partnerLogoWrap}>
                  <Image
                    src={partner.logo.src}
                    alt={partner.alt[locale]}
                    width={partner.logo.width}
                    height={partner.logo.height}
                    className={styles.partnerLogo}
                    loading="lazy"
                    unoptimized
                  />
                </div>
                <div className={styles.partnerMeta}>
                  <span className={styles.partnerName}>{partner.name}</span>
                  <span className={styles.partnerLinkHint}>
                    <span>{copy.visitLabel}</span>
                    <ArrowUpRight className={styles.partnerArrow} size={16} aria-hidden="true" />
                  </span>
                </div>
                {description ? <p className={styles.partnerDescription}>{description}</p> : null}
              </a>
            );
          })}
        </div>
      </div>
    </section>
  );
}
