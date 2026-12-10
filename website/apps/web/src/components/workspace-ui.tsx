'use client';
import {
  createContext,
  useContext,
  useCallback,
  useEffect,
  useState,
  useTransition,
  useRef,
  useId,
} from 'react';
import type { ReactNode, FormEvent } from 'react';
import { useT } from '@/i18n/client';
import { msg } from '@/i18n/config';
import { apiFetch, ApiError } from '@/lib/api';
import Link from 'next/link';
import { useHydrated } from '@/lib/use-hydrated';
import type { WorkspaceAction } from '@/lib/app-navigation';
import { Icon } from './icons';
import { Card } from './ui/card';
import { Button } from './ui/button';
import { Input as ShadcnInput } from './ui/input';
import { Label } from './ui/label';
import { NativeSelect } from './ui/native-select';
import { ArrowLeft, ArrowUpRight } from 'lucide-react';
import { Modal } from './ui/modal';
import { toast } from './ui/toast';

const FieldErrors = createContext<Record<string, string[]>>({});
export function useFieldError(name: string) {
  return useContext(FieldErrors)[name] ?? [];
}

export function useResource<T>(path: string) {
  const [result, setResult] = useState<{ path: string; value: T } | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [settledPath, setSettledPath] = useState<string | null>(null);
  const [needsMfa, setNeedsMfa] = useState(false);
  const version = useRef(0);
  const reload = useCallback(async () => {
    const requestVersion = ++version.current;
    setLoading(true);
    setError('');
    setNeedsMfa(false);
    try {
      const value = await apiFetch<T>(path);
      if (requestVersion === version.current) setResult({ path, value });
    } catch (failure) {
      if (requestVersion === version.current) {
        setResult(null);
        setNeedsMfa(failure instanceof ApiError && failure.detail.code === 'MFA_REQUIRED');
        setError(
          failure instanceof Error ? failure.message : msg('Unable to load this workspace.'),
        );
      }
    } finally {
      if (requestVersion === version.current) {
        setSettledPath(path);
        setLoading(false);
      }
    }
  }, [path]);
  useEffect(() => {
    void reload();
    return () => {
      ++version.current;
    };
  }, [reload]);
  return {
    data: result?.path === path ? result.value : null,
    error: settledPath === path ? error : '',
    loading: loading || settledPath !== path,
    reload,
    needsMfa: settledPath === path && needsMfa,
  };
}
const FeedbackContext = createContext<((message: string) => void) | null>(null);

// Lets a settings section sit on one shared page, without its own page heading.
export function SectionShell({
  embedded,
  title,
  description,
  children,
}: {
  embedded: boolean;
  title: string;
  description: string;
  children: ReactNode;
}) {
  if (embedded) return children;
  return (
    <Workspace title={title} description={description}>
      {children}
    </Workspace>
  );
}
export function Workspace({
  title,
  description,
  children,
  back,
  actions,
}: {
  title: string;
  description: string;
  children: ReactNode;
  back?: string;
  actions?: ReactNode;
}) {
  const t = useT();
  return (
    // Success messages from forms on this page pop up at the bottom (see ui/toast).
    <FeedbackContext.Provider value={toast}>
      <div className="page-heading">
        <div>
          {back && (
            <Link className="page-back" href={back} aria-label={t('Back')}>
              <ArrowLeft className="flip-rtl" size={22} aria-hidden="true" />
            </Link>
          )}
          <h1>{title}</h1>
          <p className="lead">{description}</p>
        </div>
        {actions}
      </div>
      {children}
    </FeedbackContext.Provider>
  );
}
export function WorkspaceActions({
  actions,
  label = 'Workspace actions',
}: {
  actions: WorkspaceAction[];
  label?: string;
}) {
  return (
    <nav aria-label={label} className="workspace-actions">
      {actions.map((action) => (
        <Card key={action.href} className="workspace-action-card gap-0 p-0">
          <Link href={action.href} aria-label={action.label} className="workspace-action">
            <span className="workspace-action-icon">
              <Icon name={action.icon} />
            </span>
            <div>
              <h2>{action.label}</h2>
              <p>{action.description}</p>
            </div>
            <ArrowUpRight className="size-4 shrink-0" aria-hidden="true" />
          </Link>
        </Card>
      ))}
    </nav>
  );
}
export function ResourceState({
  loading,
  error,
  retry,
  needsMfa = false,
  data,
  shape = 'rows',
}: {
  loading: boolean;
  error: string;
  retry: () => unknown;
  needsMfa?: boolean;
  /** When data is already shown, a reload keeps it on screen instead of showing placeholders. */
  data?: unknown;
  /** The grey placeholders drawn while loading: list rows or product cards. */
  shape?: 'rows' | 'cards';
}) {
  const t = useT();
  return loading && data == null ? (
    <div className={`skeleton skeleton-${shape}`} role="status">
      <span className="sr-only">{t('Loading workspace…')}</span>
      {[0, 1, 2].map((item) => (
        <div className="skeleton-item" key={item} aria-hidden="true">
          <span className="skeleton-block skeleton-media" />
          <span className="skeleton-block skeleton-line" />
          <span className="skeleton-block skeleton-line skeleton-short" />
        </div>
      ))}
    </div>
  ) : loading ? null : error ? (
    <div className="notice" role="alert">
      <p>{t(error)}</p>
      {needsMfa && (
        <p>
          <Link href="/settings/security">{t('Set up or verify two-factor authentication')}</Link>
        </p>
      )}
      <Button variant="outline" type="button" onClick={retry}>
        {t('Try again')}
      </Button>
    </div>
  ) : null;
}
export function ActionForm({
  children,
  action,
  label,
  confirm,
  onSuccess,
  className,
  successMessage = 'Saved successfully.',
  secondaryAction,
}: {
  children?: ReactNode;
  action: (data: FormData) => Promise<unknown>;
  label: string;
  confirm?: string;
  onSuccess?: () => unknown;
  className?: string;
  successMessage?: string;
  secondaryAction?: ReactNode;
}) {
  // Labels and messages arrive in English or already translated; t() leaves the latter as they are.
  const t = useT();
  const ready = useHydrated();
  const feedback = useContext(FeedbackContext);
  const [pending, start] = useTransition();
  const [message, setMessage] = useState('');
  const [needsMfa, setNeedsMfa] = useState(false);
  const [error, setError] = useState('');
  const [fieldErrors, setFieldErrors] = useState<Record<string, string[]>>({});
  const [awaitingConfirm, setAwaitingConfirm] = useState<FormData | null>(null);
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    if (confirm) setAwaitingConfirm(data);
    else run(data);
  }
  function run(data: FormData) {
    setError('');
    setFieldErrors({});
    setMessage('');
    setNeedsMfa(false);
    feedback?.('');
    start(async () => {
      try {
        await action(data);
        await onSuccess?.();
        if (feedback) feedback(t(successMessage));
        else setMessage(t(successMessage));
      } catch (failure) {
        setNeedsMfa(failure instanceof ApiError && failure.detail.code === 'MFA_REQUIRED');
        setFieldErrors(failure instanceof ApiError ? (failure.detail.fieldErrors ?? {}) : {});
        setError(
          failure instanceof Error ? t(failure.message) : t('Unable to save. Please try again.'),
        );
      }
    });
  }
  return (
    <form method="post" onSubmit={submit} className={className}>
      {confirm && (
        <Modal
          open={awaitingConfirm !== null}
          onOpenChange={(open) => !open && setAwaitingConfirm(null)}
          title={t(confirm)}
        >
          <div className="modal-actions">
            <Button type="button" variant="outline" onClick={() => setAwaitingConfirm(null)}>
              {t('Go back')}
            </Button>
            <Button
              type="button"
              onClick={() => {
                if (awaitingConfirm) run(awaitingConfirm);
                setAwaitingConfirm(null);
              }}
            >
              {t(label)}
            </Button>
          </div>
        </Modal>
      )}
      <FieldErrors.Provider value={fieldErrors}>
        <fieldset disabled={pending || !ready} aria-busy={pending}>
          {children}
          {secondaryAction ? (
            <div className="action-footer">
              {secondaryAction}
              <Button type="submit" className="action-submit">
                {pending ? t('Saving…') : t(label)}
              </Button>
            </div>
          ) : (
            <Button type="submit" className="action-submit">
              {pending ? t('Saving…') : t(label)}
            </Button>
          )}
        </fieldset>
      </FieldErrors.Provider>
      {message && (
        <p className="notice success" role="status">
          {message}
        </p>
      )}
      {error && (
        <p className="notice" role="alert">
          {error}
          {needsMfa && (
            <>
              {' '}
              <Link href="/settings/security">{t('Set up two-factor authentication')}</Link>.
            </>
          )}
        </p>
      )}
    </form>
  );
}
export function Input({
  name,
  label,
  value,
  type = 'text',
  required = false,
  min,
  max,
  step,
  minLength,
  maxLength,
  autoComplete,
  placeholder,
  icon,
}: {
  name: string;
  label: string;
  value?: string | number | null;
  type?: string;
  required?: boolean;
  min?: string;
  max?: string;
  step?: string;
  minLength?: number;
  maxLength?: number;
  autoComplete?: string;
  placeholder?: string;
  icon?: ReactNode;
}) {
  const t = useT();
  const id = useId();
  const errors = useFieldError(name);
  const [visible, setVisible] = useState(false);
  const password = type === 'password';
  return (
    <div className="field">
      <Label htmlFor={id}>
        {label}
        {required && <RequiredMark />}
      </Label>
      <div className={`input-wrap${icon ? ' has-icon' : ''}`}>
        {icon && (
          <span className="field-icon" aria-hidden="true">
            {icon}
          </span>
        )}
        <ShadcnInput
          id={id}
          // The name without the required star, as Select below does.
          aria-label={label}
          aria-invalid={errors.length ? true : undefined}
          aria-describedby={errors.length ? `${id}-error` : undefined}
          name={name}
          defaultValue={value ?? ''}
          type={password && visible ? 'text' : type}
          required={required}
          // Dates people choose for the future ("needed by", "expected on") start today.
          min={min ?? (type === 'date' ? todayIso() : undefined)}
          max={max}
          step={step}
          minLength={minLength}
          maxLength={maxLength}
          autoComplete={autoComplete}
          placeholder={placeholder}
        />
        {password && (
          <button
            type="button"
            className="reveal"
            aria-label={visible ? t('Hide {label}', { label }) : t('Show {label}', { label })}
            onClick={() => setVisible((shown) => !shown)}
          >
            {visible ? t('Hide') : t('Show')}
          </button>
        )}
      </div>
      {errors.length > 0 && (
        <p id={`${id}-error`} className="field-error">
          {errors.map((error) => t(error)).join(' ')}
        </p>
      )}
    </div>
  );
}
export function Select({
  name,
  label,
  value,
  options,
  required = false,
}: {
  name: string;
  label: string;
  value?: string;
  options: readonly string[] | readonly { value: string; label: string }[];
  required?: boolean;
}) {
  const t = useT();
  const id = useId();
  const errors = useFieldError(name);
  return (
    <div className="field">
      <Label htmlFor={id}>
        {label}
        {required && <RequiredMark />}
      </Label>
      <NativeSelect
        id={id}
        aria-label={label}
        aria-invalid={errors.length ? true : undefined}
        aria-describedby={errors.length ? `${id}-error` : undefined}
        name={name}
        defaultValue={value}
        required={required}
      >
        {options.map((item) =>
          typeof item === 'string' ? (
            <option key={item} value={item}>
              {t(humanize(item))}
            </option>
          ) : (
            <option key={item.value} value={item.value}>
              {item.label}
            </option>
          ),
        )}
      </NativeSelect>
      {errors.length > 0 && (
        <p id={`${id}-error`} className="field-error">
          {errors.map((error) => t(error)).join(' ')}
        </p>
      )}
    </div>
  );
}
/** A star after the label of a field that must be filled in; screen readers hear "required". */
function RequiredMark() {
  return <span className="required-mark" aria-hidden="true" />;
}
/** Today in the user's own time zone, as the YYYY-MM-DD a date field uses. */
export function todayIso() {
  const now = new Date();
  const pad = (value: number) => String(value).padStart(2, '0');
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}
export function humanize(value: string) {
  if (value === 'NASJ_OPERATOR') return 'NASJ operator';
  return value
    .toLowerCase()
    .replaceAll('_', ' ')
    .replace(/^./, (letter) => letter.toUpperCase());
}
export function text(data: FormData, name: string) {
  return String(data.get(name) ?? '').trim();
}
export function Checkboxes({
  name,
  options,
  selected = [],
}: {
  name: string;
  options: readonly string[];
  selected?: string[];
}) {
  const t = useT();
  return (
    <div className="check-options">
      {options.map((option) => (
        <label key={option}>
          <input
            type="checkbox"
            name={name}
            value={option}
            defaultChecked={selected.includes(option)}
          />
          {t(humanize(option))}
        </label>
      ))}
    </div>
  );
}

/** Native selection field for forms that need explicit options or controlled selection. */
export function Choice({
  label,
  ...props
}: React.ComponentProps<typeof NativeSelect> & { label: string }) {
  const id = useId();
  return (
    <div className="field">
      <Label htmlFor={id}>{label}</Label>
      <NativeSelect id={id} aria-label={label} {...props} />
    </div>
  );
}
