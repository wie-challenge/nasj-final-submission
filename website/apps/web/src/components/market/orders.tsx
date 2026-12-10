'use client';
import { useI18n, useT } from '@/i18n/client';
import { intlLocale, msg } from '@/i18n/config';
import { Ban, Download, QrCode } from 'lucide-react';
import Link from 'next/link';
import { useState, type ReactNode } from 'react';
import { ARTISANE_DEADLINE_DAYS_BEFORE } from '@nasj/contracts';
import type {
  IdentityContext,
  MarketAssociationOption,
  MarketDeclineReason,
  MarketOrderView,
  MarketWomanView,
} from '@nasj/contracts';
import { apiFetch } from '@/lib/api';
import { OrderEscrowPanel } from '../payment-escrow-panel';
import { Button } from '../ui/button';
import {
  Input,
  ResourceState,
  Select,
  Workspace,
  text,
  todayIso,
  useResource,
} from '../workspace-ui';
import {
  DeliveryCard,
  DeliveryFields,
  FileField,
  JourneyTracker,
  ModalAction,
  ProductImage,
  StatusBadge,
  chosenFile,
  deliveryInput,
  journeyFor,
  money,
  nextStepFor,
  proofPayload,
  type OrderAudience,
} from './market-ui';
import styles from './market.module.css';

// Why a woman can't do her part (association only).
const declineText: Record<MarketDeclineReason, string> = {
  BUSY: msg('No time'),
  SICK: msg('Sick'),
  OTHER: msg('Other reason'),
};
const daysBefore = (day: string, days: number) =>
  new Date(Date.parse(day) - days * 86_400_000).toISOString().slice(0, 10);
/** The women's deadline: a week before the company's date, or today if that has passed. */
function defaultDeadline(neededBy: string | null) {
  if (!neededBy) return undefined;
  const week = daysBefore(neededBy, ARTISANE_DEADLINE_DAYS_BEFORE);
  return week < todayIso() ? todayIso() : week;
}
const openStatuses = ['SENT', 'AWAITING_APPROVAL', 'WORKING', 'AT_NASJ', 'ON_THE_WAY'];
const starOptions = [5, 4, 3, 2, 1].map((value) => ({
  value: String(value),
  label: `${'★'.repeat(value)}${'☆'.repeat(5 - value)}`,
}));

function audienceFor(context: IdentityContext | null | undefined): OrderAudience {
  const personas = context?.personas ?? [];
  if (
    personas.some((persona) =>
      ['PLATFORM_ADMIN', 'NASJ_COORDINATOR', 'NASJ_FINANCE'].includes(persona),
    )
  )
    return 'nasj';
  if (personas.includes('ASSOCIATION_COORDINATOR')) return 'association';
  return 'company';
}

function OrderRow({ order, audience }: { order: MarketOrderView; audience: OrderAudience }) {
  const t = useT();
  const image = order.photoUrl ?? order.items[0]?.imageUrl ?? '/marketplace/default.jpg';
  return (
    <Link className={styles.row} href={`/orders/${order.id}`}>
      <ProductImage src={image} alt="" />
      <div>
        <h2>{order.title}</h2>
        <p className={styles.muted}>
          {order.code}
          {audience === 'company' ? '' : ` · ${order.buyerName}`}
          {audience === 'nasj' && order.associationName ? ` → ${order.associationName}` : ''}
        </p>
        <p className={styles.muted}>{nextStepFor(order, audience, t)}</p>
      </div>
      <div className={styles.rowEnd}>
        <StatusBadge order={order} audience={audience} />
        <strong>{money(order.totals?.total, t)}</strong>
      </div>
    </Link>
  );
}

export function OrderList({ title, description }: { title: string; description: string }) {
  const t = useT();
  const orders = useResource<MarketOrderView[]>('/api/v1/market/orders');
  const context = useResource<IdentityContext>('/api/v1/me/context');
  const [tab, setTab] = useState<'open' | 'done'>('open');
  const audience = audienceFor(context.data);
  const openCount = orders.data?.filter((order) => openStatuses.includes(order.status)).length;
  const doneCount = orders.data && orders.data.length - (openCount ?? 0);
  const visible = orders.data?.filter((order) =>
    tab === 'open' ? openStatuses.includes(order.status) : !openStatuses.includes(order.status),
  );
  return (
    <Workspace title={t(title)} description={t(description)}>
      <div className={`${styles.chips} ${styles.tabs}`}>
        <button type="button" aria-pressed={tab === 'open'} onClick={() => setTab('open')}>
          {t('In progress')}
          {openCount != null && <span className={styles.tabCount}>{openCount}</span>}
        </button>
        <button type="button" aria-pressed={tab === 'done'} onClick={() => setTab('done')}>
          {t('Finished')}
          {doneCount != null && <span className={styles.tabCount}>{doneCount}</span>}
        </button>
      </div>
      <ResourceState {...orders} retry={orders.reload} />
      {visible?.length === 0 && (
        <div className={styles.empty}>
          <p>
            {tab === 'open' ? t('No orders in progress right now.') : t('No finished orders yet.')}
          </p>
          {audience === 'company' && context.data && (
            <div className={styles.actions}>
              <Button asChild>
                <Link href="/catalog">{t('Browse the catalog')}</Link>
              </Button>
              <Button asChild variant="outline">
                <Link href="/custom-request">{t('Request something custom')}</Link>
              </Button>
            </div>
          )}
        </div>
      )}
      <div className={styles.stack}>
        {context.data &&
          visible?.map((order) => <OrderRow key={order.id} order={order} audience={audience} />)}
      </div>
    </Workspace>
  );
}

// Timeline titles come from the API in English; "Sent to <association>" carries a name.
function eventTitle(title: string, t: (text: string, vars?: Record<string, string>) => string) {
  return title.startsWith('Sent to ')
    ? t('Sent to {name}', { name: title.slice('Sent to '.length) })
    : t(title);
}

function post(id: string, action: string, body: unknown = {}) {
  return apiFetch(`/api/v1/market/orders/${id}/${action}`, { method: 'POST', body });
}
type ActionProps = { order: MarketOrderView; reload: () => unknown };

function NextStep({
  title,
  hint,
  children,
}: {
  title: string;
  hint?: string;
  children: ReactNode;
}) {
  const t = useT();
  return (
    <section className={`panel ${styles.nextStep}`}>
      <h2>{t(title)}</h2>
      {hint && <p className={styles.muted}>{t(hint)}</p>}
      <div className={styles.actions}>{children}</div>
    </section>
  );
}

function CompanySteps({ order, reload }: ActionProps) {
  const t = useT();
  if (order.priceStatus === 'COMPANY_REVIEW')
    return (
      <NextStep
        title={t('Your price is ready')}
        hint={t('Total {amount}, including TVA and stamp duty.', {
          amount: money(order.totals?.total, t),
        })}
      >
        <ModalAction
          label={t('Accept price')}
          title={t('Accept this price?')}
          description={t('Work starts once you accept {amount}.', {
            amount: money(order.totals?.total, t),
          })}
          submitLabel={t('Accept price')}
          successMessage={t('Price accepted.')}
          onSuccess={reload}
          action={() => post(order.id, 'company-price', { decision: 'ACCEPT', note: '' })}
        />
        <ModalAction
          label={t('Ask for a new price')}
          variant="outline"
          title={t('Ask for a new price')}
          submitLabel={t('Send')}
          successMessage={t('We asked for a new price.')}
          onSuccess={reload}
          action={(data) =>
            post(order.id, 'company-price', { decision: 'REFUSE', note: text(data, 'note') })
          }
        >
          <Input name="note" label={t('What would work for you? (optional)')} />
        </ModalAction>
      </NextStep>
    );
  if (order.status === 'ON_THE_WAY')
    return (
      <NextStep title={t('Did it arrive?')}>
        <ModalAction
          label={t('Confirm delivery')}
          title={t('Confirm delivery')}
          description={t('Confirm that your order arrived.')}
          submitLabel={t('Yes, it arrived')}
          successMessage={t('Delivery confirmed. Thank you.')}
          onSuccess={reload}
          action={() => post(order.id, 'confirm', { note: '' })}
        />
      </NextStep>
    );
  return null;
}

function CancelButton({ order, reload }: ActionProps) {
  const t = useT();
  const cancellable = ['SENT', 'AWAITING_APPROVAL'].includes(order.status);
  if (order.status === 'CANCELLED' || order.status === 'DELIVERED') return null;
  // After approval the women have started, so the button is replaced by the reason.
  if (!cancellable)
    return (
      <p className={styles.muted}>
        {t('Orders can be cancelled only until they are approved.')}{' '}
        <Link href="/support/cases">{t('Contact support')}</Link>
      </p>
    );
  return (
    <ModalAction
      label={
        <>
          <Ban size={16} aria-hidden="true" />
          {t('Cancel order')}
        </>
      }
      variant="destructive"
      title={t('Cancel this order?')}
      description={t('This can’t be undone.')}
      submitLabel={t('Cancel the order')}
      successMessage={t('Your order was cancelled.')}
      onSuccess={reload}
      action={(data) => post(order.id, 'cancel', { reason: text(data, 'reason') })}
    >
      <Input name="reason" label={t('Why are you cancelling?')} required />
    </ModalAction>
  );
}

function CoordinatorSteps({ order, reload }: ActionProps) {
  const t = useT();
  const associations = useResource<MarketAssociationOption[]>('/api/v1/market/associations');
  if (order.status === 'SENT')
    return (
      <NextStep title={t('Send it to an association')}>
        {associations.data && (
          <ModalAction
            label={t('Choose an association')}
            title={t('Send to an association')}
            submitLabel={t('Send request')}
            successMessage={t('Request sent to the association.')}
            onSuccess={reload}
            action={(data) =>
              post(order.id, 'route', {
                associationId: text(data, 'associationId'),
                note: text(data, 'note'),
              })
            }
          >
            <Select
              name="associationId"
              label={t('Association')}
              value={order.associationId ?? undefined}
              options={associations.data.map((item) => ({
                value: item.id,
                label: [
                  item.name,
                  item.region,
                  item.crafts.join(', '),
                  item.rating ? `★ ${item.rating}` : '',
                ]
                  .filter(Boolean)
                  .join(' · '),
              }))}
            />
            <Input name="note" label={t('Note for the association (optional)')} />
          </ModalAction>
        )}
      </NextStep>
    );
  if (order.status === 'WORKING' && order.associationDelivery)
    return (
      <NextStep title={t('Has it reached NASJ?')}>
        <ModalAction
          label={t('Mark as received')}
          title={t('Received at NASJ')}
          description={t('Confirm that the package reached NASJ.')}
          submitLabel={t('Yes, we received it')}
          successMessage={t('Marked as received.')}
          onSuccess={reload}
          action={() => post(order.id, 'arrived', { note: '' })}
        />
      </NextStep>
    );
  if (order.status === 'AT_NASJ' && order.qualityStatus !== 'PASSED')
    return (
      <NextStep title={t('Check the quality')}>
        <ModalAction
          label={t('Quality check')}
          title={t('Quality check')}
          submitLabel={t('Save result')}
          successMessage={t('Quality check saved.')}
          onSuccess={reload}
          action={(data) =>
            post(order.id, 'quality', {
              passed: text(data, 'result') === 'PASS',
              note: text(data, 'note'),
            })
          }
        >
          <Select
            name="result"
            label={t('Result')}
            options={[
              { value: 'PASS', label: t('Passed') },
              { value: 'FAIL', label: t('Failed, send back to the association') },
            ]}
          />
          <Input name="note" label={t('Note (required if it failed)')} />
        </ModalAction>
      </NextStep>
    );
  if (order.status === 'AT_NASJ' && !order.hasQr)
    return (
      <NextStep
        title={t('Create the package QR code')}
        hint={t('Print it and stick it on the package before shipping.')}
      >
        <ModalAction
          label={
            <>
              <QrCode size={16} aria-hidden="true" />
              {t('Create QR code')}
            </>
          }
          title={t('Create the package QR code')}
          description={t('Anyone who scans it sees what is in the package and who made it.')}
          submitLabel={t('Create QR code')}
          successMessage={t('QR code created.')}
          onSuccess={reload}
          action={() => post(order.id, 'qr-code')}
        />
      </NextStep>
    );
  if (order.status === 'AT_NASJ')
    return (
      <NextStep
        title={t('Pack and ship')}
        hint={t('The company sees the delivery details once you ship.')}
      >
        <ModalAction
          label={t('Pack and ship')}
          title={t('Delivery details')}
          submitLabel={t('Pack and ship')}
          successMessage={t('On the way to the company.')}
          onSuccess={reload}
          action={(data) => post(order.id, 'pack', deliveryInput(data))}
        >
          <DeliveryFields withTracking />
        </ModalAction>
      </NextStep>
    );
  return null;
}

function AssociationSteps({ order, reload }: ActionProps) {
  const t = useT();
  const women = useResource<MarketWomanView[]>('/api/v1/market/women');
  if (order.status === 'AWAITING_APPROVAL' && !order.acceptedAt)
    return (
      <NextStep title={t('Can your association make this?')}>
        <ModalAction
          label={t('Accept')}
          title={t('Accept this request?')}
          description={t('You choose who will make it in the next step.')}
          submitLabel={t('Accept request')}
          successMessage={t('Request accepted.')}
          onSuccess={reload}
          action={() => post(order.id, 'accept')}
        />
        <ModalAction
          label={t('Decline')}
          variant="destructive"
          title={t('Decline this request?')}
          description={t('NASJ will look for another association.')}
          submitLabel={t('Decline request')}
          successMessage={t('Declined.')}
          onSuccess={reload}
          action={(data) => post(order.id, 'decline', { reason: text(data, 'reason') })}
        >
          <Input name="reason" label={t('Why?')} required />
        </ModalAction>
      </NextStep>
    );
  if (order.status === 'AWAITING_APPROVAL' && order.priceStatus === 'WAITING_FOR_ASSOCIATION')
    return (
      <NextStep
        title={t('Propose a price')}
        hint={t('NASJ finance checks it before the company sees it.')}
      >
        <ModalAction
          label={t('Propose a price')}
          title={t('Propose a price')}
          description={t('Enter amounts without tax. TVA is added on the invoice.')}
          submitLabel={t('Send price')}
          successMessage={t('Price sent to NASJ finance.')}
          onSuccess={reload}
          action={(data) =>
            post(order.id, 'price', {
              total: text(data, 'total'),
              artisanPay: text(data, 'artisanPay'),
              note: text(data, 'note'),
            })
          }
        >
          <Input name="total" label={t('Total price, excl. tax (TND)')} required />
          <Input name="artisanPay" label={t('Total pay for the artisanes (TND)')} required />
          <Input name="note" label={t('Note (optional)')} />
        </ModalAction>
      </NextStep>
    );
  if (order.status === 'WORKING' && !order.assignedAt)
    return (
      <NextStep
        title={t('Assign the artisanes')}
        hint={t('Choose who agreed to make this and when it will be ready.')}
      >
        <ModalAction
          label={t('Assign artisanes')}
          title={t('Assign the artisanes')}
          description={t('Only choose artisanes who have agreed to this work and its pay.')}
          submitLabel={t('Start work')}
          successMessage={t('Work has started.')}
          onSuccess={reload}
          action={(data) =>
            post(order.id, 'assign', {
              artisanIds: data.getAll('artisanIds').map(String),
              dueDate: text(data, 'dueDate'),
              estimatedFinish: text(data, 'estimatedFinish'),
              note: '',
            })
          }
        >
          {women.data?.length === 0 && (
            <p className={styles.muted}>
              <Link href="/association/artisanes">{t('Add your artisanes first.')}</Link>
            </p>
          )}
          <div className={styles.choiceList}>
            {women.data?.map((woman) => (
              <label key={woman.id}>
                <input type="checkbox" name="artisanIds" value={woman.id} />
                <span>
                  {woman.name}
                  {woman.skills.length ? ` · ${woman.skills.join(', ')}` : ''}
                </span>
              </label>
            ))}
          </div>
          <Input
            name="dueDate"
            label={t('Their deadline')}
            type="date"
            value={defaultDeadline(order.neededBy)}
            max={order.neededBy ? daysBefore(order.neededBy, 1) : undefined}
            required
          />
          <Input
            name="estimatedFinish"
            label={t('Ready for the company on')}
            type="date"
            value={order.neededBy ?? undefined}
            required
          />
        </ModalAction>
      </NextStep>
    );
  if (order.status === 'WORKING' && !order.associationDelivery)
    return (
      <NextStep title={t('How is the work going?')}>
        {!order.almostReadyAt && (
          <ModalAction
            label={t('Mark almost ready')}
            variant="outline"
            title={t('Almost ready?')}
            description={t('Let NASJ know the work is nearly finished.')}
            submitLabel={t('Mark almost ready')}
            successMessage={t('Marked as almost ready.')}
            onSuccess={reload}
            action={() => post(order.id, 'almost-ready')}
          />
        )}
        <ModalAction
          label={t('Send to NASJ')}
          title={t('Send to NASJ')}
          description={t('Who is bringing the package to NASJ?')}
          submitLabel={t('Confirm delivery to NASJ')}
          successMessage={t('On the way to NASJ.')}
          onSuccess={reload}
          action={(data) => post(order.id, 'send-to-nasj', deliveryInput(data))}
        >
          <DeliveryFields />
        </ModalAction>
      </NextStep>
    );
  return null;
}

/** She said she can't: the association gives her share, with the same pay, to someone else. */
function ChooseSomeoneElse({
  order,
  declined,
  reload,
}: ActionProps & { declined: NonNullable<MarketOrderView['women']>[number] }) {
  const t = useT();
  const women = useResource<MarketWomanView[]>('/api/v1/market/women');
  const free = women.data?.filter((w) => !order.women?.some((on) => on.id === w.id)) ?? [];
  if (!women.data) return null;
  if (!free.length)
    return <Link href="/association/artisanes">{t('Add your artisanes first.')}</Link>;
  return (
    <ModalAction
      label={t('Choose someone else')}
      title={t('Choose someone else')}
      description={t('She gets the same pay, {amount}, and can say yes or no.', {
        amount: money(declined.pay, t),
      })}
      submitLabel={t('Send her the work')}
      successMessage={t('Sent. We will tell you when she answers.')}
      onSuccess={reload}
      action={(data) =>
        post(order.id, `artisanes/${declined.id}/replace`, {
          artisanId: text(data, 'artisanId'),
          dueDate: text(data, 'dueDate'),
        })
      }
    >
      <Select
        name="artisanId"
        label={t('Artisane')}
        options={free.map((w) => ({
          value: w.id,
          label: [w.name, w.skills.join(', ')].filter(Boolean).join(' · '),
        }))}
      />
      <Input
        name="dueDate"
        label={t('Her deadline')}
        type="date"
        value={
          declined.dueDate && declined.dueDate >= todayIso()
            ? declined.dueDate
            : defaultDeadline(order.neededBy)
        }
        max={order.neededBy ? daysBefore(order.neededBy, 1) : undefined}
        required
      />
    </ModalAction>
  );
}

function FinanceSteps({ order, reload }: ActionProps) {
  const t = useT();
  if (order.priceStatus !== 'FINANCE_REVIEW') return null;
  return (
    <NextStep
      title={t('Check this price')}
      hint={t('Price {price} excl. tax. Artisanes’ pay {pay}.', {
        price: money(order.totals?.subtotal, t),
        pay: money(order.artisanPay, t),
      })}
    >
      <ModalAction
        label={t('Review price')}
        title={t('Review this price')}
        submitLabel={t('Save decision')}
        successMessage={t('Decision saved.')}
        onSuccess={reload}
        action={(data) =>
          post(order.id, 'finance-price', {
            decision: text(data, 'decision'),
            note: text(data, 'note'),
          })
        }
      >
        <Select
          name="decision"
          label={t('Decision')}
          options={[
            { value: 'APPROVE', label: t('Price is fine, send to the company') },
            { value: 'REJECT', label: t('Ask the association for a new price') },
          ]}
        />
        <Input name="note" label={t('Note (required to ask for a new price)')} />
      </ModalAction>
    </NextStep>
  );
}

function RateOrder({ order, reload, audience }: ActionProps & { audience: OrderAudience }) {
  const t = useT();
  if (!order.canRate) return null;
  return (
    <NextStep title={t('How did it go?')} hint={t('Your rating helps everyone improve.')}>
      <ModalAction
        label={t('Rate this order')}
        title={t('Rate this order')}
        submitLabel={t('Send rating')}
        successMessage={t('Thank you for your rating.')}
        onSuccess={reload}
        action={(data) =>
          post(order.id, 'rate', {
            stars: Number(text(data, 'stars')),
            ...(audience === 'company' ? { qualityStars: Number(text(data, 'qualityStars')) } : {}),
            comment: text(data, 'comment'),
          })
        }
      >
        <Select name="stars" label={t('Overall experience')} options={starOptions} />
        {audience === 'company' && (
          <Select name="qualityStars" label={t('Product quality')} options={starOptions} />
        )}
        <Input name="comment" label={t('Comment (optional)')} />
      </ModalAction>
    </NextStep>
  );
}

export function OrderDetail({ id }: { id: string }) {
  const { t, locale } = useI18n();
  const order = useResource<MarketOrderView>(`/api/v1/market/orders/${encodeURIComponent(id)}`);
  const context = useResource<IdentityContext>('/api/v1/me/context');
  const data = order.data;
  const personas = context.data?.personas ?? [];
  const admin = personas.includes('PLATFORM_ADMIN');
  const audience = audienceFor(context.data);
  const back =
    audience === 'nasj'
      ? '/nasj/requests'
      : audience === 'association'
        ? '/association/requests'
        : '/orders';
  const journey = data && journeyFor(data, audience, t);
  return (
    <Workspace
      title={data ? data.title : t('Order')}
      description={
        data ? `${data.code}${audience === 'company' ? '' : ` · ${data.buyerName}`}` : ''
      }
      back={back}
      actions={
        data && context.data && audience === 'company' ? (
          <CancelButton order={data} reload={order.reload} />
        ) : null
      }
    >
      <ResourceState {...order} retry={order.reload} />
      {data && journey && context.data && (
        <div className={styles.stack}>
          <section className="panel">
            {data.status === 'CANCELLED' ? (
              <StatusBadge order={data} audience={audience} />
            ) : (
              <JourneyTracker labels={journey.labels} current={journey.current} />
            )}
            {nextStepFor(data, audience, t) && (
              <p className={`${styles.muted} ${styles.trackerNote}`}>
                {nextStepFor(data, audience, t)}
              </p>
            )}
          </section>
          {audience === 'company' && <CompanySteps order={data} reload={order.reload} />}
          {(personas.includes('NASJ_COORDINATOR') || admin) && (
            <CoordinatorSteps order={data} reload={order.reload} />
          )}
          {audience === 'association' && <AssociationSteps order={data} reload={order.reload} />}
          {(personas.includes('NASJ_FINANCE') || admin) && (
            <FinanceSteps order={data} reload={order.reload} />
          )}
          {audience !== 'nasj' && (
            <RateOrder order={data} reload={order.reload} audience={audience} />
          )}
          <div className={styles.layout}>
            <div className={styles.stack}>
              <section className="panel">
                <h2>{data.kind === 'CUSTOM' ? t('Custom request') : t('Items')}</h2>
                {data.photoUrl && (
                  <ProductImage
                    className={styles.photo}
                    src={data.photoUrl}
                    alt={t('Reference for this request')}
                  />
                )}
                {data.description && <p>{data.description}</p>}
                {data.kind === 'CUSTOM' && (
                  <p className={styles.muted}>{t('Quantity: {count}', { count: data.quantity })}</p>
                )}
                <div className={styles.stack}>
                  {data.items.map((item) => (
                    <div className={styles.row} key={item.id}>
                      <ProductImage src={item.imageUrl} alt="" />
                      <div>
                        <h3>{item.name}</h3>
                        <p className={styles.muted}>
                          {item.quantity} × {money(item.unitPrice, t)}
                          {item.unitPay
                            ? ` · ${t('artisanes’ pay {amount} each', { amount: money(item.unitPay, t) })}`
                            : ''}
                        </p>
                      </div>
                    </div>
                  ))}
                </div>
                {data.neededBy && (
                  <p className={styles.muted}>{t('Needed by {date}', { date: data.neededBy })}</p>
                )}
                {data.note && (
                  <p className={styles.muted}>{t('Note: {note}', { note: data.note })}</p>
                )}
              </section>
              {data.women && data.women.length > 0 && (
                <section className="panel">
                  <h2>{t('Artisanes on this order')}</h2>
                  <div className={styles.tableWrap}>
                    <table className={styles.table}>
                      <thead>
                        <tr>
                          <th scope="col">{t('Name')}</th>
                          <th scope="col">{t('Her answer')}</th>
                          <th scope="col">{t('Deadline')}</th>
                          <th scope="col">{t('Pay')}</th>
                          <th scope="col">{t('Payment')}</th>
                        </tr>
                      </thead>
                      <tbody>
                        {data.women.map((woman) => (
                          <tr key={woman.id}>
                            <td>{woman.name}</td>
                            <td>
                              {woman.finished
                                ? t('Finished')
                                : woman.answer === 'DECLINED'
                                  ? t('Can’t do it')
                                  : woman.answer === 'ACCEPTED'
                                    ? t('Accepted')
                                    : t('Waiting for her')}
                              {woman.declineReason && audience === 'association' && (
                                <p className={styles.muted}>
                                  {t(declineText[woman.declineReason])}
                                </p>
                              )}
                            </td>
                            <td>
                              <span dir="ltr">{woman.dueDate ?? '–'}</span>
                            </td>
                            <td>{money(woman.pay, t)}</td>
                            <td>
                              {woman.paidRecorded ? (
                                <>
                                  {woman.paymentChecked
                                    ? t('Checked by finance')
                                    : t('Recorded as paid')}
                                  {woman.proofUrl && (
                                    <p className={styles.muted}>
                                      <a href={woman.proofUrl} target="_blank" rel="noreferrer">
                                        {t('View proof')}
                                      </a>
                                    </p>
                                  )}
                                </>
                              ) : woman.answer === 'DECLINED' ? (
                                audience === 'association' &&
                                data.status === 'WORKING' &&
                                !data.associationDelivery ? (
                                  <ChooseSomeoneElse
                                    order={data}
                                    declined={woman}
                                    reload={order.reload}
                                  />
                                ) : (
                                  '–'
                                )
                              ) : audience === 'association' ? (
                                <ModalAction
                                  label={t('Record payment')}
                                  variant="outline"
                                  title={t('Record payment to {name}', { name: woman.name })}
                                  description={t(
                                    'Add proof that {name} received {amount}. NASJ finance and admins will check it.',
                                    { name: woman.name, amount: money(woman.pay, t) },
                                  )}
                                  submitLabel={t('Record payment')}
                                  successMessage={t('Payment recorded.')}
                                  onSuccess={order.reload}
                                  action={async (form) => {
                                    const file = chosenFile(form, 'proof');
                                    if (!file) throw new Error(t('Add the payment proof.'));
                                    const proof = await apiFetch<{ id: string }>(
                                      '/api/v1/market/files',
                                      {
                                        method: 'POST',
                                        body: {
                                          purpose: 'PAYMENT_PROOF',
                                          organizationId: data.associationId,
                                          ...(await proofPayload(file)),
                                        },
                                      },
                                    );
                                    await post(data.id, `artisanes/${woman.id}/paid`, {
                                      proofFileId: proof.id,
                                    });
                                  }}
                                >
                                  <FileField
                                    name="proof"
                                    label={t('Payment proof (PDF or photo)')}
                                    accept="application/pdf,image/png,image/jpeg,image/webp"
                                    required
                                    hint={t(
                                      'For example a signed receipt or a transfer confirmation. Up to 4 MB.',
                                    )}
                                  />
                                </ModalAction>
                              ) : (
                                t('Not paid yet')
                              )}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </section>
              )}
              <section className="panel">
                <h2>{t('History')}</h2>
                <ol className={styles.timeline}>
                  {[...data.events].reverse().map((event) => (
                    <li key={event.id}>
                      <p>
                        <strong>{eventTitle(event.title, t)}</strong>
                      </p>
                      <p className={styles.muted}>
                        {new Date(event.at).toLocaleString(intlLocale[locale])} · {event.actor}
                      </p>
                      {event.note && <p className={styles.muted}>{event.note}</p>}
                    </li>
                  ))}
                </ol>
              </section>
            </div>
            <div className={styles.stack}>
              <section className="panel">
                <h2>
                  {audience === 'association'
                    ? t('Amounts')
                    : data.invoiceFinal
                      ? t('Invoice')
                      : t('Pro forma')}
                </h2>
                {data.totals ? (
                  <dl className={styles.sums}>
                    <dt>{t('Subtotal excl. tax')}</dt>
                    <dd>{money(data.totals.subtotal, t)}</dd>
                    {audience !== 'association' && (
                      <>
                        <dt>{t('TVA 19%')}</dt>
                        <dd>{money(data.totals.tva, t)}</dd>
                        <dt>{t('Stamp duty')}</dt>
                        <dd>{money(data.totals.stamp, t)}</dd>
                        <dt className={styles.sumTotal}>{t('Total')}</dt>
                        <dd className={styles.sumTotal}>{money(data.totals.total, t)}</dd>
                      </>
                    )}
                    {data.artisanPay && (
                      <>
                        <dt>{t('Artisanes’ pay')}</dt>
                        <dd>{money(data.artisanPay, t)}</dd>
                      </>
                    )}
                  </dl>
                ) : (
                  <p className={styles.muted}>{t('The price is not set yet.')}</p>
                )}
                {data.invoiceAvailable && (
                  <Button asChild variant="outline">
                    <a href={`/api/v1/market/orders/${data.id}/invoice.pdf`} download>
                      <Download size={16} aria-hidden="true" />
                      {data.invoiceFinal
                        ? t('Download invoice (PDF)')
                        : t('Download pro forma (PDF)')}
                    </a>
                  </Button>
                )}
                {(personas.includes('NASJ_FINANCE') || admin) &&
                  data.totals &&
                  data.status !== 'CANCELLED' &&
                  (data.invoiceCheckedAt ? (
                    <p className={styles.muted}>{t('Invoice checked by finance.')}</p>
                  ) : (
                    <ModalAction
                      label={t('Mark invoice as checked')}
                      title={t('Mark invoice as checked?')}
                      submitLabel={t('Mark as checked')}
                      successMessage={t('Invoice checked.')}
                      onSuccess={order.reload}
                      action={() => post(data.id, 'invoice-check')}
                    />
                  ))}
              </section>
              {audience !== 'association' && data.totals && (
                <OrderEscrowPanel
                  channel="B2C"
                  orderId={data.id}
                  isFinance={personas.includes('NASJ_FINANCE') || admin}
                />
              )}
              {data.associationDelivery && audience !== 'company' && (
                <DeliveryCard title={t('Delivery to NASJ')} delivery={data.associationDelivery} />
              )}
              {data.nasjDelivery && (
                <DeliveryCard
                  title={audience === 'company' ? t('Your delivery') : t('Delivery to the company')}
                  delivery={data.nasjDelivery}
                />
              )}
              {(audience === 'nasj' ? data.hasQr : audience === 'company' && data.packed) && (
                <section className="panel">
                  <h2>
                    <QrCode size={18} aria-hidden="true" /> {t('Package QR code')}
                  </h2>
                  {/* biome-ignore lint/performance/noImgElement: generated by the API */}
                  <img
                    className={styles.qr}
                    src={`/api/v1/market/orders/${data.id}/qr.png`}
                    alt={t('QR code for this package')}
                  />
                  {audience === 'nasj' && (
                    <a
                      href={`/api/v1/market/orders/${data.id}/qr.png`}
                      download={`${data.code}-qr.png`}
                    >
                      <Download size={16} aria-hidden="true" /> {t('Download to print')}
                    </a>
                  )}
                </section>
              )}
              {data.ratings.length > 0 && (
                <section className="panel">
                  <h2>{t('Ratings')}</h2>
                  {data.ratings.map((rating) => (
                    <div key={rating.role} className={styles.rating}>
                      <p>
                        <strong>
                          {rating.role === 'COMPANY' ? t('Company') : t('Association')}
                        </strong>{' '}
                        {'★'.repeat(rating.stars)}
                      </p>
                      {rating.qualityStars && (
                        <p className={styles.muted}>
                          {t('Quality')} {'★'.repeat(rating.qualityStars)}
                        </p>
                      )}
                      {rating.comment && <p className={styles.muted}>{rating.comment}</p>}
                    </div>
                  ))}
                </section>
              )}
            </div>
          </div>
        </div>
      )}
    </Workspace>
  );
}
