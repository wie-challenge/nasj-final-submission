import { HttpException } from '@nestjs/common';
import { z } from 'zod';
import {
  assistantOrderSteps,
  assistantPages,
  assistantPageSteps,
  type AssistantAction,
  type AssistantOrderStep,
  type AssistantToolName,
  MarketOrderView,
  MarketProductView,
  MarketTotalsView,
} from '@nasj/contracts';
import type { Actor } from '../../common/identity.js';
import type { MarketService } from '../market/market.service.js';

// Nasouj read tools. Each one calls the same MarketService method the website uses, with
// the same Actor, so permissions and visibility are exactly the website's. Results are
// small projections made for the model: no billing details, no artisane names, ID numbers
// or pay, no staff names, no ratings, at most 10 items, long text cut short.

type Persona = string;
type Market = Pick<
  MarketService,
  | 'listProducts'
  | 'cart'
  | 'listOrders'
  | 'getOrder'
  | 'notifications'
  | 'counts'
  | 'myProducts'
  | 'women'
  | 'payments'
  | 'productsForReview'
  | 'organizations'
  | 'myWork'
>;

const cut = (text: string | null | undefined, max: number) =>
  !text ? null : text.length > max ? `${text.slice(0, max - 1)}…` : text;
const day = (iso: string | null | undefined) => (iso ? iso.slice(0, 10) : null);
const totals = (t: MarketTotalsView | null) =>
  t ? { subtotal: t.subtotal, tva: t.tva, stamp: t.stamp, total: t.total } : null;

const product = (p: MarketProductView) => ({
  id: p.id,
  name: p.name,
  craft: p.craft,
  pricePerPieceTnd: p.price,
  minQuantity: p.minQuantity,
  leadTimeDays: p.leadTimeDays,
  association: p.associationName ?? null,
  region: p.associationRegion ?? null,
  description: cut(p.description, 160),
});

// Plain step names for an artisane (she never sees the company's or NASJ's screens).
const artisaneStep: Record<MarketOrderView['status'], string> = {
  SENT: 'New request, not accepted yet',
  AWAITING_APPROVAL: 'Waiting for approval',
  WORKING: 'Being made',
  AT_NASJ: 'Handed to NASJ',
  ON_THE_WAY: 'On its way to the company',
  DELIVERED: 'Delivered',
  CANCELLED: 'Cancelled',
};

type Party = 'company' | 'association' | 'NASJ';

/** Who must act next on an order, and what they must do. Mirrors MarketService.counts(). */
function nextStep(o: MarketOrderView): { by: Party; what: string } | null {
  switch (o.status) {
    case 'SENT':
      return { by: 'NASJ', what: 'NASJ reviews the request and sends it to an association' };
    case 'AWAITING_APPROVAL':
      if (o.priceStatus === 'COMPANY_REVIEW')
        return { by: 'company', what: 'The company accepts or refuses the proposed price' };
      if (o.priceStatus === 'FINANCE_REVIEW')
        return { by: 'NASJ', what: 'NASJ finance checks the proposed price' };
      if (o.priceStatus === 'WAITING_FOR_ASSOCIATION' && o.acceptedAt)
        return { by: 'association', what: 'The association proposes a price' };
      return { by: 'association', what: 'The association accepts or declines the request' };
    case 'WORKING':
      return o.associationDelivery
        ? { by: 'NASJ', what: 'NASJ receives the order and checks its quality' }
        : { by: 'association', what: 'The association makes the order and sends it to NASJ' };
    case 'AT_NASJ':
      return { by: 'NASJ', what: 'NASJ packs the order and sends it to the company' };
    case 'ON_THE_WAY':
      return { by: 'company', what: 'The company confirms it received the order' };
    case 'DELIVERED':
      return o.canRate ? { by: 'company', what: 'The company can rate the order' } : null;
    case 'CANCELLED':
      return null;
  }
}

const orderLine = (o: MarketOrderView, personas: readonly string[] = []) => {
  const next = nextStep(o);
  const mine =
    next !== null &&
    ((next.by === 'company' && personas.includes('BUYER_REPRESENTATIVE')) ||
      (next.by === 'association' && personas.includes('ASSOCIATION_COORDINATOR')));
  return {
    id: o.id,
    code: o.code,
    kind: o.kind,
    title: cut(o.title, 80),
    status: o.status,
    // In plain words, so a question like "is anything waiting for me?" needs no status codes.
    nextStep: next?.what ?? 'Nothing left to do',
    waitingForYou: mine,
    priceStatus: o.priceStatus,
    // The date the buyer asked for, not an estimate.
    dateRequestedByBuyer: day(o.neededBy),
    createdAt: day(o.createdAt),
    total: o.totals?.total ?? null,
  };
};

const orderDetail = (o: MarketOrderView, personas: readonly string[] = []) => ({
  ...orderLine(o, personas),
  quantity: o.quantity,
  buyer: o.buyerName,
  association: o.associationName ?? null,
  qualityStatus: o.qualityStatus,
  // Set by the association; only meaningful while the order is being made.
  estimatedReadyDate: o.status === 'WORKING' ? day(o.estimatedFinish) : null,
  invoiceAvailable: o.invoiceAvailable,
  invoiceFinal: o.invoiceFinal,
  packed: o.packed,
  canRate: o.canRate,
  totals: totals(o.totals),
  items: o.items.slice(0, 10).map((i) => ({
    name: i.name,
    quantity: i.quantity,
    unitPriceTnd: i.unitPrice,
  })),
  // Most recent first; the actor (a person's name) is left out on purpose.
  timeline: o.events
    .slice(-6)
    .reverse()
    .map((e) => ({ status: e.status, title: e.title, note: cut(e.note, 160), at: day(e.at) })),
});

const orderRef = z
  .string()
  .trim()
  .min(1)
  .max(64)
  .regex(/^[A-Za-z0-9_-]+$/, 'Use the order code (like NSJ-12) or its id.');

export const toolInputs = {
  search_products: z
    .object({
      query: z.string().trim().max(80).optional().describe('Words to search in name/description'),
      craft: z.string().trim().max(60).optional().describe('Exact craft name, if known'),
    })
    .strict(),
  get_my_cart: z.object({}).strict(),
  list_my_orders: z
    .object({
      status: z
        .enum(['any', 'open', 'delivered', 'cancelled'])
        .default('any')
        .describe('open = not delivered and not cancelled'),
    })
    .strict(),
  get_order: z
    .object({ order: orderRef.describe('Order code such as NSJ-12, or the order id') })
    .strict(),
  list_my_notifications: z.object({}).strict(),
  draw_gift_idea: z
    .object({
      description: z
        .string()
        .trim()
        .min(3)
        .max(300)
        .describe('The handmade gift to draw, in English: craft, object, colours, materials'),
    })
    .strict(),
  propose_cart_quantity: z
    .object({
      product: z
        .string()
        .trim()
        .min(1)
        .max(128)
        .describe('Product id from search_products, or its exact catalog name'),
      quantity: z
        .number()
        .int()
        .min(0)
        .max(100000)
        .describe('How many pieces the cart line should hold after confirming; 0 removes it'),
    })
    .strict(),
  propose_cancel_order: z
    .object({
      order: orderRef.describe('Order code such as NSJ-12, or the order id'),
      reason: z.string().trim().min(3).max(300).describe("The buyer's reason, in their words"),
    })
    .strict(),
  propose_custom_request: z
    .object({
      title: z.string().trim().min(3).max(120).describe('Short name of the piece'),
      description: z
        .string()
        .trim()
        .min(10)
        .max(2000)
        .describe('What the buyer wants: size, colours, materials, occasion'),
      quantity: z.number().int().min(1).max(100000),
      ideaId: z
        .string()
        .regex(/^[a-z0-9]{20,40}$/)
        .optional()
        .describe(
          'Id of a gift idea image drawn in this chat (from draw_gift_idea or a "[gift idea image: id]" line), to use it as the photo',
        ),
    })
    .strict(),
  propose_checkout: z
    .object({
      neededBy: z
        .string()
        .date()
        .optional()
        .describe('Date the buyer needs the order (YYYY-MM-DD), only if they gave one'),
      note: z.string().trim().max(500).optional().describe("The buyer's note, in their words"),
    })
    .strict(),
  propose_order_step: z
    .object({
      order: orderRef.describe('Order code such as NSJ-12, or the order id'),
      step: z.enum(assistantOrderSteps),
      reason: z
        .string()
        .trim()
        .min(3)
        .max(500)
        .optional()
        .describe("decline_request: why, in the user's words"),
      note: z
        .string()
        .trim()
        .max(500)
        .optional()
        .describe('refuse_price, accept_price, confirm_delivery, propose_price: optional note'),
      totalTnd: z
        .string()
        .regex(/^(0|[1-9]\d{0,8})(\.\d{1,3})?$/)
        .optional()
        .describe('propose_price: total price in TND, like 450 or 450.500'),
      artisanPayTnd: z
        .string()
        .regex(/^(0|[1-9]\d{0,8})(\.\d{1,3})?$/)
        .optional()
        .describe("propose_price: the artisanes' pay in TND, not above the total"),
      stars: z.number().int().min(1).max(5).optional().describe('rate: 1 to 5'),
      comment: z.string().trim().max(500).optional().describe('rate: optional comment'),
    })
    .strict(),
  propose_open_page: z.object({ page: z.enum(assistantPages) }).strict(),
  get_my_work: z.object({}).strict(),
  list_my_products: z.object({}).strict(),
  get_artisanes_summary: z.object({}).strict(),
  list_payments_to_check: z.object({}).strict(),
  list_products_to_review: z.object({}).strict(),
  list_organizations_to_review: z.object({}).strict(),
  get_my_artisane_work: z.object({}).strict(),
  propose_my_work_step: z
    .object({
      order: orderRef.describe('Order code such as NSJ-12, or the order id'),
      step: z.enum(['accept', 'decline', 'finish']),
      reason: z
        .enum(['BUSY', 'SICK', 'OTHER'])
        .optional()
        .describe('decline: BUSY (no time), SICK, or OTHER'),
    })
    .strict(),
  propose_help_request: z
    .object({
      topic: z.enum(['PAY', 'ORDER', 'OTHER']),
      summary: z
        .string()
        .trim()
        .min(10)
        .max(1000)
        .describe('Her problem in one or two short sentences, in her own language'),
    })
    .strict(),
} satisfies Record<AssistantToolName, z.ZodType>;

export const toolDescriptions: Record<AssistantToolName, string> = {
  get_my_artisane_work:
    "This artisane's own work: the orders she works on (up to 10, newest first) with the step, quantity, dates and her pay for each, whether it was paid, and her totals paid and not yet paid. Use for any question about her work, her orders or her money.",
  propose_my_work_step:
    'Propose one step on one of this artisane\'s own orders. Changes nothing: she sees a card and confirms it. accept (a new order waiting for her answer), decline (she can\'t do it; reason BUSY, SICK or OTHER), finish (she finished her part of an accepted order). Call once per order: for "accept all my new orders", call it for each order waiting for her answer. Returns proposed:false with NOT_POSSIBLE_NOW and her current answer when the step does not apply.',
  propose_help_request:
    'Propose sending a help request to the NASJ team. Changes nothing: she sees a card and confirms it. Only after you tried to help and could not, or when she asks for a person. topic: PAY (her money), ORDER (an order or her work), OTHER.',
  get_my_work:
    'What is waiting for this user right now, as counts: requests to handle, finance checks, organizations to review, orders needing the buyer. Use for "what do I have to do?".',
  list_my_products:
    "The association's own catalog products (up to 10): status, price per piece, minimum quantity, lead time and the review note if rejected.",
  get_artisanes_summary:
    "A summary of the association's artisanes without names or personal data: how many, by craft, active orders and pay owed in total.",
  list_payments_to_check:
    'Artisane payments recorded by associations and waiting for a NASJ finance check (up to 10): order code, association and amount. No artisane names.',
  list_products_to_review:
    'Catalog products waiting for NASJ review (up to 10): name, craft, association, price, minimum quantity.',
  list_organizations_to_review:
    'Organizations waiting for approval (up to 10): name, type, region and when they applied. No contact details.',
  search_products:
    'Search approved NASJ catalog products. Returns up to 10 with price per piece in TND (excluding tax), minimum quantity and lead time.',
  get_my_cart:
    "Read the signed-in buyer's current cart: lines, totals (subtotal, TVA, stamp, total) and whether billing details are complete.",
  list_my_orders:
    'List the 10 most recent orders this user can see. Each has nextStep (who acts next, in plain words) and waitingForYou; the list also counts the orders waiting for this user. Use it for "is anything waiting for me?".',
  get_order:
    'Read one order this user can see: status, price status, items, totals, invoice availability and the latest timeline steps.',
  list_my_notifications: "Read the user's 10 most recent NASJ notifications and the unread count.",
  draw_gift_idea:
    'Draw one concept image of a handmade Tunisian gift the buyer describes, to help them imagine a custom order. Only when the buyer asks to see or imagine a gift. The image is shown to the buyer; it is not a product photo and not a promise of the result. At most once per message.',
  propose_cart_quantity:
    "Propose setting how many pieces of one catalog product are in the buyer's cart. Changes nothing: the buyer sees a card and confirms it. Only when the buyer asks to add or change a cart quantity.",
  propose_cancel_order:
    'Propose cancelling one of the buyer\'s orders. Changes nothing: the buyer sees a card and confirms it. Only orders still at "Request sent" or "Awaiting approval" can be cancelled.',
  propose_checkout:
    "Propose sending the buyer's whole cart as an order. Changes nothing: the buyer sees a card with every line and the total and confirms it. Returns proposed:false with BILLING_REQUIRED (billing details missing) or CART_EMPTY.",
  propose_order_step:
    "Propose the next step on one order. Changes nothing: the user sees a card and confirms it. Company steps: accept_price or refuse_price (a price waiting for the company), confirm_delivery (order on its way), rate (delivered order, stars 1-5). Association steps: accept_request or decline_request (a new request, reason needed to decline), propose_price (a custom request already accepted, totalTnd and artisanPayTnd needed), almost_ready, assign_artisanes, send_to_nasj, record_artisane_pay (the last three open the order page, where the user picks names or adds details). Returns proposed:false with NOT_POSSIBLE_NOW and the order's current step when the step does not apply.",
  propose_open_page:
    'Propose opening a website form that needs files or personal details: add_product (association: a new catalog product), add_artisane (association: a new artisane), billing_details (company: billing and delivery details, needed before sending the cart).',
  propose_custom_request:
    'Propose a custom request. Changes nothing: the buyer sees a card. With ideaId (a gift idea image drawn in this chat), confirming the card sends the request with that image as its photo. Without ideaId, the card opens the filled-in form and the buyer adds a photo.',
};

// Server-side map: which personas may use which tool. The token's list is intersected with
// this, so a token can never grant more than the user's current personas allow.
const everyone: AssistantToolName[] = [
  'search_products',
  'list_my_orders',
  'get_order',
  'list_my_notifications',
];
const byPersona: Record<string, AssistantToolName[]> = {
  ASSOCIATION_COORDINATOR: ['list_my_products', 'get_artisanes_summary'],
  NASJ_FINANCE: ['list_payments_to_check', 'list_products_to_review'],
  NASJ_OPERATOR: ['list_organizations_to_review'],
  PLATFORM_ADMIN: [
    'list_payments_to_check',
    'list_products_to_review',
    'list_organizations_to_review',
  ],
};
const buyerProposals: AssistantToolName[] = [
  'propose_cart_quantity',
  'propose_cancel_order',
  'propose_custom_request',
  'propose_checkout',
  'propose_order_step',
  'propose_open_page',
];
const associationProposals: AssistantToolName[] = ['propose_order_step', 'propose_open_page'];
/** Agent mode (ASSISTANT_AGENT_ENABLED) adds the proposal tools of companies and associations. */
export function toolsFor(personas: readonly Persona[], agent = false): AssistantToolName[] {
  // A woman artisan reads only her own work: no catalog, company orders or notifications.
  // Agent mode lets her accept, decline or finish her part, and ask NASJ for help.
  if (personas.length === 1 && personas[0] === 'ARTISAN')
    return agent
      ? ['get_my_artisane_work', 'propose_my_work_step', 'propose_help_request']
      : ['get_my_artisane_work'];
  const tools = new Set<AssistantToolName>([...everyone, 'get_my_work']);
  for (const persona of personas) for (const tool of byPersona[persona] ?? []) tools.add(tool);
  if (personas.includes('BUYER_REPRESENTATIVE'))
    for (const tool of [
      'get_my_cart',
      'draw_gift_idea',
      ...(agent ? buyerProposals : []),
    ] satisfies AssistantToolName[])
      tools.add(tool);
  if (agent && personas.includes('ASSOCIATION_COORDINATOR'))
    for (const tool of associationProposals) tools.add(tool);
  return [...tools];
}

export type ToolOutcome =
  | { ok: true; data: unknown; action?: AssistantAction }
  | { ok: false; code: 'NOT_FOUND' | 'FORBIDDEN' | 'INVALID_INPUT' | 'UNAVAILABLE' };

// Plain words for product statuses: the model must never show internal codes.
const productStatus: Record<string, string> = {
  PENDING_REVIEW: 'Waiting for NASJ review',
  APPROVED: 'In the catalog',
  REJECTED: 'Refused',
  ARCHIVED: 'Archived',
};
const OPEN = new Set(['SENT', 'AWAITING_APPROVAL', 'WORKING', 'AT_NASJ', 'ON_THE_WAY']);
// The statuses MarketService.cancel accepts.
const CANCELLABLE = new Set(['SENT', 'AWAITING_APPROVAL']);
const COMPANY_STEPS = new Set<AssistantOrderStep>([
  'accept_price',
  'refuse_price',
  'confirm_delivery',
  'rate',
]);
const millimes = (tnd: string) => {
  const [whole = '0', part = ''] = tnd.split('.');
  return Number(whole) * 1000 + Number(part.padEnd(3, '0'));
};

/** Whether `step` can happen on this order now, for this side. Mirrors MarketService; the
 *  endpoint checks again when the user confirms. */
function stepApplies(o: MarketOrderView, step: AssistantOrderStep, association: boolean) {
  if (COMPANY_STEPS.has(step) && association && step !== 'rate') return false;
  if (!COMPANY_STEPS.has(step) && !association) return false;
  const pending = o.status === 'AWAITING_APPROVAL';
  switch (step) {
    case 'accept_price':
    case 'refuse_price':
      return pending && o.priceStatus === 'COMPANY_REVIEW';
    case 'confirm_delivery':
      return o.status === 'ON_THE_WAY';
    case 'rate':
      return o.canRate;
    case 'accept_request':
      return pending && !o.acceptedAt;
    case 'decline_request':
      return pending;
    case 'propose_price':
      return (
        pending &&
        o.kind === 'CUSTOM' &&
        Boolean(o.acceptedAt) &&
        o.priceStatus === 'WAITING_FOR_ASSOCIATION'
      );
    case 'assign_artisanes':
      return o.status === 'WORKING' && !o.assignedAt;
    case 'almost_ready':
      return o.status === 'WORKING' && Boolean(o.assignedAt) && !o.almostReadyAt;
    case 'send_to_nasj':
      return o.status === 'WORKING' && Boolean(o.assignedAt) && !o.associationDelivery;
    case 'record_artisane_pay':
      return (o.women ?? []).some((w) => !w.paidRecorded);
  }
}

/** Builds the card for one order step, or says why there is none. */
function orderStep(
  o: MarketOrderView,
  input: z.infer<typeof toolInputs.propose_order_step>,
  personas: readonly string[],
): ToolOutcome {
  // The association's view of an order carries acceptedAt; the company's never does.
  const association = 'acceptedAt' in o && personas.includes('ASSOCIATION_COORDINATOR');
  const { step } = input;
  if (!stepApplies(o, step, association))
    return {
      ok: true,
      data: { proposed: false, reason: 'NOT_POSSIBLE_NOW', code: o.code, status: o.status },
    };
  const missing = (reason: string) => ({
    ok: true as const,
    data: { proposed: false, reason },
  });
  if (step === 'decline_request' && !input.reason) return missing('REASON_NEEDED');
  if (step === 'rate' && !input.stars) return missing('STARS_NEEDED');
  if (step === 'propose_price') {
    if (!input.totalTnd || !input.artisanPayTnd) return missing('AMOUNTS_NEEDED');
    if (millimes(input.artisanPayTnd) > millimes(input.totalTnd)) return missing('PAY_ABOVE_PRICE');
  }
  const fields = {
    ...(step === 'decline_request' ? { reason: input.reason } : {}),
    ...(['accept_price', 'refuse_price', 'confirm_delivery', 'propose_price'].includes(step) &&
    input.note
      ? { note: input.note }
      : {}),
    ...(step === 'propose_price'
      ? { totalTnd: input.totalTnd, artisanPayTnd: input.artisanPayTnd }
      : {}),
    ...(step === 'rate' ? { stars: input.stars, comment: input.comment ?? '' } : {}),
  };
  return {
    ok: true,
    data: {
      proposed: true,
      waitingForUser: true,
      code: o.code,
      step,
      opensOrderPage: assistantPageSteps.includes(step),
    },
    action: {
      kind: 'order_step',
      step,
      orderId: o.id,
      code: o.code,
      title: cut(o.title, 120) ?? o.code,
      ...fields,
    },
  };
}

async function findOrder(market: Market, actor: Actor, order: string) {
  const code = /^nsj-\d+$/i.test(order) ? order.toUpperCase() : null;
  return code
    ? (await market.listOrders(actor)).find((o) => o.code === code)
    : await market.getOrder(actor, order);
}

export async function runTool(
  market: Market,
  actor: Actor,
  name: AssistantToolName,
  rawInput: unknown,
  personas: readonly string[] = [],
): Promise<ToolOutcome> {
  const parsed = toolInputs[name].safeParse(rawInput ?? {});
  if (!parsed.success) return { ok: false, code: 'INVALID_INPUT' };
  // The worker runs this one itself and saves the image through /internal/gift-ideas.
  if (name === 'draw_gift_idea') return { ok: false, code: 'UNAVAILABLE' };
  try {
    switch (name) {
      case 'search_products': {
        const input = parsed.data as z.infer<typeof toolInputs.search_products>;
        const rows = await market.listProducts(actor, { q: input.query, craft: input.craft });
        return { ok: true, data: { count: rows.length, products: rows.slice(0, 10).map(product) } };
      }
      case 'get_my_cart': {
        const cart = await market.cart(actor);
        return {
          ok: true,
          data: {
            lines: cart.lines.slice(0, 10).map((l) => ({
              product: l.product.name,
              quantity: l.quantity,
              lineTotalTnd: l.lineTotal,
            })),
            lineCount: cart.lines.length,
            totals: totals(cart.totals),
            deliveries: cart.deliveries,
            billingComplete: cart.billing !== null,
          },
        };
      }
      case 'list_my_orders': {
        const { status } = parsed.data as z.infer<typeof toolInputs.list_my_orders>;
        const rows = (await market.listOrders(actor)).filter(
          (o) =>
            status === 'any' ||
            (status === 'open' && OPEN.has(o.status)) ||
            (status === 'delivered' && o.status === 'DELIVERED') ||
            (status === 'cancelled' && o.status === 'CANCELLED'),
        );
        return {
          ok: true,
          data: {
            count: rows.length,
            waitingForYou: rows.filter((o) => orderLine(o, personas).waitingForYou).length,
            orders: rows.slice(0, 10).map((o) => orderLine(o, personas)),
          },
        };
      }
      case 'get_order': {
        const { order } = parsed.data as z.infer<typeof toolInputs.get_order>;
        const found = await findOrder(market, actor, order);
        if (!found) return { ok: false, code: 'NOT_FOUND' };
        return { ok: true, data: orderDetail(found, personas) };
      }
      case 'get_my_work': {
        const c = await market.counts(actor);
        return {
          ok: true,
          data: {
            requestsWaitingForYou: c.requests,
            financeChecksWaiting: c.finance,
            organizationsToReview: c.organizations,
            ordersWaitingForYourAnswer: c.orders,
            cartLines: c.cart,
          },
        };
      }
      case 'get_my_artisane_work': {
        const work = await market.myWork(actor);
        return {
          ok: true,
          data: {
            association: work.associationName,
            paidToHerTnd: work.paid,
            // Her pay on orders not yet recorded as paid, including work still in progress.
            notYetPaidTnd: work.owed,
            orders: work.orders.slice(0, 10).map((o) => ({
              code: o.code,
              title: cut(o.title, 80),
              quantity: o.quantity,
              step: artisaneStep[o.status],
              dateRequestedByBuyer: o.neededBy,
              estimatedReadyDate: o.status === 'WORKING' ? o.estimatedFinish : null,
              herPayTnd: o.pay,
              paid: o.paidRecorded,
              herDeadline: o.dueDate,
              herAnswer: o.answer,
              herPartFinished: o.finished,
            })),
            moreOrders: Math.max(0, work.orders.length - 10),
          },
        };
      }
      case 'list_my_products': {
        const rows = await market.myProducts(actor);
        return {
          ok: true,
          data: {
            count: rows.length,
            products: rows.slice(0, 10).map((p) => ({
              name: p.name,
              craft: p.craft,
              status: productStatus[p.status] ?? p.status,
              pricePerPieceTnd: p.price,
              minQuantity: p.minQuantity,
              leadTimeDays: p.leadTimeDays,
              reviewNote: p.status === 'REJECTED' ? cut(p.reviewNote, 160) : null,
            })),
          },
        };
      }
      case 'get_artisanes_summary': {
        const rows = await market.women(actor);
        const byCraft: Record<string, number> = {};
        for (const w of rows)
          for (const skill of w.skills) byCraft[skill] = (byCraft[skill] ?? 0) + 1;
        const owed = rows.reduce((sum, w) => sum + (Number(w.owed) || 0), 0);
        return {
          ok: true,
          data: {
            artisanes: rows.length,
            byCraft,
            withActiveOrders: rows.filter((w) => w.activeOrders > 0).length,
            // Pay for finished work the association has not yet recorded as paid.
            payDueToArtisanesNotYetPaidTnd: owed.toFixed(3),
          },
        };
      }
      case 'list_payments_to_check': {
        const rows = (await market.payments(actor)).filter(
          (p) => p.paidRecorded && !p.paymentChecked,
        );
        return {
          ok: true,
          data: {
            count: rows.length,
            payments: rows.slice(0, 10).map((p) => ({
              order: p.code,
              association: p.associationName,
              payTnd: p.pay,
            })),
          },
        };
      }
      case 'list_products_to_review': {
        const rows = (await market.productsForReview(actor)).filter(
          (p) => p.status === 'PENDING_REVIEW',
        );
        return {
          ok: true,
          data: {
            count: rows.length,
            products: rows.slice(0, 10).map((p) => ({
              name: p.name,
              craft: p.craft,
              association: p.associationName ?? null,
              pricePerPieceTnd: p.price,
              minQuantity: p.minQuantity,
            })),
          },
        };
      }
      case 'list_organizations_to_review': {
        const rows = await market.organizations(actor, 'PENDING_REVIEW');
        return {
          ok: true,
          data: {
            count: rows.length,
            organizations: rows.slice(0, 10).map((o) => ({
              name: o.name,
              type: o.type,
              region: o.region,
              appliedOn: day(o.createdAt),
            })),
          },
        };
      }
      // Proposals: read and check only. The `action` goes to the widget as a card; the model
      // gets `data`, which says nothing has changed yet.
      case 'propose_cart_quantity': {
        const input = parsed.data as z.infer<typeof toolInputs.propose_cart_quantity>;
        const products = await market.listProducts(actor, {});
        const wanted = input.product.toLowerCase();
        const found =
          products.find((p) => p.id === input.product) ??
          products.find((p) => p.name.trim().toLowerCase() === wanted);
        // Ids are not kept between chat messages, so the model may send a name in the buyer's
        // language: give it the choices instead of a dead end.
        if (!found)
          return {
            ok: true,
            data: {
              proposed: false,
              reason: 'PRODUCT_NOT_FOUND',
              products: products.slice(0, 20).map((p) => ({ id: p.id, name: cut(p.name, 80) })),
            },
          };
        // 0 removes the line; any other quantity must reach the product's minimum.
        if (input.quantity > 0 && input.quantity < found.minQuantity)
          return {
            ok: true,
            data: { proposed: false, reason: 'BELOW_MINIMUM', minQuantity: found.minQuantity },
          };
        const cart = await market.cart(actor);
        const inCart = cart.lines.find((l) => l.product.id === found.id)?.quantity ?? 0;
        if (input.quantity === 0 && inCart === 0)
          return { ok: true, data: { proposed: false, reason: 'NOT_IN_CART' } };
        return {
          ok: true,
          data: {
            proposed: true,
            waitingForBuyer: true,
            product: found.name,
            quantity: input.quantity,
          },
          action: {
            kind: 'set_cart_quantity',
            productId: found.id,
            product: cut(found.name, 120) ?? found.name.slice(0, 120),
            quantity: input.quantity,
            inCart,
            pricePerPieceTnd: found.price,
          },
        };
      }
      case 'propose_cancel_order': {
        const input = parsed.data as z.infer<typeof toolInputs.propose_cancel_order>;
        const found = await findOrder(market, actor, input.order);
        if (!found) return { ok: false, code: 'NOT_FOUND' };
        if (!CANCELLABLE.has(found.status))
          return {
            ok: true,
            data: { proposed: false, reason: 'NOT_CANCELLABLE', code: found.code },
          };
        return {
          ok: true,
          data: { proposed: true, waitingForBuyer: true, code: found.code },
          action: {
            kind: 'cancel_order',
            orderId: found.id,
            code: found.code,
            title: cut(found.title, 120) ?? found.code,
            reason: input.reason,
          },
        };
      }
      case 'propose_custom_request': {
        const input = parsed.data as z.infer<typeof toolInputs.propose_custom_request>;
        return {
          ok: true,
          data: { proposed: true, waitingForBuyer: true, title: input.title },
          action: { kind: 'custom_request', ...input },
        };
      }
      case 'propose_checkout': {
        const input = parsed.data as z.infer<typeof toolInputs.propose_checkout>;
        const cart = await market.cart(actor);
        if (!cart.lines.length)
          return { ok: true, data: { proposed: false, reason: 'CART_EMPTY' } };
        if (!cart.billing)
          return { ok: true, data: { proposed: false, reason: 'BILLING_REQUIRED' } };
        return {
          ok: true,
          data: {
            proposed: true,
            waitingForBuyer: true,
            lineCount: cart.lines.length,
            totalTnd: cart.totals.total,
          },
          action: {
            kind: 'checkout',
            lines: cart.lines.slice(0, 10).map((l) => ({
              product: cut(l.product.name, 120) ?? l.product.name.slice(0, 120),
              quantity: l.quantity,
            })),
            lineCount: cart.lines.length,
            totalTnd: cart.totals.total,
            ...(input.neededBy ? { neededBy: input.neededBy } : {}),
            ...(input.note ? { note: input.note } : {}),
          },
        };
      }
      case 'propose_order_step': {
        const input = parsed.data as z.infer<typeof toolInputs.propose_order_step>;
        const found = await findOrder(market, actor, input.order);
        if (!found) return { ok: false, code: 'NOT_FOUND' };
        return orderStep(found, input, personas);
      }
      case 'propose_open_page': {
        const { page } = parsed.data as z.infer<typeof toolInputs.propose_open_page>;
        const association = personas.includes('ASSOCIATION_COORDINATOR');
        const buyer = personas.includes('BUYER_REPRESENTATIVE');
        if (page === 'billing_details' ? !buyer : !association)
          return { ok: false, code: 'FORBIDDEN' };
        return {
          ok: true,
          data: { proposed: true, waitingForUser: true, page },
          action: { kind: 'open_page', page },
        };
      }
      case 'propose_my_work_step': {
        const input = parsed.data as z.infer<typeof toolInputs.propose_my_work_step>;
        const work = await market.myWork(actor);
        const ref = input.order.toUpperCase();
        const found = work.orders.find((o) => o.id === input.order || o.code.toUpperCase() === ref);
        if (!found) return { ok: false, code: 'NOT_FOUND' };
        const possible =
          found.status === 'WORKING' &&
          (input.step === 'finish'
            ? found.answer === 'ACCEPTED' && !found.finished
            : found.answer === 'WAITING');
        if (!possible)
          return {
            ok: true,
            data: {
              proposed: false,
              reason: 'NOT_POSSIBLE_NOW',
              code: found.code,
              herAnswer: found.answer,
              herPartFinished: found.finished,
              step: artisaneStep[found.status],
            },
          };
        if (input.step === 'decline' && !input.reason)
          return { ok: true, data: { proposed: false, reason: 'REASON_NEEDED', code: found.code } };
        return {
          ok: true,
          data: { proposed: true, waitingForUser: true, code: found.code, step: input.step },
          action: {
            kind: 'my_work_step',
            step: input.step,
            orderId: found.id,
            title: cut(found.title, 120) ?? found.code,
            ...(found.dueDate ? { dueDate: found.dueDate } : {}),
            ...(input.step === 'decline' ? { reason: input.reason } : {}),
          },
        };
      }
      case 'propose_help_request': {
        const input = parsed.data as z.infer<typeof toolInputs.propose_help_request>;
        return {
          ok: true,
          data: { proposed: true, waitingForUser: true, topic: input.topic },
          action: { kind: 'help_request', topic: input.topic, summary: input.summary },
        };
      }
      case 'list_my_notifications': {
        const view = await market.notifications(actor);
        return {
          ok: true,
          data: {
            unread: view.unread,
            items: view.items.slice(0, 10).map((n) => ({
              title: cut(n.title, 120),
              at: day(n.at),
              unread: n.unread,
            })),
          },
        };
      }
    }
  } catch (error) {
    if (error instanceof HttpException) {
      const status = error.getStatus();
      if (status === 404) return { ok: false, code: 'NOT_FOUND' };
      if (status === 403) return { ok: false, code: 'FORBIDDEN' };
      if (status === 400) return { ok: false, code: 'INVALID_INPUT' };
    }
    return { ok: false, code: 'UNAVAILABLE' };
  }
}
