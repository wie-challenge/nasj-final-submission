import type { Locale, Messages } from './config';
import { tables } from './tables';

// Only the server imports this file: the browser receives the one dictionary it needs from the
// root layout, never all of them.

function build(column: 0 | 1): Messages {
  const messages: Messages = {};
  for (const table of Object.values(tables))
    for (const [english, row] of Object.entries(table)) messages[english] = row[column];
  return messages;
}
const all: Record<Locale, Messages> = { en: {}, fr: build(0), ar: build(1) };

export const messagesFor = (locale: Locale): Messages => all[locale];
