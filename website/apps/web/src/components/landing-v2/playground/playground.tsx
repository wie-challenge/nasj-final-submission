'use client';
import { useT } from '@/i18n/client';
import { msg } from '@/i18n/config';
import { Check, RotateCcw, X } from 'lucide-react';
import Image from 'next/image';
import Link from 'next/link';
import { useId, useReducer, useRef } from 'react';
import styles from '../landing-v2.module.css';
import { gsap, useGSAP } from '../motion/gsap';
import { MOTION, QUERIES } from '../motion/motion-config';
import { DEMO_CRAFTS, DEMO_MILESTONES, DEMO_QUANTITY } from './demo-data';
import {
  allocate,
  canReach,
  coveredPieces,
  declaredTotal,
  DEMO_STEPS,
  type DemoAction,
  type DemoState,
  demoReducer,
  formatTnd,
  getCraft,
  initialDemoState,
  NAME_MAX,
  quote,
  stepComplete,
  WEEKS,
} from './demo-state';

const STEP_LABELS: Record<(typeof DEMO_STEPS)[number], string> = {
  brief: msg('Brief'),
  capacity: msg('Capacity'),
  offers: msg('Offers'),
  quote: msg('Quotation'),
  production: msg('Production'),
  delivered: msg('Delivered'),
};

/**
 * A self-contained simulation of one NASJ order. State lives in this component only:
 * it never calls the API, never writes storage and never touches a real account.
 */
export function LandingPlayground() {
  const t = useT();
  const [state, dispatch] = useReducer(demoReducer, undefined, initialDemoState);
  const panel = useRef<HTMLDivElement>(null);
  const baseId = useId();
  const step = DEMO_STEPS[state.step];

  useGSAP(
    () => {
      const mm = gsap.matchMedia();
      mm.add(QUERIES.motion, () => {
        gsap.from('[data-panel-item]', {
          y: 14,
          duration: MOTION.duration.component,
          ease: MOTION.ease.out,
          stagger: 0.05,
        });
      });
      return () => mm.revert();
    },
    { scope: panel, dependencies: [state.step], revertOnUpdate: true },
  );

  const tabId = (index: number) => `${baseId}-tab-${index}`;
  const panelId = `${baseId}-panel`;

  const onTabKey = (event: React.KeyboardEvent<HTMLButtonElement>, index: number) => {
    const delta = event.key === 'ArrowRight' ? 1 : event.key === 'ArrowLeft' ? -1 : 0;
    if (!delta) return;
    event.preventDefault();
    const rtl = getComputedStyle(event.currentTarget).direction === 'rtl' ? -1 : 1;
    for (
      let next = index + delta * rtl;
      next >= 0 && next < DEMO_STEPS.length;
      next += delta * rtl
    ) {
      if (canReach(state, next)) {
        dispatch({ type: 'goTo', step: next });
        document.getElementById(tabId(next))?.focus();
        return;
      }
    }
  };

  return (
    <section id="playground" className={styles.playground} aria-labelledby="playground-title">
      <div className={styles.frame}>
        <div className={styles.sectionHead} data-reveal>
          <h2 id="playground-title" className={styles.heading}>
            {t('Follow an order, end to end.')}
          </h2>
          <p className={styles.lead}>
            {t(
              'Plan a sample gift order and watch each step respond. It is a simulation that runs only in your browser: nothing is sent to NASJ and no real account, offer or payment is created.',
            )}
          </p>
        </div>

        <div className={styles.playgroundShell} data-reveal>
          <div className={styles.playgroundTabs} role="tablist" aria-label={t('Order steps')}>
            {DEMO_STEPS.map((item, index) => {
              const reachable = canReach(state, index);
              const selected = index === state.step;
              return (
                <button
                  key={item}
                  id={tabId(index)}
                  type="button"
                  role="tab"
                  aria-selected={selected}
                  aria-controls={panelId}
                  tabIndex={selected ? 0 : -1}
                  aria-disabled={!reachable}
                  data-done={index < state.step && stepComplete(state, index) ? '' : undefined}
                  onClick={() => dispatch({ type: 'goTo', step: index })}
                  onKeyDown={(event) => onTabKey(event, index)}
                >
                  <span>{String(index + 1).padStart(2, '0')}</span>
                  {t(STEP_LABELS[item])}
                </button>
              );
            })}
          </div>

          <div
            ref={panel}
            id={panelId}
            role="tabpanel"
            aria-labelledby={tabId(state.step)}
            className={styles.playgroundPanel}
          >
            {step === 'brief' ? <BriefStep state={state} dispatch={dispatch} /> : null}
            {step === 'capacity' ? <CapacityStep state={state} dispatch={dispatch} /> : null}
            {step === 'offers' ? <OffersStep state={state} dispatch={dispatch} /> : null}
            {step === 'quote' ? <QuoteStep state={state} /> : null}
            {step === 'production' ? <ProductionStep state={state} dispatch={dispatch} /> : null}
            {step === 'delivered' ? <DeliveredStep state={state} dispatch={dispatch} /> : null}
          </div>

          <div className={styles.playgroundFooter}>
            <button
              type="button"
              className={styles.ghostButton}
              onClick={() => dispatch({ type: 'reset' })}
            >
              <RotateCcw size={16} aria-hidden="true" /> {t('Reset')}
            </button>
            <span className={styles.sampleTag}>
              {t('Simulation · fictional people and values')}
            </span>
            <div className={styles.playgroundNav}>
              <button
                type="button"
                className={styles.ghostButton}
                disabled={state.step === 0}
                onClick={() => dispatch({ type: 'back' })}
              >
                {t('Back')}
              </button>
              {state.step < DEMO_STEPS.length - 1 ? (
                <button
                  type="button"
                  className={styles.btn}
                  disabled={!canReach(state, state.step + 1)}
                  onClick={() => dispatch({ type: 'next' })}
                >
                  {t('Next: {step}', { step: t(STEP_LABELS[DEMO_STEPS[state.step + 1]]) })}
                </button>
              ) : (
                <Link className={styles.btn} href="/catalog">
                  {t('Browse the catalog')}
                </Link>
              )}
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

interface StepProps {
  state: DemoState;
  dispatch: React.Dispatch<DemoAction>;
}

function BriefStep({ state, dispatch }: StepProps) {
  const t = useT();
  const id = useId();
  const craft = getCraft(state.craftId);
  return (
    <div className={styles.panelGrid}>
      <div className={styles.panelForm}>
        <fieldset className={styles.craftChoice} data-panel-item>
          <legend>{t('Craft')}</legend>
          {DEMO_CRAFTS.map((item) => (
            <label key={item.id} data-checked={item.id === state.craftId ? '' : undefined}>
              <input
                type="radio"
                name={`${id}-craft`}
                value={item.id}
                checked={item.id === state.craftId}
                onChange={() => dispatch({ type: 'setCraft', craftId: item.id })}
              />
              <Image src={item.image} alt="" width={96} height={96} loading="lazy" />
              <span>{t(item.name)}</span>
            </label>
          ))}
        </fieldset>
        <div className={styles.field} data-panel-item>
          <label htmlFor={`${id}-name`}>{t('Project name')}</label>
          <input
            id={`${id}-name`}
            value={state.projectName}
            maxLength={NAME_MAX}
            aria-invalid={!stepComplete(state, 0)}
            aria-describedby={`${id}-name-hint`}
            onChange={(event) => dispatch({ type: 'setName', name: event.target.value })}
          />
          <span id={`${id}-name-hint`} className={styles.uiMeta}>
            {t('Required, up to {count} characters.', { count: NAME_MAX })}
          </span>
        </div>
        <div className={styles.field} data-panel-item>
          <label htmlFor={`${id}-qty`}>
            {t('Quantity')}{' '}
            <output htmlFor={`${id}-qty`}>{t('{count} pieces', { count: state.quantity })}</output>
          </label>
          <input
            id={`${id}-qty`}
            type="range"
            min={DEMO_QUANTITY.min}
            max={DEMO_QUANTITY.max}
            step={DEMO_QUANTITY.step}
            value={state.quantity}
            onChange={(event) =>
              dispatch({ type: 'setQuantity', quantity: Number(event.target.value) })
            }
          />
        </div>
        <div className={styles.field} data-panel-item>
          <label htmlFor={`${id}-weeks`}>
            {t('Delivery in')}{' '}
            <output htmlFor={`${id}-weeks`}>
              {t('{count} weeks', { count: state.deliveryWeeks })}
            </output>
          </label>
          <input
            id={`${id}-weeks`}
            type="range"
            min={WEEKS.min}
            max={WEEKS.max}
            value={state.deliveryWeeks}
            onChange={(event) => dispatch({ type: 'setWeeks', weeks: Number(event.target.value) })}
          />
        </div>
      </div>
      <div className={styles.preview} data-panel-item>
        <div className={styles.previewBody}>
          <p className={styles.uiLabel}>{t('Request for quotation')}</p>
          <dl className={styles.previewFields}>
            <div>
              <dt>{t('Project')}</dt>
              <dd>{state.projectName.trim() || '—'}</dd>
            </div>
            <div>
              <dt>{t('Product')}</dt>
              <dd>{t(craft.product)}</dd>
            </div>
            <div>
              <dt>{t('Quantity')}</dt>
              <dd>{t('{count} pieces', { count: state.quantity })}</dd>
            </div>
            <div>
              <dt>{t('Deadline')}</dt>
              <dd>{t('In {count} weeks', { count: state.deliveryWeeks })}</dd>
            </div>
          </dl>
        </div>
      </div>
    </div>
  );
}

function Coverage({ covered, needed, label }: { covered: number; needed: number; label: string }) {
  const t = useT();
  const share = Math.min(1, covered / needed);
  return (
    <div className={styles.coverage} data-panel-item data-short={covered < needed ? '' : undefined}>
      <span className={styles.uiMeter} aria-hidden="true">
        <span style={{ inlineSize: `${share * 100}%` }} />
      </span>
      <p aria-live="polite">
        {covered >= needed
          ? t('{label}: all {count} pieces are covered.', { label, count: needed })
          : t('{label}: {covered} of {count} pieces covered.', { label, covered, count: needed })}
      </p>
    </div>
  );
}

function CapacityStep({ state, dispatch }: StepProps) {
  const t = useT();
  const rows = allocate(state, false);
  const declared = declaredTotal(state.deliveryWeeks);
  const short = declared < state.quantity;
  // Largest orderable quantity that fits the declared capacity (rounded down, never up).
  const fits = Math.floor(declared / DEMO_QUANTITY.step) * DEMO_QUANTITY.step;
  return (
    <div>
      <p className={styles.panelIntro} data-panel-item>
        {t(
          'NASJ plans against what artisanes declared. Craft: {craft}. Window: {weeks} weeks. Declared: {count} pieces in total.',
          { craft: t(getCraft(state.craftId).name), weeks: state.deliveryWeeks, count: declared },
        )}
      </p>
      <table className={styles.demoTable} data-panel-item>
        <thead>
          <tr>
            <th scope="col">{t('Artisane')}</th>
            <th scope="col">{t('Association')}</th>
            <th scope="col">{t('Declared')}</th>
            <th scope="col">{t('Planned')}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.artisane.id}>
              <th scope="row">{t(row.artisane.name)}</th>
              <td>{t(row.artisane.association)}</td>
              <td>{row.capacity}</td>
              <td>{row.pieces}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <Coverage
        covered={Math.min(declared, state.quantity)}
        needed={state.quantity}
        label={t('Capacity')}
      />
      {short ? (
        <div className={styles.panelActions} data-panel-item>
          <p>{t('Not enough declared capacity. NASJ would never over-commit an artisane.')}</p>
          <button
            type="button"
            className={styles.ghostButton}
            onClick={() => dispatch({ type: 'setWeeks', weeks: state.deliveryWeeks + 2 })}
            disabled={state.deliveryWeeks >= WEEKS.max}
          >
            {t('Allow 2 more weeks')}
          </button>
          <button
            type="button"
            className={styles.ghostButton}
            onClick={() => dispatch({ type: 'setQuantity', quantity: fits })}
            disabled={fits < DEMO_QUANTITY.min}
          >
            {t('Order {count} pieces instead', { count: fits })}
          </button>
        </div>
      ) : null}
    </div>
  );
}

function OffersStep({ state, dispatch }: StepProps) {
  const t = useT();
  const rows = allocate(state, false);
  return (
    <div>
      <p className={styles.panelIntro} data-panel-item>
        {t(
          'Each association brings the offer to its artisanes. Decide for each of them, as she would.',
        )}
      </p>
      <ul className={styles.offerList}>
        {rows.map((row) => {
          const decision = state.decisions[row.artisane.id];
          return (
            <li key={row.artisane.id} data-panel-item data-decision={decision}>
              <span>
                <strong>{t(row.artisane.name)}</strong>
                <span className={styles.uiMeta}>
                  {t(row.artisane.association)} ·{' '}
                  {t('up to {count} pieces', { count: row.capacity })}
                </span>
              </span>
              <span className={styles.offerButtons}>
                <button
                  type="button"
                  aria-pressed={decision === 'accepted'}
                  aria-label={t('Accept for {name}', { name: t(row.artisane.name) })}
                  onClick={() =>
                    dispatch({ type: 'decide', artisaneId: row.artisane.id, decision: 'accepted' })
                  }
                >
                  <Check size={14} aria-hidden="true" /> {t('Accept')}
                </button>
                <button
                  type="button"
                  aria-pressed={decision === 'declined'}
                  aria-label={t('Decline for {name}', { name: t(row.artisane.name) })}
                  onClick={() =>
                    dispatch({ type: 'decide', artisaneId: row.artisane.id, decision: 'declined' })
                  }
                >
                  <X size={14} aria-hidden="true" /> {t('Decline')}
                </button>
              </span>
            </li>
          );
        })}
      </ul>
      <Coverage
        covered={coveredPieces(state, true)}
        needed={state.quantity}
        label={t('Accepted')}
      />
    </div>
  );
}

function QuoteStep({ state }: { state: DemoState }) {
  const t = useT();
  const q = quote(state);
  const craft = getCraft(state.craftId);
  return (
    <div className={styles.panelGrid}>
      <dl className={styles.quoteLines} data-panel-item>
        <div>
          <dt>
            {t('Artisan work')} · {state.quantity} × {t(craft.product)}
          </dt>
          <dd>{formatTnd(q.labour)}</dd>
        </div>
        <div>
          <dt>{t('Materials')}</dt>
          <dd>{formatTnd(q.materials)}</dd>
        </div>
        <div>
          <dt>{t('Coordination')}</dt>
          <dd>{formatTnd(q.coordination)}</dd>
        </div>
        <div className={styles.quoteTotal}>
          <dt>{t('Total')}</dt>
          <dd>{formatTnd(q.total)}</dd>
        </div>
        <div>
          <dt>{t('Per piece')}</dt>
          <dd>{formatTnd(q.perPiece)}</dd>
        </div>
      </dl>
      <p className={styles.panelIntro} data-panel-item>
        {t(
          'Every amount here is illustrative and does not reflect NASJ pricing. In the product, the company reviews the real quotation in dinars before committing.',
        )}
      </p>
    </div>
  );
}

function Milestones({ state }: { state: DemoState }) {
  const t = useT();
  return (
    <ol className={styles.milestones}>
      {DEMO_MILESTONES.map((label, index) => (
        <li
          key={label}
          data-panel-item
          data-state={
            index <= state.milestone ? 'done' : index === state.milestone + 1 ? 'next' : 'todo'
          }
        >
          <span aria-hidden="true">
            {index <= state.milestone ? <Check size={14} /> : index + 1}
          </span>
          {t(label)}{' '}
          <span className={styles.srOnly}>
            {index <= state.milestone ? t(', done') : t(', not yet')}
          </span>
        </li>
      ))}
    </ol>
  );
}

function ProductionStep({ state, dispatch }: StepProps) {
  const t = useT();
  const atShipped = state.milestone >= DEMO_MILESTONES.length - 2;
  return (
    <div className={styles.panelGrid}>
      <Milestones state={state} />
      <div className={styles.panelActions} data-panel-item>
        <p aria-live="polite">
          {state.milestone < 0
            ? t('Production has not started.')
            : t('Latest update: {step}.', { step: t(DEMO_MILESTONES[state.milestone]) })}
        </p>
        <button
          type="button"
          className={styles.btn}
          disabled={atShipped}
          onClick={() => dispatch({ type: 'advanceMilestone' })}
        >
          {t('Record: {step}', {
            step: t(DEMO_MILESTONES[Math.min(state.milestone + 1, DEMO_MILESTONES.length - 2)]),
          })}
        </button>
      </div>
    </div>
  );
}

function DeliveredStep({ state, dispatch }: StepProps) {
  const t = useT();
  const received = state.milestone >= DEMO_MILESTONES.length - 1;
  const makers = allocate(state, true).filter((row) => row.pieces > 0);
  return (
    <div className={styles.panelGrid}>
      <Milestones state={state} />
      <div className={styles.panelActions} data-panel-item>
        {received ? (
          <div className={styles.previewTrace}>
            <p>
              <strong>{t('The story behind “{name}”', { name: state.projectName.trim() })}</strong>
              <span>
                {t('{count} pieces made by hand by {makers} artisanes: {names}.', {
                  count: state.quantity,
                  makers: makers.length,
                  names: makers.map((row) => `${t(row.artisane.name)} (${row.pieces})`).join(', '),
                })}
              </span>
            </p>
          </div>
        ) : (
          <>
            <p>{t('The shipment has arrived. Confirm what you received.')}</p>
            <button
              type="button"
              className={styles.btn}
              onClick={() => dispatch({ type: 'advanceMilestone' })}
            >
              {t('Confirm receipt')}
            </button>
          </>
        )}
      </div>
    </div>
  );
}
