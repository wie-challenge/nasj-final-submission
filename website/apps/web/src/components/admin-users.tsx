'use client';
import { useT } from '@/i18n/client';
import { useHydrated } from '@/lib/use-hydrated';
import { useState, useTransition } from 'react';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import { Button } from './ui/button';
import { Input } from './ui/input';
import { NativeSelect } from './ui/native-select';
import type { AccountUpdate, Page, UserView } from '@nasj/contracts';
import { apiFetch, ApiError } from '@/lib/api';
export function AdminUsers({ initial }: { initial: Page<UserView> }) {
  const t = useT();
  const router = useRouter();
  const ready = useHydrated();
  const [data, setData] = useState(initial);
  const [query, setQuery] = useState('');
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [pending, start] = useTransition();
  function load(page: number) {
    start(async () => {
      setError('');
      try {
        setData(
          await apiFetch(
            `/api/v1/admin/users?page=${page}&pageSize=20&q=${encodeURIComponent(query)}`,
          ),
        );
      } catch (failure) {
        setError(failure instanceof Error ? failure.message : t('Unable to load users.'));
      }
    });
  }
  function update(user: UserView, input: AccountUpdate) {
    start(async () => {
      setError('');
      setMessage('');
      try {
        const updated = await apiFetch<UserView>(`/api/v1/admin/users/${user.id}`, {
          method: 'PATCH',
          body: input,
        });
        setData((previous) => ({
          ...previous,
          items: previous.items.map((item) => (item.id === user.id ? updated : item)),
        }));
        setMessage(t('Account access updated. Existing sessions were revoked.'));
        router.refresh();
      } catch (failure) {
        if (failure instanceof ApiError && failure.status === 401) router.replace('/auth/login');
        setError(failure instanceof Error ? failure.message : t('Unable to update account.'));
      }
    });
  }
  return (
    <>
      <div className="page-heading">
        <div>
          <p className="eyebrow">{t('ADMINISTRATION')}</p>
          <h1>{t('User accounts')}</h1>
          <p className="lead">
            {t('Find people and manage platform access, account status and sessions.')}
          </p>
        </div>
        <span className="badge">{t('{count} accounts', { count: data.total })}</span>
      </div>
      {error && (
        <p className="notice" role="alert">
          {error}
        </p>
      )}
      {message && (
        <p className="notice success" role="status">
          {message}
        </p>
      )}
      <section className="panel">
        <form
          className="search-form"
          onSubmit={(event) => {
            event.preventDefault();
            load(1);
          }}
        >
          <label htmlFor="search">{t('Search by name or email')}</label>
          <div>
            <Input
              id="search"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              maxLength={120}
            />
            <Button type="submit" className="button secondary" disabled={pending || !ready}>
              {t('Search')}
            </Button>
          </div>
        </form>
        <p className="hint" id="platform-access-note">
          {t('Platform access controls administration.')}{' '}
          <Link href="/admin/operators">{t('Manage operators')}</Link> {t('and')}{' '}
          <Link href="/admin/coordinators">{t('manage coordinators')}</Link>{' '}
          {t('separately. Buyer representatives belong to their company’s membership settings.')}
        </p>
        <div className="table-scroll">
          <table>
            <caption className="sr-only">{t('User administration')}</caption>
            <thead>
              <tr>
                <th scope="col">{t('Person')}</th>
                <th scope="col">{t('Verification')}</th>
                <th scope="col">{t('Platform access')}</th>
                <th scope="col">{t('Status')}</th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((user) => (
                <tr key={user.id}>
                  <td>
                    <strong>{user.name}</strong>
                    <span>{user.email}</span>
                  </td>
                  <td>{user.emailVerified ? t('Verified') : t('Pending')}</td>
                  <td>
                    <NativeSelect
                      aria-label={t('Platform access for {name}', { name: user.name })}
                      aria-describedby="platform-access-note"
                      value={user.role}
                      disabled={pending || !ready || !user.emailVerified}
                      onChange={(event) =>
                        update(user, { role: event.target.value as UserView['role'] })
                      }
                    >
                      <option value="USER">{t('Member')}</option>
                      <option value="ADMIN">{t('Platform admin')}</option>
                    </NativeSelect>
                  </td>
                  <td>
                    <NativeSelect
                      aria-label={t('Status for {name}', { name: user.name })}
                      value={user.status}
                      disabled={pending || !ready}
                      onChange={(event) =>
                        update(user, { status: event.target.value as UserView['status'] })
                      }
                    >
                      <option value="ACTIVE">{t('Active')}</option>
                      <option value="SUSPENDED">{t('Suspended')}</option>
                      <option value="DISABLED">{t('Disabled')}</option>
                    </NativeSelect>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {data.items.length === 0 && <p>{t('No matching accounts.')}</p>}
        <div className="pagination">
          <Button
            type="button"
            className="text-button"
            disabled={pending || data.page === 1}
            onClick={() => load(data.page - 1)}
          >
            {t('Previous')}
          </Button>
          <span>{t('Page {page} · {count} accounts', { page: data.page, count: data.total })}</span>
          <Button
            type="button"
            className="text-button"
            disabled={pending || data.page * data.pageSize >= data.total}
            onClick={() => load(data.page + 1)}
          >
            {t('Next')}
          </Button>
        </div>
      </section>
    </>
  );
}
