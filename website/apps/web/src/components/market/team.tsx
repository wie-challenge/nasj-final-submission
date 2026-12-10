'use client';
import { useI18n, useT } from '@/i18n/client';
import { intlLocale } from '@/i18n/config';
import { UserPlus } from 'lucide-react';
import type { IdentityContext } from '@nasj/contracts';
import { apiFetch } from '@/lib/api';
import { Input, ResourceState, Workspace, text, useResource } from '../workspace-ui';
import { ModalAction } from './market-ui';
import styles from './market.module.css';

type Members = {
  items: {
    id: string;
    isManager: boolean;
    status: string;
    user: { name: string; email: string };
  }[];
};
type Invitations = {
  items: { id: string; email: string; status: string; expiresAt: string }[];
};

function TeamTables({ id, type }: { id: string; type: string }) {
  const { t, locale } = useI18n();
  const members = useResource<Members>(`/api/v1/organizations/${id}/members`);
  const invitations = useResource<Invitations>(`/api/v1/organizations/${id}/invitations`);
  const pending = invitations.data?.items.filter((item) => item.status === 'PENDING') ?? [];
  const role = type === 'BUYER_BUSINESS' ? 'BUYER_REPRESENTATIVE' : 'ASSOCIATION_COORDINATOR';
  return (
    <Workspace
      title={t('Your team')}
      description={t(
        'The people who can act for your organization. Each person belongs to one organization.',
      )}
      actions={
        <ModalAction
          label={
            <>
              <UserPlus size={16} aria-hidden="true" />
              {t('Invite someone')}
            </>
          }
          title={t('Invite someone to your team')}
          description={t('We will email them an invitation.')}
          submitLabel={t('Send invitation')}
          successMessage={t('Invitation sent.')}
          onSuccess={invitations.reload}
          action={(data) =>
            apiFetch(`/api/v1/organizations/${id}/invitations`, {
              method: 'POST',
              body: { email: text(data, 'email'), roles: [role], isManager: false },
            })
          }
        >
          <Input name="email" label={t('Their email address')} type="email" required />
        </ModalAction>
      }
    >
      <ResourceState {...members} retry={members.reload} />
      {members.data && (
        <div className={`panel ${styles.tableWrap}`}>
          <table className={styles.table}>
            <thead>
              <tr>
                <th scope="col">{t('Name')}</th>
                <th scope="col">{t('Email')}</th>
                <th scope="col">{t('Access')}</th>
              </tr>
            </thead>
            <tbody>
              {members.data.items.map((member) => (
                <tr key={member.id}>
                  <td>{member.user.name}</td>
                  <td>{member.user.email}</td>
                  <td>{member.isManager ? t('Manager') : t('Member')}</td>
                </tr>
              ))}
              {pending.map((invite) => (
                <tr key={invite.id}>
                  <td>
                    <span className={styles.badge}>{t('Invited')}</span>
                  </td>
                  <td>{invite.email}</td>
                  <td className={styles.muted}>
                    {t('Waiting until {date}', {
                      date: new Date(invite.expiresAt).toLocaleDateString(intlLocale[locale]),
                    })}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Workspace>
  );
}

export function Team() {
  const t = useT();
  const context = useResource<IdentityContext>('/api/v1/me/context');
  const own = context.data?.organizations.find((org) => org.type !== 'INTERNAL');
  if (!context.data) return <ResourceState {...context} retry={context.reload} />;
  if (!own) return <p>{t('You are not part of a company or association yet.')}</p>;
  return <TeamTables id={own.id} type={own.type} />;
}
