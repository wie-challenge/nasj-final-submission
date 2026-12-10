'use client';
import { useT } from '@/i18n/client';
import Image from 'next/image';
import Link from 'next/link';
import { useRef } from 'react';
import { HERO } from './content';
import styles from './landing-v2.module.css';
import { gsap, useGSAP } from './motion/gsap';
import { Magnetic } from './motion/magnetic';
import { MOTION, QUERIES } from './motion/motion-config';
import { SplitWords } from './motion/split-words';
import { Kilim } from './kilim';

export function LandingHero() {
  const t = useT();
  const section = useRef<HTMLElement>(null);
  const visual = useRef<HTMLDivElement>(null);

  useGSAP(
    () => {
      const mm = gsap.matchMedia();
      mm.add(QUERIES.motion, () => {
        const tl = gsap.timeline({ defaults: { ease: MOTION.ease.out } });
        tl.from('[data-split-word]', {
          yPercent: 110,
          duration: MOTION.duration.cinematic,
          stagger: MOTION.stagger.words,
        })
          .from(
            '[data-hero-fade]',
            { y: 18, duration: MOTION.duration.section, stagger: 0.1 },
            '-=0.7',
          )
          .fromTo(
            '[data-hero-panel]',
            { clipPath: 'inset(100% 0% 0% 0% round 999px 999px 8px 8px)' },
            {
              clipPath: 'inset(0% 0% 0% 0% round 999px 999px 8px 8px)',
              duration: MOTION.duration.cinematic,
              clearProps: 'clipPath',
            },
            0.1,
          )
          .from(
            '[data-hero-card]',
            { y: 32, autoAlpha: 0, duration: MOTION.duration.section, stagger: 0.14 },
            0.6,
          )
          // The mergoum is woven from the bottom up, one band of picks at a time.
          .fromTo(
            '[data-kilim-weave]',
            { clipPath: 'inset(100% 0% 0% 0%)' },
            {
              clipPath: 'inset(0% 0% 0% 0%)',
              duration: 2.2,
              ease: 'steps(24)',
              clearProps: 'clipPath',
            },
            0.35,
          );

        // Leaving the hero: the composition drifts up slower than the page (depth).
        gsap.to('[data-hero-visual]', {
          yPercent: -8,
          ease: 'none',
          scrollTrigger: {
            trigger: section.current,
            start: 'top top',
            end: 'bottom top',
            scrub: true,
          },
        });
      });

      mm.add(`${QUERIES.motion} and ${QUERIES.finePointer}`, () => {
        const box = visual.current;
        if (!box) return;
        const layers = gsap.utils.toArray<HTMLElement>('[data-depth]', box).map((element) => ({
          depth: Number(element.dataset.depth ?? 0),
          x: gsap.quickTo(element, 'x', { duration: 0.9, ease: MOTION.ease.out }),
          y: gsap.quickTo(element, 'y', { duration: 0.9, ease: MOTION.ease.out }),
        }));
        const move = (event: PointerEvent) => {
          const rect = box.getBoundingClientRect();
          const nx = ((event.clientX - rect.left) / rect.width) * 2 - 1;
          const ny = ((event.clientY - rect.top) / rect.height) * 2 - 1;
          for (const layer of layers) {
            layer.x(nx * MOTION.distance.parallax * layer.depth);
            layer.y(ny * MOTION.distance.parallax * layer.depth);
          }
        };
        const leave = () => {
          for (const layer of layers) {
            layer.x(0);
            layer.y(0);
          }
        };
        box.addEventListener('pointermove', move);
        box.addEventListener('pointerleave', leave);
        return () => {
          box.removeEventListener('pointermove', move);
          box.removeEventListener('pointerleave', leave);
        };
      });
      return () => mm.revert();
    },
    { scope: section },
  );

  return (
    <section ref={section} className={styles.hero} aria-labelledby="hero-title">
      <div className={styles.heroCopy}>
        <p className={styles.eyebrow} data-hero-fade>
          {t(HERO.eyebrow)}
        </p>
        <h1 id="hero-title" className={styles.heroTitle}>
          <SplitWords text={HERO.title.map((line) => t(line)).join('\n')} />
        </h1>
        <p className={styles.lead} data-hero-fade>
          {t(HERO.lead)}
        </p>
        <div className={styles.actions} data-hero-fade>
          <Magnetic>
            <Link className={styles.btn} href={HERO.primary.href}>
              {t(HERO.primary.label)}
            </Link>
          </Magnetic>
          <a className={styles.textLink} href={HERO.secondary.href}>
            {t(HERO.secondary.label)}
          </a>
        </div>
      </div>

      <div ref={visual} className={styles.heroVisual} data-hero-visual>
        <div className={styles.heroPanel} data-hero-panel data-depth="0.35">
          <Kilim className={styles.heroKilim} />
        </div>
        <figure className={styles.heroPhoto} data-depth="0.7">
          <Image
            src="/brand/artisan-weaving.jpg"
            alt={t('Hands weaving a patterned textile')}
            width={685}
            height={753}
            fetchPriority="high"
            sizes="(max-width: 1023px) 46vw, 18vw"
          />
        </figure>
        <div className={`${styles.uiCard} ${styles.heroCardBrief}`} data-hero-card data-depth="1.1">
          <span className={styles.uiLabel}>{t('Request for quotation')}</span>
          <strong>{t('120 embroidered pouches')}</strong>
          <span className={styles.uiMeta}>{t('Tunis · in 6 weeks')}</span>
        </div>
        <div className={`${styles.uiCard} ${styles.heroCardOffer}`} data-hero-card data-depth="0.9">
          <span className={styles.uiDot} data-tone="green" aria-hidden="true" />
          <span>
            <strong>{t('Offer accepted')}</strong>
            <span className={styles.uiMeta}>{t('Artisane B · 20 pieces')}</span>
          </span>
        </div>
        <div className={`${styles.uiCard} ${styles.heroCardQa}`} data-hero-card data-depth="1.3">
          <span className={styles.uiLabel}>{t('Quality checked')}</span>
          <span className={styles.uiMeter} aria-hidden="true">
            <span style={{ inlineSize: '60%' }} />
          </span>
          <span className={styles.uiMeta}>{t('72 of 120 pieces')}</span>
        </div>
        <p className={styles.heroSample} data-hero-card>
          {t('Sample data')}
        </p>
      </div>
    </section>
  );
}
