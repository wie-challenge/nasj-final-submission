import { expect, test } from '@playwright/test';

const origin = 'http://127.0.0.1:3100';
const password = 'Browser-wellness-password-2026!';

test('only an artisane sees the health page, in French and in right-to-left Arabic on mobile', async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 360, height: 800 });
  await page.goto('/wellness');
  await expect(page).toHaveURL(/\/auth\/login/);

  const email = 'wellness-artisane@example.com';
  expect(
    (
      await request.post('/api/auth/sign-up/email', {
        headers: { Origin: origin },
        data: { email, name: 'Wellness Browser User', password },
      })
    ).status(),
  ).toBe(202);
  const { token } = await (
    await request.get(`${process.env.E2E_CONTROL_URL}/token?email=${encodeURIComponent(email)}`)
  ).json();
  expect(
    (await request.get(`/api/auth/verify-email?token=${encodeURIComponent(token)}`)).status(),
  ).toBe(200);

  await page.goto('/auth/login?next=%2Fwellness');
  await page.getByLabel('Email address', { exact: true }).fill(email);
  await page.getByLabel('Password', { exact: true }).fill(password);
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  await expect(page).toHaveURL(/\/welcome$/);
  // The page follows the site language, chosen in the header menu and kept in a cookie.
  await page.context().addCookies([{ name: 'nasj_locale', value: 'fr', url: origin }]);
  // Personal health belongs to the women artisanes: any other account is sent away.
  await page.goto('/wellness');
  await expect(page).toHaveURL(/\/welcome$/);
  expect(
    (
      await request.post(
        `${process.env.E2E_CONTROL_URL}/artisane-fixture?email=${encodeURIComponent(email)}`,
      )
    ).status(),
  ).toBe(200);
  await page.goto('/wellness');
  await expect(page).toHaveURL(/\/wellness$/);
  await expect(page.getByRole('heading', { name: 'Ma santé', exact: true })).toBeVisible();
  await expect(page.getByText('Cœur (battements par minute)', { exact: true })).toBeVisible();
  const reading = await page.request.get('/api/v1/wellbeing/me');
  expect(reading.status()).toBe(200);
  expect(await reading.json()).toMatchObject({ state: 'FINE', bracelet: { connected: true } });

  await page.context().addCookies([{ name: 'nasj_locale', value: 'ar', url: origin }]);
  await page.reload();
  await expect(page.locator('html')).toHaveAttribute('dir', 'rtl');
  await expect(page.getByRole('heading', { name: 'صحتي', exact: true })).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= document.documentElement.clientWidth,
    ),
  ).toBe(true);
});
