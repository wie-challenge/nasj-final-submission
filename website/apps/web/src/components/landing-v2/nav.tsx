'use client';
import { useT } from '@/i18n/client';
import { Menu, X } from 'lucide-react';
import Image from 'next/image';
import Link from 'next/link';
import { useEffect, useRef, useState } from 'react';
import { NAV_LINKS } from './content';
import styles from './landing-v2.module.css';
import { Magnetic } from './motion/magnetic';

/**
 * Floating pill navigation. Becomes compact once the hero is behind the visitor, highlights
 * the section in view, and uses a native <dialog> on small screens (focus trap, Escape and
 * inert background come from the browser).
 */
export function LandingNav() {
  const t = useT();
  const [compact, setCompact] = useState(false);
  const [active, setActive] = useState<string | null>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const menuButton = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    const onScroll = () => setCompact(window.scrollY > 72);
    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => window.removeEventListener('scroll', onScroll);
  }, []);

  useEffect(() => {
    const sections = NAV_LINKS.map((link) => document.getElementById(link.id)).filter(
      (element): element is HTMLElement => element !== null,
    );
    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) if (entry.isIntersecting) setActive(entry.target.id);
      },
      { rootMargin: '-45% 0px -50% 0px' },
    );
    for (const section of sections) observer.observe(section);
    return () => observer.disconnect();
  }, []);

  const closeMenu = () => {
    dialog.current?.close();
    menuButton.current?.focus();
  };

  return (
    <header className={styles.nav} data-compact={compact ? '' : undefined}>
      <div className={styles.navPill}>
        <Link href="/" className={styles.navLogo}>
          <Image
            src="/brand/nasj-logo.png"
            alt="NASJ | نسج"
            width={960}
            height={219}
            loading="eager"
          />
        </Link>
        <nav aria-label={t('Main')} className={styles.navLinks}>
          {NAV_LINKS.map((link) => (
            <a
              key={link.id}
              href={`#${link.id}`}
              aria-current={active === link.id ? 'location' : undefined}
            >
              {t(link.label)}
            </a>
          ))}
        </nav>
        <div className={styles.navActions}>
          <Link href="/auth/login" className={styles.navSignIn}>
            {t('Sign in')}
          </Link>
          <Magnetic className={styles.navCta}>
            <Link className={styles.btnSmall} href="/auth/register">
              {t('Get started')}
            </Link>
          </Magnetic>
          <button
            ref={menuButton}
            type="button"
            className={styles.navMenuButton}
            aria-haspopup="dialog"
            onClick={() => dialog.current?.showModal()}
          >
            <Menu size={20} aria-hidden="true" />
            <span className={styles.srOnly}>{t('Open menu')}</span>
          </button>
        </div>
      </div>

      <dialog
        ref={dialog}
        className={styles.navDrawer}
        aria-label={t('Menu')}
        onClose={() => menuButton.current?.focus()}
      >
        <div className={styles.navDrawerHead}>
          <Image src="/brand/nasj-logo.png" alt="NASJ | نسج" width={960} height={219} />
          <button type="button" className={styles.navMenuButton} onClick={closeMenu}>
            <X size={20} aria-hidden="true" />
            <span className={styles.srOnly}>{t('Close menu')}</span>
          </button>
        </div>
        <nav aria-label={t('Mobile')}>
          {NAV_LINKS.map((link) => (
            <a key={link.id} href={`#${link.id}`} onClick={() => dialog.current?.close()}>
              {t(link.label)}
            </a>
          ))}
        </nav>
        <div className={styles.navDrawerActions}>
          <Link className={styles.btn} href="/auth/register">
            {t('Get started')}
          </Link>
          <Link className={styles.textLink} href="/auth/login">
            {t('Sign in')}
          </Link>
        </div>
      </dialog>
    </header>
  );
}
