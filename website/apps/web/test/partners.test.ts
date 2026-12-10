import assert from 'node:assert/strict';
import { existsSync } from 'node:fs';
import { registerHooks } from 'node:module';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import {
  getOrderedPartners,
  getPartnersCopy,
  PARTNERS,
  PARTNERS_COPY,
  type PartnerEntry,
  type PartnerLocale,
} from '../src/lib/partners';

registerHooks({
  load(url, context, nextLoad) {
    if (url.endsWith('.css')) {
      return {
        format: 'module',
        shortCircuit: true,
        source: 'export default new Proxy({}, { get: (_, prop) => String(prop) });',
      };
    }
    if (url.includes('/next/image')) {
      return {
        format: 'module',
        shortCircuit: true,
        source: `
          import { createElement } from 'react';
          export default function MockImage({ unoptimized, ...props }) {
            return createElement('img', props);
          }
        `,
      };
    }
    return nextLoad(url, context);
  },
});

const { LandingPartners } = await import('../src/components/landing/landing-partners');

test('partner registry includes AvyloAI with verified URL and local SVG asset', () => {
  assert.equal(PARTNERS.length, 1);
  const avylo = PARTNERS[0];
  assert.equal(avylo.id, 'avyloai');
  assert.equal(avylo.name, 'AvyloAI');
  assert.equal(avylo.url, 'https://avyloai.com');
  assert.equal(avylo.logo.src, '/partners/avyloai-logo.svg');
  assert.ok(avylo.logo.width > 0 && avylo.logo.height > 0);

  const assetPath = fileURLToPath(new URL(`../public${avylo.logo.src}`, import.meta.url));
  assert.equal(existsSync(assetPath), true, `Missing local asset at ${assetPath}`);

  for (const locale of ['en', 'fr', 'ar'] as const) {
    assert.ok(avylo.alt[locale].trim().length > 0);
  }
});

test('partners i18n provides complete EN, FR, and AR copy with RTL for Arabic', () => {
  const locales: PartnerLocale[] = ['en', 'fr', 'ar'];
  const baseKeys = Object.keys(PARTNERS_COPY.en).sort();

  for (const locale of locales) {
    const copy = getPartnersCopy(locale);
    assert.deepEqual(Object.keys(copy).sort(), baseKeys);
    assert.equal(copy.dir, locale === 'ar' ? 'rtl' : 'ltr');
    assert.ok(copy.title.trim().length > 0);
    assert.ok(copy.subtitle.trim().length > 0);
    assert.ok(copy.visitLabel.trim().length > 0);
  }

  assert.equal(getPartnersCopy('en').title, 'Our Partners');
  assert.equal(getPartnersCopy('fr').title, 'Nos partenaires');
  assert.equal(getPartnersCopy('ar').title, 'شركاؤنا');
});

test('getOrderedPartners sorts by order ascending without mutating input', () => {
  const input: PartnerEntry[] = [
    { ...PARTNERS[0], id: 'second', order: 2 },
    { ...PARTNERS[0], id: 'first', order: 1 },
  ];
  const ordered = getOrderedPartners(input);
  assert.deepEqual(
    ordered.map((p) => p.id),
    ['first', 'second'],
  );
  assert.deepEqual(
    input.map((p) => p.id),
    ['second', 'first'],
  );
});

test('LandingPartners renders single-partner centered layout, localized copy, and safe external link', () => {
  const enHtml = renderToStaticMarkup(createElement(LandingPartners, { initialLocale: 'en' }));
  assert.match(enHtml, /id="partners"/);
  assert.match(enHtml, /lang="en"/);
  assert.match(enHtml, /dir="ltr"/);
  assert.match(enHtml, /data-partner-layout="single"/);
  assert.match(enHtml, /Our Partners/);
  assert.match(enHtml, /Building a stronger ecosystem through meaningful collaborations\./);
  assert.match(enHtml, /href="https:\/\/avyloai\.com"/);
  assert.match(enHtml, /target="_blank"/);
  assert.match(enHtml, /rel="noopener noreferrer"/);
  assert.match(enHtml, /AvyloAI/);

  const frHtml = renderToStaticMarkup(createElement(LandingPartners, { initialLocale: 'fr' }));
  assert.match(frHtml, /lang="fr"/);
  assert.match(frHtml, /dir="ltr"/);
  assert.match(frHtml, /Nos partenaires/);
  assert.match(frHtml, /Construire un écosystème plus fort grâce à des collaborations durables\./);

  const arHtml = renderToStaticMarkup(createElement(LandingPartners, { initialLocale: 'ar' }));
  assert.match(arHtml, /lang="ar"/);
  assert.match(arHtml, /dir="rtl"/);
  assert.match(arHtml, /شركاؤنا/);
  assert.match(arHtml, /نبني منظومة أقوى من خلال شراكات مثمرة\./);
});

test('LandingPartners adapts automatically to grid layout for multiple partners and omits empty state', () => {
  const multiHtml = renderToStaticMarkup(
    createElement(LandingPartners, {
      partners: [
        PARTNERS[0],
        {
          ...PARTNERS[0],
          id: 'second-partner',
          name: 'Second Partner',
          order: 2,
        },
      ],
    }),
  );
  assert.match(multiHtml, /data-partner-layout="grid"/);
  assert.match(multiHtml, /Second Partner/);

  const emptyHtml = renderToStaticMarkup(createElement(LandingPartners, { partners: [] }));
  assert.equal(emptyHtml, '');
});
