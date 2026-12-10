import 'server-only';
import { cookies, headers } from 'next/headers';
import { type Locale, type Vars, fromAcceptLanguage, isLocale, translate } from './config';
import { messagesFor } from './messages';

/** The user's language: their saved choice, else their browser's, else English. */
export async function getLocale(): Promise<Locale> {
  const saved = (await cookies()).get('nasj_locale')?.value;
  if (isLocale(saved)) return saved;
  return fromAcceptLanguage((await headers()).get('accept-language'));
}

/** t() for server components. */
export async function getT() {
  const locale = await getLocale();
  const messages = messagesFor(locale);
  return (text: string, vars?: Vars) => translate(messages, text, vars);
}
