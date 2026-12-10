import { mkdir } from 'node:fs/promises';
import { test, expect, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import { actionEmail } from '../../apps/api/src/modules/mail/action-email';

const origin = 'http://127.0.0.1:3100';
const password = 'Synthetic-identity-design-password-2026!';
const widths = [1920, 1672, 1440, 1280, 1024, 768, 390, 320];
const output = 'output/playwright/nasj-redesign';

test.beforeEach(async ({ page }) => {
  page.setDefaultTimeout(10000);
});

async function capture(page: Page, name: string) {
  await mkdir(output, { recursive: true });
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({ path: `${output}/${name}.png`, fullPage: true, animations: 'disabled' });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), name).toBe(
    true,
  );
}

async function accessible(page: Page) {
  const result = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa'])
    .analyze();
  expect(result.violations).toEqual([]);
}

async function token(page: Page, email: string, kind = 'verify') {
  const response = await page.request.get(
    `${process.env.E2E_CONTROL_URL}/token?email=${encodeURIComponent(email)}&kind=${kind}`,
  );
  expect(response.ok()).toBeTruthy();
  return (await response.json()).token as string;
}

async function account(page: Page, email: string) {
  expect(
    (
      await page.request.post('/api/auth/sign-up/email', {
        headers: { Origin: origin },
        data: { name: 'Design Applicant', email, password },
      })
    ).status(),
  ).toBe(202);
  const verification = await token(page, email);
  expect(
    (
      await page.request.get(`/api/auth/verify-email?token=${encodeURIComponent(verification)}`)
    ).status(),
  ).toBe(200);
  expect(
    (
      await page.request.post('/api/auth/sign-in/email', {
        headers: { Origin: origin },
        data: { email, password },
      })
    ).status(),
  ).toBe(200);
}

test('authentication layouts reflow, keep labels, and expose clear verification and recovery states', async ({
  page,
}) => {
  test.setTimeout(240000);
  for (const mode of ['login', 'register', 'forgot-password', 'reset-password', 'verify-email']) {
    await page.goto(`/auth/${mode}`);
    for (const width of widths) {
      await page.setViewportSize({ width, height: 941 });
      await capture(page, `${mode}-${width}`);
    }
    await accessible(page);
  }
  await page.setViewportSize({ width: 1672, height: 941 });
  await page.goto('/auth/forgot-password');
  await page.getByLabel('Email address', { exact: true }).fill('design-recovery@example.com');
  await page.getByRole('button', { name: 'Send recovery link' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Check your inbox');
  for (const width of widths) {
    await page.setViewportSize({ width, height: 941 });
    await capture(page, `recovery-confirmation-${width}`);
  }
  await accessible(page);
  await page.goto('/auth/verify-email#token=synthetic-expired-link');
  await expect(page.getByRole('alert')).toBeVisible();
  expect(await page.evaluate(() => location.hash)).toBe('');
  for (const width of widths) {
    await page.setViewportSize({ width, height: 941 });
    await capture(page, `verification-error-${width}`);
  }
  await accessible(page);
  // The error state allows another email; the API still enforces eligibility and enumeration protection.
  await page.getByRole('button', { name: 'Request a new link' }).click();
  await page.getByLabel('Email address', { exact: true }).fill('design-recovery@example.com');
  await page.getByRole('button', { name: 'Send verification email' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Check your inbox');
});

test('verified and new-password states preserve token cleanup and never offer a contradictory resend', async ({
  page,
}) => {
  const email = 'design-verification@example.com';
  await page.setViewportSize({ width: 1672, height: 941 });
  expect(
    (
      await page.request.post('/api/auth/sign-up/email', {
        headers: { Origin: origin },
        data: { name: 'Design Verification', email, password },
      })
    ).status(),
  ).toBe(202);
  await page.goto(`/auth/verify-email#token=${encodeURIComponent(await token(page, email))}`);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Email verified');
  await expect(page.getByRole('button', { name: 'Send verification email' })).toHaveCount(0);
  expect(await page.evaluate(() => location.hash)).toBe('');
  for (const width of widths) {
    await page.setViewportSize({ width, height: 941 });
    await capture(page, `verification-success-${width}`);
  }
  await accessible(page);
  await page.goto('/auth/forgot-password');
  await page.getByLabel('Email address', { exact: true }).fill(email);
  await page.getByRole('button', { name: 'Send recovery link' }).click();
  await expect(page.getByRole('status')).toBeVisible();
  await page.goto(
    `/auth/reset-password#token=${encodeURIComponent(await token(page, email, 'reset'))}`,
  );
  await expect(page.getByLabel('New password', { exact: true })).toBeVisible();
  expect(await page.evaluate(() => location.hash)).toBe('');
  for (const width of widths) {
    await page.setViewportSize({ width, height: 941 });
    await capture(page, `new-password-${width}`);
  }
  await accessible(page);
});

test('both organization dialogs reflow, trap focus, save real drafts and retain document verification', async ({
  page,
}) => {
  test.setTimeout(240000);
  await account(page, 'design-company@example.com');
  await page.goto('/welcome');
  const company = page.getByRole('button', { name: /Create a company/ });
  await expect(company).toBeVisible();
  for (const width of widths) {
    await page.setViewportSize({ width, height: 941 });
    await capture(page, `welcome-${width}`);
  }
  await accessible(page);
  for (const locale of ['fr', 'ar']) {
    await page.context().addCookies([{ name: 'nasj_locale', value: locale, url: origin }]);
    await page.reload();
    for (const width of [1672, 320]) {
      await page.setViewportSize({ width, height: 941 });
      await capture(page, `welcome-${locale}-${width}`);
      await page.locator('main button').first().click();
      await expect(page.getByRole('dialog')).toBeVisible();
      await capture(page, `company-dialog-${locale}-${width}`);
      await accessible(page);
      await page.keyboard.press('Escape');
    }
  }
  await page.context().addCookies([{ name: 'nasj_locale', value: 'en', url: origin }]);
  await page.reload();
  for (const type of ['company', 'association']) {
    await page.setViewportSize({ width: 1672, height: 941 });
    await page
      .getByRole('button', {
        name: new RegExp(`Create a${type === 'association' ? 'n' : ''} ${type}`),
      })
      .click();
    const dialog = page.getByRole('dialog');
    await expect(dialog).toBeVisible();
    for (const width of widths) {
      await page.setViewportSize({ width, height: 941 });
      await capture(page, `${type}-dialog-${width}`);
    }
    await accessible(page);
    for (let index = 0; index < 12; index++) {
      await page.keyboard.press('Tab');
      expect(await dialog.evaluate((element) => element.contains(document.activeElement))).toBe(
        true,
      );
    }
    await page.keyboard.press('Escape');
    await expect(dialog).toHaveCount(0);
    await expect(
      page.getByRole('button', {
        name: new RegExp(`Create a${type === 'association' ? 'n' : ''} ${type}`),
      }),
    ).toBeFocused();
  }
  await page.setViewportSize({ width: 1672, height: 941 });
  await company.click();
  const form = page.getByRole('dialog');
  await form.getByLabel('Legal organization name').fill('Design Company');
  await form.getByLabel('Company registration number').fill('DESIGN-2026');
  await form.getByLabel('Representative’s full name').fill('Design Applicant');
  await form.getByLabel('Region').fill('Tunis');
  await form.getByLabel('Contact email').fill('design-company@example.com');
  await form
    .getByLabel(/What does the organization do/)
    .fill('Sources handmade Tunisian products.');
  await form.getByRole('button', { name: 'Save and continue' }).click();
  await expect(page.getByRole('heading', { name: 'Finish your application' })).toBeVisible();
  await expect(page.getByLabel('Organization registration', { exact: true })).toBeVisible();
  for (const width of widths) {
    await page.setViewportSize({ width, height: 941 });
    await capture(page, `document-verification-${width}`);
  }
  await accessible(page);
  await page.reload();
  await expect(page.getByText('Design Company · DESIGN-2026')).toBeVisible();
  await page.goto('/settings/profile');
  await expect(page.getByLabel('Your name', { exact: true })).toBeVisible();
  for (const width of widths) {
    await page.setViewportSize({ width, height: 941 });
    await capture(page, `profile-${width}`);
  }
  await accessible(page);
  for (const locale of ['fr', 'ar']) {
    await page.context().addCookies([{ name: 'nasj_locale', value: locale, url: origin }]);
    await page.reload();
    await expect(page.locator('html')).toHaveAttribute('dir', locale === 'ar' ? 'rtl' : 'ltr');
    await capture(page, `profile-${locale}-320`);
    await accessible(page);
    await page.goto('/auth/login');
    await capture(page, `login-${locale}-320`);
    await accessible(page);
    await page.goto('/settings/profile');
  }
});

test('association verification uploads, pending review, requested changes and approval retain their real workflow', async ({
  page,
  browser,
}) => {
  test.setTimeout(180000);
  await account(page, 'design-association@example.com');
  await page.goto('/welcome');
  await page.getByRole('button', { name: /Create an association/ }).click();
  const dialog = page.getByRole('dialog');
  await dialog.getByLabel('Legal organization name').fill('Design Association');
  await dialog.getByLabel('Association registration reference').fill('DESIGN-ASSOCIATION-2026');
  await dialog.getByLabel('Representative’s full name').fill('Design Applicant');
  await dialog.getByLabel('Region').fill('Tunis');
  await dialog.getByLabel('Contact email').fill('design-association@example.com');
  await dialog
    .getByLabel(/What does the organization do/)
    .fill('Supports Tunisian women artisans.');
  await dialog.getByRole('button', { name: 'Save and continue' }).click();
  for (const label of ['Organization registration', 'Representative authority']) {
    const input = page.getByLabel(label, { exact: true });
    const name =
      label === 'Organization registration' ? 'design-registration.pdf' : 'design-authority.pdf';
    await input.setInputFiles({
      name,
      mimeType: 'application/pdf',
      buffer: Buffer.from('%PDF-1.7\n% Synthetic design fixture'),
    });
    await page
      .locator('form')
      .filter({ has: input })
      .getByRole('button', { name: 'Save PDF' })
      .click();
    await expect(page.getByRole('link', { name, exact: true })).toBeVisible();
  }
  await page.getByRole('button', { name: 'Send application', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Your application is in review' })).toBeVisible();
  for (const width of widths) {
    await page.setViewportSize({ width, height: 941 });
    await capture(page, `pending-review-${width}`);
  }
  await accessible(page);
  const adminContext = await browser.newContext({ baseURL: origin });
  try {
    const admin = await adminContext.newPage();
    const email = 'design-reviewer@example.com';
    await account(admin, email);
    expect(
      (await admin.request.post(`${process.env.E2E_CONTROL_URL}/promote?email=${email}`)).ok(),
    ).toBeTruthy();
    expect(
      (
        await admin.request.post('/api/auth/sign-in/email', {
          headers: { Origin: origin },
          data: { email, password },
        })
      ).status(),
    ).toBe(200);
    const me = await (await admin.request.get('/api/v1/me')).json();
    const review = async (decision: 'REJECT' | 'APPROVE') => {
      const response = await admin.request.get(
        '/api/v1/market/organizations?status=PENDING_REVIEW',
      );
      expect(response.ok()).toBeTruthy();
      const application = (await response.json()).find(
        (org: { name: string }) => org.name === 'Design Association',
      );
      expect(application).toBeTruthy();
      const saved = await admin.request.post(
        `/api/v1/market/organizations/${application.id}/review`,
        {
          headers: { Origin: origin, 'X-CSRF-Token': me.csrfToken },
          data: {
            decision,
            applicationVersion: application.applicationVersion,
            note: decision === 'REJECT' ? 'Provide a current mandate.' : '',
            ...(decision === 'APPROVE'
              ? { registrationChecked: true, authorityChecked: true }
              : {}),
          },
        },
      );
      expect(saved.status()).toBe(200);
    };
    await review('REJECT');
    await page.reload();
    await expect(page.getByRole('heading', { name: 'Update your application' })).toBeVisible();
    await expect(page.getByText('Provide a current mandate.', { exact: false })).toBeVisible();
    for (const width of widths) {
      await page.setViewportSize({ width, height: 941 });
      await capture(page, `requested-changes-${width}`);
    }
    await accessible(page);
    await page.getByRole('button', { name: 'Resubmit application' }).click();
    await expect(
      page.getByRole('heading', { name: 'Your application is in review' }),
    ).toBeVisible();
    await review('APPROVE');
    await page.reload();
    await expect(
      page.getByRole('heading', { name: 'Design Association is approved' }),
    ).toBeVisible();
    for (const width of widths) {
      await page.setViewportSize({ width, height: 941 });
      await capture(page, `organization-approved-${width}`);
    }
    await accessible(page);
    await expect(page.getByRole('button', { name: 'Open navigation', exact: true })).toBeVisible();
  } finally {
    await adminContext.close();
  }
});

test('transactional email uses live text, absolute brand assets and a responsive action button', async ({
  page,
}) => {
  await page.goto('/auth/login');
  await page.setContent(
    actionEmail(
      {
        title: 'Reset your password',
        intro: 'Use this link to choose a new password for your NASJ account.',
        label: 'Reset password',
        url: `${origin}/auth/reset-password`,
        note: 'This link works for one hour. If you did not ask for this, you can ignore this email.',
      },
      origin,
    ),
  );
  for (const width of [1672, 768, 600, 390, 320]) {
    await page.setViewportSize({ width, height: 941 });
    await capture(page, `password-reset-email-${width}`);
  }
  await expect(page.getByRole('link', { name: 'Reset password', exact: true })).toHaveAttribute(
    'href',
    `${origin}/auth/reset-password`,
  );
  await accessible(page);
});
