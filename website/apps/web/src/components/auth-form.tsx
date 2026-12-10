'use client';
import { useHydrated } from '@/lib/use-hydrated';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useEffect, useRef, useState, useTransition } from 'react';
import {
  emailRequestSchema,
  loginSchema,
  registerSchema,
  resetPasswordSchema,
} from '@nasj/contracts';
import type { IdentityContext } from '@nasj/contracts';
import { ApiError, apiFetch } from '@/lib/api';
import { useT } from '@/i18n/client';
import { msg } from '@/i18n/config';
import { Field } from './field';
import { CircleCheck, MailCheck, MailQuestion, MailWarning, KeyRound } from 'lucide-react';
import styles from './auth.module.css';
export type AuthMode = 'login' | 'register' | 'forgot-password' | 'reset-password' | 'verify-email';
const titles: Record<AuthMode, string> = {
  login: msg('Welcome back.'),
  register: msg('Make yourself at home.'),
  'forgot-password': msg('Reset Password'),
  'reset-password': msg('Choose a new password.'),
  'verify-email': msg('Verify your email.'),
};
const descriptions: Record<AuthMode, string> = {
  login: msg('Sign in to your NASJ account.'),
  register: msg('Create an account and verify your email to get started.'),
  'forgot-password': msg('We’ll send a recovery link if an account matches this address.'),
  'reset-password': msg('Use at least 12 characters. Your other sessions will be signed out.'),
  'verify-email': msg('Open your verification link, or request another email below.'),
};
export function AuthForm({
  mode,
  next,
  embedded = false,
  onAuthenticated,
  onRegistered,
}: {
  mode: AuthMode;
  next: string;
  embedded?: boolean;
  onAuthenticated?: () => void | Promise<void>;
  onRegistered?: () => void;
}) {
  const t = useT();
  const ready = useHydrated();
  const router = useRouter();
  const [token, setToken] = useState('');
  const [twoFactorChallenge, setTwoFactorChallenge] = useState(false);
  const [useBackupCode, setUseBackupCode] = useState(false);
  const [message, setMessage] = useState('');
  const [success, setSuccess] = useState(false);
  const [verified, setVerified] = useState(false);
  const [errors, setErrors] = useState<Record<string, string[]>>({});
  const [pending, start] = useTransition();
  const autoVerified = useRef(false);
  useEffect(() => {
    if (mode !== 'reset-password' && mode !== 'verify-email') return;
    const url = new URL(window.location.href);
    const value = new URLSearchParams(url.hash.slice(1)).get('token') ?? '';
    if (!value) return;
    setToken(value);
    url.hash = '';
    url.searchParams.delete('token');
    window.history.replaceState(null, '', url.pathname + url.search);
  }, [mode]);
  useEffect(() => {
    if (mode !== 'verify-email' || !token || autoVerified.current) return;
    autoVerified.current = true;
    verify();
  });
  function handleError(error: unknown) {
    setMessage(
      error instanceof ApiError
        ? error.message
        : t('Unable to complete this request. Please try again.'),
    );
    if (error instanceof ApiError) setErrors(error.detail.fieldErrors ?? {});
  }
  function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setMessage('');
    setErrors({});
    const input = Object.fromEntries(new FormData(event.currentTarget));
    const schema =
      mode === 'register'
        ? registerSchema
        : mode === 'login'
          ? loginSchema
          : mode === 'reset-password'
            ? resetPasswordSchema
            : emailRequestSchema;
    const parsed = schema.safeParse(mode === 'reset-password' ? { ...input, token } : input);
    if (!parsed.success) {
      setErrors(parsed.error.flatten().fieldErrors as Record<string, string[]>);
      setMessage(t('Check the highlighted fields.'));
      return;
    }
    start(async () => {
      try {
        const endpoints: Record<AuthMode, string> = {
          login: '/sign-in/email',
          register: '/sign-up/email',
          'forgot-password': '/request-password-reset',
          'reset-password': '/reset-password',
          'verify-email': '/send-verification-email',
        };
        const response = await apiFetch<{ twoFactorRedirect?: boolean }>(
          `/api/auth${endpoints[mode]}`,
          { method: 'POST', body: parsed.data },
        );
        if (mode === 'login' && response?.twoFactorRedirect) {
          setTwoFactorChallenge(true);
          return;
        }
        if (mode === 'login') {
          if (onAuthenticated) await onAuthenticated();
          else {
            router.replace(
              next === '/dashboard'
                ? (await apiFetch<IdentityContext>('/api/v1/me/context')).landingPath
                : next,
            );
            router.refresh();
          }
          return;
        }
        if (mode === 'register' && onRegistered) {
          onRegistered();
          return;
        }
        setSuccess(true);
        setToken('');
        setMessage(
          mode === 'reset-password'
            ? t('Your password has been updated. Sign in with your new password.')
            : t('If this address is eligible, check your inbox for the next step.'),
        );
      } catch (error) {
        handleError(error);
      }
    });
  }
  function verify() {
    setMessage('');
    start(async () => {
      try {
        await apiFetch(`/api/auth/verify-email?token=${encodeURIComponent(token)}`);
        setToken('');
        setSuccess(true);
        setVerified(true);
        setMessage(t('Your email is verified. You can sign in now.'));
      } catch (error) {
        handleError(error);
      }
    });
  }
  return (
    <section className={`auth-card ${styles.form}`} aria-busy={pending}>
      {mode !== 'login' && mode !== 'register' && (
        <div className={styles.statusIcon} aria-hidden="true">
          {verified || (success && mode === 'reset-password') ? (
            <CircleCheck />
          ) : success ? (
            <MailCheck />
          ) : mode === 'reset-password' ? (
            <KeyRound />
          ) : message ? (
            <MailWarning />
          ) : (
            <MailQuestion />
          )}
        </div>
      )}
      {embedded ? (
        <h2>{t(titles[mode])}</h2>
      ) : (
        <h1>
          {t(
            verified
              ? 'Email verified'
              : mode === 'verify-email' && message && !success
                ? 'Unable to verify email'
                : success && mode !== 'reset-password'
                  ? 'Check your inbox'
                  : titles[mode],
          )}
        </h1>
      )}
      {(!success || mode === 'reset-password') && <p className="lead">{t(descriptions[mode])}</p>}
      {message && (
        <p className={success ? 'notice success' : 'notice'} role={success ? 'status' : 'alert'}>
          {message}
        </p>
      )}
      {twoFactorChallenge ? (
        <form
          method="post"
          onSubmit={(event) => {
            event.preventDefault();
            const data = new FormData(event.currentTarget);
            setMessage('');
            start(async () => {
              try {
                await apiFetch(
                  `/api/auth/two-factor/${useBackupCode ? 'verify-backup-code' : 'verify-totp'}`,
                  { method: 'POST', body: { code: String(data.get('code') ?? '').trim() } },
                );
                if (onAuthenticated) await onAuthenticated();
                else {
                  router.replace(
                    next === '/dashboard'
                      ? (await apiFetch<IdentityContext>('/api/v1/me/context')).landingPath
                      : next,
                  );
                  router.refresh();
                }
              } catch (error) {
                handleError(error);
              }
            });
          }}
        >
          <fieldset disabled={pending || !ready}>
            <Field
              name="code"
              label={useBackupCode ? t('Recovery code') : t('Authenticator code')}
              autoComplete="one-time-code"
            />
            <button className="button" type="submit">
              {t('Verify sign-in')}
            </button>
            <button
              type="button"
              className="text-button"
              onClick={() => setUseBackupCode((value) => !value)}
            >
              {useBackupCode ? t('Use authenticator code') : t('Use recovery code')}
            </button>
          </fieldset>
        </form>
      ) : success ? (
        <Link className="button" href="/auth/login">
          {t('Continue to sign in')}
        </Link>
      ) : mode === 'verify-email' && token ? (
        <>
          <button type="button" className="button" disabled={pending || !ready} onClick={verify}>
            {pending ? t('Verifying…') : t('Verify email address')}
          </button>
          {message && (
            <button
              type="button"
              className="text-button"
              disabled={pending || !ready}
              onClick={() => {
                setToken('');
                setMessage('');
              }}
            >
              {t('Request a new link')}
            </button>
          )}
        </>
      ) : mode === 'reset-password' && !token ? (
        <p className="notice">
          {t('Open the password reset link from your email.')}{' '}
          <Link href="/auth/forgot-password">{t('Request a new link')}</Link>
        </p>
      ) : (
        <form method="post" onSubmit={submit} noValidate>
          <fieldset disabled={pending || !ready} aria-busy={pending}>
            {mode === 'register' && (
              <Field
                name="name"
                label={t('Your name')}
                autoComplete="name"
                error={errors.name}
                placeholder={t('Enter your full name')}
              />
            )}
            {mode !== 'reset-password' && (
              <Field
                name="email"
                label={t('Email address')}
                type="email"
                autoComplete="email"
                error={errors.email}
                placeholder={t('Enter your email address')}
              />
            )}
            {(mode === 'login' || mode === 'register') && (
              <div className="auth-password">
                <Field
                  name="password"
                  label={t('Password')}
                  type="password"
                  autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
                  error={errors.password}
                  placeholder={t('Enter your password')}
                  hint={mode === 'register' ? t('At least 12 characters.') : undefined}
                />
                {mode === 'login' && !embedded && (
                  <Link className="auth-forgot" href="/auth/forgot-password">
                    {t('Forgot password?')}
                  </Link>
                )}
              </div>
            )}
            {mode === 'reset-password' && (
              <Field
                name="newPassword"
                label={t('New password')}
                type="password"
                autoComplete="new-password"
                error={errors.newPassword}
                placeholder={t('Enter your new password')}
                hint={t('At least 12 characters.')}
              />
            )}
            <button className="button" type="submit">
              {pending
                ? t('Please wait…')
                : mode === 'login'
                  ? t('Sign in')
                  : mode === 'register'
                    ? t('Create account')
                    : mode === 'reset-password'
                      ? t('Update password')
                      : mode === 'verify-email'
                        ? t('Send verification email')
                        : t('Send recovery link')}
            </button>
          </fieldset>
        </form>
      )}
      {!embedded && !success && (
        <nav className="auth-links" aria-label={t('Account options')}>
          {mode === 'login' ? (
            <span>
              {t('New here?')} <Link href="/auth/register">{t('Create an account')}</Link>
            </span>
          ) : mode === 'register' ? (
            <span>
              {t('Already have an account?')} <Link href="/auth/login">{t('Sign in')}</Link>
            </span>
          ) : (
            <Link href="/auth/login">{t('Back to sign in')}</Link>
          )}
          {mode === 'login' && message && (
            <span>
              {t('Email not verified?')}{' '}
              <Link href="/auth/verify-email">{t('Resend the link')}</Link>
            </span>
          )}
        </nav>
      )}
    </section>
  );
}
