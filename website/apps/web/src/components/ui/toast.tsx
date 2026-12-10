'use client';
import Link from 'next/link';
import { useSyncExternalStore } from 'react';
import { CircleCheck, X } from 'lucide-react';
import { useT } from '@/i18n/client';

// Short confirmations ("Details saved.") shown at the bottom of the screen, so they are seen
// wherever the page is scrolled. They close by themselves; one with a button (Undo, View cart)
// stays a little longer. Messages arrive already translated.

type ToastAction = { label: string; href?: string; run?: () => unknown };
type Toast = { id: number; message: string; action?: ToastAction };

let toasts: Toast[] = [];
let next = 1;
const listeners = new Set<() => void>();
const emit = () => {
  for (const listener of listeners) listener();
};

export function dismissToast(id: number) {
  toasts = toasts.filter((item) => item.id !== id);
  emit();
}

export function toast(message: string, action?: ToastAction) {
  if (!message) return;
  const id = next++;
  // At most three at once; the oldest goes first.
  toasts = [...toasts.slice(-2), { id, message, action }];
  emit();
  setTimeout(() => dismissToast(id), action ? 7000 : 4500);
}

const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => listeners.delete(listener);
};
const empty: Toast[] = [];

export function Toaster() {
  const t = useT();
  const list = useSyncExternalStore(
    subscribe,
    () => toasts,
    () => empty,
  );
  return (
    // The live region is always on the page, so screen readers announce new messages. Only a
    // shown message is a status, so an empty toaster never adds a second status to the page.
    <div className="toaster" aria-live="polite">
      {list.map((item) => (
        <div className="toast" role="status" key={item.id}>
          <CircleCheck className="toast-icon" size={18} aria-hidden="true" />
          <span className="toast-message">{item.message}</span>
          {item.action?.href ? (
            <Link
              className="toast-action"
              href={item.action.href}
              onClick={() => dismissToast(item.id)}
            >
              {item.action.label}
            </Link>
          ) : item.action ? (
            <button
              type="button"
              className="toast-action"
              onClick={() => {
                dismissToast(item.id);
                void item.action?.run?.();
              }}
            >
              {item.action.label}
            </button>
          ) : null}
          <button
            type="button"
            className="toast-close"
            aria-label={t('Close')}
            onClick={() => dismissToast(item.id)}
          >
            <X size={16} aria-hidden="true" />
          </button>
        </div>
      ))}
    </div>
  );
}
