'use client';
import type {
  AssociationWellbeingView,
  WellbeingAlertView,
  WellbeingLocation,
  WellbeingState,
} from '@nasj/contracts';
import { AlertTriangle, MapPin, Phone } from 'lucide-react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useState } from 'react';
import { useT } from '@/i18n/client';
import { msg } from '@/i18n/config';
import { apiFetch } from '@/lib/api';
import { usePolled } from '../market/notifications';
import { ResourceState, useResource } from '../workspace-ui';
import { useDates } from './women-ui';
import styles from './women.module.css';

// The association sees each woman's state from her bracelet (fine, not ok, in danger) and
// never her readings. In danger, it gets the emergency numbers and where she is.

const stateLabel: Record<WellbeingState, string> = {
  FINE: msg('Fine'),
  NOT_OK: msg('Not ok'),
  DANGER: msg('In danger'),
};
// Tunisia's emergency numbers.
const emergency = [
  { number: '190', label: msg('Ambulance') },
  { number: '198', label: msg('Civil protection') },
  { number: '197', label: msg('Police') },
] as const;

const mapUrl = ({ latitude, longitude }: WellbeingLocation) =>
  `https://www.google.com/maps/search/?api=1&query=${latitude},${longitude}`;

function DangerAlert({
  name,
  alert,
  onDone,
}: {
  name: string;
  alert: NonNullable<AssociationWellbeingView['women'][number]['alert']>;
  onDone: () => void;
}) {
  const t = useT();
  const dates = useDates();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const take = async () => {
    setBusy(true);
    setError('');
    try {
      await apiFetch(`/api/v1/wellbeing/alerts/${alert.id}/acknowledge`, { method: 'POST' });
      onDone();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : t('Something went wrong.'));
    } finally {
      setBusy(false);
    }
  };
  return (
    <article className={styles.alert} role="alert">
      <h3>
        <AlertTriangle size={22} aria-hidden /> {t('{name} may be in danger', { name })}
      </h3>
      <p>{t('Since {time}. Call for help now.', { time: dates.time(alert.openedAt) })}</p>
      <div className={styles.calls}>
        {emergency.map((e) => (
          <a key={e.number} className={styles.call} href={`tel:${e.number}`}>
            <Phone size={18} aria-hidden /> {e.number} <small>{t(e.label)}</small>
          </a>
        ))}
      </div>
      <div className={styles.alertFoot}>
        <a
          className={styles.mapLink}
          href={mapUrl(alert.location)}
          target="_blank"
          rel="noopener noreferrer"
        >
          <MapPin size={18} aria-hidden /> {t('Where she is')}
        </a>
        {alert.acknowledged ? (
          <span className={styles.badge}>{t('Someone is on it')}</span>
        ) : (
          <button type="button" className={styles.no} disabled={busy} onClick={take}>
            {t('I’m on it')}
          </button>
        )}
      </div>
      {error && <p className={styles.error}>{error}</p>}
    </article>
  );
}

export function AssociationWellbeing() {
  const t = useT();
  const first = useResource<AssociationWellbeingView>('/api/v1/wellbeing/association');
  const polled = usePolled<AssociationWellbeingView>('/api/v1/wellbeing/association');
  const data = polled.data ?? first.data;
  if (!data) return <ResourceState {...first} retry={first.reload} />;
  const reload = () => void polled.load();
  const alerts = data.women.filter((w) => w.alert);
  return (
    <div className={styles.page}>
      <header className={styles.hello}>
        <h1>{t('Women’s wellbeing')}</h1>
        <p>{t('Only how they are, from their bracelet. Never their health details.')}</p>
      </header>
      {alerts.map((w) =>
        w.alert ? <DangerAlert key={w.id} name={w.name} alert={w.alert} onDone={reload} /> : null,
      )}
      {data.women.length === 0 ? (
        <p className={styles.quiet}>{t('No artisanes yet.')}</p>
      ) : (
        <ul className={styles.women}>
          {data.women.map((w) => (
            <li key={w.id} className={styles.woman}>
              <span>{w.name}</span>
              {w.state ? (
                <span className={styles.badge} data-state={w.state}>
                  {t(stateLabel[w.state])}
                </span>
              ) : (
                <span className={styles.quiet}>{t('No bracelet')}</span>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** A red bar on every page of an association while a woman's alert waits for someone. */
export function WellbeingBanner() {
  const t = useT();
  const pathname = usePathname();
  const alerts = usePolled<WellbeingAlertView[]>('/api/v1/wellbeing/alerts').data ?? [];
  const waiting = alerts.filter((a) => !a.acknowledged);
  if (!waiting.length || pathname.startsWith('/association/wellbeing')) return null;
  return (
    <div className={styles.banner} role="alert">
      <span>
        <AlertTriangle size={18} aria-hidden />{' '}
        {waiting.length === 1
          ? t('{name} may be in danger', { name: waiting[0].name })
          : t('{count} artisanes may be in danger', { count: waiting.length })}
      </span>
      <Link href="/association/wellbeing">{t('See now')}</Link>
    </div>
  );
}
