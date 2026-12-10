'use client';
import { useT } from '@/i18n/client';
import { Check } from 'lucide-react';
import styles from './onboarding.module.css';

export function OnboardingStepper({
  step,
  compact = false,
}: {
  step: 1 | 2 | 3;
  compact?: boolean;
}) {
  const t = useT();
  return (
    <ol
      className={`${styles.stepper} ${compact ? styles.compact : ''}`}
      aria-label={t('Organization onboarding')}
    >
      {['Choose your role', 'Organization info', 'Verification'].map((label, index) => (
        <li
          key={label}
          aria-current={step === index + 1 ? 'step' : undefined}
          data-complete={step > index + 1 || undefined}
        >
          <span aria-hidden="true">{step > index + 1 ? <Check size={18} /> : index + 1}</span>
          <span className={compact ? 'sr-only' : undefined}>{t(label)}</span>
        </li>
      ))}
    </ol>
  );
}
