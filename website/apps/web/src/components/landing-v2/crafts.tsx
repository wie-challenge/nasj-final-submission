'use client';
import { useT } from '@/i18n/client';
import { ArrowLeft, ArrowRight } from 'lucide-react';
import Image from 'next/image';
import Link from 'next/link';
import { useEffect, useRef } from 'react';
import { CRAFTS } from './content';
import styles from './landing-v2.module.css';

/**
 * A horizontal exhibition of the crafts NASJ works with. Native scroll-snap does the heavy
 * lifting: touch swipes, trackpads and the arrow buttons all move the same track. Mouse users
 * can also drag it. Craft status labels come from the existing landing copy.
 */
export function LandingCrafts() {
  const t = useT();
  const track = useRef<HTMLUListElement>(null);

  useEffect(() => {
    const element = track.current;
    if (!element) return;
    let startX = 0;
    let startScroll = 0;
    let dragging = false;
    const down = (event: PointerEvent) => {
      if (event.pointerType !== 'mouse' || event.button !== 0) return;
      if ((event.target as HTMLElement).closest('a, button')) return;
      dragging = true;
      startX = event.clientX;
      startScroll = element.scrollLeft;
      element.setPointerCapture(event.pointerId);
      element.dataset.dragging = '';
    };
    const move = (event: PointerEvent) => {
      if (dragging) element.scrollLeft = startScroll - (event.clientX - startX);
    };
    const up = (event: PointerEvent) => {
      if (!dragging) return;
      dragging = false;
      element.releasePointerCapture(event.pointerId);
      delete element.dataset.dragging;
    };
    element.addEventListener('pointerdown', down);
    element.addEventListener('pointermove', move);
    element.addEventListener('pointerup', up);
    element.addEventListener('pointercancel', up);
    return () => {
      element.removeEventListener('pointerdown', down);
      element.removeEventListener('pointermove', move);
      element.removeEventListener('pointerup', up);
      element.removeEventListener('pointercancel', up);
    };
  }, []);

  const scrollByCard = (direction: 1 | -1) => {
    const element = track.current;
    const card = element?.querySelector('li');
    if (!element || !card) return;
    const rtl = getComputedStyle(element).direction === 'rtl' ? -1 : 1;
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    element.scrollBy({
      left: direction * rtl * (card.getBoundingClientRect().width + 24),
      behavior: reduced ? 'auto' : 'smooth',
    });
  };

  return (
    <section id="crafts" className={styles.crafts} aria-labelledby="crafts-title">
      <div className={`${styles.frame} ${styles.craftsHead}`}>
        <div data-reveal>
          <h2 id="crafts-title" className={styles.heading}>
            {t('Crafts your team will keep.')}
          </h2>
          <p className={styles.lead}>
            {t('Tunisian handwork, starting with embroidery and growing craft by craft.')}
          </p>
        </div>
        <div className={styles.craftsControls}>
          <button type="button" className={styles.roundButton} onClick={() => scrollByCard(-1)}>
            <ArrowLeft size={20} aria-hidden="true" />
            <span className={styles.srOnly}>{t('Previous craft')}</span>
          </button>
          <button type="button" className={styles.roundButton} onClick={() => scrollByCard(1)}>
            <ArrowRight size={20} aria-hidden="true" />
            <span className={styles.srOnly}>{t('Next craft')}</span>
          </button>
        </div>
      </div>

      <ul ref={track} className={styles.craftsTrack} aria-label={t('Crafts')}>
        {CRAFTS.map((craft) => (
          <li key={craft.name} className={styles.craftCard}>
            <div className={styles.craftImage}>
              <Image
                src={craft.image}
                alt={t(craft.alt)}
                fill
                sizes="(max-width: 767px) 78vw, (max-width: 1279px) 40vw, 28vw"
                loading="lazy"
                draggable={false}
              />
            </div>
            <div className={styles.craftMeta}>
              <span
                className={styles.chip}
                data-tone={craft.status === 'Starting craft' ? 'green' : 'sand'}
              >
                {t(craft.status)}
              </span>
              <h3>{t(craft.name)}</h3>
              <p>{t(craft.text)}</p>
              {craft.status === 'Starting craft' ? (
                <Link className={styles.textLink} href="/catalog">
                  {t('See catalog examples')}
                </Link>
              ) : null}
            </div>
          </li>
        ))}
      </ul>
      <p className={`${styles.frame} ${styles.craftsCredit}`}>
        {t('Some photographs are illustrative and come from public-domain and CC0 collections.')}
      </p>
    </section>
  );
}
