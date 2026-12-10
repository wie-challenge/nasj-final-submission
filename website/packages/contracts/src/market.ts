import { z } from 'zod';
import {
  organizationDocumentPurposes,
  type OrganizationVerificationDocuments,
} from './organizations.js';

const resourceId = z.string().min(1).max(128);

export const marketOrderStatuses = [
  'SENT',
  'AWAITING_APPROVAL',
  'WORKING',
  'AT_NASJ',
  'ON_THE_WAY',
  'DELIVERED',
  'CANCELLED',
] as const;
export type MarketOrderStatus = (typeof marketOrderStatuses)[number];
export type MarketPriceStatus =
  | 'NOT_NEEDED'
  | 'WAITING_FOR_ASSOCIATION'
  | 'FINANCE_REVIEW'
  | 'COMPANY_REVIEW'
  | 'ACCEPTED';
export type MarketQualityStatus = 'NOT_CHECKED' | 'PASSED' | 'FAILED';

// Standard rates, kept in one place so an accountant can correct them.
export const MARKET_TVA_PERCENT = 19n;
export const MARKET_STAMP_MILLIMES = 1000n;
// Below this share of the price, finance sees a warning. A starting point to confirm with the team.
export const MARKET_MIN_ARTISAN_SHARE_PERCENT = 40n;
export function marketTotals(subtotal: bigint) {
  const tva = (subtotal * MARKET_TVA_PERCENT + 50n) / 100n;
  const stamp = subtotal > 0n ? MARKET_STAMP_MILLIMES : 0n;
  return { subtotal, tva, stamp, total: subtotal + tva + stamp };
}

const tnd = z
  .string()
  .trim()
  .regex(/^(0|[1-9]\d{0,8})(\.\d{1,3})?$/, 'Enter an amount in dinars, like 45 or 45.500.');
const note = z.string().trim().max(1000);
const requiredNote = z.string().trim().min(3).max(1000);
const quantity = z.coerce.number().int().min(1).max(100000);
const leadTime = z.coerce.number().int().min(1).max(365);
const phone = z.string().trim().min(6).max(30);
const imageLink = z
  .string()
  .trim()
  .url('Use a full image link starting with https://')
  .max(1000)
  .startsWith('https://', 'Use a full image link starting with https://');

export const MARKET_MAX_FILE_BYTES = 4 * 1024 * 1024;
const maxBase64Length = 4 * Math.ceil(MARKET_MAX_FILE_BYTES / 3);
export const marketFileSchema = z
  .object({
    purpose: z.enum([
      'PRODUCT_IMAGE',
      'ORDER_PHOTO',
      'PAYMENT_PROOF',
      ...organizationDocumentPurposes,
    ]),
    organizationId: resourceId,
    filename: z.string().trim().min(1).max(120),
    mime: z.enum(['image/png', 'image/jpeg', 'image/webp', 'application/pdf']),
    base64: z
      .string()
      .min(4)
      .max(maxBase64Length)
      .regex(/^[A-Za-z0-9+/]+={0,2}$/),
  })
  .strict();
export type MarketFileInput = z.infer<typeof marketFileSchema>;

const productFields = {
  name: z.string().trim().min(2).max(120),
  description: z.string().trim().min(5).max(1000),
  craft: z.string().trim().min(2).max(60),
  price: tnd,
  artisanPay: tnd,
  leadTimeDays: leadTime,
  minQuantity: quantity,
  imageUrl: imageLink.optional(),
};
export const marketProductCreateSchema = z
  .object({ ...productFields, imageFileId: resourceId.optional() })
  .strict();
export type MarketProductCreate = z.infer<typeof marketProductCreateSchema>;
export const marketProductImportSchema = z
  .object({ rows: z.array(z.object(productFields).strict()).min(1).max(200) })
  .strict();
export type MarketProductImport = z.infer<typeof marketProductImportSchema>;
export const marketReviewSchema = z
  .object({ decision: z.enum(['APPROVE', 'REJECT']), note })
  .strict()
  .refine((input) => input.decision === 'APPROVE' || input.note.length >= 3, {
    path: ['note'],
    message: 'Explain what needs to change.',
  });
export type MarketReview = z.infer<typeof marketReviewSchema>;

export const marketOrganizationReviewSchema = z
  .object({
    ...marketReviewSchema.shape,
    applicationVersion: z.iso.datetime().optional(),
    registrationChecked: z.boolean().optional(),
    authorityChecked: z.boolean().optional(),
  })
  .strict()
  .refine((input) => input.decision === 'APPROVE' || input.note.length >= 3, {
    path: ['note'],
    message: 'Explain what the applicant should correct.',
  });
export type MarketOrganizationReview = z.infer<typeof marketOrganizationReviewSchema>;

export const marketBillingSchema = z
  .object({
    legalName: z.string().trim().min(2).max(160),
    taxId: z.string().trim().min(3).max(40),
    billingAddress: z.string().trim().min(5).max(300),
    shippingAddress: z.string().trim().min(5).max(300),
    contactName: z.string().trim().min(2).max(120),
    contactPhone: phone,
    paymentMethod: z.enum(['DHMAD', 'BANK_TRANSFER']),
  })
  .strict();
export type MarketBilling = z.infer<typeof marketBillingSchema>;

export const marketCartSetSchema = z
  .object({ quantity: z.number().int().min(0).max(100000) })
  .strict();
export const marketCheckoutSchema = z
  .object({ note, neededBy: z.string().date().optional() })
  .strict();
export type MarketCheckout = z.infer<typeof marketCheckoutSchema>;
export const marketCustomOrderSchema = z
  .object({
    title: z.string().trim().min(3).max(120),
    description: z.string().trim().min(10).max(2000),
    quantity,
    neededBy: z.string().date().optional(),
    photoFileId: resourceId,
  })
  .strict();
export type MarketCustomOrder = z.infer<typeof marketCustomOrderSchema>;
export const marketRouteSchema = z.object({ associationId: resourceId, note }).strict();
export const marketPriceSchema = z.object({ total: tnd, artisanPay: tnd, note }).strict();
export const marketPriceDecisionSchema = z
  .object({ decision: z.enum(['ACCEPT', 'REFUSE']), note })
  .strict();
export const marketAssignSchema = z
  .object({
    artisanIds: z.array(resourceId).min(1, 'Choose at least one artisane.').max(50),
    estimatedFinish: z.string().date(),
    // The artisanes' own deadline, before the company's date. Default: 7 days before it.
    dueDate: z.string().date().optional(),
    note,
  })
  .strict();
/** Give a share that an artisane declined to someone else, with the same pay. */
export const marketReplaceSchema = z
  .object({ artisanId: resourceId, dueDate: z.string().date().optional() })
  .strict();
export const marketDeliverySchema = z
  .object({
    carrier: z.string().trim().min(2).max(120),
    driverName: z.string().trim().min(2).max(120),
    driverPhone: phone,
    expectedOn: z.string().date(),
    tracking: z.string().trim().max(80).optional(),
  })
  .strict();
export type MarketDelivery = z.infer<typeof marketDeliverySchema>;
export const marketRatingSchema = z
  .object({
    stars: z.number().int().min(1).max(5),
    qualityStars: z.number().int().min(1).max(5).optional(),
    comment: z.string().trim().max(1000),
  })
  .strict();
export type MarketRating = z.infer<typeof marketRatingSchema>;
export const marketPaymentSchema = z.object({ proofFileId: resourceId }).strict();
export const marketReasonSchema = z.object({ reason: requiredNote }).strict();
export const marketNoteSchema = z.object({ note }).strict();
export const marketQualitySchema = z
  .object({ passed: z.boolean(), note })
  .strict()
  .refine((input) => input.passed || input.note.length >= 3, {
    path: ['note'],
    message: 'Explain what failed so the association can fix it.',
  });
export const marketProductQuerySchema = z
  .object({ q: z.string().trim().max(80).optional(), craft: z.string().trim().max(60).optional() })
  .strict();
export const marketOrgQuerySchema = z
  .object({ status: z.enum(['PENDING_REVIEW', 'APPROVED', 'REJECTED']).default('PENDING_REVIEW') })
  .strict();
export const marketWomanSchema = z
  .object({
    name: z.string().trim().min(2).max(120),
    region: z.string().trim().min(1).max(120),
    idNumber: z.string().trim().min(4).max(40),
    phone: z.string().trim().max(30),
    craftIds: z.array(resourceId).max(20),
    agreed: z.literal(true, { message: 'Confirm that she agreed before adding her.' }),
  })
  .strict();
export type MarketWoman = z.infer<typeof marketWomanSchema>;
// The association gives a woman her own login: she (or a relative) gets an invitation email.
export const marketWomanLoginSchema = z
  .object({ email: z.string().trim().toLowerCase().email().max(254) })
  .strict();

export type MarketProductView = {
  id: string;
  name: string;
  description: string;
  craft: string;
  price: string;
  artisanPay?: string;
  leadTimeDays: number;
  minQuantity: number;
  imageUrl: string;
  associationId?: string;
  associationName?: string;
  associationRegion?: string;
  status: 'PENDING_REVIEW' | 'APPROVED' | 'REJECTED' | 'ARCHIVED';
  reviewNote: string | null;
};
export type MarketTotalsView = { subtotal: string; tva: string; stamp: string; total: string };
export type MarketCartView = {
  lines: { product: MarketProductView; quantity: number; lineTotal: string }[];
  totals: MarketTotalsView;
  deliveries: number;
  billing: MarketBilling | null;
};
export type MarketOrderView = {
  id: string;
  code: string;
  kind: 'CATALOG' | 'CUSTOM';
  status: MarketOrderStatus;
  title: string;
  description: string | null;
  note: string | null;
  neededBy: string | null;
  photoUrl: string | null;
  quantity: number;
  buyerName: string;
  associationId?: string | null;
  associationName?: string | null;
  totals: MarketTotalsView | null;
  artisanPay?: string | null;
  priceStatus: MarketPriceStatus;
  qualityStatus: MarketQualityStatus;
  invoiceCheckedAt?: string | null;
  invoiceAvailable: boolean;
  invoiceFinal: boolean;
  billing?: MarketBilling | null;
  acceptedAt?: string | null;
  assignedAt?: string | null;
  almostReadyAt?: string | null;
  estimatedFinish: string | null;
  associationDelivery?: MarketDelivery | null;
  nasjDelivery: MarketDelivery | null;
  /** The package QR code exists. NASJ creates it before shipping. */
  hasQr: boolean;
  /** Shipped to the company. */
  packed: boolean;
  items: {
    id: string;
    name: string;
    imageUrl: string;
    quantity: number;
    unitPrice: string;
    unitPay?: string;
  }[];
  women?: {
    id: string;
    name: string;
    dueDate: string | null;
    answer: MarketWorkAnswer;
    declineReason: MarketDeclineReason | null;
    finished: boolean;
    pay: string;
    paidRecorded: boolean;
    paymentChecked: boolean;
    proofUrl: string | null;
  }[];
  ratings: {
    role: 'COMPANY' | 'ASSOCIATION';
    stars: number;
    qualityStars: number | null;
    comment: string;
  }[];
  canRate: boolean;
  events: {
    id: string;
    status: MarketOrderStatus;
    title: string;
    note: string | null;
    actor: string;
    at: string;
  }[];
  createdAt: string;
};
export type MarketWomanView = {
  id: string;
  name: string;
  region: string;
  idNumber: string;
  phone: string;
  skills: string[];
  craftIds: string[];
  activeOrders: number;
  owed: string;
  paid: string;
  login: 'NONE' | 'INVITED' | 'ACTIVE';
  loginEmail: string | null;
};
// What a woman sees about her own work: only the orders she works on, and her own pay.
export type MarketMyWorkView = {
  name: string;
  associationName: string | null;
  owed: string;
  paid: string;
  orders: {
    id: string;
    code: string;
    title: string;
    quantity: number;
    status: MarketOrderStatus;
    neededBy: string | null;
    estimatedFinish: string | null;
    // Her own deadline and her part of the work.
    dueDate: string | null;
    answer: MarketWorkAnswer;
    finished: boolean;
    pay: string;
    paidRecorded: boolean;
    paymentChecked: boolean;
  }[];
};
// Her answer when an order reaches her, and why she can't do it (no typing needed).
export type MarketWorkAnswer = 'WAITING' | 'ACCEPTED' | 'DECLINED';
export const marketDeclineReasons = ['BUSY', 'SICK', 'OTHER'] as const;
export type MarketDeclineReason = (typeof marketDeclineReasons)[number];
export const marketWorkDeclineSchema = z.object({ reason: z.enum(marketDeclineReasons) }).strict();
/** Her deadline: at most this many days before the company's date by default. */
export const ARTISANE_DEADLINE_DAYS_BEFORE = 7;

// Wellbeing from her bracelet. She sees her own readings; her association sees only the state,
// and her location while a danger alert is open.
export type WellbeingState = 'FINE' | 'NOT_OK' | 'DANGER';
export type MyWellbeingView = {
  state: WellbeingState;
  at: string;
  heartRate: number;
  pressure: string; // "118/76"
  oxygen: number;
  temperature: string; // "36.7"
  week: { day: string; state: WellbeingState | null }[];
  bracelet: { connected: boolean; lastSync: string };
};
export type WellbeingLocation = { latitude: number; longitude: number };
export type AssociationWellbeingView = {
  women: {
    id: string;
    name: string;
    state: WellbeingState | null;
    since: string | null;
    alert: {
      id: string;
      openedAt: string;
      acknowledged: boolean;
      location: WellbeingLocation;
    } | null;
  }[];
};
export type WellbeingAlertView = {
  id: string;
  name: string;
  openedAt: string;
  acknowledged: boolean;
  location: WellbeingLocation;
};
export type MarketPaymentView = {
  orderId: string;
  code: string;
  associationName: string;
  artisanId: string;
  artisanName: string;
  pay: string;
  paidRecorded: boolean;
  paymentChecked: boolean;
  proofUrl: string | null;
};
export type MarketOrganizationView = {
  id: string;
  name: string;
  type: string;
  region: string;
  description: string;
  representativeName: string;
  contactEmail: string;
  contactPhone: string | null;
  approvalStatus: string;
  approvalReason: string | null;
  createdAt: string;
  registrationNumber: string | null;
  documents: OrganizationVerificationDocuments;
  applicationVersion: string;
  people: { name: string; email: string; manager: boolean }[];
};
export type MarketTrackView = {
  title: string;
  craft: string | null;
  status: MarketOrderStatus;
  madeBy: string;
};
export type MarketAssociationOption = {
  id: string;
  name: string;
  region: string;
  crafts: string[];
  rating: number | null;
};
export type MarketCounts = {
  requests: number;
  finance: number;
  organizations: number;
  orders: number;
  cart: number;
  // An artisane: orders waiting for her answer. An association: open danger alerts.
  work: number;
  alerts: number;
};
export type MarketNotificationsView = {
  unread: number;
  items: { id: string; title: string; link: string; at: string; unread: boolean }[];
};
