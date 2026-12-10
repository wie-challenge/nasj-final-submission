# Translations (English, French, Arabic)

The website shows every page in English, French or Arabic. Arabic pages run right to left.

## How the language is chosen

1. The `nasj_locale` cookie. The EN · FR · ع switch, in the header and on the home page, sets it
   for one year.
2. If the cookie is missing, the browser's `Accept-Language` header.
3. If neither one gives a match, English.

The server reads the language in `src/i18n/server.ts` and sets `<html lang dir>`. The client gets
only the dictionary for the active language (`I18nProvider` in `src/i18n/client.tsx`). The URLs
stay the same in all three languages.

## Writing text

The English text is the key. If a text has no translation, the English is shown.

- Client components: `const t = useT();` then `t('Save profile')`. With a value, write
  `t('{count} accounts', { count })`. If you also need the language or the text direction, use
  `useI18n()`, which returns `{ t, locale, dir, setLocale }`.
- Server components: `const t = await getT();` and `getLocale()` from `src/i18n/server.ts`.
- Text kept in data and translated later, such as menu labels, page titles or thrown errors: wrap
  it in `msg('...')`, which marks it for the check below, and call `t(value)` where it is shown.
- Dates: `toLocaleDateString(intlLocale[locale])`.
- Write whole sentences with `{placeholders}`. Never join pieces of a sentence together, because
  word order differs between languages.
- Styles: use logical CSS (`ms-`, `pe-`, `start-`, `end-`, `inset-inline-*`) so layouts flip in
  Arabic. Give arrows the class `flip-rtl`.

Shared pieces translate what they receive: `ActionForm` (label, success message, confirm text and
errors), `Input`, `Select`, `Modal`, `ResourceState` and `NextStep`. API error messages are
translated in `ApiError` (`src/lib/api.ts`). Form check messages follow the language through Zod's
own locales.

## Tables

Translations live in `src/i18n/tables/*.ts`, one file per area: `common`, `shell`, `ui`, `landing`,
`auth`, `orders`, `market`, `errors` and `account`. Each entry is
`'English': ['Français', 'العربية']`. To add an area, create a table and add it to `tables/index.ts`.

The site uses formal Arabic everywhere. The exception is Nasouj's own text (suggested questions,
cards, buttons, status), which is Tunisian Derja and lives in the assistant components.

## Checks

`apps/web/test/i18n.test.ts` fails when:

- a literal `t('...')` or `msg('...')` has no French or Arabic;
- a translation loses a `{placeholder}`;
- the same English key has two different translations in two tables.

The test cannot see text built at run time, such as `t(humanize(status))`. Add those status words
to a table by hand.

## Not translated yet

- Emails sent by the API are in English only.
- Older pages that are not in the menu (the legacy trace page, the older payment and organization
  panels) are in English.
- The French and Arabic text has not been reviewed by a qualified translator. See #44 in
  [known gaps](../08-backlog-and-acceptance/known-gaps.md).
