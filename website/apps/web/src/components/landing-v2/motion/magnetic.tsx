'use client';
import { useRef } from 'react';
import { gsap, useGSAP } from './gsap';
import { MOTION, QUERIES } from './motion-config';

/**
 * Pulls its child gently toward the pointer. Only on fine pointers with motion allowed;
 * keyboard focus and touch behave exactly like a normal link or button.
 */
export function Magnetic({
  children,
  strength = 0.28,
  className,
}: {
  children: React.ReactNode;
  strength?: number;
  className?: string;
}) {
  const ref = useRef<HTMLSpanElement>(null);

  useGSAP(
    () => {
      const element = ref.current;
      if (!element) return;
      const mm = gsap.matchMedia();
      mm.add(`${QUERIES.motion} and ${QUERIES.finePointer}`, () => {
        const toX = gsap.quickTo(element, 'x', {
          duration: MOTION.duration.component,
          ease: MOTION.ease.out,
        });
        const toY = gsap.quickTo(element, 'y', {
          duration: MOTION.duration.component,
          ease: MOTION.ease.out,
        });
        const move = (event: PointerEvent) => {
          const box = element.getBoundingClientRect();
          toX((event.clientX - (box.left + box.width / 2)) * strength);
          toY((event.clientY - (box.top + box.height / 2)) * strength);
        };
        const leave = () => {
          toX(0);
          toY(0);
        };
        element.addEventListener('pointermove', move);
        element.addEventListener('pointerleave', leave);
        return () => {
          element.removeEventListener('pointermove', move);
          element.removeEventListener('pointerleave', leave);
          gsap.set(element, { x: 0, y: 0 });
        };
      });
      return () => mm.revert();
    },
    { scope: ref },
  );

  return (
    <span ref={ref} className={className} style={{ display: 'inline-flex' }}>
      {children}
    </span>
  );
}
