'use client';
import { ChevronLeft, ChevronRight } from 'lucide-react';
import { type ReactNode, useMemo, useState } from 'react';
import { useI18n } from '@/i18n/client';
import { intlLocale } from '@/i18n/config';
import styles from './women.module.css';

// Shared by the artisane's pages (My work, her wellness): a real month calendar and short,
// local dates. Dates are plain YYYY-MM-DD days, compared in local time.

export function isoDay(date: Date) {
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}
function fromIso(day: string) {
  const [y, m, d] = day.slice(0, 10).split('-').map(Number);
  return new Date(y, m - 1, d);
}
/** Whole days from today to `day`: 0 today, negative when late. */
export function daysUntil(day: string) {
  const today = fromIso(isoDay(new Date()));
  return Math.round((fromIso(day).getTime() - today.getTime()) / 86_400_000);
}

export function useDates() {
  const { locale } = useI18n();
  return useMemo(() => {
    const tag = intlLocale[locale];
    const short = new Intl.DateTimeFormat(tag, {
      weekday: 'short',
      day: 'numeric',
      month: 'short',
    });
    const month = new Intl.DateTimeFormat(tag, { month: 'long', year: 'numeric' });
    const weekday = new Intl.DateTimeFormat(tag, { weekday: 'narrow' });
    const time = new Intl.DateTimeFormat(tag, { hour: '2-digit', minute: '2-digit' });
    return {
      day: (iso: string) => short.format(fromIso(iso)),
      month: (date: Date) => month.format(date),
      // Monday first, as in Tunisia; 2024-01-01 was a Monday.
      weekdays: Array.from({ length: 7 }, (_, i) => weekday.format(new Date(2024, 0, 1 + i))),
      time: (iso: string) => time.format(new Date(iso)),
    };
  }, [locale]);
}

export type DayTone = 'due' | 'soon' | 'late' | 'done' | 'fine' | 'notok' | 'danger';
export type DayMark = { day: string; tone: DayTone };

/**
 * One month as a grid, Monday first. Marked days are coloured; a tap picks a day (the parent
 * shows what is on it). Days without a mark are plain and cannot be picked.
 */
export function MonthCalendar({
  marks,
  selected,
  onPick,
  label,
}: {
  marks: DayMark[];
  selected?: string | null;
  onPick?: (day: string | null) => void;
  label: string;
}) {
  const { dir, t } = useI18n();
  const dates = useDates();
  const [shown, setShown] = useState(() => {
    const today = new Date();
    return new Date(today.getFullYear(), today.getMonth(), 1);
  });
  const byDay = new Map<string, DayTone>();
  // The most urgent tone wins when two things fall on the same day.
  const rank: DayTone[] = ['danger', 'late', 'notok', 'soon', 'due', 'done', 'fine'];
  for (const mark of marks) {
    const before = byDay.get(mark.day);
    if (!before || rank.indexOf(mark.tone) < rank.indexOf(before)) byDay.set(mark.day, mark.tone);
  }
  const lead = (shown.getDay() + 6) % 7;
  const length = new Date(shown.getFullYear(), shown.getMonth() + 1, 0).getDate();
  const today = isoDay(new Date());
  const cells: (string | null)[] = [
    ...Array.from({ length: lead }, () => null),
    ...Array.from({ length }, (_, i) =>
      isoDay(new Date(shown.getFullYear(), shown.getMonth(), i + 1)),
    ),
  ];
  const move = (by: number) => {
    setShown(new Date(shown.getFullYear(), shown.getMonth() + by, 1));
    onPick?.(null);
  };
  const [Back, Next] = dir === 'rtl' ? [ChevronRight, ChevronLeft] : [ChevronLeft, ChevronRight];
  return (
    <section className={styles.calendar} aria-label={label}>
      <header>
        <button type="button" onClick={() => move(-1)} aria-label={t('Previous month')}>
          <Back size={20} aria-hidden />
        </button>
        <strong>{dates.month(shown)}</strong>
        <button type="button" onClick={() => move(1)} aria-label={t('Next month')}>
          <Next size={20} aria-hidden />
        </button>
      </header>
      <div className={styles.calendarGrid}>
        {dates.weekdays.map((name, i) => (
          // biome-ignore lint/suspicious/noArrayIndexKey: narrow weekday names repeat (T, S)
          <span key={`w${i}`} className={styles.weekday} aria-hidden>
            {name}
          </span>
        ))}
        {cells.map((day, i) => {
          if (!day)
            // biome-ignore lint/suspicious/noArrayIndexKey: empty cells before the 1st
            return <span key={`e${i}`} />;
          const tone = byDay.get(day);
          return (
            <button
              key={day}
              type="button"
              disabled={!tone || !onPick}
              aria-pressed={selected === day}
              aria-label={dates.day(day)}
              data-tone={tone}
              data-today={day === today || undefined}
              onClick={() => onPick?.(selected === day ? null : day)}
            >
              {Number(day.slice(8))}
            </button>
          );
        })}
      </div>
    </section>
  );
}

/** A big round icon with a short word under it, for the artisane's simple pages. */
export function IconTile({
  icon,
  label,
  value,
  tone,
}: {
  icon: ReactNode;
  label: string;
  value: ReactNode;
  tone?: 'fine' | 'notok' | 'danger';
}) {
  return (
    <div className={styles.tile} data-tone={tone}>
      <span className={styles.tileIcon}>{icon}</span>
      <strong>{value}</strong>
      <span>{label}</span>
    </div>
  );
}
