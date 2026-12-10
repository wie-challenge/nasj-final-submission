import type { ReactNode } from 'react';
import Image from 'next/image';
import Link from 'next/link';
import { ArrowLeft } from 'lucide-react';
import { getT } from '@/i18n/server';
import { Weave, Wordmark } from './brand';
import styles from './auth.module.css';

export async function AuthLayout({ mode, children }: { mode: string; children: ReactNode }) {
  const t = await getT();
  const recovery = mode !== 'login' && mode !== 'register';
  return (
    <main className={`${styles.layout} ${recovery ? styles.recovery : ''}`} id="main-content">
      <div className={styles.photograph} aria-hidden="true">
        <Image src="/brand/artisan-weaving.jpg" alt="" fill sizes="100vw" preload />
      </div>
      <header className={styles.brand}>
        <Wordmark light />
      </header>
      {!recovery && (
        <aside className={styles.story}>
          <h2>
            {t('Made by her.')}
            <br />
            {t('Shared with the world.')}
          </h2>
          <p>{t('Connecting Tunisian craftsmanship with meaningful opportunities.')}</p>
        </aside>
      )}
      <div className={styles.card}>
        {!recovery && (
          <Link className={styles.back} href="/">
            <ArrowLeft size={20} className="flip-rtl" aria-hidden="true" />
            {t('Back to home')}
          </Link>
        )}
        {children}
      </div>
      <Weave className={styles.border} />
    </main>
  );
}
