'use client';
import { useId, useState } from 'react';
import { Eye, EyeOff, LockKeyhole, Mail, UserRound } from 'lucide-react';
import { useT } from '@/i18n/client';
import { Input } from './ui/input';
import { Label } from './ui/label';
export function Field({
  name,
  label,
  type = 'text',
  autoComplete,
  error,
  hint,
  defaultValue,
  placeholder,
}: {
  name: string;
  label: string;
  type?: string;
  autoComplete?: string;
  error?: string[];
  hint?: string;
  defaultValue?: string;
  placeholder?: string;
}) {
  const t = useT();
  const id = useId();
  const [visible, setVisible] = useState(false);
  const password = type === 'password';
  const Icon = password
    ? LockKeyhole
    : type === 'email'
      ? Mail
      : name === 'name'
        ? UserRound
        : null;
  return (
    <div className="field">
      <Label htmlFor={id}>{label}</Label>
      <div className={`input-wrap${Icon ? ' has-icon' : ''}`}>
        {Icon && <Icon className="field-icon" size={22} aria-hidden="true" />}
        <Input
          id={id}
          name={name}
          type={password && visible ? 'text' : type}
          autoComplete={autoComplete}
          defaultValue={defaultValue}
          placeholder={placeholder}
          required
          aria-invalid={Boolean(error?.length)}
          aria-describedby={
            [hint ? `${id}-hint` : '', error?.length ? `${id}-error` : '']
              .filter(Boolean)
              .join(' ') || undefined
          }
        />
        {password && (
          <button
            type="button"
            className="reveal"
            aria-pressed={visible}
            aria-label={
              visible
                ? t('Hide {label}', { label: label.toLowerCase() })
                : t('Show {label}', { label: label.toLowerCase() })
            }
            onClick={() => setVisible((value) => !value)}
          >
            {visible ? (
              <Eye size={22} aria-hidden="true" />
            ) : (
              <EyeOff size={22} aria-hidden="true" />
            )}
          </button>
        )}
      </div>
      {hint && (
        <span className="hint" id={`${id}-hint`}>
          {hint}
        </span>
      )}
      {error?.length ? (
        <span className="field-error" id={`${id}-error`}>
          {error.map((text) => t(text)).join(' ')}
        </span>
      ) : null}
    </div>
  );
}
