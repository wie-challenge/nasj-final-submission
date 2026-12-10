'use client';
import { useRef, useState } from 'react';
import Link from 'next/link';
import {
  assistantPageSteps,
  type AssistantAction,
  type AssistantOrderStep,
  type IdentityContext,
} from '@nasj/contracts';
import { apiFetch } from '@/lib/api';
import { loadGiftIdea, sendCustomRequest } from '../market/market-ui';
import { sendHelp } from '../women/help';
import type { NasoujLocale } from './nasouj-demo-replies';

// Agent mode: Nasouj only proposes. Nothing changes until the user presses Confirm, which calls
// the same endpoint as the website's own buttons, with the user's session and CSRF token, so
// every permission and state check still applies. Steps that need names, files or delivery
// details only open the right page.

type Of<K extends AssistantAction['kind']> = Extract<AssistantAction, { kind: K }>;
type Step = Of<'order_step'>;
type Page = Of<'open_page'>['page'];
type StepCopy = { title: (code: string) => string; done: string };
type WorkStep = Of<'my_work_step'>['step'];
type HelpTopic = Of<'help_request'>['topic'];

type Copy = {
  note: string;
  confirm: string;
  dismiss: string;
  dismissed: string;
  working: string;
  failed: string;
  retryOrders: string;
  orderLink: string;
  cartTitle: string;
  cartRemoveTitle: string;
  cartBody: (a: Of<'set_cart_quantity'>) => string;
  cartRemoveBody: (product: string) => string;
  cartDone: string;
  cartLink: string;
  cancelTitle: (code: string) => string;
  cancelConfirm: string;
  cancelDone: (code: string) => string;
  reason: string;
  noteLabel: string;
  customTitle: string;
  customBody: (title: string, quantity: number) => string;
  customLink: string;
  customWithIdea: (title: string, quantity: number) => string;
  customSend: string;
  customDone: string;
  customEdit: string;
  noCompany: string;
  ideaGone: string;
  checkoutTitle: string;
  checkoutMore: (count: number) => string;
  checkoutTotal: (total: string) => string;
  neededBy: string;
  checkoutSend: string;
  checkoutDone: string;
  ordersLink: string;
  steps: Record<AssistantOrderStep, StepCopy>;
  price: (total: string, pay: string) => string;
  stars: (n: number) => string;
  pageStep: string;
  openOrder: string;
  pages: Record<Page, { title: string; body: string; link: string }>;
  // A woman artisan's own steps and her help request.
  work: Record<WorkStep, { title: string; confirm: string; done: string }>;
  workBy: string;
  workReasons: Record<'BUSY' | 'SICK' | 'OTHER', string>;
  workLink: string;
  helpTitle: string;
  helpTopics: Record<HelpTopic, string>;
  helpSend: string;
  helpDone: string;
  helpLink: string;
};

const copy: Record<NasoujLocale, Copy> = {
  en: {
    note: 'Nothing changes until you confirm.',
    confirm: 'Confirm',
    dismiss: 'Not now',
    dismissed: 'Not done.',
    working: 'Working…',
    failed: 'This did not work:',
    retryOrders: 'Check your orders before trying again.',
    orderLink: 'Open the order',
    cartTitle: 'Put in your cart',
    cartRemoveTitle: 'Remove from your cart',
    cartBody: (a) =>
      `${a.quantity} × ${a.product}, ${a.pricePerPieceTnd} TND per piece before tax` +
      (a.inCart ? ` (now ${a.inCart} in your cart)` : ''),
    cartRemoveBody: (product) => product,
    cartDone: 'Done. Your cart is updated.',
    cartLink: 'Open your cart',
    cancelTitle: (code) => `Cancel order ${code}`,
    cancelConfirm: 'Cancel this order',
    cancelDone: (code) => `Order ${code} is cancelled.`,
    reason: 'Reason',
    noteLabel: 'Note',
    customTitle: 'Start a custom request',
    customBody: (title, quantity) => `${title}, ${quantity} pieces. You add the photo and send it.`,
    customLink: 'Open the form',
    customWithIdea: (title, quantity) =>
      `${title}, ${quantity} pieces, with the gift idea picture as its photo. NASJ sends you a price before any work starts.`,
    customSend: 'Send the request',
    customDone: 'Your custom request was sent. NASJ will send you a price.',
    customEdit: 'Change it in the form',
    noCompany: 'An approved company account is required.',
    ideaGone:
      'The picture is no longer available (it is kept 24 hours). Open the form to add a photo.',
    checkoutTitle: 'Send your cart as an order',
    checkoutMore: (count) => `and ${count} more`,
    checkoutTotal: (total) => `Total ${total} TND with tax`,
    neededBy: 'Needed by',
    checkoutSend: 'Send the order',
    checkoutDone: 'Your order is sent. NASJ will confirm it.',
    ordersLink: 'Open your orders',
    steps: {
      accept_price: {
        title: (c) => `Accept the price for ${c}`,
        done: 'Price accepted.',
      },
      refuse_price: {
        title: (c) => `Refuse the price for ${c}`,
        done: 'Price refused. A new price will be proposed.',
      },
      confirm_delivery: {
        title: (c) => `Confirm delivery of ${c}`,
        done: 'Delivery confirmed.',
      },
      rate: {
        title: (c) => `Rate order ${c}`,
        done: 'Thank you, your rating is saved.',
      },
      accept_request: {
        title: (c) => `Accept request ${c}`,
        done: 'Request accepted.',
      },
      decline_request: {
        title: (c) => `Decline request ${c}`,
        done: 'Request declined. NASJ will find another association.',
      },
      propose_price: {
        title: (c) => `Send a price for ${c}`,
        done: 'Price sent. NASJ finance checks it first.',
      },
      almost_ready: {
        title: (c) => `Mark ${c} as almost ready`,
        done: 'Marked almost ready.',
      },
      assign_artisanes: {
        title: (c) => `Choose the artisanes for ${c}`,
        done: '',
      },
      send_to_nasj: { title: (c) => `Hand ${c} to NASJ`, done: '' },
      record_artisane_pay: {
        title: (c) => `Record the artisanes' pay for ${c}`,
        done: '',
      },
    },
    price: (total, pay) => `Total ${total} TND, artisanes' pay ${pay} TND`,
    stars: (n) => `${n} out of 5`,
    pageStep: 'Finish this step on the order page.',
    openOrder: 'Open the order page',
    pages: {
      add_product: {
        title: 'Add a product',
        body: 'Add its photo, price and details on your products page.',
        link: 'Open your products',
      },
      add_artisane: {
        title: 'Add an artisane',
        body: 'Add her details, with her consent, on your artisanes page.',
        link: 'Open your artisanes',
      },
      billing_details: {
        title: 'Add your billing details',
        body: 'They are needed before you send your cart.',
        link: 'Open your cart',
      },
    },
    work: {
      accept: {
        title: 'Accept this work',
        confirm: 'Accept',
        done: 'Accepted. Your association knows.',
      },
      decline: {
        title: 'Say you can’t do it',
        confirm: 'I can’t',
        done: 'Your association has been told.',
      },
      finish: {
        title: 'I finished my part',
        confirm: 'I finished',
        done: 'Well done! Your association knows.',
      },
    },
    workBy: 'Finish by',
    workReasons: { BUSY: 'No time', SICK: 'I am sick', OTHER: 'Other reason' },
    workLink: 'See my work',
    helpTitle: 'Ask NASJ for help',
    helpTopics: { PAY: 'My money', ORDER: 'An order', OTHER: 'Something else' },
    helpSend: 'Send to NASJ',
    helpDone: 'Sent. NASJ will answer you soon.',
    helpLink: 'See my requests',
  },
  fr: {
    note: 'Rien ne change tant que vous ne confirmez pas.',
    confirm: 'Confirmer',
    dismiss: 'Pas maintenant',
    dismissed: 'Non effectué.',
    working: 'En cours…',
    failed: 'Cela n’a pas fonctionné :',
    retryOrders: 'Vérifiez vos commandes avant de réessayer.',
    orderLink: 'Ouvrir la commande',
    cartTitle: 'Mettre dans votre panier',
    cartRemoveTitle: 'Retirer de votre panier',
    cartBody: (a) =>
      `${a.quantity} × ${a.product}, ${a.pricePerPieceTnd} TND HT la pièce` +
      (a.inCart ? ` (actuellement ${a.inCart} dans votre panier)` : ''),
    cartRemoveBody: (product) => product,
    cartDone: 'C’est fait. Votre panier est à jour.',
    cartLink: 'Ouvrir le panier',
    cancelTitle: (code) => `Annuler la commande ${code}`,
    cancelConfirm: 'Annuler cette commande',
    cancelDone: (code) => `La commande ${code} est annulée.`,
    reason: 'Motif',
    noteLabel: 'Note',
    customTitle: 'Commencer une demande sur mesure',
    customBody: (title, quantity) =>
      `${title}, ${quantity} pièces. Vous ajoutez la photo et vous l’envoyez.`,
    customLink: 'Ouvrir le formulaire',
    customWithIdea: (title, quantity) =>
      `${title}, ${quantity} pièces, avec l’image de l’idée cadeau comme photo. NASJ vous envoie un prix avant le début du travail.`,
    customSend: 'Envoyer la demande',
    customDone: 'Votre demande sur mesure est envoyée. NASJ vous enverra un prix.',
    customEdit: 'Modifier dans le formulaire',
    noCompany: 'Un compte entreprise approuvé est nécessaire.',
    ideaGone:
      'L’image n’est plus disponible (gardée 24 heures). Ouvrez le formulaire pour ajouter une photo.',
    checkoutTitle: 'Envoyer votre panier comme commande',
    checkoutMore: (count) => `et ${count} de plus`,
    checkoutTotal: (total) => `Total ${total} TND TTC`,
    neededBy: 'Pour le',
    checkoutSend: 'Envoyer la commande',
    checkoutDone: 'Votre commande est envoyée. NASJ va la confirmer.',
    ordersLink: 'Ouvrir vos commandes',
    steps: {
      accept_price: {
        title: (c) => `Accepter le prix de ${c}`,
        done: 'Prix accepté.',
      },
      refuse_price: {
        title: (c) => `Refuser le prix de ${c}`,
        done: 'Prix refusé. Un nouveau prix sera proposé.',
      },
      confirm_delivery: {
        title: (c) => `Confirmer la livraison de ${c}`,
        done: 'Livraison confirmée.',
      },
      rate: {
        title: (c) => `Noter la commande ${c}`,
        done: 'Merci, votre note est enregistrée.',
      },
      accept_request: {
        title: (c) => `Accepter la demande ${c}`,
        done: 'Demande acceptée.',
      },
      decline_request: {
        title: (c) => `Refuser la demande ${c}`,
        done: 'Demande refusée. NASJ va trouver une autre association.',
      },
      propose_price: {
        title: (c) => `Envoyer un prix pour ${c}`,
        done: 'Prix envoyé. La finance NASJ le vérifie d’abord.',
      },
      almost_ready: {
        title: (c) => `Marquer ${c} presque prête`,
        done: 'Marquée presque prête.',
      },
      assign_artisanes: {
        title: (c) => `Choisir les artisanes pour ${c}`,
        done: '',
      },
      send_to_nasj: { title: (c) => `Remettre ${c} à NASJ`, done: '' },
      record_artisane_pay: {
        title: (c) => `Enregistrer la paie des artisanes de ${c}`,
        done: '',
      },
    },
    price: (total, pay) => `Total ${total} TND, paie des artisanes ${pay} TND`,
    stars: (n) => `${n} sur 5`,
    pageStep: 'Terminez cette étape sur la page de la commande.',
    openOrder: 'Ouvrir la page de la commande',
    pages: {
      add_product: {
        title: 'Ajouter un produit',
        body: 'Ajoutez sa photo, son prix et ses détails sur la page de vos produits.',
        link: 'Ouvrir vos produits',
      },
      add_artisane: {
        title: 'Ajouter une artisane',
        body: 'Ajoutez ses informations, avec son accord, sur la page de vos artisanes.',
        link: 'Ouvrir vos artisanes',
      },
      billing_details: {
        title: 'Ajouter vos informations de facturation',
        body: 'Elles sont nécessaires avant d’envoyer votre panier.',
        link: 'Ouvrir le panier',
      },
    },
    work: {
      accept: {
        title: 'Accepter ce travail',
        confirm: 'Accepter',
        done: 'Accepté. Votre association est informée.',
      },
      decline: {
        title: 'Dire que vous ne pouvez pas',
        confirm: 'Je ne peux pas',
        done: 'Votre association est informée.',
      },
      finish: {
        title: 'J’ai fini ma part',
        confirm: 'J’ai fini',
        done: 'Bravo ! Votre association est informée.',
      },
    },
    workBy: 'À finir avant le',
    workReasons: { BUSY: 'Pas le temps', SICK: 'Je suis malade', OTHER: 'Autre raison' },
    workLink: 'Voir mon travail',
    helpTitle: 'Demander de l’aide à NASJ',
    helpTopics: { PAY: 'Mon argent', ORDER: 'Une commande', OTHER: 'Autre chose' },
    helpSend: 'Envoyer à NASJ',
    helpDone: 'Envoyé. NASJ vous répondra bientôt.',
    helpLink: 'Voir mes demandes',
  },
  ar: {
    note: 'حتى شي ما يتبدّل كان ما تأكّدش.',
    confirm: 'أكّد',
    dismiss: 'موش توّا',
    dismissed: 'ما تعملش.',
    working: 'قاعد نخدم…',
    failed: 'ما نجحتش:',
    retryOrders: 'ثبّت في الطلبيات متاعك قبل ما تعاود.',
    orderLink: 'حلّ الطلبية',
    cartTitle: 'حطّ في السلة',
    cartRemoveTitle: 'نحّي من السلة',
    cartBody: (a) =>
      `${a.quantity} × ${a.product}، ${a.pricePerPieceTnd} د.ت للقطعة بلا أداءات` +
      (a.inCart ? ` (توّا ${a.inCart} في السلة)` : ''),
    cartRemoveBody: (product) => product,
    cartDone: 'تعمل. السلة متاعك تبدّلت.',
    cartLink: 'حلّ السلة',
    cancelTitle: (code) => `إلغاء الطلبية ${code}`,
    cancelConfirm: 'ألغي الطلبية هاذي',
    cancelDone: (code) => `الطلبية ${code} تلغات.`,
    reason: 'السبب',
    noteLabel: 'ملاحظة',
    customTitle: 'ابدا طلب خاص',
    customBody: (title, quantity) => `${title}، ${quantity} قطعة. إنت تزيد التصويرة وتبعثها.`,
    customLink: 'حلّ الاستمارة',
    customWithIdea: (title, quantity) =>
      `${title}، ${quantity} قطعة، والتصويرة اللي رسمها نسوج هي تصويرة الطلب. NASJ تبعثلك السوم قبل ما تبدا الخدمة.`,
    customSend: 'ابعث الطلب',
    customDone: 'الطلب الخاص متاعك تبعث. NASJ باش تبعثلك السوم.',
    customEdit: 'بدّل في الاستمارة',
    noCompany: 'لازمك حساب شركة مقبول.',
    ideaGone: 'التصويرة ما عادش موجودة (تتخبّى 24 ساعة). حلّ الاستمارة وزيد تصويرة.',
    checkoutTitle: 'ابعث السلة كطلبية',
    checkoutMore: (count) => `و${count} أخرين`,
    checkoutTotal: (total) => `المجموع ${total} د.ت بالأداءات`,
    neededBy: 'لازمة نهار',
    checkoutSend: 'ابعث الطلبية',
    checkoutDone: 'الطلبية متاعك تبعثت. NASJ باش تأكّدها.',
    ordersLink: 'حلّ الطلبيات',
    steps: {
      accept_price: {
        title: (c) => `اقبل السوم متاع ${c}`,
        done: 'السوم تقبل.',
      },
      refuse_price: {
        title: (c) => `ارفض السوم متاع ${c}`,
        done: 'السوم ترفض. باش يتبعثلك سوم جديد.',
      },
      confirm_delivery: {
        title: (c) => `أكّد اللي ${c} وصلت`,
        done: 'الوصول تأكّد.',
      },
      rate: {
        title: (c) => `قيّم الطلبية ${c}`,
        done: 'يعيشك، التقييم متاعك تسجّل.',
      },
      accept_request: { title: (c) => `اقبل الطلب ${c}`, done: 'الطلب تقبل.' },
      decline_request: {
        title: (c) => `ارفض الطلب ${c}`,
        done: 'الطلب ترفض. NASJ باش تلوّج على جمعية أخرى.',
      },
      propose_price: {
        title: (c) => `ابعث سوم لـ ${c}`,
        done: 'السوم تبعث. الفينانس متاع NASJ تثبّت فيه قبل.',
      },
      almost_ready: {
        title: (c) => `${c} قريب تحضر`,
        done: 'تسجّلت قريب حاضرة.',
      },
      assign_artisanes: { title: (c) => `اختار الحرفيات لـ ${c}`, done: '' },
      send_to_nasj: { title: (c) => `سلّم ${c} لـ NASJ`, done: '' },
      record_artisane_pay: {
        title: (c) => `سجّل خلاص الحرفيات متاع ${c}`,
        done: '',
      },
    },
    price: (total, pay) => `المجموع ${total} د.ت، خلاص الحرفيات ${pay} د.ت`,
    stars: (n) => `${n} من 5`,
    pageStep: 'كمّل الخطوة هاذي في صفحة الطلبية.',
    openOrder: 'حلّ صفحة الطلبية',
    pages: {
      add_product: {
        title: 'زيد منتوج',
        body: 'زيد التصويرة والسوم والتفاصيل في صفحة المنتوجات متاعك.',
        link: 'حلّ المنتوجات',
      },
      add_artisane: {
        title: 'زيد حرفية',
        body: 'زيد المعلومات متاعها، بموافقتها، في صفحة الحرفيات.',
        link: 'حلّ الحرفيات',
      },
      billing_details: {
        title: 'زيد معلومات الفوترة',
        body: 'لازمين قبل ما تبعث السلة.',
        link: 'حلّ السلة',
      },
    },
    work: {
      accept: { title: 'اقبلي الخدمة هاذي', confirm: 'نقبل', done: 'تقبلت. الجمعية متاعك عرفت.' },
      decline: { title: 'قولي اللي ما تنجميش', confirm: 'ما ننجمش', done: 'الجمعية متاعك عرفت.' },
      finish: {
        title: 'كمّلت الخدمة متاعي',
        confirm: 'كمّلت',
        done: 'يعطيك الصحة! الجمعية متاعك عرفت.',
      },
    },
    workBy: 'تكمّل قبل',
    workReasons: { BUSY: 'ما عنديش وقت', SICK: 'مريضة', OTHER: 'سبب آخر' },
    workLink: 'شوفي خدمتي',
    helpTitle: 'اطلبي المساعدة من NASJ',
    helpTopics: { PAY: 'فلوسي', ORDER: 'طلبية', OTHER: 'حاجة أخرى' },
    helpSend: 'ابعثي لـ NASJ',
    helpDone: 'تبعث. NASJ باش تجاوبك قريب.',
    helpLink: 'شوفي طلباتي',
  },
};

const pageHref: Record<Page, string> = {
  add_product: '/association/products',
  add_artisane: '/association/artisanes',
  billing_details: '/cart',
};

/** Where the custom request form opens, filled in (read by CustomOrder in buyer.tsx). */
export function customRequestHref(a: Of<'custom_request'>) {
  const query = new URLSearchParams({
    title: a.title,
    description: a.description,
    quantity: String(a.quantity),
    ...(a.ideaId ? { idea: a.ideaId } : {}),
  });
  return `/custom-request?${query}`;
}

const orderPath = (id: string, path: string) =>
  `/api/v1/market/orders/${encodeURIComponent(id)}/${path}`;

/** The endpoint call for one order step, exactly what the order page's own button sends. */
function runStep(a: Step) {
  const post = (path: string, body?: unknown) =>
    apiFetch(orderPath(a.orderId, path), {
      method: 'POST',
      ...(body ? { body } : {}),
    });
  switch (a.step) {
    case 'accept_price':
    case 'refuse_price':
      return post('company-price', {
        decision: a.step === 'accept_price' ? 'ACCEPT' : 'REFUSE',
        note: a.note ?? '',
      });
    case 'confirm_delivery':
      return post('confirm', { note: a.note ?? '' });
    case 'rate':
      return post('rate', { stars: a.stars, comment: a.comment ?? '' });
    case 'accept_request':
      return post('accept');
    case 'decline_request':
      return post('decline', { reason: a.reason });
    case 'propose_price':
      return post('price', {
        total: a.totalTnd,
        artisanPay: a.artisanPayTnd,
        note: a.note ?? '',
      });
    case 'almost_ready':
      return post('almost-ready');
    default:
      throw new Error('This step is done on the order page.');
  }
}

type State = 'open' | 'working' | 'done' | 'dismissed' | 'failed';

export function NasoujActionCard({
  action,
  locale,
}: {
  action: AssistantAction;
  locale: NasoujLocale;
}) {
  const t = copy[locale];
  const [state, setState] = useState<State>('open');
  const [problem, setProblem] = useState('');
  const [orderId, setOrderId] = useState('');
  const running = useRef(false);
  const linkOnly =
    action.kind === 'open_page' ||
    (action.kind === 'custom_request' && !action.ideaId) ||
    (action.kind === 'order_step' && assistantPageSteps.includes(action.step));
  // Creating an order is never retried from the card: a timeout may hide a success.
  const once = action.kind === 'checkout' || action.kind === 'custom_request';

  async function confirm() {
    if (running.current || (state !== 'open' && state !== 'failed')) return;
    running.current = true;
    setState('working');
    setProblem('');
    try {
      if (action.kind === 'set_cart_quantity')
        await apiFetch(`/api/v1/market/cart/${encodeURIComponent(action.productId)}`, {
          method: 'PUT',
          body: { quantity: action.quantity },
        });
      else if (action.kind === 'cancel_order')
        await apiFetch(orderPath(action.orderId, 'cancel'), {
          method: 'POST',
          body: { reason: action.reason },
        });
      else if (action.kind === 'checkout')
        await apiFetch('/api/v1/market/cart/checkout', {
          method: 'POST',
          body: {
            note: action.note ?? '',
            ...(action.neededBy ? { neededBy: action.neededBy } : {}),
          },
        });
      else if (action.kind === 'order_step') await runStep(action);
      else if (action.kind === 'my_work_step') {
        await apiFetch(
          `/api/v1/market/my-work/${encodeURIComponent(action.orderId)}/${action.step}`,
          { method: 'POST', body: action.step === 'decline' ? { reason: action.reason } : {} },
        );
        // My work listens for this, so her page shows the change at once.
        window.dispatchEvent(new Event('nasj:work-changed'));
      } else if (action.kind === 'help_request') await sendHelp(action.topic, action.summary);
      else if (action.kind === 'custom_request' && action.ideaId) {
        const context = await apiFetch<IdentityContext>('/api/v1/me/context');
        const company = context.organizations.find(
          (org) => org.type === 'BUYER_BUSINESS' && org.approvalStatus === 'APPROVED',
        );
        if (!company) throw new Error(t.noCompany);
        const file = await loadGiftIdea(action.ideaId);
        if (!file) throw new Error(t.ideaGone);
        const order = await sendCustomRequest(company.id, {
          title: action.title,
          description: action.description,
          quantity: action.quantity,
          file,
        });
        setOrderId(order.id);
      }
      setState('done');
    } catch (error) {
      setProblem(error instanceof Error ? error.message : '');
      setState('failed');
    } finally {
      running.current = false;
    }
  }

  let title = '';
  let lines: string[] = [];
  let confirmLabel = t.confirm;
  let done = '';
  let link: { href: string; label: string } | null = null;
  switch (action.kind) {
    case 'set_cart_quantity':
      title = action.quantity ? t.cartTitle : t.cartRemoveTitle;
      lines = [action.quantity ? t.cartBody(action) : t.cartRemoveBody(action.product)];
      done = t.cartDone;
      link = { href: '/cart', label: t.cartLink };
      break;
    case 'cancel_order':
      title = t.cancelTitle(action.code);
      lines = [action.title, `${t.reason}: ${action.reason}`];
      confirmLabel = t.cancelConfirm;
      done = t.cancelDone(action.code);
      link = { href: `/orders/${action.orderId}`, label: t.orderLink };
      break;
    case 'custom_request':
      title = t.customTitle;
      lines = [
        action.ideaId
          ? t.customWithIdea(action.title, action.quantity)
          : t.customBody(action.title, action.quantity),
      ];
      confirmLabel = t.customSend;
      done = t.customDone;
      link = action.ideaId
        ? {
            href: orderId ? `/orders/${orderId}` : '/orders',
            label: t.orderLink,
          }
        : { href: customRequestHref(action), label: t.customLink };
      break;
    case 'checkout':
      title = t.checkoutTitle;
      lines = [
        ...action.lines.map((l) => `${l.quantity} × ${l.product}`),
        ...(action.lineCount > action.lines.length
          ? [t.checkoutMore(action.lineCount - action.lines.length)]
          : []),
        t.checkoutTotal(action.totalTnd),
        ...(action.neededBy ? [`${t.neededBy}: ${action.neededBy}`] : []),
        ...(action.note ? [`${t.noteLabel}: ${action.note}`] : []),
      ];
      confirmLabel = t.checkoutSend;
      done = t.checkoutDone;
      link = { href: '/orders', label: t.ordersLink };
      break;
    case 'order_step': {
      const step = t.steps[action.step];
      title = step.title(action.code);
      lines = [
        action.title,
        ...(action.step === 'propose_price' && action.totalTnd && action.artisanPayTnd
          ? [t.price(action.totalTnd, action.artisanPayTnd)]
          : []),
        ...(action.stars
          ? [`${'★'.repeat(action.stars)}${'☆'.repeat(5 - action.stars)} ${t.stars(action.stars)}`]
          : []),
        ...(action.comment ? [action.comment] : []),
        ...(action.reason ? [`${t.reason}: ${action.reason}`] : []),
        ...(action.note ? [`${t.noteLabel}: ${action.note}`] : []),
        ...(linkOnly ? [t.pageStep] : []),
      ];
      done = step.done;
      link = {
        href: `/orders/${action.orderId}`,
        label: linkOnly ? t.openOrder : t.orderLink,
      };
      break;
    }
    case 'my_work_step': {
      const step = t.work[action.step];
      title = step.title;
      lines = [
        action.title,
        ...(action.dueDate && action.step !== 'decline' ? [`${t.workBy}: ${action.dueDate}`] : []),
        ...(action.reason ? [t.workReasons[action.reason]] : []),
      ];
      confirmLabel = step.confirm;
      done = step.done;
      link = { href: '/my-work', label: t.workLink };
      break;
    }
    case 'help_request':
      title = t.helpTitle;
      lines = [t.helpTopics[action.topic], action.summary];
      confirmLabel = t.helpSend;
      done = t.helpDone;
      link = { href: '/support/help', label: t.helpLink };
      break;
    case 'open_page':
      title = t.pages[action.page].title;
      lines = [t.pages[action.page].body];
      link = { href: pageHref[action.page], label: t.pages[action.page].link };
      break;
  }

  return (
    <section className="nasouj-action" aria-label={title} dir="auto" lang={locale}>
      <strong>{title}</strong>
      {lines.map((line) => (
        <p key={line}>{line}</p>
      ))}
      {action.kind === 'custom_request' && action.ideaId && state !== 'done' && (
        <p>
          <Link href={customRequestHref(action)}>{t.customEdit}</Link>
        </p>
      )}
      {linkOnly && link && (
        <Link className="nasouj-action-confirm" href={link.href}>
          {link.label}
        </Link>
      )}
      {state === 'done' && (
        <p role="status">
          {done} {link && <Link href={link.href}>{link.label}</Link>}
        </p>
      )}
      {state === 'dismissed' && <p role="status">{t.dismissed}</p>}
      {state === 'failed' && (
        <p role="alert">
          {t.failed} {problem}
          {once && (
            <>
              {' '}
              {t.retryOrders} <Link href="/orders">{t.ordersLink}</Link>
            </>
          )}
        </p>
      )}
      {!linkOnly && (state === 'open' || state === 'working' || (state === 'failed' && !once)) && (
        <>
          <small>{t.note}</small>
          <div className="nasouj-action-buttons">
            <button
              type="button"
              className="nasouj-action-confirm"
              disabled={state === 'working'}
              onClick={() => void confirm()}
            >
              {state === 'working' ? t.working : confirmLabel}
            </button>
            <button
              type="button"
              className="nasouj-action-dismiss"
              disabled={state === 'working'}
              onClick={() => setState('dismissed')}
            >
              {t.dismiss}
            </button>
          </div>
        </>
      )}
    </section>
  );
}
