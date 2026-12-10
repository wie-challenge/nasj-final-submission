'use client';
import { useT } from '@/i18n/client';
import { msg } from '@/i18n/config';
import { Minus, Plus, ShoppingCart } from 'lucide-react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useMemo, useRef, useState, useEffect } from 'react';
import type {
  IdentityContext,
  MarketBilling,
  MarketCartView,
  MarketProductView,
} from '@nasj/contracts';
import { apiFetch } from '@/lib/api';
import { Button } from '../ui/button';
import { Label } from '../ui/label';
import { Textarea } from '../ui/textarea';
import { toast } from '../ui/toast';
import {
  ActionForm,
  Input,
  ResourceState,
  Select,
  Workspace,
  text,
  useResource,
} from '../workspace-ui';
import {
  FileField,
  ModalAction,
  ProductImage,
  chosenFile,
  loadGiftIdea,
  money,
  sendCustomRequest,
} from './market-ui';
import styles from './market.module.css';

export const paymentLabels = {
  DHMAD: msg('Dhmad secure payment'),
  BANK_TRANSFER: msg('Bank transfer'),
};

function ProductCard({
  product,
  onAdd,
}: {
  product: MarketProductView;
  onAdd: (id: string, quantity: number) => Promise<void>;
}) {
  const t = useT();
  const [quantity, setQuantity] = useState(product.minQuantity);
  const [state, setState] = useState<'idle' | 'saving' | 'added'>('idle');
  const [error, setError] = useState('');
  return (
    <article className={styles.card}>
      <ProductImage className={styles.cardImage} src={product.imageUrl} alt={product.name} />
      <div className={styles.cardBody}>
        <h2>{product.name}</h2>
        <p className={styles.muted}>{product.craft}</p>
        <p className={styles.muted}>{product.description}</p>
        <p className={styles.price}>{money(product.price, t)}</p>
        <p className={styles.muted}>
          {t('Minimum {count} · Ready in about {days} days', {
            count: product.minQuantity,
            days: product.leadTimeDays,
          })}
        </p>
        <div className={styles.cardFoot}>
          <input
            className={styles.qty}
            type="number"
            min={product.minQuantity}
            value={quantity}
            aria-label={t('Quantity of {name}', { name: product.name })}
            onChange={(event) => setQuantity(Number(event.target.value))}
          />
          <Button
            type="button"
            disabled={state === 'saving'}
            onClick={async () => {
              setState('saving');
              setError('');
              try {
                await onAdd(product.id, quantity);
                setState('added');
                toast(t('{name} is in your cart.', { name: product.name }), {
                  label: t('View cart'),
                  href: '/cart',
                });
                setTimeout(() => setState('idle'), 2000);
              } catch (failure) {
                setState('idle');
                setError(
                  failure instanceof Error ? t(failure.message) : t('Could not add this item.'),
                );
              }
            }}
          >
            {state === 'added'
              ? t('Added ✓')
              : state === 'saving'
                ? t('Adding…')
                : t('Add to cart')}
          </Button>
        </div>
        {error && (
          <p className="field-error" role="alert">
            {error}
          </p>
        )}
      </div>
    </article>
  );
}

// Products have no date, so "newest" cannot be offered; "suggested" keeps the catalog's order.
type Sort = 'suggested' | 'priceUp' | 'priceDown' | 'name';
const sortOptions: { id: Sort; label: string }[] = [
  { id: 'suggested', label: msg('Suggested') },
  { id: 'priceUp', label: msg('Price: low to high') },
  { id: 'priceDown', label: msg('Price: high to low') },
  { id: 'name', label: msg('Name: A to Z') },
];
type Compare = (a: MarketProductView, b: MarketProductView) => number;
const sorters: Record<Sort, Compare> = {
  suggested: () => 0,
  priceUp: (a, b) => Number(a.price) - Number(b.price),
  priceDown: (a, b) => Number(b.price) - Number(a.price),
  name: (a, b) => a.name.localeCompare(b.name),
};

export function Catalog() {
  const t = useT();
  const [q, setQ] = useState('');
  const [craft, setCraft] = useState('');
  const [sort, setSort] = useState<Sort>('suggested');
  const products = useResource<MarketProductView[]>('/api/v1/market/products');
  const cart = useResource<MarketCartView>('/api/v1/market/cart');
  const crafts = useMemo(
    () => [...new Set(products.data?.map((product) => product.craft) ?? [])],
    [products.data],
  );
  const visible = products.data
    ?.filter(
      (product) =>
        (!craft || product.craft === craft) &&
        `${product.name} ${product.description}`.toLowerCase().includes(q.trim().toLowerCase()),
    )
    .sort(sorters[sort]);
  const count = cart.data?.lines.length ?? 0;
  return (
    <Workspace title={t('Catalog')} description={t('Handmade gifts, made by women artisans.')}>
      <div className={styles.toolbar}>
        <input
          type="search"
          value={q}
          placeholder={t('Search products')}
          aria-label={t('Search products')}
          onChange={(event) => setQ(event.target.value)}
        />
        <Button asChild variant="outline">
          <Link href="/custom-request">{t('Request something custom')}</Link>
        </Button>
        <Button asChild>
          <Link href="/cart">
            <ShoppingCart size={18} aria-hidden="true" />
            {t('Cart')}
            {count ? ` (${count})` : ''}
          </Link>
        </Button>
      </div>
      <div className={`${styles.chips} ${styles.tabs}`}>
        <button type="button" aria-pressed={!craft} onClick={() => setCraft('')}>
          {t('All crafts')}
        </button>
        {crafts.map((item) => (
          <button
            key={item}
            type="button"
            aria-pressed={craft === item}
            onClick={() => setCraft(item)}
          >
            {item}
          </button>
        ))}
      </div>
      {visible && visible.length > 0 && (
        <div className={styles.resultBar}>
          <p className={styles.muted} aria-live="polite">
            {visible.length === 1
              ? t('1 product')
              : t('{count} products', { count: visible.length })}
          </p>
          <label className={styles.sort}>
            <span>{t('Sort by')}</span>
            <select value={sort} onChange={(event) => setSort(event.target.value as Sort)}>
              {sortOptions.map((option) => (
                <option key={option.id} value={option.id}>
                  {t(option.label)}
                </option>
              ))}
            </select>
          </label>
        </div>
      )}
      <ResourceState {...products} retry={products.reload} shape="cards" />
      {visible?.length === 0 && (
        <div className={styles.empty}>
          <p>{t('No products match your search.')}</p>
          <Button asChild variant="outline">
            <Link href="/custom-request">{t('Request it as a custom order')}</Link>
          </Button>
        </div>
      )}
      <div className={styles.grid}>
        {visible?.map((product) => (
          <ProductCard
            key={product.id}
            product={product}
            onAdd={async (id, quantity) => {
              await apiFetch(`/api/v1/market/cart/${id}`, { method: 'PUT', body: { quantity } });
              await cart.reload();
            }}
          />
        ))}
      </div>
    </Workspace>
  );
}

function BillingFields({ billing }: { billing: MarketBilling | null }) {
  const t = useT();
  return (
    <>
      <Input name="legalName" label={t('Legal company name')} value={billing?.legalName} required />
      <Input name="taxId" label={t('Tax ID')} value={billing?.taxId} required />
      <Input
        name="billingAddress"
        label={t('Billing address')}
        value={billing?.billingAddress}
        required
      />
      <Input
        name="shippingAddress"
        label={t('Shipping address')}
        value={billing?.shippingAddress}
        required
      />
      <Input
        name="contactName"
        label={t('Person receiving the delivery')}
        value={billing?.contactName}
        required
      />
      <Input
        name="contactPhone"
        label={t('Phone')}
        type="tel"
        value={billing?.contactPhone}
        required
      />
      <Select
        name="paymentMethod"
        label={t('Payment method')}
        value={billing?.paymentMethod}
        options={[
          { value: 'DHMAD', label: t(paymentLabels.DHMAD) },
          { value: 'BANK_TRANSFER', label: t(paymentLabels.BANK_TRANSFER) },
        ]}
      />
    </>
  );
}
function billingInput(data: FormData) {
  return {
    legalName: text(data, 'legalName'),
    taxId: text(data, 'taxId'),
    billingAddress: text(data, 'billingAddress'),
    shippingAddress: text(data, 'shippingAddress'),
    contactName: text(data, 'contactName'),
    contactPhone: text(data, 'contactPhone'),
    paymentMethod: text(data, 'paymentMethod'),
  };
}
export function BillingButton({
  billing,
  onSaved,
}: {
  billing: MarketBilling | null;
  onSaved: () => unknown;
}) {
  const t = useT();
  return (
    <ModalAction
      label={billing ? t('Edit details') : t('Add billing and delivery details')}
      variant={billing ? 'outline' : 'default'}
      title={t('Billing and delivery details')}
      description={t('These details appear on your invoices and tell us where to deliver.')}
      submitLabel={t('Save details')}
      successMessage={t('Details saved.')}
      onSuccess={onSaved}
      action={(data) =>
        apiFetch('/api/v1/market/billing', { method: 'PUT', body: billingInput(data) })
      }
    >
      <BillingFields billing={billing} />
    </ModalAction>
  );
}

export function Cart() {
  const t = useT();
  const checkoutAttempt = useRef<{ payload: string; key: string } | null>(null);
  const router = useRouter();
  const cart = useResource<MarketCartView>('/api/v1/market/cart');
  const [error, setError] = useState('');
  const [saving, setSaving] = useState('');
  async function change(id: string, quantity: number) {
    setError('');
    setSaving(id);
    try {
      await apiFetch(`/api/v1/market/cart/${id}`, { method: 'PUT', body: { quantity } });
      await cart.reload();
      return true;
    } catch (failure) {
      setError(failure instanceof Error ? t(failure.message) : t('Could not update your cart.'));
      return false;
    } finally {
      setSaving('');
    }
  }
  async function remove(product: MarketProductView, quantity: number) {
    if (await change(product.id, 0))
      toast(t('{name} was removed from your cart.', { name: product.name }), {
        label: t('Undo'),
        run: () => change(product.id, quantity),
      });
  }
  const billing = cart.data?.billing ?? null;
  return (
    <Workspace
      title={t('Your cart')}
      description={t('Check your items and details, then send your request.')}
    >
      <ResourceState {...cart} retry={cart.reload} />
      {error && (
        <p className="notice" role="alert">
          {error}
        </p>
      )}
      {cart.data?.lines.length === 0 && (
        <div className={styles.empty}>
          <ShoppingCart size={32} aria-hidden="true" />
          <p>{t('Your cart is empty.')}</p>
          <Button asChild>
            <Link href="/catalog">{t('Browse the catalog')}</Link>
          </Button>
        </div>
      )}
      {cart.data && cart.data.lines.length > 0 && (
        <div className={styles.layout}>
          <div className={styles.stack}>
            {cart.data.lines.map(({ product, quantity, lineTotal }) => (
              <div className={styles.row} key={product.id}>
                <ProductImage src={product.imageUrl} alt="" />
                <div>
                  <h2>{product.name}</h2>
                  <p className={styles.muted}>
                    {t('{price} each · minimum {count}', {
                      price: money(product.price, t),
                      count: product.minQuantity,
                    })}
                  </p>
                </div>
                <div className={styles.rowEnd}>
                  <fieldset
                    className={styles.stepper}
                    disabled={saving === product.id}
                    aria-busy={saving === product.id}
                  >
                    <legend className="sr-only">
                      {t('Quantity of {name}', { name: product.name })}
                    </legend>
                    <button
                      type="button"
                      aria-label={t('One less')}
                      disabled={quantity <= product.minQuantity}
                      onClick={() => change(product.id, quantity - 1)}
                    >
                      <Minus size={16} aria-hidden="true" />
                    </button>
                    <input
                      // A new key after each save shows the saved number again.
                      key={quantity}
                      className={styles.qty}
                      type="number"
                      inputMode="numeric"
                      min={product.minQuantity}
                      defaultValue={quantity}
                      aria-label={t('Quantity of {name}', { name: product.name })}
                      onKeyDown={(event) => {
                        if (event.key === 'Enter') event.currentTarget.blur();
                      }}
                      onBlur={(event) => {
                        const next = Number(event.target.value);
                        if (!Number.isInteger(next) || next < product.minQuantity) {
                          event.target.value = String(quantity);
                          setError(
                            t('The minimum for {name} is {count}.', {
                              name: product.name,
                              count: product.minQuantity,
                            }),
                          );
                        } else if (next !== quantity) void change(product.id, next);
                      }}
                    />
                    <button
                      type="button"
                      aria-label={t('One more')}
                      onClick={() => change(product.id, quantity + 1)}
                    >
                      <Plus size={16} aria-hidden="true" />
                    </button>
                  </fieldset>
                  <strong>{money(lineTotal, t)}</strong>
                  <button
                    type="button"
                    className="text-button"
                    onClick={() => remove(product, quantity)}
                  >
                    {t('Remove')}
                  </button>
                </div>
              </div>
            ))}
          </div>
          <div className={styles.stack}>
            <section className="panel">
              <h2>{t('Billing and delivery')}</h2>
              {billing ? (
                <dl className={styles.facts}>
                  <dt>{t('Company')}</dt>
                  <dd>
                    {billing.legalName} · {t('Tax ID {id}', { id: billing.taxId })}
                  </dd>
                  <dt>{t('Billing address')}</dt>
                  <dd>{billing.billingAddress}</dd>
                  <dt>{t('Shipping address')}</dt>
                  <dd>{billing.shippingAddress}</dd>
                  <dt>{t('Payment method')}</dt>
                  <dd>{t(paymentLabels[billing.paymentMethod])}</dd>
                </dl>
              ) : (
                <p className={styles.muted}>
                  {t('Add these before you can get an invoice or send.')}
                </p>
              )}
              <BillingButton billing={billing} onSaved={cart.reload} />
            </section>
            <section className="panel">
              <h2>{t('Summary')}</h2>
              <dl className={styles.sums}>
                <dt>{t('Subtotal excl. tax')}</dt>
                <dd>{money(cart.data.totals.subtotal, t)}</dd>
                <dt>{t('TVA 19%')}</dt>
                <dd>{money(cart.data.totals.tva, t)}</dd>
                <dt>{t('Stamp duty')}</dt>
                <dd>{money(cart.data.totals.stamp, t)}</dd>
                <dt className={styles.sumTotal}>{t('Total')}</dt>
                <dd className={styles.sumTotal}>{money(cart.data.totals.total, t)}</dd>
              </dl>
              {cart.data.deliveries > 1 && (
                <p className={styles.muted}>
                  {t('Your items will arrive in {count} separate deliveries.', {
                    count: cart.data.deliveries,
                  })}
                </p>
              )}
              <div className={styles.stackTight}>
                {billing ? (
                  <Button asChild variant="outline">
                    <a href="/api/v1/market/cart/invoice.pdf" download>
                      {t('Download pro forma invoice (PDF)')}
                    </a>
                  </Button>
                ) : (
                  <Button variant="outline" disabled>
                    {t('Download pro forma invoice (PDF)')}
                  </Button>
                )}
                <ModalAction
                  label={t('Send request')}
                  disabled={!billing}
                  title={t('Send your request')}
                  description={t('You can still cancel until your request is approved.')}
                  submitLabel={t('Confirm and send')}
                  successMessage={t('Your request was sent.')}
                  action={async (data) => {
                    const neededBy = text(data, 'neededBy');
                    const body = { note: text(data, 'note'), ...(neededBy ? { neededBy } : {}) };
                    const payload = JSON.stringify(body);
                    if (checkoutAttempt.current?.payload !== payload)
                      checkoutAttempt.current = { payload, key: crypto.randomUUID() };
                    const attempt = checkoutAttempt.current;
                    await apiFetch('/api/v1/market/cart/checkout', {
                      method: 'POST',
                      body,
                      idempotencyKey: attempt.key,
                    });
                    if (checkoutAttempt.current === attempt) checkoutAttempt.current = null;
                    router.push('/orders');
                  }}
                >
                  <Input name="neededBy" label={t('Needed by (optional)')} type="date" />
                  <Input name="note" label={t('Note for NASJ (optional)')} />
                </ModalAction>
              </div>
            </section>
          </div>
        </div>
      )}
    </Workspace>
  );
}

// Filled in by Nasouj (/custom-request?title=…&description=…&quantity=…&idea=<id>): text the
// buyer can still change, and a gift idea image that is the buyer's own upload (24 hours).
type Prefill = { title: string; description: string; quantity: string };
function usePrefill() {
  const [fields, setFields] = useState<Prefill | null>(null);
  useEffect(() => {
    const query = new URLSearchParams(window.location.search);
    const quantity = Number(query.get('quantity'));
    const values = {
      title: (query.get('title') ?? '').slice(0, 120),
      description: (query.get('description') ?? '').slice(0, 2000),
      quantity:
        Number.isInteger(quantity) && quantity >= 1 && quantity <= 100000 ? String(quantity) : '',
    };
    if (values.title || values.description || values.quantity) setFields(values);
  }, []);
  return fields;
}

// A gift idea Nasouj drew (/custom-request?idea=<id>): the buyer's own image, kept 24 hours.
function useGiftIdea() {
  const [idea, setIdea] = useState<{ file: File; url: string } | null>(null);
  useEffect(() => {
    const id = new URLSearchParams(window.location.search).get('idea');
    if (!id || !/^[a-z0-9]{20,40}$/.test(id)) return;
    let cancelled = false;
    let url = '';
    loadGiftIdea(id)
      .then((file) => {
        if (!file || cancelled) return;
        url = URL.createObjectURL(file);
        setIdea({ file, url });
      })
      .catch(() => {});
    return () => {
      cancelled = true;
      if (url) URL.revokeObjectURL(url);
    };
  }, []);
  return idea;
}

export function CustomOrder() {
  const t = useT();
  const router = useRouter();
  const idea = useGiftIdea();
  const prefill = usePrefill();
  const context = useResource<IdentityContext>('/api/v1/me/context');
  const cart = useResource<MarketCartView>('/api/v1/market/cart');
  const company = context.data?.organizations.find((org) => org.type === 'BUYER_BUSINESS');
  const billing = cart.data?.billing ?? null;
  return (
    <Workspace
      title={t('Request something custom')}
      description={t(
        'Show us what you have in mind. NASJ will send you a price, and you decide before work starts.',
      )}
    >
      <ResourceState {...cart} retry={cart.reload} />
      {cart.data && !billing && (
        <section className="panel">
          <h2>{t('First, your billing and delivery details')}</h2>
          <p className={styles.muted}>{t('We need these before we can take a request.')}</p>
          <BillingButton billing={billing} onSaved={cart.reload} />
        </section>
      )}
      {billing && (
        <section className="panel">
          <ActionForm
            // Remount once Nasouj's prefill is read, so the fields show it.
            key={prefill ? 'prefilled' : 'empty'}
            label={t('Send custom request')}
            successMessage={t('Your custom request was sent.')}
            action={async (data) => {
              const file = chosenFile(data, 'photo') ?? idea?.file;
              if (!file) throw new Error(t('Add a photo of the product you have in mind.'));
              if (!company) throw new Error(t('An approved company account is required.'));
              const order = await sendCustomRequest(company.id, {
                title: text(data, 'title'),
                description: text(data, 'description'),
                quantity: Number(text(data, 'quantity')),
                neededBy: text(data, 'neededBy') || undefined,
                file,
              });
              router.push(`/orders/${order.id}`);
            }}
          >
            <Input name="title" label={t('What do you need?')} value={prefill?.title} required />
            <div className="field">
              <Label htmlFor="custom-description">{t('Describe it')}</Label>
              <Textarea
                id="custom-description"
                name="description"
                required
                rows={4}
                defaultValue={prefill?.description}
                placeholder={t('Size, colours, materials, your logo, the occasion…')}
              />
            </div>
            {idea && (
              <figure className={styles.giftIdea}>
                {/* biome-ignore lint/performance/noImgElement: a local blob URL, not a remote image */}
                <img
                  className={styles.giftIdeaImage}
                  src={idea.url}
                  alt={t('Gift idea drawn by Nasouj')}
                  width={160}
                  height={160}
                />
                <figcaption className={styles.muted}>
                  {t(
                    'Nasouj’s gift idea: an AI concept image, not a product photo. It will be sent as your photo unless you choose another one below.',
                  )}
                </figcaption>
              </figure>
            )}
            <FileField
              name="photo"
              label={idea ? t('Another photo (optional)') : t('Photo of the product')}
              accept="image/png,image/jpeg,image/webp"
              required={!idea}
            />
            <Input
              name="quantity"
              label={t('Quantity')}
              type="number"
              min="1"
              value={prefill?.quantity}
              required
            />
            <Input name="neededBy" label={t('Needed by (optional)')} type="date" />
          </ActionForm>
        </section>
      )}
    </Workspace>
  );
}
