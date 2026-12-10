'use client';
import { useT } from '@/i18n/client';
import { msg } from '@/i18n/config';
import { useState } from 'react';
import { ShieldCheck } from 'lucide-react';
import Link from 'next/link';
import { apiFetch, ApiError } from '@/lib/api';
import { traceModules } from '@/lib/trace-qr';
import { Button } from './ui/button';
import { SectionShell, ResourceState, ActionForm, Input, useResource, text } from './workspace-ui';
type Security = {
  sessionVerified: boolean;
  twoFactorEnabled: boolean;
  privilegedMfaRequired: boolean;
  hasPrivilegedAccess: boolean;
};
type Enrollment = { totpURI: string; backupCodes: string[] };
const securityPath = '/api/v1/settings/security';
const mfaRequest = <T,>(
  action: 'enable' | 'verify-totp' | 'disable',
  body: Record<string, string>,
) => apiFetch<T>(`/api/auth/two-factor/${action}`, { method: 'POST', body, timeoutMs: 35000 });

function AuthenticatorQr({ uri }: { uri: string }) {
  const t = useT();
  const { size, cells } = traceModules(uri);
  const blocks = cells
    .map((dark, i) => (dark ? `M${i % size} ${Math.floor(i / size)}h1v1h-1z` : ''))
    .join('');
  return (
    <svg
      role="img"
      aria-label={t('Authenticator setup QR code')}
      width={208}
      height={208}
      viewBox={`-4 -4 ${size + 8} ${size + 8}`}
      shapeRendering="crispEdges"
      className="max-w-full"
    >
      <rect x={-4} y={-4} width={size + 8} height={size + 8} fill="white" />
      <path d={blocks} fill="black" />
    </svg>
  );
}

export function MfaSettings({
  embedded = false,
  returnTo = '/settings/profile',
  onVerified,
}: {
  embedded?: boolean;
  returnTo?: '/settings/profile' | '/welcome';
  onVerified?: () => void;
}) {
  const t = useT();
  const resource = useResource<Security>(securityPath);
  const [enrollment, setEnrollment] = useState<Enrollment | null>(null);
  const [needsSignIn, setNeedsSignIn] = useState(false);
  async function startEnrollment(data: FormData) {
    setNeedsSignIn(false);
    try {
      const setup = await mfaRequest<Enrollment | null>('enable', {
        password: String(data.get('password') ?? ''),
      });
      if (!setup?.totpURI || !Array.isArray(setup.backupCodes))
        throw new ApiError(503, {
          code: 'MFA_SETUP_INCOMPLETE',
          message: msg('Setup details were incomplete.'),
        });
      setEnrollment(setup);
    } catch (error) {
      if (error instanceof ApiError) {
        setNeedsSignIn(
          ['ACCOUNT_UNAVAILABLE', 'REAUTHENTICATION_REQUIRED'].includes(error.detail.code),
        );
        if (error.status >= 500)
          throw new Error(
            'We couldn’t load your setup key. Select Set up authenticator to try again.',
          );
      }
      throw error;
    }
  }
  async function verifyCode(data: FormData) {
    setNeedsSignIn(false);
    try {
      await mfaRequest('verify-totp', { code: text(data, 'code') });
    } catch (error) {
      if (!(error instanceof ApiError) || error.status < 500) throw error;
      const security = await apiFetch<Security>(securityPath).catch((failure: unknown) => {
        if (failure instanceof ApiError && failure.status === 401) setNeedsSignIn(true);
        return null;
      });
      if (!security?.sessionVerified || !security.twoFactorEnabled)
        throw new Error(
          'We couldn’t confirm verification. Keep your authenticator entry and recovery codes. If prompted to sign in again, use that authenticator.',
        );
    }
    setEnrollment(null);
    if (onVerified) onVerified();
    else await resource.reload();
  }
  return (
    <SectionShell
      embedded={embedded}
      title={t('Account security.')}
      description={t('Protect your account with an authenticator app and recovery codes.')}
    >
      <ResourceState {...resource} retry={resource.reload} />
      {resource.data && (
        <section className="panel">
          <h2>
            {embedded && <ShieldCheck aria-hidden="true" />}
            {t('Two-factor authentication')}
          </h2>
          <p>
            {resource.data.twoFactorEnabled
              ? t('Two-factor authentication is enabled.')
              : t('Two-factor authentication is not enabled.')}
          </p>
          {resource.data.privilegedMfaRequired && !onVerified && (
            <p className="notice">
              {t(
                'Two-factor authentication is required for privileged actions. Complete enrollment before managing organization access or administration.',
              )}
            </p>
          )}
          {!resource.data.twoFactorEnabled && !enrollment && (
            <ActionForm label={t('Set up authenticator')} action={startEnrollment}>
              <Input
                name="password"
                label={t('Password for authenticator setup')}
                type="password"
                autoComplete="current-password"
                required
              />
            </ActionForm>
          )}
          {enrollment && (
            <>
              <h3>{t('Add to your authenticator')}</h3>
              <p>
                {t(
                  'Scan this code with your authenticator app, or import the setup URI. Keep both private.',
                )}
              </p>
              <AuthenticatorQr uri={enrollment.totpURI} />
              <label className="field">
                <span className="label">{t('Authenticator setup URI')}</span>
                <input readOnly value={enrollment.totpURI} autoComplete="off" />
              </label>
              <h3>{t('Save your recovery codes')}</h3>
              <p>
                {t(
                  'Store these codes somewhere private. Each code can be used once if you lose access to the authenticator.',
                )}
              </p>
              <pre className="recovery-codes">{enrollment.backupCodes.join('\n')}</pre>
              <ActionForm label={t('Confirm authenticator code')} action={verifyCode}>
                <Input name="code" label={t('Six-digit authenticator code')} required />
              </ActionForm>
            </>
          )}
          {resource.data.twoFactorEnabled && !resource.data.sessionVerified && (
            <ActionForm label={t('Verify this session')} action={verifyCode}>
              <Input name="code" label={t('Authenticator code for this session')} required />
            </ActionForm>
          )}
          {!onVerified &&
            resource.data.twoFactorEnabled &&
            resource.data.hasPrivilegedAccess &&
            resource.data.privilegedMfaRequired && (
              <p>
                {t('Your privileged access requires two-factor authentication to remain enabled.')}
              </p>
            )}
          {!onVerified &&
            resource.data.twoFactorEnabled &&
            !(resource.data.hasPrivilegedAccess && resource.data.privilegedMfaRequired) && (
              <ActionForm
                label={t('Disable two-factor authentication')}
                confirm={t(
                  'Disable two-factor authentication? Privileged operations will require re-enrollment.',
                )}
                onSuccess={resource.reload}
                action={(data) =>
                  mfaRequest('disable', { password: String(data.get('password') ?? '') })
                }
              >
                <Input
                  name="password"
                  label={t('Password to disable two-factor authentication')}
                  type="password"
                  required
                />
              </ActionForm>
            )}
          {onVerified && resource.data.twoFactorEnabled && resource.data.sessionVerified && (
            <Button type="button" onClick={onVerified}>
              {t('Continue application')}
            </Button>
          )}
          {needsSignIn && (
            <p>
              <Link href={`/auth/login?next=${encodeURIComponent(returnTo)}`}>
                {t('Sign in again')}
              </Link>{' '}
              {t('to continue setting up two-factor authentication.')}
            </p>
          )}
        </section>
      )}
    </SectionShell>
  );
}
