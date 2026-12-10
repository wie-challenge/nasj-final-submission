'use client';
import { useEffect, useMemo, useState, useSyncExternalStore } from 'react';
import { QUERIES } from './motion-config';

function subscribeTo(query: string) {
  return (onChange: () => void) => {
    const list = window.matchMedia(query);
    list.addEventListener('change', onChange);
    return () => list.removeEventListener('change', onChange);
  };
}

/** Live media-query match. Returns `serverValue` during SSR and the first client render. */
export function useMediaQuery(query: string, serverValue = false) {
  const subscribe = useMemo(() => subscribeTo(query), [query]);
  return useSyncExternalStore(
    subscribe,
    () => window.matchMedia(query).matches,
    () => serverValue,
  );
}

/** Defaults to reduced motion on the server so nothing animates before we know. */
export function useReducedMotion() {
  return useMediaQuery(QUERIES.reduced, true);
}

export type WebGLSupport = 'unknown' | 'supported' | 'unsupported';

/** Detects WebGL once, after mount, without keeping a context alive. */
export function useWebGLSupport(): WebGLSupport {
  const [support, setSupport] = useState<WebGLSupport>('unknown');
  useEffect(() => {
    try {
      const canvas = document.createElement('canvas');
      const context = canvas.getContext('webgl2') ?? canvas.getContext('webgl');
      setSupport(context ? 'supported' : 'unsupported');
      (context as WebGLRenderingContext | null)?.getExtension('WEBGL_lose_context')?.loseContext();
    } catch {
      setSupport('unsupported');
    }
  }, []);
  return support;
}

/** Coarse device tier from hints the browser exposes; used to lower 3D quality. */
export function getDeviceTier(): 'low' | 'high' {
  if (typeof navigator === 'undefined') return 'low';
  const memory = (navigator as Navigator & { deviceMemory?: number }).deviceMemory ?? 4;
  const cores = navigator.hardwareConcurrency ?? 4;
  const small = window.matchMedia('(max-width: 767px)').matches;
  return memory <= 4 || cores <= 4 || small ? 'low' : 'high';
}

/** True once the element has come within `rootMargin` of the viewport. Never resets. */
export function useNearViewport<T extends Element>(
  ref: React.RefObject<T | null>,
  rootMargin = '200px',
) {
  const [near, setNear] = useState(false);
  useEffect(() => {
    const element = ref.current;
    if (!element || near) return;
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry?.isIntersecting) {
          setNear(true);
          observer.disconnect();
        }
      },
      { rootMargin },
    );
    observer.observe(element);
    return () => observer.disconnect();
  }, [ref, rootMargin, near]);
  return near;
}

/** Live visibility, used to stop rendering 3D when it scrolls out of view. */
export function useInViewport<T extends Element>(ref: React.RefObject<T | null>) {
  const [visible, setVisible] = useState(false);
  useEffect(() => {
    const element = ref.current;
    if (!element) return;
    const observer = new IntersectionObserver(([entry]) => setVisible(!!entry?.isIntersecting));
    observer.observe(element);
    return () => observer.disconnect();
  }, [ref]);
  return visible;
}
