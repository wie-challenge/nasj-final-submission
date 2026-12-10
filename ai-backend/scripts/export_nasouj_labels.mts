// Writes src/nasj_ai/assistant_v1/labels.json: the French and Arabic names of every page, button
// and step that Nasouj's articles and prompts quote in English. Taken from the website's own
// translations, so Nasouj names exactly what the user sees. Run again when an article changes:
//   cd website && npx tsx ../ai-backend/scripts/export_nasouj_labels.mts
// Prints the quoted names that have no translation (most are ordinary quotes, not labels).
import { readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';

const root = join(import.meta.dirname, '..', 'src', 'nasj_ai', 'assistant_v1');
const website = process.argv[2] ?? process.cwd();
const module_ = await import(
  pathToFileURL(join(website, 'apps/web/src/i18n/tables/index.ts')).href
);
const tables: Record<string, Record<string, [string, string]>> =
  module_.tables ?? module_.default.tables;
// Same merge as the website's messages.ts: a later table wins.
const all = new Map<string, [string, string]>();
for (const table of Object.values(tables))
  for (const [en, pair] of Object.entries(table)) all.set(en, pair);
// "Support cases" is written "Support cases." and "Needed by" is "Needed by (optional)" there.
const find = (en: string): [string, string] | undefined => {
  if (all.has(en)) return all.get(en);
  for (const [suffix, trim] of [['.', /\.$/], [' (optional)', / \([^)]*\)$/]] as const) {
    const pair = all.get(en + suffix);
    if (pair) return [pair[0].replace(trim, ''), pair[1].replace(trim, '')];
  }
  return undefined;
};

const files = (dir: string): string[] =>
  readdirSync(dir, { withFileTypes: true }).flatMap((f) =>
    f.isDirectory() ? files(join(dir, f.name)) : f.name.endsWith('.md') ? [join(dir, f.name)] : [],
  );
const text = [...files(join(root, 'knowledge')), ...files(join(root, 'profiles')), join(root, 'prompt.py')]
  .map((f) => readFileSync(f, 'utf8'))
  .join('\n');
const labels: Record<string, { fr: string; ar: string }> = {};
const missing: string[] = [];
for (const [, quoted] of new Set([...text.matchAll(/"([A-Z][^"\n]{2,70})"/g)].map((m) => m[0])).entries()) {
  const en = quoted.slice(1, -1);
  const pair = find(en);
  if (pair) labels[en] = { fr: pair[0], ar: pair[1] };
  else missing.push(en);
}
const sorted = Object.fromEntries(Object.entries(labels).sort(([a], [b]) => a.localeCompare(b)));
writeFileSync(join(root, 'labels.json'), JSON.stringify(sorted, null, 2) + '\n');
console.log(`${Object.keys(sorted).length} labels. Not translated: ${missing.join(' | ')}`);
