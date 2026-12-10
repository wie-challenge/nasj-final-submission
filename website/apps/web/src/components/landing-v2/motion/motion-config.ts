// One motion language for the whole landing page. Durations are in seconds (GSAP units).
export const MOTION = {
  duration: {
    micro: 0.2, // 150–250 ms: hovers, toggles, button feedback
    component: 0.4, // 300–500 ms: panels, tabs, cards
    section: 0.75, // 600–900 ms: section reveals
    cinematic: 1.1, // 800–1200 ms: hero assembly, story transitions
  },
  ease: {
    out: 'power3.out',
    inOut: 'power2.inOut',
    expo: 'expo.out',
    soft: 'sine.inOut',
  },
  stagger: {
    words: 0.06,
    items: 0.08,
  },
  distance: {
    reveal: 28,
    parallax: 18,
  },
} as const;

/** Media queries shared by gsap.matchMedia and CSS. Keep in sync with landing-v2.module.css. */
export const QUERIES = {
  motion: '(prefers-reduced-motion: no-preference)',
  reduced: '(prefers-reduced-motion: reduce)',
  desktop: '(min-width: 1024px)',
  finePointer: '(hover: hover) and (pointer: fine)',
} as const;
