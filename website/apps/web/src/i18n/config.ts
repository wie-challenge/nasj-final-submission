// The platform's languages. Text is written in English in the code and translated through
// t('English text'); the English text is the key, so an untranslated text still shows (in
// English) instead of breaking the page. Arabic is formal Arabic (user decision, 8 Dec 2026)
// and is laid out right to left.

export const locales = ['en', 'fr', 'ar'] as const;
export type Locale = (typeof locales)[number];
export const defaultLocale: Locale = 'en';
export const LOCALE_COOKIE = 'nasj_locale';

export const localeNames: Record<Locale, string> = {
  en: 'English',
  fr: 'Français',
  ar: 'العربية',
};

export const isLocale = (value: unknown): value is Locale =>
  typeof value === 'string' && (locales as readonly string[]).includes(value);

export const dirOf = (locale: Locale) => (locale === 'ar' ? 'rtl' : 'ltr');

/** First supported language in an Accept-Language header, for a first visit. */
export function fromAcceptLanguage(header: string | null): Locale {
  for (const part of (header ?? '').split(',')) {
    const code = part.split(';')[0]?.trim().slice(0, 2).toLowerCase();
    if (isLocale(code)) return code;
  }
  return defaultLocale;
}

// Date and number formats for each language; Tunisian Arabic formats keep Western digits.
export const intlLocale: Record<Locale, string> = { en: 'en-GB', fr: 'fr-FR', ar: 'ar-TN' };

/** Marks a text kept in data (a menu label, a status name) to be translated where it is shown. */
export const msg = (text: string) => text;

export type Messages = Record<string, string>;
export type Vars = Record<string, string | number>;

/** The translation of `text`, or `text` itself; "{name}" is replaced by vars.name. */
export function translate(messages: Messages, text: string, vars?: Vars): string {
  const template = messages[text] ?? text;
  return vars
    ? template.replace(/\{(\w+)\}/g, (match, name: string) =>
        name in vars ? String(vars[name]) : match,
      )
    : template;
}
