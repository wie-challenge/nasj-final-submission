'use client';
import { useT } from '@/i18n/client';
import { useId, useState, type ComponentProps, type CSSProperties, type ReactNode } from 'react';
import {
  MARKET_MAX_FILE_BYTES,
  type MarketDelivery,
  type MarketOrderStatus,
  type MarketOrderView,
} from '@nasj/contracts';
import { msg } from '@/i18n/config';
import { apiFetch } from '@/lib/api';
import { Button } from '../ui/button';
import { Modal } from '../ui/modal';
import { ActionForm, Input, text } from '../workspace-ui';
import styles from './market.module.css';

type T = (text: string, vars?: Record<string, string | number>) => string;
const same: T = (text, vars) =>
  vars ? text.replace(/\{(\w+)\}/g, (m, k: string) => String(vars[k] ?? m)) : text;

/** A price in dinars; pass useT()'s t so the currency and "to confirm" follow the language. */
export const money = (value: string | null | undefined, t: T = same) =>
  value ? t('{amount} TND', { amount: value }) : t('Price to confirm');
export const defaultImage = '/marketplace/default.jpg';

export type OrderAudience = 'company' | 'association' | 'nasj';

const companySteps: { status: MarketOrderStatus; label: string }[] = [
  { status: 'SENT', label: msg('Request sent') },
  { status: 'AWAITING_APPROVAL', label: msg('Awaiting approval') },
  { status: 'WORKING', label: msg('Working on it') },
  { status: 'AT_NASJ', label: msg('Delivered to NASJ') },
  { status: 'ON_THE_WAY', label: msg('Coming to you') },
  { status: 'DELIVERED', label: msg('Delivered') },
];
// Everyone follows the same order, each from their own point of view.
export function journeyFor(order: MarketOrderView, audience: OrderAudience, t: T = same) {
  if (audience === 'association') {
    const labels = [
      t('New request'),
      t('Accepted'),
      t('Artisanes working'),
      t('Almost ready'),
      t('Sent to NASJ'),
      t('Received by NASJ'),
      t('Sent to {name}', { name: order.buyerName }),
      t('Delivered'),
    ];
    let current = 0;
    if (order.acceptedAt) current = 1;
    if (order.assignedAt) current = 2;
    if (order.almostReadyAt) current = 3;
    if (order.associationDelivery) current = 4;
    if (order.status === 'AT_NASJ') current = 5;
    if (order.status === 'ON_THE_WAY') current = 6;
    if (order.status === 'DELIVERED') current = 8;
    return { labels, current };
  }
  if (audience === 'nasj') {
    const labels = [
      t('Request received'),
      t('Sent to association'),
      t('In production'),
      t('Received at NASJ'),
      t('Quality checked'),
      t('Packed and shipped'),
      t('Delivered'),
    ];
    let current = 0;
    if (order.status === 'AWAITING_APPROVAL') current = 1;
    if (order.status === 'WORKING') current = 2;
    if (order.status === 'AT_NASJ') current = order.qualityStatus === 'PASSED' ? 4 : 3;
    if (order.status === 'ON_THE_WAY') current = 5;
    if (order.status === 'DELIVERED') current = 7;
    return { labels, current };
  }
  const index = companySteps.findIndex((step) => step.status === order.status);
  return {
    labels: companySteps.map((step) => t(step.label)),
    current: order.status === 'DELIVERED' ? companySteps.length : index,
  };
}
export function statusLabel(order: MarketOrderView, audience: OrderAudience, t: T = same) {
  if (order.status === 'CANCELLED') return t('Cancelled');
  const { labels, current } = journeyFor(order, audience, t);
  return current >= labels.length ? labels[labels.length - 1] : labels[current];
}
export function StatusBadge({
  order,
  audience,
}: {
  order: MarketOrderView;
  audience: OrderAudience;
}) {
  const t = useT();
  const tone =
    order.status === 'CANCELLED'
      ? styles.badgeRed
      : order.status === 'DELIVERED'
        ? styles.badgeGreen
        : '';
  return <span className={`${styles.badge} ${tone}`}>{statusLabel(order, audience, t)}</span>;
}
export function nextStepFor(order: MarketOrderView, audience: OrderAudience, t: T = same) {
  if (order.status === 'CANCELLED') return null;
  if (audience === 'company') {
    if (order.status === 'SENT' || order.status === 'AWAITING_APPROVAL')
      return order.priceStatus === 'COMPANY_REVIEW'
        ? t('Your price is ready. Please accept it to start.')
        : t('NASJ is arranging your request.');
    if (order.status === 'WORKING')
      return order.estimatedFinish
        ? t('Being made by hand. Estimated ready on {date}.', { date: order.estimatedFinish })
        : t('Your order is being made by hand.');
    if (order.status === 'AT_NASJ') return t('NASJ is checking the quality.');
    if (order.status === 'ON_THE_WAY') return t('On the way to you.');
    return null;
  }
  if (audience === 'association') {
    if (order.status === 'AWAITING_APPROVAL' && !order.acceptedAt)
      return t('NASJ sent you this request.');
    if (order.status === 'AWAITING_APPROVAL' && order.priceStatus === 'WAITING_FOR_ASSOCIATION')
      return t('NASJ is waiting for your price.');
    if (order.status === 'WORKING' && !order.assignedAt)
      return t('Choose the artisanes who will make this.');
    if (order.status === 'AT_NASJ') return t('NASJ is checking the quality.');
    if (order.status === 'ON_THE_WAY') return t('On the way to {name}.', { name: order.buyerName });
  }
  if (order.status === 'SENT') return t('Waiting for a coordinator to choose an association.');
  if (order.status === 'AWAITING_APPROVAL') {
    if (!order.acceptedAt) return t('Waiting for the association to answer.');
    if (order.priceStatus === 'WAITING_FOR_ASSOCIATION')
      return t('Waiting for the association to propose a price.');
    if (order.priceStatus === 'FINANCE_REVIEW') return t('NASJ finance is checking the price.');
    if (order.priceStatus === 'COMPANY_REVIEW') return t('Waiting for the company to accept.');
  }
  if (order.status === 'WORKING') {
    if (!order.assignedAt) return t('Waiting for the association to assign artisanes.');
    if (order.associationDelivery) return t('On the way to NASJ.');
    return order.estimatedFinish
      ? t('Being made. Estimated finish on {date}.', { date: order.estimatedFinish })
      : t('Being made.');
  }
  if (order.status === 'AT_NASJ')
    return order.qualityStatus === 'PASSED'
      ? t('Ready to pack and ship.')
      : t('Needs a quality check.');
  if (order.status === 'ON_THE_WAY') return t('On the way to the company.');
  return null;
}
export function JourneyTracker({ labels, current }: { labels: string[]; current: number }) {
  const t = useT();
  return (
    <ol
      className={styles.tracker}
      style={{ '--steps': labels.length } as CSSProperties}
      aria-label={t('Order journey')}
    >
      {labels.map((label, index) => {
        const state = index < current ? 'done' : index === current ? 'current' : 'upcoming';
        return (
          <li
            key={label}
            data-state={state}
            aria-current={state === 'current' ? 'step' : undefined}
          >
            <span className={styles.dot} aria-hidden="true">
              {state === 'done' ? '✓' : index + 1}
            </span>
            <span>{label}</span>
          </li>
        );
      })}
    </ol>
  );
}
export function ProductImage({
  src,
  alt,
  className,
}: {
  src: string;
  alt: string;
  className?: string;
}) {
  return (
    // biome-ignore lint/performance/noImgElement: images come from the API or from a public link
    <img
      className={className}
      src={src}
      alt={alt}
      loading="lazy"
      onError={(event) => {
        if (!event.currentTarget.src.endsWith(defaultImage)) event.currentTarget.src = defaultImage;
      }}
    />
  );
}
export function ModalAction({
  label,
  title,
  description,
  submitLabel,
  variant,
  disabled = false,
  action,
  onSuccess,
  children,
  successMessage,
}: {
  label: ReactNode;
  title: string;
  description?: string;
  submitLabel: string;
  variant?: ComponentProps<typeof Button>['variant'];
  disabled?: boolean;
  action: (data: FormData) => Promise<unknown>;
  onSuccess?: () => unknown;
  children?: ReactNode;
  successMessage?: string;
}) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button type="button" variant={variant} disabled={disabled} onClick={() => setOpen(true)}>
        {label}
      </Button>
      <Modal open={open} onOpenChange={setOpen} title={title} description={description}>
        <ActionForm
          label={submitLabel}
          successMessage={successMessage}
          action={action}
          onSuccess={async () => {
            setOpen(false);
            await onSuccess?.();
          }}
        >
          {children}
        </ActionForm>
      </Modal>
    </>
  );
}
export function DeliveryFields({ withTracking = false }: { withTracking?: boolean }) {
  const t = useT();
  return (
    <>
      <Input name="carrier" label={t('Delivery company')} required />
      <Input name="driverName" label={t('Delivery person')} required />
      <Input name="driverPhone" label={t('Phone')} type="tel" required />
      <Input name="expectedOn" label={t('Expected on')} type="date" required />
      {withTracking && <Input name="tracking" label={t('Tracking number (optional)')} />}
    </>
  );
}
export function deliveryInput(data: FormData): MarketDelivery {
  const tracking = text(data, 'tracking');
  return {
    carrier: text(data, 'carrier'),
    driverName: text(data, 'driverName'),
    driverPhone: text(data, 'driverPhone'),
    expectedOn: text(data, 'expectedOn'),
    ...(tracking ? { tracking } : {}),
  };
}
export function DeliveryCard({ title, delivery }: { title: string; delivery: MarketDelivery }) {
  const t = useT();
  return (
    <section className="panel">
      <h2>{title}</h2>
      <dl className={styles.facts}>
        <dt>{t('Delivery company')}</dt>
        <dd>{delivery.carrier}</dd>
        <dt>{t('Delivery person')}</dt>
        <dd>{delivery.driverName}</dd>
        <dt>{t('Phone')}</dt>
        <dd>
          <a href={`tel:${delivery.driverPhone}`}>{delivery.driverPhone}</a>
        </dd>
        <dt>{t('Expected on')}</dt>
        <dd>{delivery.expectedOn}</dd>
        {delivery.tracking && (
          <>
            <dt>{t('Tracking number')}</dt>
            <dd>{delivery.tracking}</dd>
          </>
        )}
      </dl>
    </section>
  );
}
export function FileField({
  name,
  label,
  accept,
  required = false,
  hint,
}: {
  name: string;
  label: string;
  accept: string;
  required?: boolean;
  hint?: string;
}) {
  const id = useId();
  return (
    <div className={styles.fileField}>
      <label htmlFor={id}>{label}</label>
      <input id={id} name={name} type="file" accept={accept} required={required} />
      {hint && <p className={styles.muted}>{hint}</p>}
    </div>
  );
}
function readBase64(blob: Blob) {
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error(msg('This file could not be read.')));
    reader.onload = () => resolve(String(reader.result).split(',')[1] ?? '');
    reader.readAsDataURL(blob);
  });
}
// Phone photos are far larger than a product card needs, so shrink them before upload.
async function shrinkImage(file: File) {
  const bitmap = await createImageBitmap(file);
  const scale = Math.min(1, 1600 / Math.max(bitmap.width, bitmap.height));
  const canvas = document.createElement('canvas');
  canvas.width = Math.round(bitmap.width * scale);
  canvas.height = Math.round(bitmap.height * scale);
  canvas.getContext('2d')?.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  bitmap.close();
  const blob = await new Promise<Blob | null>((resolve) =>
    canvas.toBlob(resolve, 'image/jpeg', 0.85),
  );
  if (!blob) throw new Error(msg('This image could not be prepared.'));
  return blob;
}
function safeName(name: string) {
  return name.replace(/[^a-zA-Z0-9_. -]/g, '_').slice(-100) || 'file';
}
export async function pdfPayload(file: File) {
  if (file.size > MARKET_MAX_FILE_BYTES) throw new Error(msg('Choose a PDF no larger than 4 MB.'));
  if ((await file.slice(0, 5).text()) !== '%PDF-') throw new Error(msg('Choose a valid PDF file.'));
  return { filename: safeName(file.name), mime: 'application/pdf', base64: await readBase64(file) };
}
export async function proofPayload(file: File) {
  return file.type === 'application/pdf' ? pdfPayload(file) : imagePayload(file);
}
export async function imagePayload(file: File) {
  if (!file.type.startsWith('image/')) throw new Error(msg('Choose an image file.'));
  const image = await shrinkImage(file);
  if (image.size > MARKET_MAX_FILE_BYTES) throw new Error(msg('Choose an image under 4 MB.'));
  return {
    filename: `${safeName(file.name).replace(/\.[^.]+$/, '')}.jpg`,
    mime: 'image/jpeg',
    base64: await readBase64(image),
  };
}
// A gift idea image Nasouj drew: the buyer's own upload, kept 24 hours. Null if gone.
export async function loadGiftIdea(id: string): Promise<File | null> {
  if (!/^[a-z0-9]{20,40}$/.test(id)) return null;
  const response = await fetch(`/api/v1/assistant/uploads/${id}`, {
    credentials: 'same-origin',
    cache: 'no-store',
  });
  if (!response.ok || response.headers.get('content-type') !== 'image/jpeg') return null;
  return new File([await response.blob()], 'nasouj-gift-idea.jpg', { type: 'image/jpeg' });
}
// Sends a custom request: the photo first, then the request. Used by the form and by Nasouj's
// confirm card, both with the buyer's own session.
export async function sendCustomRequest(
  organizationId: string,
  input: { title: string; description: string; quantity: number; neededBy?: string; file: File },
) {
  const photo = await apiFetch<{ id: string }>('/api/v1/market/files', {
    method: 'POST',
    body: { purpose: 'ORDER_PHOTO', organizationId, ...(await imagePayload(input.file)) },
  });
  return apiFetch<{ id: string }>('/api/v1/market/orders/custom', {
    method: 'POST',
    body: {
      title: input.title,
      description: input.description,
      quantity: input.quantity,
      photoFileId: photo.id,
      ...(input.neededBy ? { neededBy: input.neededBy } : {}),
    },
  });
}
export function chosenFile(data: FormData, name: string) {
  const value = data.get(name);
  return value instanceof File && value.size > 0 ? value : null;
}
