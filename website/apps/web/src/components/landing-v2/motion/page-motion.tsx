'use client';
import { gsap, ScrollTrigger, useGSAP } from './gsap';
import { MOTION, QUERIES } from './motion-config';

/**
 * Page-wide, low-cost reveals. Movement only, never opacity, so text never passes through
 * low contrast (the convention of the original landing page).
 * for anything marked `data-reveal` (and `data-reveal-group`
 * children). Content is fully visible without JavaScript and with reduced motion:
 * GSAP only sets the hidden start state once it is about to animate it.
 * Sections with their own timelines (hero, story, playground) do not use data-reveal.
 */
export function PageMotion() {
  useGSAP(() => {
    const mm = gsap.matchMedia();
    mm.add(QUERIES.motion, () => {
      for (const element of gsap.utils.toArray<HTMLElement>('[data-landing-v2] [data-reveal]')) {
        gsap.from(element, {
          y: MOTION.distance.reveal,
          duration: MOTION.duration.section,
          ease: MOTION.ease.out,
          scrollTrigger: { trigger: element, start: 'top 88%', once: true },
        });
      }
      for (const group of gsap.utils.toArray<HTMLElement>(
        '[data-landing-v2] [data-reveal-group]',
      )) {
        gsap.from(group.children, {
          y: MOTION.distance.reveal * 0.6,
          duration: MOTION.duration.component * 1.5,
          ease: MOTION.ease.out,
          stagger: MOTION.stagger.items,
          scrollTrigger: { trigger: group, start: 'top 85%', once: true },
        });
      }
      // Fonts and lazy images change heights after first layout.
      const refresh = () => ScrollTrigger.refresh();
      document.fonts?.ready.then(refresh);
      window.addEventListener('load', refresh, { once: true });
      return () => window.removeEventListener('load', refresh);
    });
    return () => mm.revert();
  });
  return null;
}
