import { test } from 'node:test';
import assert from 'node:assert/strict';
import { actionEmail } from '../../src/modules/mail/action-email.js';

test('authentication email keeps the action URL intact, escapes content, and uses absolute brand assets', () => {
  const html = actionEmail(
    {
      title: 'Verify <account>',
      intro: 'A & B',
      label: 'Verify email',
      url: 'https://nasj.example/auth/verify-email#token=synthetic%2Bvalue',
      note: 'Expires in 24 hours.',
    },
    'https://nasj.example',
  );
  assert.match(html, /Verify &lt;account&gt;/);
  assert.match(html, /A &amp; B/);
  assert.match(html, /href="https:\/\/nasj\.example\/auth\/verify-email#token=synthetic%2Bvalue"/);
  assert.match(html, /src="https:\/\/nasj\.example\/brand\/nasj-logo-white.png"/);
  assert.match(html, /alt="NASJ \| نسج/);
  assert.match(html, /Expires in 24 hours\./);
  assert.match(html, /role="presentation"/);
});
