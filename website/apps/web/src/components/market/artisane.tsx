'use client';
import type { MarketDeclineReason, MarketMyWorkView } from '@nasj/contracts';
import {
  CalendarDays,
  Check,
  CheckCheck,
  Clock,
  HelpCircle,
  Package,
  Thermometer,
  Wallet,
  X,
} from 'lucide-react';
import Link from 'next/link';
import { useEffect, useState } from 'react';
import { useT } from '@/i18n/client';
import { msg } from '@/i18n/config';
import { apiFetch } from '@/lib/api';
import { type DayMark, MonthCalendar, daysUntil, useDates } from '../women/women-ui';
import styles from '../women/women.module.css';
import { ResourceState, useResource } from '../workspace-ui';
import { money } from './market-ui';

// A woman artisan's own page, made for a phone: new work to answer, work to finish with its
// deadline, a month calendar, and what is done. Few words, big buttons. It follows the site's
// language (formal Arabic, French or English; user decision, 8 Dec 2026).

type Order = MarketMyWorkView['orders'][number];

const reasons: { id: MarketDeclineReason; label: string; icon: typeof Clock }[] = [
  { id: 'BUSY', label: msg('No time'), icon: Clock },
  { id: 'SICK', label: msg('I am sick'), icon: Thermometer },
  { id: 'OTHER', label: msg('Other reason'), icon: HelpCircle },
];

const isNew = (o: Order) => o.status === 'WORKING' && o.answer === 'WAITING';
const isTodo = (o: Order) => o.status === 'WORKING' && o.answer === 'ACCEPTED' && !o.finished;

function Deadline({ day }: { day: string | null }) {
  const t = useT();
  const dates = useDates();
  if (!day) return null;
  const left = daysUntil(day);
  const tone = left < 0 ? 'late' : left <= 2 ? 'soon' : 'due';
  return (
    <span className={styles.deadline} data-tone={tone}>
      <CalendarDays size={18} aria-hidden />
      <span>{dates.day(day)}</span>
      <small>
        {left < 0
          ? t('{count} days late', { count: -left })
          : left === 0
            ? t('Today')
            : left === 1
              ? t('Tomorrow')
              : t('{count} days left', { count: left })}
      </small>
    </span>
  );
}

function WorkCard({
  order,
  busy,
  onStep,
}: {
  order: Order;
  busy: boolean;
  onStep: (path: string, body?: unknown) => void;
}) {
  const t = useT();
  const [asking, setAsking] = useState<'decline' | 'finish' | null>(null);
  const base = `/api/v1/market/my-work/${order.id}`;
  return (
    <li className={styles.card} data-new={isNew(order) || undefined}>
      <div className={styles.cardHead}>
        <Package size={22} aria-hidden />
        <h3>{order.title}</h3>
      </div>
      <div className={styles.facts}>
        <span>× {order.quantity}</span>
        <span>
          <Wallet size={16} aria-hidden /> {money(order.pay, t)}
        </span>
      </div>
      <Deadline day={order.dueDate} />
      {isNew(order) &&
        (asking === 'decline' ? (
          <div className={styles.choices}>
            <p>{t('Why?')}</p>
            {reasons.map(({ id, label, icon: Icon }) => (
              <button
                key={id}
                type="button"
                className={styles.choice}
                disabled={busy}
                onClick={() => onStep(`${base}/decline`, { reason: id })}
              >
                <Icon size={20} aria-hidden /> {t(label)}
              </button>
            ))}
            <button type="button" className={styles.link} onClick={() => setAsking(null)}>
              {t('Back')}
            </button>
          </div>
        ) : (
          <div className={styles.actions}>
            <button
              type="button"
              className={styles.yes}
              disabled={busy}
              onClick={() => onStep(`${base}/accept`)}
            >
              <Check size={22} aria-hidden /> {t('Accept')}
            </button>
            <button
              type="button"
              className={styles.no}
              disabled={busy}
              onClick={() => setAsking('decline')}
            >
              <X size={22} aria-hidden /> {t('I can’t')}
            </button>
          </div>
        ))}
      {isTodo(order) &&
        (asking === 'finish' ? (
          <div className={styles.actions}>
            <button
              type="button"
              className={styles.yes}
              disabled={busy}
              onClick={() => onStep(`${base}/finish`)}
            >
              <CheckCheck size={22} aria-hidden /> {t('Yes, it is finished')}
            </button>
            <button type="button" className={styles.link} onClick={() => setAsking(null)}>
              {t('Back')}
            </button>
          </div>
        ) : (
          <button
            type="button"
            className={styles.yes}
            disabled={busy}
            onClick={() => setAsking('finish')}
          >
            <CheckCheck size={22} aria-hidden /> {t('I finished')}
          </button>
        ))}
    </li>
  );
}

function doneLabel(o: Order) {
  if (o.answer === 'DECLINED') return msg('You said no');
  if (o.status === 'CANCELLED') return msg('Cancelled');
  if (o.status === 'DELIVERED') return msg('Delivered');
  return msg('Finished');
}

export function ArtisaneWork() {
  const t = useT();
  const dates = useDates();
  const work = useResource<MarketMyWorkView>('/api/v1/market/my-work');
  const [fresh, setFresh] = useState<MarketMyWorkView | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState('');
  const [picked, setPicked] = useState<string | null>(null);
  const data = fresh ?? work.data;
  const { reload } = work;
  // Nasouj's card can answer or finish an order too (see nasouj-action-card.tsx).
  useEffect(() => {
    const refresh = () => {
      setFresh(null);
      void reload();
    };
    window.addEventListener('nasj:work-changed', refresh);
    return () => window.removeEventListener('nasj:work-changed', refresh);
  }, [reload]);

  const step = async (orderId: string, path: string, body?: unknown) => {
    setBusy(orderId);
    setError('');
    try {
      setFresh(await apiFetch<MarketMyWorkView>(path, { method: 'POST', body: body ?? {} }));
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : t('Something went wrong.'));
    } finally {
      setBusy(null);
    }
  };

  if (!data) return <ResourceState {...work} retry={work.reload} />;
  const waiting = data.orders.filter(isNew);
  const todo = data.orders.filter(isTodo);
  const done = data.orders.filter((o) => !isNew(o) && !isTodo(o));
  const marks: DayMark[] = [...waiting, ...todo].flatMap((o) => {
    if (!o.dueDate) return [];
    const left = daysUntil(o.dueDate);
    return [{ day: o.dueDate, tone: left < 0 ? 'late' : left <= 2 ? 'soon' : 'due' }];
  });
  const onDay = picked ? [...waiting, ...todo].filter((o) => o.dueDate === picked) : [];
  const card = (order: Order) => (
    <WorkCard
      key={order.id}
      order={order}
      busy={busy === order.id}
      onStep={(path, body) => void step(order.id, path, body)}
    />
  );

  return (
    <div className={styles.page}>
      <header className={styles.hello}>
        <h1>{t('Hello {name}', { name: data.name })}</h1>
        {data.associationName && <p>{data.associationName}</p>}
      </header>

      <div className={styles.money}>
        <div>
          <Wallet size={20} aria-hidden />
          <strong>{money(data.owed, t)}</strong>
          <span>{t('Not paid yet')}</span>
        </div>
        <div>
          <Check size={20} aria-hidden />
          <strong>{money(data.paid, t)}</strong>
          <span>{t('Paid')}</span>
        </div>
      </div>

      {error && (
        <p className={styles.error} role="alert">
          {error}
        </p>
      )}

      {waiting.length > 0 && (
        <section className={styles.section}>
          <h2>
            {t('New work')} <span className={styles.count}>{waiting.length}</span>
          </h2>
          <ul className={styles.cards}>{waiting.map(card)}</ul>
        </section>
      )}

      <section className={styles.section}>
        <h2>{t('To do')}</h2>
        {todo.length ? (
          <ul className={styles.cards}>{todo.map(card)}</ul>
        ) : (
          <p className={styles.quiet}>
            {waiting.length ? t('Accept a new order to start.') : t('Nothing to do right now.')}
          </p>
        )}
      </section>

      <section className={styles.section}>
        <h2>{t('My calendar')}</h2>
        <MonthCalendar
          marks={marks}
          selected={picked}
          onPick={setPicked}
          label={t('My calendar')}
        />
        {picked && (
          <ul className={styles.dayList}>
            <li className={styles.dayTitle}>{dates.day(picked)}</li>
            {onDay.map((o) => (
              <li key={o.id}>
                <Package size={16} aria-hidden /> {o.title} × {o.quantity}
              </li>
            ))}
          </ul>
        )}
      </section>

      {done.length > 0 && (
        <section className={styles.section}>
          <h2>{t('Done')}</h2>
          <ul className={styles.doneList}>
            {done.map((o) => (
              <li key={o.id}>
                <span>{o.title}</span>
                <small>
                  {t(doneLabel(o))}
                  {o.answer !== 'DECLINED' &&
                    ` · ${o.paidRecorded ? t('Paid') : t('Not paid yet')}`}
                </small>
              </li>
            ))}
          </ul>
        </section>
      )}

      <Link href="/support/help" className={styles.helpLink}>
        <HelpCircle size={20} aria-hidden /> {t('Help from NASJ')}
      </Link>
    </div>
  );
}
