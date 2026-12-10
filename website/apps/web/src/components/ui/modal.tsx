'use client';
import type { ReactNode } from 'react';
import { X } from 'lucide-react';
import { Dialog } from 'radix-ui';
import { useT } from '@/i18n/client';
import styles from './modal.module.css';

export function Modal({
  open,
  onOpenChange,
  title,
  description,
  children,
  className,
  sidePanel,
  headingIcon,
  progress,
  onCloseAutoFocus,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: string;
  children: ReactNode;
  className?: string;
  sidePanel?: ReactNode;
  headingIcon?: ReactNode;
  progress?: ReactNode;
  onCloseAutoFocus?: (event: Event) => void;
}) {
  const t = useT();
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className={styles.overlay} />
        <Dialog.Content
          className={`${styles.content} ${className ?? ''}`}
          onCloseAutoFocus={onCloseAutoFocus}
          {...(description ? {} : { 'aria-describedby': undefined })}
        >
          {sidePanel}
          <div className={styles.body}>
            <div className={styles.head}>
              {headingIcon}
              <Dialog.Title className={styles.title}>{t(title)}</Dialog.Title>
              {progress}
              <Dialog.Close className={styles.close} aria-label={t('Close')}>
                <X size={20} aria-hidden="true" />
              </Dialog.Close>
            </div>
            {description && (
              <Dialog.Description className={styles.description}>
                {t(description)}
              </Dialog.Description>
            )}
            {children}
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
