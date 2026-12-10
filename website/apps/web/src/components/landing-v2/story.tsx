'use client';
import { useT } from '@/i18n/client';
import { msg } from '@/i18n/config';
import Image from 'next/image';
import { useRef, useState } from 'react';
import { STORY, STORY_INTRO } from './content';
import styles from './landing-v2.module.css';
import { gsap, ScrollTrigger, useGSAP } from './motion/gsap';
import { QUERIES } from './motion/motion-config';
import { StoryScenes } from './story-scenes';

/** Mobile and reduced-motion: one photograph per chapter, no sticky stage. */
const CHAPTER_PHOTOS = [
  {
    src: '/landing/workshop.jpg',
    alt: msg('A workshop table with embroidered fabric laid out'),
    position: '50% 62%',
  },
  {
    src: '/brand/artisan-weaving.jpg',
    alt: msg('An artisane’s hands working a patterned textile'),
    position: '50% 50%',
  },
  {
    src: '/marketplace/gift-basket.jpg',
    alt: msg('A palm-leaf basket, the chosen concept'),
    position: '50% 50%',
  },
  {
    src: '/landing/embroidery.jpg',
    alt: msg('A hand stitching gold thread onto fabric'),
    position: '42% 50%',
  },
  {
    src: '/landing/nasj-gifting.jpg',
    alt: msg('A NASJ gift set: tote bag, palm basket with a tag and a printed card'),
    position: '50% 45%',
  },
] as const;

/**
 * From idea to craftsmanship. On wide screens a sticky photographic stage changes scene as the
 * five chapters scroll past; one scrubbed timeline drives every transition, so scrolling back
 * plays it in reverse. On small screens, and whenever reduced motion is requested, each
 * chapter carries its own photograph instead.
 */
export function LandingStory() {
  const t = useT();
  const section = useRef<HTMLElement>(null);
  const [active, setActive] = useState(0);

  useGSAP(
    () => {
      const mm = gsap.matchMedia();

      mm.add(`${QUERIES.motion} and ${QUERIES.desktop}`, () => {
        const q = gsap.utils.selector(section);
        const tl = gsap.timeline({
          defaults: { ease: 'power2.inOut', duration: 0.5 },
          scrollTrigger: {
            trigger: q('[data-story-chapters]')[0],
            start: 'top center',
            end: 'bottom center',
            scrub: 0.6,
          },
        });
        // Five chapters of equal height: chapter k is centred at time k + 0.5.
        // Transition k → k+1 runs from k + 0.75 to k + 1.25; holds in between.

        // Scene 1 · Imagine — already laid out; its objects settle while the first chapter holds.
        tl.fromTo(
          q('[data-scene="0"] [data-item]'),
          { y: 24, scale: 0.97 },
          { y: 0, scale: 1, stagger: 0.06, duration: 0.4, ease: 'power3.out' },
          0,
        );

        // 1 → 2 · Match: the table clears, the brief becomes a small note, photographs unmask.
        tl.to(
          q('[data-scene="0"] [data-item]'),
          { y: -30, autoAlpha: 0, stagger: 0.03, duration: 0.35 },
          0.75,
        )
          .to(q('[data-brief]'), { scale: 0.56, xPercent: -8, yPercent: -16, rotate: -3 }, 0.75)
          .fromTo(q('[data-scene="1"]'), { autoAlpha: 0 }, { autoAlpha: 1, duration: 0.01 }, 0.85)
          .fromTo(
            q('[data-scene="1"] [data-mask]'),
            { clipPath: 'inset(100% 0% 0% 0%)' },
            { clipPath: 'inset(0% 0% 0% 0%)', stagger: 0.1 },
            0.85,
          )
          .fromTo(
            q('[data-scene="1"] [data-zoom]'),
            { scale: 1.16 },
            { scale: 1, duration: 1.1, ease: 'none' },
            0.85,
          )
          .fromTo(
            q('[data-scene="1"] [data-caption]'),
            { y: 16, autoAlpha: 0 },
            { y: 0, autoAlpha: 1, duration: 0.25 },
            1.05,
          );

        // 2 → 3 · Choose: three concepts arrive, then the chosen one takes the centre.
        tl.to(
          q('[data-scene="1"] [data-mask]'),
          { clipPath: 'inset(0% 0% 100% 0%)', stagger: 0.06 },
          1.75,
        )
          .to(q('[data-scene="1"] [data-caption]'), { autoAlpha: 0, duration: 0.25 }, 1.75)
          .set(q('[data-scene="1"]'), { autoAlpha: 0 }, 2.25)
          .fromTo(q('[data-scene="2"]'), { autoAlpha: 0 }, { autoAlpha: 1, duration: 0.01 }, 1.85)
          .fromTo(
            q('[data-scene="2"] [data-concept]'),
            { clipPath: 'inset(100% 0% 0% 0% round 999px 999px 6px 6px)', y: 30 },
            { clipPath: 'inset(0% 0% 0% 0% round 999px 999px 6px 6px)', y: 0, stagger: 0.08 },
            1.85,
          )
          .to(q('[data-concept="other"]'), { scale: 0.82, autoAlpha: 0.35, duration: 0.3 }, 2.15)
          .to(q('[data-concept="other"]:first-child'), { xPercent: -14, duration: 0.3 }, 2.15)
          .to(q('[data-concept="other"]:last-child'), { xPercent: 14, duration: 0.3 }, 2.15)
          .to(q('[data-concept="chosen"]'), { scale: 1.12, yPercent: -4, duration: 0.3 }, 2.15)
          .fromTo(
            q('[data-scene="2"] [data-caption]'),
            { y: 16, autoAlpha: 0 },
            { y: 0, autoAlpha: 1, duration: 0.25 },
            2.2,
          );

        // 3 → 4 · Create: the brief note leaves; a close-up of the work slowly comes closer.
        tl.to(q('[data-scene="2"]'), { autoAlpha: 0, scale: 0.96, duration: 0.4 }, 2.75)
          .to(q('[data-brief]'), { autoAlpha: 0, yPercent: -40, duration: 0.35 }, 2.75)
          .fromTo(q('[data-scene="3"]'), { autoAlpha: 0 }, { autoAlpha: 1, duration: 0.01 }, 2.85)
          .fromTo(
            q('[data-scene="3"] [data-mask="main"]'),
            { clipPath: 'inset(18% 18% 18% 18% round 12px)' },
            { clipPath: 'inset(0% 0% 0% 0% round 12px)' },
            2.85,
          )
          .fromTo(
            q('[data-scene="3"] [data-zoom]'),
            { scale: 1.22 },
            { scale: 1, duration: 1.4, ease: 'none' },
            2.85,
          )
          .fromTo(
            q('[data-scene="3"] [data-mask="detail"]'),
            { clipPath: 'inset(100% 0% 0% 0%)', yPercent: 24 },
            { clipPath: 'inset(0% 0% 0% 0%)', yPercent: 0, duration: 0.45 },
            2.95,
          )
          .fromTo(
            q('[data-scene="3"] [data-caption]'),
            { y: 16, autoAlpha: 0 },
            { y: 0, autoAlpha: 1, duration: 0.25 },
            3.05,
          )
          // Gentle parallax on the detail while the chapter holds.
          .to(
            q('[data-scene="3"] [data-mask="detail"]'),
            { yPercent: -12, duration: 0.6, ease: 'none' },
            3.4,
          );

        // 4 → 5 · Deliver: the finished gift set is revealed; its story tag and QR arrive last.
        tl.to(q('[data-scene="3"]'), { autoAlpha: 0, duration: 0.35 }, 3.75)
          .fromTo(q('[data-scene="4"]'), { autoAlpha: 0 }, { autoAlpha: 1, duration: 0.01 }, 3.8)
          .fromTo(
            q('[data-scene="4"] [data-mask]'),
            { clipPath: 'circle(0% at 50% 58%)' },
            { clipPath: 'circle(75% at 50% 58%)', duration: 0.6 },
            3.8,
          )
          .fromTo(
            q('[data-scene="4"] [data-zoom]'),
            { scale: 1.1 },
            { scale: 1, duration: 0.9, ease: 'none' },
            3.8,
          )
          .fromTo(
            q('[data-tag]'),
            { y: 40, rotate: -9, autoAlpha: 0 },
            { y: 0, rotate: -3, autoAlpha: 1, duration: 0.3, ease: 'power3.out' },
            4.05,
          )
          .fromTo(
            q('[data-qr]'),
            { scale: 0.6, autoAlpha: 0 },
            { scale: 1, autoAlpha: 1, duration: 0.2 },
            4.2,
          )
          .fromTo(
            q('[data-scene="4"] [data-caption]'),
            { y: 16, autoAlpha: 0 },
            { y: 0, autoAlpha: 1, duration: 0.25 },
            4.1,
          )
          // Keep the timeline exactly five units long so chapter centres line up.
          .set({}, {}, 5);

        return () => tl.scrollTrigger?.kill();
      });

      // Small screens with motion: each chapter photograph unmasks once as it arrives.
      mm.add(`${QUERIES.motion} and (max-width: 1023px)`, () => {
        for (const photo of gsap.utils.toArray<HTMLElement>(
          '[data-chapter-photo]',
          section.current,
        )) {
          gsap.fromTo(
            photo,
            { clipPath: 'inset(100% 0% 0% 0% round 999px 999px 8px 8px)' },
            {
              clipPath: 'inset(0% 0% 0% 0% round 999px 999px 8px 8px)',
              duration: 0.9,
              ease: 'power3.out',
              scrollTrigger: {
                trigger: photo,
                start: 'top 85%',
                toggleActions: 'play none none reverse',
              },
            },
          );
          gsap.fromTo(
            photo.querySelector('img'),
            { scale: 1.12 },
            {
              scale: 1,
              duration: 1.2,
              ease: 'power2.out',
              scrollTrigger: {
                trigger: photo,
                start: 'top 85%',
                toggleActions: 'play none none reverse',
              },
            },
          );
        }
      });

      // Active chapter, with or without motion.
      for (const [index, chapter] of gsap.utils
        .toArray<HTMLElement>('[data-chapter]', section.current)
        .entries()) {
        ScrollTrigger.create({
          trigger: chapter,
          start: 'top center',
          end: 'bottom center',
          onToggle: (self) => {
            if (self.isActive) setActive(index);
          },
        });
      }
      return () => mm.revert();
    },
    { scope: section },
  );

  return (
    <section ref={section} id="story" className={styles.story} aria-labelledby="story-title">
      <div className={`${styles.frame} ${styles.storyIntro}`}>
        <h2 id="story-title" className={styles.headingLight} data-reveal>
          {t(STORY_INTRO.title)}
        </h2>
        <p className={styles.leadLight} data-reveal>
          {t(STORY_INTRO.text)}
        </p>
      </div>

      <div className={`${styles.frame} ${styles.storyBody}`}>
        <div className={styles.storyStage}>
          <StoryScenes />
          <ol className={styles.storyIndex} aria-label={t('Chapters')}>
            {STORY.map((chapter, index) => (
              <li key={chapter.id} aria-current={index === active ? 'step' : undefined}>
                <a href={`#chapter-${chapter.id}`}>
                  <span>{chapter.number}</span> {t(chapter.kicker)}
                </a>
              </li>
            ))}
          </ol>
        </div>

        <div className={styles.storyChapters} data-story-chapters>
          {STORY.map((chapter, index) => (
            <article
              key={chapter.id}
              id={`chapter-${chapter.id}`}
              className={styles.chapter}
              data-chapter
              aria-labelledby={`chapter-${chapter.id}-title`}
            >
              <p className={styles.chapterKicker}>
                <span>{chapter.number}</span> {t(chapter.kicker)}
              </p>
              <h3 id={`chapter-${chapter.id}-title`} className={styles.chapterTitle}>
                {t(chapter.title)}
              </h3>
              <p className={styles.chapterText}>{t(chapter.text)}</p>
              <figure className={styles.chapterPhoto} data-chapter-photo>
                <Image
                  src={CHAPTER_PHOTOS[index].src}
                  alt={t(CHAPTER_PHOTOS[index].alt)}
                  fill
                  sizes="(max-width: 767px) 92vw, 70vw"
                  loading="lazy"
                  style={{ objectPosition: CHAPTER_PHOTOS[index].position }}
                />
              </figure>
            </article>
          ))}
          <p className={styles.storyNote}>
            {t('Illustrative photography and sample brief. Not a real order or real artisan data.')}
          </p>
        </div>
      </div>
    </section>
  );
}
