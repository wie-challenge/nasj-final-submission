'use client';
import type { MyWellbeingView, WellbeingState } from '@nasj/contracts';
import {
  AlertTriangle,
  Droplets,
  Gauge,
  HeartPulse,
  Smile,
  Thermometer,
  Watch,
} from 'lucide-react';
import { useT } from '@/i18n/client';
import { msg } from '@/i18n/config';
import { usePolled } from '../market/notifications';
import { ResourceState, useResource } from '../workspace-ui';
import { IconTile, MonthCalendar, useDates } from './women-ui';
import styles from './women.module.css';

// The artisane's own health page: how she is now, four readings from her bracelet, her week
// on a calendar. Few words; the numbers refresh with the shell's polling (about a minute).

const stateCopy: Record<WellbeingState, { title: string; hint: string }> = {
  FINE: { title: msg('You are fine'), hint: msg('Everything looks normal.') },
  NOT_OK: { title: msg('Take a rest'), hint: msg('Drink water and rest a little.') },
  DANGER: { title: msg('Help is coming'), hint: msg('Your association has been told.') },
};
const tone = { FINE: 'fine', NOT_OK: 'notok', DANGER: 'danger' } as const;

// The same limits as the server's stateOf(), per reading, to colour each tile.
type Tone = 'fine' | 'notok' | 'danger';
const heartTone = (v: number): Tone =>
  v < 45 || v > 140 ? 'danger' : v < 55 || v > 100 ? 'notok' : 'fine';
const pressureTone = (v: string): Tone => {
  const [sys, dia] = v.split('/').map(Number);
  return sys < 85 ? 'danger' : sys >= 140 || dia >= 90 ? 'notok' : 'fine';
};
const oxygenTone = (v: number): Tone => (v < 90 ? 'danger' : v < 95 ? 'notok' : 'fine');
const temperatureTone = (v: string): Tone => (Number(v) >= 37.6 ? 'notok' : 'fine');

export function MyHealth() {
  const t = useT();
  const dates = useDates();
  const first = useResource<MyWellbeingView>('/api/v1/wellbeing/me');
  const polled = usePolled<MyWellbeingView>('/api/v1/wellbeing/me').data;
  const data = polled ?? first.data;
  if (!data) return <ResourceState {...first} retry={first.reload} />;
  const copy = stateCopy[data.state];
  const StateIcon = data.state === 'FINE' ? Smile : AlertTriangle;
  return (
    <div className={styles.page}>
      <header className={styles.hello}>
        <h1>{t('My health')}</h1>
      </header>

      <div className={styles.state} data-state={data.state} role="status">
        <span className={styles.stateIcon}>
          <StateIcon size={30} aria-hidden />
        </span>
        <div>
          <strong>{t(copy.title)}</strong>
          <small>{t(copy.hint)}</small>
        </div>
      </div>

      <div className={styles.tiles}>
        <IconTile
          icon={<HeartPulse size={20} aria-hidden />}
          value={data.heartRate}
          label={t('Heart (beats a minute)')}
          tone={heartTone(data.heartRate)}
        />
        <IconTile
          icon={<Gauge size={20} aria-hidden />}
          value={<span dir="ltr">{data.pressure}</span>}
          label={t('Blood pressure')}
          tone={pressureTone(data.pressure)}
        />
        <IconTile
          icon={<Droplets size={20} aria-hidden />}
          value={`${data.oxygen}%`}
          label={t('Oxygen')}
          tone={oxygenTone(data.oxygen)}
        />
        <IconTile
          icon={<Thermometer size={20} aria-hidden />}
          value={<span dir="ltr">{data.temperature}°</span>}
          label={t('Temperature')}
          tone={temperatureTone(data.temperature)}
        />
      </div>

      <section className={styles.section}>
        <h2>{t('My week')}</h2>
        <MonthCalendar
          label={t('My week')}
          marks={data.week.flatMap((d) => (d.state ? [{ day: d.day, tone: tone[d.state] }] : []))}
        />
      </section>

      <div className={styles.row}>
        <Watch size={22} aria-hidden />
        <div>
          <strong>
            {data.bracelet.connected ? t('Bracelet connected') : t('Bracelet not connected')}
          </strong>
          <br />
          <small>{t('Updated at {time}', { time: dates.time(data.bracelet.lastSync) })}</small>
        </div>
      </div>
    </div>
  );
}
