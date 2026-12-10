import assert from 'node:assert/strict';
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { test } from 'node:test';
import { fromAcceptLanguage, translate } from '../src/i18n/config';
import { tables } from '../src/i18n/tables';

const SRC = join(import.meta.dirname, '..', 'src');

function files(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return files(path);
    return /\.tsx?$/.test(name) && !path.includes(`${join('src', 'i18n')}`) ? [path] : [];
  });
}

// Every literal t('...') or msg('...') in the code; t(variable) cannot be checked here.
const CALL = /\b(?:t|msg)\(\s*(?:'((?:[^'\\\n]|\\.)*)'|"((?:[^"\\\n]|\\.)*)")/g;
const unquote = (text: string) => text.replace(/\\(.)/g, '$1');

test('every text the code translates has a French and an Arabic version', () => {
  const known = new Map<string, readonly [string, string]>();
  for (const table of Object.values(tables))
    for (const [english, row] of Object.entries(table)) known.set(english, row);
  const missing = new Set<string>();
  for (const file of files(SRC))
    for (const match of readFileSync(file, 'utf8').matchAll(CALL)) {
      const text = unquote(match[1] ?? match[2] ?? '');
      const row = known.get(text);
      if (!row?.[0].trim() || !row[1].trim()) missing.add(text);
    }
  assert.deepEqual([...missing].sort(), [], 'add these to a table in src/i18n/tables');
});

test('a text translated in two tables is translated the same way', () => {
  const seen = new Map<string, string>();
  for (const [area, table] of Object.entries(tables))
    for (const [english, row] of Object.entries(table)) {
      const before = seen.get(english);
      assert.ok(!before || before === row.join('|'), `${english} differs in ${area}`);
      seen.set(english, row.join('|'));
    }
});

test('translations keep their {placeholders}', () => {
  for (const table of Object.values(tables))
    for (const [english, [fr, ar]] of Object.entries(table)) {
      const names = (text: string) => (text.match(/\{\w+\}/g) ?? []).sort().join(',');
      assert.equal(names(fr), names(english), `fr: ${english}`);
      assert.equal(names(ar), names(english), `ar: ${english}`);
    }
});

test('translate falls back to English and fills in values', () => {
  assert.equal(translate({}, 'Order {code}', { code: 'NSJ-1' }), 'Order NSJ-1');
  assert.equal(
    translate({ 'Order {code}': 'Commande {code}' }, 'Order {code}', { code: 'NSJ-1' }),
    'Commande NSJ-1',
  );
  assert.equal(fromAcceptLanguage('ar-TN,ar;q=0.9,fr;q=0.8'), 'ar');
  assert.equal(fromAcceptLanguage('de-DE,fr;q=0.5'), 'fr');
  assert.equal(fromAcceptLanguage(null), 'en');
});
