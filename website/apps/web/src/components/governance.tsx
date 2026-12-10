'use client';
import { useI18n, useT } from '@/i18n/client';
import { intlLocale } from '@/i18n/config';
import { NativeSelect } from './ui/native-select';
import { Label } from './ui/label';
import Link from 'next/link';
import { useEffect, useState } from 'react';
import { Languages, Bell } from 'lucide-react';
import type { Page, OrganizationView, MeView } from '@nasj/contracts';
import { apiFetch } from '@/lib/api';
import {
  Workspace,
  SectionShell,
  ResourceState,
  ActionForm,
  Input,
  Select,
  useResource,
  text,
  humanize,
} from './workspace-ui';
type PrivacyRequest = {
  id: string;
  type: string;
  status: string;
  details: string;
  submittedAt: string;
  resolutionNotes: string | null;
  retentionExceptions: string | null;
};
type Audit = {
  id: string;
  action: string;
  actorId: string;
  targetType: string;
  targetId: string;
  timestamp: string;
  reason: string | null;
  organizationId: string | null;
  correlationId: string;
};
type SupportCase = {
  id: string;
  subject: string;
  description: string;
  status: string;
  organizationId: string | null;
  resolution: string | null;
  assignedToUserId: string | null;
  dueAt: string | null;
  canManage?: boolean;
};
type Consent = {
  id: string;
  purpose: string;
  policyVersion: string;
  decision: boolean;
  collectedAt: string;
  withdrawnAt: string | null;
};
type Preference = {
  category: string;
  channel: 'EMAIL';
  language: string;
  optedIn: boolean;
};
export function Privacy({ admin = false }: { admin?: boolean }) {
  const { t, locale } = useI18n();
  const [page, setPage] = useState(1);
  const resource = useResource<Page<PrivacyRequest>>(
    `/api/v1/${admin ? 'admin/privacy-requests' : 'privacy/requests/me'}?page=${page}`,
  );
  return (
    <Workspace
      title={admin ? t('Privacy request review.') : t('Your data and privacy.')}
      description={
        admin
          ? t('Review requests and record outcomes and any retention exceptions.')
          : t('Request a correction, export or deletion and track its progress.')
      }
    >
      {!admin && (
        <div className="settings-grid">
          <section className="panel">
            <h2>{t('Submit a request')}</h2>
            <ActionForm
              label={t('Submit privacy request')}
              onSuccess={resource.reload}
              action={(data) =>
                apiFetch('/api/v1/privacy/requests', {
                  method: 'POST',
                  body: {
                    type: text(data, 'type'),
                    details: text(data, 'details'),
                  },
                })
              }
            >
              <Select
                name="type"
                label={t('Request type')}
                options={['EXPORT', 'CORRECTION', 'DELETION']}
              />
              <Input name="details" label={t('Request details')} required />
            </ActionForm>
          </section>
          <section className="panel">
            <h2>{t('Personal data export')}</h2>
            <p>
              {t(
                'Download your own account, membership, artisan and consent records. Required retained history is reviewed separately from account deactivation.',
              )}
            </p>
            <ActionForm
              label={t('Download my data')}
              action={async () => {
                const payload = await apiFetch('/api/v1/privacy/export');
                const url = URL.createObjectURL(
                  new Blob([JSON.stringify(payload, null, 2)], {
                    type: 'application/json',
                  }),
                );
                const link = document.createElement('a');
                link.href = url;
                link.download = 'nasj-personal-data.json';
                link.click();
                setTimeout(() => URL.revokeObjectURL(url), 1000);
              }}
            />
          </section>
          <section className="panel wide">
            <Consents />
          </section>
        </div>
      )}
      <section className="panel section-gap">
        <h2>{admin ? t('Request queue') : t('Your requests')}</h2>
        <ResourceState {...resource} retry={resource.reload} />
        <ul className="record-list">
          {resource.data?.items.map((request) => (
            <li key={request.id}>
              <h3>
                {t(humanize(request.type))} · {t(humanize(request.status))}
              </h3>
              <p>{request.details}</p>
              <p>
                {t('Submitted {date}', {
                  date: new Date(request.submittedAt).toLocaleString(intlLocale[locale]),
                })}
              </p>
              {request.resolutionNotes && (
                <p>{t('Resolution: {text}', { text: request.resolutionNotes })}</p>
              )}
              {request.retentionExceptions && (
                <p>{t('Retention exceptions: {text}', { text: request.retentionExceptions })}</p>
              )}
              {admin && (
                <ActionForm
                  label={t('Save request review')}
                  onSuccess={resource.reload}
                  action={(data) =>
                    apiFetch(`/api/v1/admin/privacy-requests/${request.id}`, {
                      method: 'PATCH',
                      body: {
                        status: text(data, 'status'),
                        resolutionNotes: text(data, 'resolutionNotes'),
                        retentionExceptions: text(data, 'retentionExceptions'),
                      },
                    })
                  }
                >
                  <Select
                    name="status"
                    label={t('Review status')}
                    value={request.status === 'SUBMITTED' ? 'IN_REVIEW' : request.status}
                    options={['IN_REVIEW', 'RESOLVED', 'REJECTED']}
                  />
                  <Input
                    name="resolutionNotes"
                    label={t('Resolution notes')}
                    value={request.resolutionNotes}
                    required
                  />
                  <Input
                    name="retentionExceptions"
                    label={t('Applicable retention exceptions')}
                    value={request.retentionExceptions}
                  />
                </ActionForm>
              )}
            </li>
          ))}
        </ul>
        {resource.data?.items.length === 0 && <p>{t('No privacy requests.')}</p>}
        <Pagination data={resource.data} page={page} change={setPage} />
      </section>
    </Workspace>
  );
}
function Consents() {
  const t = useT();
  const resource = useResource<{ items: Consent[] }>('/api/v1/consents');
  return (
    <>
      <h2>{t('Your consent history')}</h2>
      <ResourceState {...resource} retry={resource.reload} />
      <ul className="record-list">
        {resource.data?.items.map((consent) => (
          <li key={consent.id}>
            <strong>{consent.purpose}</strong>
            <p>
              {t('Policy {version}', { version: consent.policyVersion })} ·{' '}
              {consent.withdrawnAt
                ? t('Withdrawn')
                : consent.decision
                  ? t('Granted')
                  : t('Declined')}
            </p>
            {consent.decision && !consent.withdrawnAt && (
              <ActionForm
                label={t('Withdraw consent')}
                confirm={t('Withdraw this consent? Related assistance permissions may be revoked.')}
                onSuccess={resource.reload}
                action={() =>
                  apiFetch(`/api/v1/consents/${consent.id}`, {
                    method: 'DELETE',
                  })
                }
              />
            )}
          </li>
        ))}
      </ul>
      {resource.data?.items.length === 0 && <p>{t('No consent records yet.')}</p>}
    </>
  );
}
export function Notifications({ embedded = false }: { embedded?: boolean }) {
  const t = useT();
  const resource = useResource<{ items: Preference[] }>('/api/v1/notifications/preferences');
  const language = useResource<{ preferredLanguage: string }>('/api/v1/settings/preferences');
  const categories = ['PRODUCT_UPDATES', 'OPPORTUNITIES', 'SUPPORT_UPDATES'];
  return (
    <SectionShell
      embedded={embedded}
      title={t('Language and notifications.')}
      description={t('Choose your communication language and which optional emails you receive.')}
    >
      <div className="settings-grid">
        <section className="panel">
          <h2>
            {embedded && <Languages aria-hidden="true" />}
            {t('Preferred language')}
          </h2>
          <ResourceState {...language} retry={language.reload} />
          {language.data && (
            <ActionForm
              label={t('Save language preference')}
              onSuccess={language.reload}
              action={(data) =>
                apiFetch('/api/v1/settings/preferences', {
                  method: 'PATCH',
                  body: { preferredLanguage: text(data, 'preferredLanguage') },
                })
              }
            >
              <Select
                name="preferredLanguage"
                label={t('Preferred communication language')}
                value={language.data.preferredLanguage}
                options={[
                  { value: 'en', label: 'English' },
                  { value: 'fr', label: 'Français' },
                  { value: 'ar', label: 'العربية' },
                ]}
              />
              <p className="hint">
                {t('To change the language of the pages, use EN · FR · ع at the top of the page.')}
              </p>
            </ActionForm>
          )}
        </section>
        <section className="panel">
          <h2>
            {embedded && <Bell aria-hidden="true" />}
            {t('Optional email notifications')}
          </h2>
          <ResourceState {...resource} retry={resource.reload} />
          {resource.data && (
            <ActionForm
              key={JSON.stringify(resource.data)}
              label={t('Save notification preferences')}
              onSuccess={resource.reload}
              action={(data) =>
                apiFetch('/api/v1/notifications/preferences', {
                  method: 'PUT',
                  body: {
                    items: categories.map((category) => ({
                      category,
                      channel: 'EMAIL',
                      language: language.data?.preferredLanguage ?? 'en',
                      optedIn: data.has(category),
                    })),
                  },
                })
              }
            >
              {categories.map((category) => (
                <label className="check-label" key={category}>
                  <input
                    name={category}
                    type="checkbox"
                    defaultChecked={
                      resource.data?.items.find((item) => item.category === category)?.optedIn ??
                      false
                    }
                  />
                  {humanize(category)}
                </label>
              ))}
              <p className="hint">
                {t(
                  'Saving preferences does not indicate notification delivery. Security and verification messages follow account policy.',
                )}
              </p>
            </ActionForm>
          )}
        </section>
      </div>
    </SectionShell>
  );
}
export function AuditLog({ organizationId }: { organizationId?: string }) {
  const { t, locale } = useI18n();
  const [page, setPage] = useState(1);
  const resource = useResource<Page<Audit>>(
    `/api/v1/${organizationId ? `organizations/${encodeURIComponent(organizationId)}/audit-events` : 'admin/audit-events'}?page=${page}`,
  );
  return (
    <Workspace
      title={t('Audit history.')}
      description={t(
        'Review scoped access changes and sensitive actions. Records do not include session or invitation secrets.',
      )}
    >
      <ResourceState {...resource} retry={resource.reload} />
      <section className="panel">
        <ul className="record-list">
          {resource.data?.items.map((event) => (
            <li key={event.id}>
              <strong>{event.action}</strong>
              <p>
                {new Date(event.timestamp).toLocaleString(intlLocale[locale])} ·{' '}
                {t('Actor {id}', { id: event.actorId })}
              </p>
              <p>
                {event.targetType} {event.targetId}
                {event.organizationId &&
                  ` · ${t('Organization {id}', { id: event.organizationId })}`}
              </p>
              {event.reason && <p>{event.reason}</p>}
              <small>{t('Reference {id}', { id: event.correlationId })}</small>
            </li>
          ))}
        </ul>
        {resource.data?.items.length === 0 && <p>{t('No audit events found.')}</p>}
        <Pagination data={resource.data} page={page} change={setPage} />
      </section>
    </Workspace>
  );
}
/** Subject and description Nasouj's "Talk to a person" button passes in the address. */
function useCasePrefill() {
  const [prefill, setPrefill] = useState<{
    subject: string;
    description: string;
  } | null>(null);
  useEffect(() => {
    const query = new URLSearchParams(window.location.search);
    const subject = (query.get('subject') ?? '').slice(0, 160);
    const description = (query.get('description') ?? '').slice(0, 5000);
    if (subject || description) setPrefill({ subject, description });
  }, []);
  return prefill;
}

export function SupportCases() {
  const t = useT();
  const prefill = useCasePrefill();
  const [organizationId, setOrganizationId] = useState('');
  const [page, setPage] = useState(1);
  const me = useResource<MeView>('/api/v1/me');
  const memberships =
    useResource<Page<OrganizationView & { permissions?: string[] }>>('/api/v1/organizations');
  const resource = useResource<Page<SupportCase>>(
    organizationId === '__platform'
      ? `/api/v1/admin/support/cases?page=${page}`
      : `/api/v1/support/cases?page=${page}${organizationId ? `&organizationId=${encodeURIComponent(organizationId)}` : ''}`,
  );
  return (
    <Workspace
      title={t('Support cases.')}
      description={t(
        'Create a private support case and follow its resolution. Organization support staff can review cases within their assigned scope.',
      )}
    >
      <div className="settings-grid">
        <section className="panel">
          <h2>{t('Create a case')}</h2>
          {prefill && (
            <p>{t('Your chat with Nasouj is below. Check it, add anything, then send.')}</p>
          )}
          <ActionForm
            // Remount once the chat summary is read, so the fields show it.
            key={prefill ? 'prefilled' : 'empty'}
            label={t('Create support case')}
            onSuccess={resource.reload}
            action={(data) =>
              apiFetch('/api/v1/support/cases', {
                method: 'POST',
                body: {
                  subject: text(data, 'subject'),
                  description: text(data, 'description'),
                  ...(organizationId && organizationId !== '__platform' ? { organizationId } : {}),
                },
              })
            }
          >
            <Input name="subject" label={t('Subject')} required value={prefill?.subject} />
            <Input
              name="description"
              label={t('What do you need help with?')}
              required
              value={prefill?.description}
            />
          </ActionForm>
          <p>
            <Link href="/support/privacy">{t('Manage personal-data requests')}</Link>
          </p>
        </section>
        <section className="panel">
          <h2>{t('Case scope')}</h2>
          <label className="field">
            <span className="label">{t('View cases for')}</span>
            <select
              aria-label={t('View cases for')}
              value={organizationId}
              onChange={(event) => {
                setOrganizationId(event.target.value);
                setPage(1);
              }}
            >
              <option value="">{t('My personal cases')}</option>
              {me.data?.user.role === 'ADMIN' && (
                <option value="__platform">{t('Platform account support')}</option>
              )}
              {memberships.data?.items.map((org) => (
                <option key={org.id} value={org.id}>
                  {org.name}
                </option>
              ))}
            </select>
          </label>
          <p>
            {t('The server checks your organization support permissions before returning cases.')}
          </p>
        </section>
        <section className="panel wide">
          <h2>{t('Cases')}</h2>
          <ResourceState {...resource} retry={resource.reload} />
          <ul className="record-list">
            {resource.data?.items.map((item) => (
              <li key={item.id}>
                <h3>{item.subject}</h3>
                <p>{item.description}</p>
                <p>{t(humanize(item.status))}</p>
                {item.resolution && <p>{t('Resolution: {text}', { text: item.resolution })}</p>}
                {item.canManage && (
                  <ActionForm
                    label={t('Update support case')}
                    onSuccess={resource.reload}
                    action={(data) =>
                      apiFetch(`/api/v1/support/cases/${item.id}`, {
                        method: 'PATCH',
                        body: {
                          status: text(data, 'status'),
                          resolution: text(data, 'resolution'),
                          ...(data.has('assignSelf') ? { assignedToUserId: me.data?.user.id } : {}),
                          ...(text(data, 'dueAt')
                            ? {
                                dueAt: new Date(text(data, 'dueAt')).toISOString(),
                              }
                            : {}),
                        },
                      })
                    }
                  >
                    <Select
                      name="status"
                      label={t('Case status')}
                      value={item.status}
                      options={['OPEN', 'IN_PROGRESS', 'RESOLVED']}
                    />
                    <Input
                      name="resolution"
                      label={t('Resolution notes')}
                      value={item.resolution}
                    />
                    <Input name="dueAt" label={t('Response due')} type="datetime-local" />
                    <label className="check-label">
                      <input type="checkbox" name="assignSelf" />
                      {t('Assign this case to me')}
                    </label>
                  </ActionForm>
                )}
                {item.canManage && (
                  <ActionForm
                    label={t('Send case update email')}
                    successMessage={t(
                      'Email accepted by the mail service. Delivery is not confirmed.',
                    )}
                    action={async () => {
                      const response = await apiFetch<{
                        status: string;
                        delivered: boolean;
                      }>(`/api/v1/support/cases/${item.id}/notify`, {
                        method: 'POST',
                      });
                      if (response.status !== 'ACCEPTED_BY_SMTP')
                        throw new Error(
                          'Notification was not accepted for sending. Check recipient preferences and email service configuration.',
                        );
                    }}
                  />
                )}
              </li>
            ))}
          </ul>
          {resource.data?.items.length === 0 && <p>{t('No support cases found.')}</p>}
          <Pagination data={resource.data} page={page} change={setPage} />
        </section>
      </div>
    </Workspace>
  );
}
export function AdminOrganizations({ pending = false, id }: { pending?: boolean; id?: string }) {
  const t = useT();
  const [page, setPage] = useState(1);
  const [type, setType] = useState('');
  const resource = useResource<Page<OrganizationView> | OrganizationView>(
    id
      ? `/api/v1/admin/organizations/${encodeURIComponent(id)}`
      : `/api/v1/admin/organizations${pending ? '/pending' : ''}?page=${page}${!pending && type ? `&type=${type}` : ''}`,
  );
  const items = resource.data
    ? 'items' in resource.data
      ? resource.data.items
      : [resource.data]
    : undefined;
  return (
    <Workspace
      title={pending ? 'Organization approvals.' : 'Organization administration.'}
      description={t('Review organization profiles and record approval decisions with a reason.')}
    >
      <nav className="workspace-tabs">
        <Link href="/admin/organizations">{t('All organizations')}</Link>
        <Link href="/admin/approvals">{t('Pending approval')}</Link>
        <Link href="/admin/users">{t('User accounts')}</Link>
        <Link href="/admin/audit">{t('Audit history')}</Link>
        <Link href="/admin/privacy-requests">{t('Privacy requests')}</Link>
      </nav>
      {!id && !pending && (
        <div className="field">
          <Label htmlFor="organization-type-filter">{t('Organization type')}</Label>
          <NativeSelect
            id="organization-type-filter"
            value={type}
            onChange={(e) => {
              setType(e.target.value);
              setPage(1);
            }}
          >
            <option value="">{t('All organization types')}</option>
            {['BUYER_BUSINESS', 'ASSOCIATION', 'PARTNER_COOPERATIVE', 'INTERNAL'].map((t) => (
              <option key={t} value={t}>
                {humanize(t)}
              </option>
            ))}
          </NativeSelect>
        </div>
      )}
      <ResourceState {...resource} retry={resource.reload} />
      <ul className="record-list">
        {items?.map((org) => (
          <li className="panel" key={org.id}>
            <h2>{org.name}</h2>
            <p>
              {humanize(org.type)} · {humanize(org.approvalStatus)}
            </p>
            <p>{org.description}</p>
            <p>
              {org.representativeName} · {org.contactEmail} · {org.region}
            </p>
            {org.approvalReason && (
              <p>
                {t('Latest review:')} {org.approvalReason}
              </p>
            )}
            {['PENDING_REVIEW', 'APPROVED', 'SUSPENDED'].includes(org.approvalStatus) && (
              <ActionForm
                label={t('Record approval decision')}
                confirm={t('Apply this organization approval decision?')}
                onSuccess={resource.reload}
                action={(data) =>
                  apiFetch(`/api/v1/admin/organizations/${org.id}/${text(data, 'decision')}`, {
                    method: 'POST',
                    body: { reason: text(data, 'reason') },
                  })
                }
              >
                <Select
                  name="decision"
                  label={`Decision for ${org.name}`}
                  options={
                    org.approvalStatus === 'PENDING_REVIEW'
                      ? ['approve', 'reject']
                      : org.approvalStatus === 'APPROVED'
                        ? ['suspend']
                        : ['approve']
                  }
                />
                <Input name="reason" label={t('Review reason')} required />
              </ActionForm>
            )}
          </li>
        ))}
      </ul>
      {items?.length === 0 && <p>{t('No organizations found.')}</p>}
      <Pagination
        data={resource.data && 'items' in resource.data ? resource.data : null}
        page={page}
        change={setPage}
      />
    </Workspace>
  );
}
export function Pagination({
  data,
  page,
  change,
}: {
  data: { total: number; pageSize: number } | null;
  page: number;
  change: (page: number) => void;
}) {
  const t = useT();
  if (!data || data.total <= data.pageSize) return null;
  return (
    <nav className="pagination" aria-label={t('Results pages')}>
      <button
        type="button"
        className="button secondary"
        disabled={page === 1}
        onClick={() => change(page - 1)}
      >
        {t('Previous')}
      </button>
      <span>{t('Page {page} · {count} results', { page, count: data.total })}</span>
      <button
        type="button"
        className="button secondary"
        disabled={page * data.pageSize >= data.total}
        onClick={() => change(page + 1)}
      >
        {t('Next')}
      </button>
    </nav>
  );
}
