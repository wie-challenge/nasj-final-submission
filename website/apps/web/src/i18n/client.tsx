'use client';
import { useRouter } from 'next/navigation';
import {
  createContext,
  type KeyboardEvent,
  type ReactNode,
  useCallback,
  useContext,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
} from 'react';
import {
  type Locale,
  LOCALE_COOKIE,
  type Messages,
  type Vars,
  defaultLocale,
  dirOf,
  localeNames,
  locales,
  translate,
} from './config';
import { z } from 'zod';
import ar from 'zod/v4/locales/ar.js';
import en from 'zod/v4/locales/en.js';
import fr from 'zod/v4/locales/fr.js';
import { setApiMessages } from '@/lib/api';
import { Flag } from './flags';

// Form checks (zod) speak the same language; zod ships these translations.
const zodLocales = { en, fr, ar };

type I18n = {
  locale: Locale;
  dir: 'ltr' | 'rtl';
  t: (text: string, vars?: Vars) => string;
  setLocale: (locale: Locale) => void;
};

const I18nContext = createContext<I18n>({
  locale: defaultLocale,
  dir: 'ltr',
  t: (text, vars) => translate({}, text, vars),
  setLocale: () => {},
});

export function I18nProvider({
  locale,
  messages,
  children,
}: {
  locale: Locale;
  messages: Messages;
  children: ReactNode;
}) {
  const router = useRouter();
  setApiMessages(messages);
  z.config(zodLocales[locale]());
  const setLocale = useCallback(
    (next: Locale) => {
      // A year; the server reads it to pick the dictionary and the page direction.
      // biome-ignore lint/suspicious/noDocumentCookie: a plain preference cookie, read by the server
      document.cookie = `${LOCALE_COOKIE}=${next}; path=/; max-age=31536000; samesite=lax`;
      router.refresh();
    },
    [router],
  );
  const value = useMemo<I18n>(
    () => ({
      locale,
      dir: dirOf(locale),
      t: (text, vars) => translate(messages, text, vars),
      setLocale,
    }),
    [locale, messages, setLocale],
  );
  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export const useI18n = () => useContext(I18nContext);
/** t('English text', {vars}) in client components. */
export const useT = () => useContext(I18nContext).t;

/**
 * The language menu: a button with the current flag and language; it opens a list of the three
 * languages. Escape or a click elsewhere closes it; arrow keys move through the list.
 */
export function LanguageSwitcher({ className = 'language-switcher' }: { className?: string }) {
  const { locale, setLocale, t } = useI18n();
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const listId = useId();

  useEffect(() => {
    if (!open) return;
    const outside = (event: PointerEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener('pointerdown', outside);
    root.current?.querySelector<HTMLButtonElement>('[aria-current="true"]')?.focus();
    return () => document.removeEventListener('pointerdown', outside);
  }, [open]);

  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key === 'Escape' && open) {
      event.stopPropagation();
      setOpen(false);
      trigger.current?.focus();
      return;
    }
    if (!open || (event.key !== 'ArrowDown' && event.key !== 'ArrowUp')) return;
    event.preventDefault();
    const items = [...(root.current?.querySelectorAll<HTMLButtonElement>('li button') ?? [])];
    const at = items.indexOf(document.activeElement as HTMLButtonElement);
    const step = event.key === 'ArrowDown' ? 1 : -1;
    items[(at + step + items.length) % items.length]?.focus();
  };

  return (
    // biome-ignore lint/a11y/noStaticElementInteractions: keys only move focus between the buttons inside
    <div ref={root} className={className} onKeyDown={onKeyDown}>
      <button
        ref={trigger}
        type="button"
        className="language-trigger"
        aria-expanded={open}
        aria-controls={listId}
        onClick={() => setOpen((value) => !value)}
      >
        <span className="sr-only">{t('Language')}: </span>
        <Flag locale={locale} />
        <span className="language-name" lang={locale}>
          {localeNames[locale]}
        </span>
        <svg
          className="language-chevron"
          viewBox="0 0 12 12"
          width="12"
          height="12"
          aria-hidden="true"
        >
          <path d="M2.5 4.5 6 8l3.5-3.5" fill="none" stroke="currentColor" strokeWidth="1.6" />
        </svg>
      </button>
      <ul id={listId} hidden={!open}>
        {locales.map((item) => (
          <li key={item}>
            <button
              type="button"
              lang={item}
              aria-current={locale === item}
              onClick={() => {
                setOpen(false);
                if (locale !== item) setLocale(item);
                trigger.current?.focus();
              }}
            >
              <Flag locale={item} />
              <span>{localeNames[item]}</span>
              {locale === item && (
                <svg
                  className="language-check"
                  viewBox="0 0 12 12"
                  width="12"
                  height="12"
                  aria-hidden="true"
                >
                  <path d="M2 6.5 5 9l5-6" fill="none" stroke="currentColor" strokeWidth="1.8" />
                </svg>
              )}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
