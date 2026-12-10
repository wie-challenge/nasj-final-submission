'use client';
import { useRouter } from 'next/navigation';
import { useState } from 'react';
import { useT } from '@/i18n/client';
import { apiFetch } from '@/lib/api';
import { Button } from './ui/button';
import { LogOut } from 'lucide-react';
import { DropdownMenu } from 'radix-ui';
export function LogoutButton({
  menuItem = false,
  iconOnly = false,
}: {
  menuItem?: boolean;
  iconOnly?: boolean;
}) {
  const t = useT();
  const router = useRouter();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');
  const button = (
    <Button
      type="button"
      variant="ghost"
      size={iconOnly ? 'icon' : 'default'}
      className={
        iconOnly
          ? 'min-h-11 min-w-11 shrink-0 text-muted-foreground'
          : 'w-full justify-start text-muted-foreground'
      }
      aria-label={iconOnly ? (pending ? t('Signing out…') : t('Sign out')) : undefined}
      disabled={pending}
      onClick={async () => {
        setPending(true);
        setError('');
        try {
          await apiFetch('/api/auth/sign-out', { method: 'POST' });
          router.replace('/auth/login');
          router.refresh();
        } catch {
          setError(t('Unable to sign out. Try again.'));
          setPending(false);
        }
      }}
    >
      <LogOut size={16} aria-hidden="true" />
      {!iconOnly && (pending ? t('Signing out…') : t('Sign out'))}
    </Button>
  );
  return (
    <span className={iconOnly ? 'logout-control' : undefined}>
      {menuItem ? (
        <DropdownMenu.Item asChild onSelect={(event) => event.preventDefault()}>
          {button}
        </DropdownMenu.Item>
      ) : (
        button
      )}
      {error && <span role="alert">{error}</span>}
    </span>
  );
}
