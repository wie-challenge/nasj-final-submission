'use client';
import { useT } from '@/i18n/client';
import { msg } from '@/i18n/config';
import { useId, useState } from 'react';
import styles from './landing-v2.module.css';

const SCATTERED = [
  { text: msg('“Can you do 120 by March?”'), x: 8, y: 10, r: -4 },
  { text: msg('Price per piece?'), x: 52, y: 6, r: 3 },
  { text: msg('Voice note · 0:48'), x: 30, y: 30, r: -2 },
  { text: msg('Who has the gold thread?'), x: 60, y: 36, r: 5 },
  { text: msg('quantities_v3_final.xlsx'), x: 6, y: 52, r: 2 },
  { text: msg('“She can only do 20 this month”'), x: 40, y: 60, r: -5 },
  { text: msg('Delivery address?'), x: 66, y: 74, r: 2 },
  { text: msg('Photo of sample (blurry)'), x: 12, y: 78, r: -3 },
];

const ORGANISED = [
  [msg('Request'), msg('120 embroidered pouches · Tunis · 6 weeks')],
  [msg('Capacity'), msg('135 pieces declared across 3 groups')],
  [msg('Offers'), msg('4 accepted · 1 declined')],
  [msg('Quotation'), msg('Reviewed in dinars before commitment')],
  [msg('Production'), msg('90 made · 72 quality checked')],
  [msg('Delivery'), msg('Receipt confirmed · QR story ready')],
] as const;

/**
 * Before and after, in one frame. The range input is the whole control, so it works with
 * keyboard, touch and screen readers with no custom gesture code.
 */
export function LandingTransformation() {
  const t = useT();
  const [split, setSplit] = useState(50);
  const id = useId();
  return (
    <section className={styles.transform} aria-labelledby="transform-title">
      <div className={styles.frame}>
        <div className={styles.sectionHead} data-reveal>
          <h2 id="transform-title" className={styles.heading}>
            {t('From scattered threads to one order.')}
          </h2>
          <p className={styles.lead}>
            {t(
              'Custom orders for handmade gifts often live in chats, calls and spreadsheets. NASJ keeps the request, the people and the progress in one place.',
            )}
          </p>
        </div>

        <div
          className={styles.compare}
          style={{ '--split': `${split}%` } as React.CSSProperties}
          data-reveal
        >
          <div className={styles.compareBefore}>
            <p className={styles.compareTag}>{t('Without a shared workspace')}</p>
            <ul aria-label={t('Without a shared workspace')}>
              {SCATTERED.map((chip) => (
                <li
                  key={chip.text}
                  style={
                    {
                      insetInlineStart: `${chip.x}%`,
                      insetBlockStart: `${chip.y}%`,
                      '--tilt': `${chip.r}deg`,
                    } as React.CSSProperties
                  }
                >
                  {t(chip.text)}
                </li>
              ))}
            </ul>
          </div>
          <div className={styles.compareAfter}>
            <p className={styles.compareTag}>{t('With NASJ')}</p>
            <dl>
              {ORGANISED.map(([term, detail]) => (
                <div key={term}>
                  <dt>{t(term)}</dt>
                  <dd>{t(detail)}</dd>
                </div>
              ))}
            </dl>
          </div>
          <span className={styles.compareHandle} aria-hidden="true" />
          <label htmlFor={id} className={styles.srOnly}>
            {t('Compare without and with NASJ')}
          </label>
          <input
            id={id}
            className={styles.compareRange}
            type="range"
            min={0}
            max={100}
            value={split}
            aria-valuetext={t('{count}% showing NASJ', { count: split })}
            onChange={(event) => setSplit(Number(event.target.value))}
          />
        </div>
        <p className={styles.sampleTagDark}>{t('Sample data')}</p>
      </div>
    </section>
  );
}
