import assert from 'node:assert/strict';
import { writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { chromium } from '@playwright/test';
import { loopbackOrigin } from '../config/environments.js';

export async function measureBrowser(
  origin: string,
  account: { email: string; password: string },
  reports: string,
) {
  loopbackOrigin(origin);
  const browser = await chromium.launch({
    executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE,
  });
  try {
    const context = await browser.newContext({
      viewport: { width: 1365, height: 768 },
      serviceWorkers: 'block',
    });
    await context.route('**/*', (route) =>
      new URL(route.request().url()).origin === origin ? route.continue() : route.abort(),
    );
    const page = await context.newPage();
    page.setDefaultTimeout(10000);
    const samples = [];
    for (const path of ['/', '/auth/login']) {
      const response = await page.goto(origin + path, { waitUntil: 'load', timeout: 20000 });
      assert.equal(response?.status(), 200);
      assert.ok(await page.title());
      samples.push(
        await page.evaluate(() => {
          const nav = performance.getEntriesByType('navigation')[0] as PerformanceNavigationTiming;
          return {
            path: location.pathname,
            ttfbMs: nav.responseStart,
            domContentLoadedMs: nav.domContentLoadedEventEnd,
            loadMs: nav.loadEventEnd || performance.now(),
            transferBytes: nav.transferSize,
            firstContentfulPaintMs:
              performance.getEntriesByName('first-contentful-paint')[0]?.startTime ?? null,
          };
        }),
      );
    }
    await page.getByLabel('Email address').fill(account.email);
    await page.getByLabel('Password', { exact: true }).fill(account.password);
    const loginResponse = page.waitForResponse(
      (response) => response.url() === `${origin}/api/auth/sign-in/email`,
    );
    await page.getByRole('button', { name: 'Sign in', exact: true }).click();
    assert.equal((await loginResponse).status(), 200);
    const me = await context.request.get(`${origin}/api/v1/me`, { maxRedirects: 0, timeout: 5000 });
    assert.equal((await me.json()).user.email, account.email);
    await writeFile(
      join(reports, 'browser.json'),
      JSON.stringify({ samples, sessionVerified: true }, null, 2),
    );
  } finally {
    await browser.close();
  }
}
