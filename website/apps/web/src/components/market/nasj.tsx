'use client';
import { useT } from '@/i18n/client';
import { msg } from '@/i18n/config';
import Link from 'next/link';
import { useState } from 'react';
import { MARKET_MIN_ARTISAN_SHARE_PERCENT, parseTnd } from '@nasj/contracts';
import type {
  MarketOrderView,
  MarketOrganizationView,
  MarketPaymentView,
  MarketProductView,
} from '@nasj/contracts';
import { apiFetch } from '@/lib/api';
import { Input, ResourceState, Select, Workspace, text, useResource } from '../workspace-ui';
import { ModalAction, ProductImage, StatusBadge, money } from './market-ui';
import styles from './market.module.css';

const typeLabel: Record<string, string> = {
  BUYER_BUSINESS: msg('Company'),
  ASSOCIATION: msg('Association'),
  PARTNER_COOPERATIVE: msg('Association'),
};
const decisions = [
  { value: 'APPROVE', label: msg('Accept') },
  { value: 'REJECT', label: msg('Request changes') },
];

export function OrganizationReview() {
  const t = useT();
  const [status, setStatus] = useState<'PENDING_REVIEW' | 'APPROVED' | 'REJECTED'>(
    'PENDING_REVIEW',
  );
  const organizations = useResource<MarketOrganizationView[]>(
    `/api/v1/market/organizations?status=${status}`,
  );
  return (
    <Workspace
      title={t('Companies and associations')}
      description={t(
        'Review organization registration and representative authority before granting workspace access.',
      )}
    >
      <div className={`${styles.chips} ${styles.tabs}`}>
        {(
          [
            ['PENDING_REVIEW', msg('Waiting for review')],
            ['APPROVED', msg('Accepted')],
            ['REJECTED', msg('Changes requested')],
          ] as const
        ).map(([value, label]) => (
          <button
            key={value}
            type="button"
            aria-pressed={status === value}
            onClick={() => setStatus(value)}
          >
            {t(label)}
          </button>
        ))}
      </div>
      <ResourceState {...organizations} retry={organizations.reload} />
      {organizations.data?.length === 0 && (
        <div className={styles.empty}>
          <p>{t('Nothing here right now.')}</p>
        </div>
      )}
      {organizations.data && organizations.data.length > 0 && (
        <div className={`panel ${styles.tableWrap}`}>
          <table className={styles.table}>
            <thead>
              <tr>
                <th scope="col">{t('Organization')}</th>
                <th scope="col">{t('Type')}</th>
                <th scope="col">{t('Representative')}</th>
                <th scope="col">{t('Team')}</th>
                <th scope="col">{t('Verification documents')}</th>
                <th scope="col">
                  <span className="sr-only">{t('Decision')}</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {organizations.data.map((org) => (
                <tr key={org.id}>
                  <td>
                    {org.name}
                    <p className={styles.muted}>{org.region}</p>
                    {org.registrationNumber && (
                      <p>{t('Registration: {number}', { number: org.registrationNumber })}</p>
                    )}
                  </td>
                  <td>{t(typeLabel[org.type] ?? org.type)}</td>
                  <td>
                    {org.representativeName}
                    <p className={styles.muted}>{org.contactEmail}</p>
                  </td>
                  <td>
                    {org.people.length} {org.people.length === 1 ? 'person' : 'people'}
                  </td>
                  <td>
                    <div>
                      {org.documents.registration ? (
                        <a href={org.documents.registration.url} target="_blank" rel="noreferrer">
                          {t('Registration PDF')}
                        </a>
                      ) : (
                        <span className={styles.muted}>{t('Registration PDF missing')}</span>
                      )}
                    </div>
                    <div>
                      {org.documents.authority ? (
                        <a href={org.documents.authority.url} target="_blank" rel="noreferrer">
                          {t('Authority PDF')}
                        </a>
                      ) : (
                        <span className={styles.muted}>{t('Authority PDF missing')}</span>
                      )}
                    </div>
                  </td>
                  <td>
                    {org.approvalStatus === 'PENDING_REVIEW' ? (
                      <ModalAction
                        label={t('Review')}
                        title={`Review ${org.name}`}
                        description={org.description}
                        submitLabel={t('Save decision')}
                        successMessage={t('Decision saved.')}
                        onSuccess={organizations.reload}
                        action={(data) =>
                          apiFetch(`/api/v1/market/organizations/${org.id}/review`, {
                            method: 'POST',
                            body: {
                              decision: text(data, 'decision'),
                              note: text(data, 'note'),
                              applicationVersion: org.applicationVersion,
                              registrationChecked: data.has('registrationChecked'),
                              authorityChecked: data.has('authorityChecked'),
                            },
                          })
                        }
                      >
                        <Select
                          name="decision"
                          label={t('Decision')}
                          options={decisions.map((d) => ({ ...d, label: t(d.label) }))}
                        />
                        {org.registrationNumber && (
                          <>
                            <label className="field">
                              <span>
                                <input type="checkbox" name="registrationChecked" />{' '}
                                {t(
                                  'I checked that the registration PDF matches the organization name and registration number.',
                                )}
                              </span>
                            </label>
                            <label className="field">
                              <span>
                                <input type="checkbox" name="authorityChecked" />{' '}
                                {t(
                                  'I checked that the named representative is authorized to act for this organization.',
                                )}
                              </span>
                            </label>
                          </>
                        )}
                        <Input
                          name="note"
                          label={t(
                            'What should the applicant correct? (required when requesting changes)',
                          )}
                          maxLength={1000}
                        />
                      </ModalAction>
                    ) : (
                      <span className={styles.muted}>{org.approvalReason}</span>
                    )}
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

function Share({ pay, total }: { pay?: string | null; total?: string | null }) {
  const t = useT();
  if (!pay || !total) return null;
  const whole = parseTnd(total);
  if (whole <= 0n) return null;
  const percent = (parseTnd(pay) * 100n) / whole;
  if (percent >= MARKET_MIN_ARTISAN_SHARE_PERCENT) return <>{`${percent}%`}</>;
  return (
    <span className={styles.shareLow}>
      {t('{percent}% · below the {minimum}% minimum', {
        percent: String(percent),
        minimum: String(MARKET_MIN_ARTISAN_SHARE_PERCENT),
      })}
    </span>
  );
}
const tabs = [
  ['prices', msg('Prices')],
  ['invoices', msg('Orders and invoices')],
  ['payments', msg('Artisanes’ payments')],
] as const;

export function FinanceReview() {
  const t = useT();
  const [tab, setTab] = useState<(typeof tabs)[number][0]>('prices');
  const products = useResource<MarketProductView[]>('/api/v1/market/products/review');
  const orders = useResource<MarketOrderView[]>('/api/v1/market/orders');
  const payments = useResource<MarketPaymentView[]>('/api/v1/market/payments');
  const priced = orders.data?.filter((order) => order.totals && order.status !== 'CANCELLED');
  return (
    <Workspace
      title={t('Finance')}
      description={t(
        'Check that every price is fair, that the artisanes are paid properly and that every invoice is right.',
      )}
    >
      <div className={`${styles.chips} ${styles.tabs}`}>
        {tabs.map(([value, label]) => (
          <button
            key={value}
            type="button"
            aria-pressed={tab === value}
            onClick={() => setTab(value)}
          >
            {t(label)}
          </button>
        ))}
      </div>
      {tab === 'prices' && (
        <>
          <ResourceState {...products} retry={products.reload} />
          {products.data && (
            <div className={`panel ${styles.tableWrap}`}>
              <table className={styles.table}>
                <thead>
                  <tr>
                    <th scope="col">{t('Photo')}</th>
                    <th scope="col">{t('Product')}</th>
                    <th scope="col">{t('Price')}</th>
                    <th scope="col">{t("Artisanes' pay")}</th>
                    <th scope="col">{t('Their share')}</th>
                    <th scope="col">{t('Status')}</th>
                  </tr>
                </thead>
                <tbody>
                  {products.data.map((product) => (
                    <tr key={product.id}>
                      <td>
                        <ProductImage src={product.imageUrl} alt="" />
                      </td>
                      <td>
                        {product.name}
                        <p className={styles.muted}>{product.associationName}</p>
                      </td>
                      <td>{money(product.price, t)}</td>
                      <td>{money(product.artisanPay, t)}</td>
                      <td>
                        <Share pay={product.artisanPay} total={product.price} />
                      </td>
                      <td>
                        {product.status === 'PENDING_REVIEW' ? (
                          <ModalAction
                            label={t('Review')}
                            title={`Review ${product.name}`}
                            description={t('Price {price}, artisanes’ pay {pay}.', {
                              price: money(product.price, t),
                              pay: money(product.artisanPay, t),
                            })}
                            submitLabel={t('Save decision')}
                            successMessage={t('Decision saved.')}
                            onSuccess={products.reload}
                            action={(data) =>
                              apiFetch(`/api/v1/market/products/${product.id}/review`, {
                                method: 'POST',
                                body: {
                                  decision: text(data, 'decision'),
                                  note: text(data, 'note'),
                                },
                              })
                            }
                          >
                            <Select
                              name="decision"
                              label={t('Decision')}
                              options={decisions.map((d) => ({ ...d, label: t(d.label) }))}
                            />
                            <Input name="note" label={t('Note (required to reject)')} />
                          </ModalAction>
                        ) : (
                          t('In the catalog')
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
      {tab === 'invoices' && (
        <>
          <ResourceState {...orders} retry={orders.reload} />
          <p className={styles.muted}>{t('Payments are not collected yet.')}</p>
          {priced?.length === 0 && <p className={styles.muted}>{t('No priced orders yet.')}</p>}
          {priced && priced.length > 0 && (
            <div className={`panel ${styles.tableWrap}`}>
              <table className={styles.table}>
                <thead>
                  <tr>
                    <th scope="col">{t('Order')}</th>
                    <th scope="col">{t('Status')}</th>
                    <th scope="col">{t('Excl. tax')}</th>
                    <th scope="col">{t('Total')}</th>
                    <th scope="col">{t("Artisanes' pay")}</th>
                    <th scope="col">{t('Their share')}</th>
                    <th scope="col">{t('Invoice')}</th>
                  </tr>
                </thead>
                <tbody>
                  {priced.map((order) => (
                    <tr key={order.id}>
                      <td>
                        <Link href={`/orders/${order.id}`}>{order.code}</Link>
                        <p className={styles.muted}>{order.buyerName}</p>
                      </td>
                      <td>
                        <StatusBadge order={order} audience="nasj" />
                      </td>
                      <td>{money(order.totals?.subtotal, t)}</td>
                      <td>{money(order.totals?.total, t)}</td>
                      <td>{money(order.artisanPay, t)}</td>
                      <td>
                        <Share pay={order.artisanPay} total={order.totals?.subtotal} />
                      </td>
                      <td>
                        {order.invoiceCheckedAt ? (
                          'Checked'
                        ) : (
                          <ModalAction
                            label={t('Check')}
                            variant="outline"
                            title={t('Check the invoice for {code}?', { code: order.code })}
                            description={t('Total {amount}.', {
                              amount: money(order.totals?.total, t),
                            })}
                            submitLabel={t('Mark as checked')}
                            successMessage={t('Invoice checked.')}
                            onSuccess={orders.reload}
                            action={() =>
                              apiFetch(`/api/v1/market/orders/${order.id}/invoice-check`, {
                                method: 'POST',
                              })
                            }
                          />
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
      {tab === 'payments' && (
        <>
          <ResourceState {...payments} retry={payments.reload} />
          {payments.data?.length === 0 && (
            <p className={styles.muted}>{t('No artisanes assigned yet.')}</p>
          )}
          {payments.data && payments.data.length > 0 && (
            <div className={`panel ${styles.tableWrap}`}>
              <table className={styles.table}>
                <thead>
                  <tr>
                    <th scope="col">{t('Artisane')}</th>
                    <th scope="col">{t('Association')}</th>
                    <th scope="col">{t('Order')}</th>
                    <th scope="col">{t('Pay')}</th>
                    <th scope="col">{t('Proof')}</th>
                    <th scope="col">{t('Payment')}</th>
                  </tr>
                </thead>
                <tbody>
                  {payments.data.map((row) => (
                    <tr key={`${row.orderId}-${row.artisanId}`}>
                      <td>{row.artisanName}</td>
                      <td>{row.associationName}</td>
                      <td>
                        <Link href={`/orders/${row.orderId}`}>{row.code}</Link>
                      </td>
                      <td>{money(row.pay, t)}</td>
                      <td>
                        {row.proofUrl ? (
                          <a href={row.proofUrl} target="_blank" rel="noreferrer">
                            {t('View proof')}
                          </a>
                        ) : (
                          <span className={styles.muted}>{t('None yet')}</span>
                        )}
                      </td>
                      <td>
                        {row.paymentChecked ? (
                          'Checked'
                        ) : row.paidRecorded ? (
                          <ModalAction
                            label={t('Check payment')}
                            variant="outline"
                            title={t('Check this payment?')}
                            description={t('The association recorded {amount} paid to {name}.', {
                              amount: money(row.pay, t),
                              name: row.artisanName,
                            })}
                            submitLabel={t('Mark as checked')}
                            successMessage={t('Payment checked.')}
                            onSuccess={payments.reload}
                            action={() =>
                              apiFetch(
                                `/api/v1/market/orders/${row.orderId}/artisanes/${row.artisanId}/payment-check`,
                                { method: 'POST' },
                              )
                            }
                          />
                        ) : (
                          t('Not paid yet')
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </Workspace>
  );
}
