'use client';
// Single registration point for GSAP plugins. Import gsap, ScrollTrigger and useGSAP from here
// so plugins are registered exactly once and only in landing-page client bundles.
import { useGSAP } from '@gsap/react';
import gsap from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';

if (typeof window !== 'undefined') {
  gsap.registerPlugin(ScrollTrigger, useGSAP);
  // Mobile browsers resize the viewport when the URL bar hides; do not re-layout on that.
  ScrollTrigger.config({ ignoreMobileResize: true });
}

export { gsap, ScrollTrigger, useGSAP };
