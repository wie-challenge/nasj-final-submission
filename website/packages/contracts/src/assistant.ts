import { z } from 'zod';

export const assistantPersonaSchema = z.enum([
  'PLATFORM_ADMIN',
  'NASJ_OPERATOR',
  'NASJ_COORDINATOR',
  'NASJ_FINANCE',
  'BUYER_REPRESENTATIVE',
  'ASSOCIATION_COORDINATOR',
  'ARTISAN',
]);
export const assistantMessageSchema = z
  .object({
    role: z.enum(['user', 'assistant']),
    content: z.string().trim().min(1).max(2000),
  })
  .strict();
// Files a user attaches to a Nasouj chat: uploaded first, then referenced by id.
export const ASSISTANT_MAX_UPLOAD_BYTES = 4 * 1024 * 1024;
export const assistantUploadMimes = [
  'image/png',
  'image/jpeg',
  'image/webp',
  'application/pdf',
] as const;
export const assistantUploadSchema = z
  .object({
    filename: z.string().trim().min(1).max(120),
    mime: z.enum(assistantUploadMimes),
    base64: z
      .string()
      .min(4)
      .max(4 * Math.ceil(ASSISTANT_MAX_UPLOAD_BYTES / 3))
      .regex(/^[A-Za-z0-9+/]+={0,2}$/),
  })
  .strict();
export type AssistantUploadInput = z.infer<typeof assistantUploadSchema>;
export type AssistantUploadView = { id: string; filename: string; kind: 'image' | 'pdf' };
// Gift idea images (draw_gift_idea): JPEG from the image model, at most 5 per user per day.
export const ASSISTANT_GIFT_IDEA_FILENAME = 'nasouj-gift-idea.jpg';
export const ASSISTANT_MAX_GIFT_IDEAS_PER_DAY = 5;
export const ASSISTANT_MAX_GIFT_IDEA_BYTES = 2 * 1024 * 1024;
export const assistantGiftIdeaSchema = z
  .object({
    base64: z
      .string()
      .min(4)
      .max(4 * Math.ceil(ASSISTANT_MAX_GIFT_IDEA_BYTES / 3))
      .regex(/^[A-Za-z0-9+/]+={0,2}$/),
  })
  .strict();
const uploadId = z.string().regex(/^[a-z0-9]{20,40}$/);
export const assistantChatSchema = z
  .object({
    language: z.enum(['en', 'fr', 'ar']),
    messages: z.array(assistantMessageSchema).min(1).max(10),
    // Attached to the last user message only.
    attachments: z
      .array(z.object({ id: uploadId }).strict())
      .max(3)
      .optional(),
  })
  .strict()
  .refine((v) => v.messages.at(-1)?.role === 'user', 'End with a user message.')
  .refine(
    (v) => v.messages.reduce((n, m) => n + m.content.length, 0) <= 16000,
    'History too large.',
  );
export const assistantRequestSchema = z
  .object({
    version: z.literal(1),
    requestId: z.uuid(),
    deadline: z.number().int().positive(),
    personas: z.array(assistantPersonaSchema).max(6),
    chat: assistantChatSchema,
    // Short-lived signed token for the internal MCP tool endpoint. Only present when
    // ASSISTANT_TOOLS_ENABLED; travels API -> broker -> worker, never to the browser.
    toolToken: z.string().min(20).max(2048).optional(),
    // Checked by the website: owned by this user, not expired. The worker fetches the bytes
    // from /internal/files/:id with the tool token; they never travel through the broker.
    attachments: z
      .array(
        z
          .object({
            id: uploadId,
            kind: z.enum(['image', 'pdf']),
            name: z.string().min(1).max(120),
          })
          .strict(),
      )
      .max(3)
      .optional(),
  })
  .strict();
// Tool names the worker may report in a status event. Must equal the MCP tool names.
// draw_gift_idea (buyers only) is run by the worker, which holds the image model key; the
// website lists it, signs it into the token and stores the result (POST /internal/gift-ideas).
// propose_* (agent mode, companies and associations, ASSISTANT_AGENT_ENABLED) never change
// anything: they check the request and return an action the widget shows as a card for the
// user to confirm.
// get_my_work and the list_* work views serve associations and NASJ staff: small summaries,
// no personal data. get_my_artisane_work is the only tool of a woman artisan: her own orders
// and her own pay.
export const assistantToolNames = [
  'search_products',
  'get_my_cart',
  'list_my_orders',
  'get_order',
  'list_my_notifications',
  'draw_gift_idea',
  'propose_cart_quantity',
  'propose_cancel_order',
  'propose_custom_request',
  'propose_checkout',
  'propose_order_step',
  'propose_open_page',
  'get_my_work',
  'list_my_products',
  'get_artisanes_summary',
  'list_payments_to_check',
  'list_products_to_review',
  'list_organizations_to_review',
  'get_my_artisane_work',
  'propose_my_work_step',
  'propose_help_request',
] as const;
export type AssistantToolName = (typeof assistantToolNames)[number];

// Agent mode: what Nasouj may propose. The widget shows each one as a card; only the user's
// click calls the normal REST endpoint, with their own session and CSRF token, so every
// permission and state check of that endpoint still applies. The AI never writes.
const recordId = z.string().regex(/^[A-Za-z0-9_-]{1,128}$/);
const orderCode = z.string().min(1).max(32);
const orderTitle = z.string().min(1).max(120);
const amount = z.string().regex(/^(0|[1-9]\d{0,8})(\.\d{1,3})?$/);
/** Order steps Nasouj can prepare. Page steps open the order page (they need names or files). */
export const assistantOrderSteps = [
  'accept_price',
  'refuse_price',
  'confirm_delivery',
  'rate',
  'accept_request',
  'decline_request',
  'propose_price',
  'almost_ready',
  'assign_artisanes',
  'send_to_nasj',
  'record_artisane_pay',
] as const;
export type AssistantOrderStep = (typeof assistantOrderSteps)[number];
export const assistantPageSteps: readonly AssistantOrderStep[] = [
  'assign_artisanes',
  'send_to_nasj',
  'record_artisane_pay',
];
export const assistantPages = ['add_product', 'add_artisane', 'billing_details'] as const;
export const assistantActionSchema = z.discriminatedUnion('kind', [
  // PUT /api/v1/market/cart/:productId {quantity}: the cart line becomes this quantity
  // (0 removes it).
  z
    .object({
      kind: z.literal('set_cart_quantity'),
      productId: recordId,
      product: z.string().min(1).max(120),
      quantity: z.number().int().min(0).max(100000),
      inCart: z.number().int().min(0).max(100000),
      pricePerPieceTnd: z.string().max(32),
    })
    .strict(),
  // POST /api/v1/market/orders/:id/cancel {reason}: only while SENT or AWAITING_APPROVAL.
  z
    .object({
      kind: z.literal('cancel_order'),
      orderId: recordId,
      code: orderCode,
      title: orderTitle,
      reason: z.string().trim().min(3).max(1000),
    })
    .strict(),
  // With ideaId, Confirm sends the request with the drawn picture; without, it opens the
  // filled-in form and the buyer adds the photo.
  z
    .object({
      kind: z.literal('custom_request'),
      title: z.string().trim().min(3).max(120),
      description: z.string().trim().min(10).max(2000),
      quantity: z.number().int().min(1).max(100000),
      ideaId: uploadId.optional(),
    })
    .strict(),
  // POST /api/v1/market/cart/checkout {note, neededBy}: sends the whole cart. The card shows
  // every line and the total; the server reads the cart again when the buyer confirms.
  z
    .object({
      kind: z.literal('checkout'),
      lines: z
        .array(
          z
            .object({ product: z.string().min(1).max(120), quantity: z.number().int().min(1) })
            .strict(),
        )
        .min(1)
        .max(10),
      lineCount: z.number().int().min(1).max(1000),
      totalTnd: z.string().max(32),
      neededBy: z.string().date().optional(),
      note: z.string().trim().max(1000).optional(),
    })
    .strict(),
  // One step on one order, sent to that step's own endpoint (see nasouj-action-card.tsx).
  z
    .object({
      kind: z.literal('order_step'),
      step: z.enum(assistantOrderSteps),
      orderId: recordId,
      code: orderCode,
      title: orderTitle,
      reason: z.string().trim().min(3).max(1000).optional(),
      note: z.string().trim().max(1000).optional(),
      totalTnd: amount.optional(),
      artisanPayTnd: amount.optional(),
      stars: z.number().int().min(1).max(5).optional(),
      comment: z.string().trim().max(1000).optional(),
    })
    .strict(),
  // A link to a form that needs files or personal details the AI must not handle.
  z.object({ kind: z.literal('open_page'), page: z.enum(assistantPages) }).strict(),
  // An artisane's own step on her part of an order:
  // POST /api/v1/market/my-work/:orderId/accept | decline {reason} | finish
  z
    .object({
      kind: z.literal('my_work_step'),
      step: z.enum(['accept', 'decline', 'finish']),
      orderId: recordId,
      title: orderTitle,
      dueDate: z.string().date().optional(),
      reason: z.enum(['BUSY', 'SICK', 'OTHER']).optional(),
    })
    .strict(),
  // A help request to NASJ (POST /api/v1/support/cases), when Nasouj could not solve it.
  z
    .object({
      kind: z.literal('help_request'),
      topic: z.enum(['PAY', 'ORDER', 'OTHER']),
      summary: z.string().trim().min(10).max(1000),
    })
    .strict(),
]);
export type AssistantAction = z.infer<typeof assistantActionSchema>;
export const ASSISTANT_MAX_ACTIONS_PER_ANSWER = 3;
const base = { version: z.literal(1), requestId: z.uuid(), seq: z.number().int().min(0).max(4096) };
export const assistantEventSchema = z.discriminatedUnion('type', [
  z.object({ ...base, type: z.literal('delta'), text: z.string().min(1).max(4096) }).strict(),
  // Progress, shown as a short label in the widget: a tool running (with its name) or an
  // attached file being read. Sent only to requests that carried a toolToken, so an older
  // website never receives it.
  z
    .object({
      ...base,
      type: z.literal('status'),
      stage: z.enum(['tool', 'reading']),
      tool: z.enum(assistantToolNames).optional(),
    })
    .strict()
    .refine((e) => (e.stage === 'tool') === (e.tool !== undefined), 'tool only with stage tool'),
  // A gift idea image Nasouj drew (draw_gift_idea), stored as one of the user's uploads.
  // The widget loads it from GET /api/v1/assistant/uploads/:id. Never a product photo.
  z.object({ ...base, type: z.literal('image'), id: uploadId }).strict(),
  // Agent mode: a proposal for the user to confirm (see assistantActionSchema).
  z.object({ ...base, type: z.literal('action'), action: assistantActionSchema }).strict(),
  // Must equal DoneProvider in ai-backend/src/nasj_ai/assistant_v1/schemas.py.
  // primary/fallback: which tier of the model router produced the answer.
  z
    .object({
      ...base,
      type: z.literal('done'),
      provider: z.enum(['fake', 'ollama', 'primary', 'fallback']),
    })
    .strict(),
  z
    .object({
      ...base,
      type: z.literal('error'),
      code: z.enum(['ASSISTANT_UNAVAILABLE', 'ASSISTANT_TIMEOUT']),
    })
    .strict(),
]);
export type AssistantChat = z.infer<typeof assistantChatSchema>;
export type AssistantEvent = z.infer<typeof assistantEventSchema>;

// Voice input: the widget records, converts to WAV (PCM 16-bit, mono, 16 kHz) and sends it to
// be turned into text the user can edit before sending. The audio is never stored.
export const ASSISTANT_VOICE_RATE = 16000;
export const ASSISTANT_MAX_VOICE_SECONDS = 30;
// Header + 30 s of samples, with room for small extra chunks some encoders add.
export const ASSISTANT_MAX_VOICE_BYTES =
  44 + ASSISTANT_VOICE_RATE * 2 * ASSISTANT_MAX_VOICE_SECONDS + 4096;
const base64Of = (bytes: number) =>
  z
    .string()
    .min(64)
    .max(4 * Math.ceil(bytes / 3))
    .regex(/^[A-Za-z0-9+/]+={0,2}$/);
// `language` is a hint; `force` (the user chose English or French in Nasouj's settings) makes
// speech recognition use it instead of detecting the language.
export const assistantTranscribeSchema = z
  .object({
    language: z.enum(['en', 'fr', 'ar']),
    force: z.boolean().optional(),
    audio: base64Of(ASSISTANT_MAX_VOICE_BYTES),
  })
  .strict();
export type AssistantTranscribeInput = z.infer<typeof assistantTranscribeSchema>;
export type AssistantTranscriptView = { text: string };
// API -> broker (queue nasouj.transcribe.v1) -> worker. Personas are not needed: no data access.
export const assistantTranscribeRequestSchema = z
  .object({
    version: z.literal(1),
    requestId: z.uuid(),
    deadline: z.number().int().positive(),
    language: z.enum(['en', 'fr', 'ar']),
    force: z.boolean().optional(),
    audio: base64Of(ASSISTANT_MAX_VOICE_BYTES),
  })
  .strict();
// One reply per request. Must equal the transcript events in ai-backend voice.py.
export const assistantTranscriptEventSchema = z.discriminatedUnion('type', [
  z
    .object({
      ...base,
      type: z.literal('transcript'),
      text: z.string().max(1000),
      provider: z.enum(['elevenlabs', 'omni']),
    })
    .strict(),
  z
    .object({
      ...base,
      type: z.literal('error'),
      code: z.enum(['ASSISTANT_UNAVAILABLE', 'ASSISTANT_TIMEOUT']),
    })
    .strict(),
]);
export type AssistantTranscriptEvent = z.infer<typeof assistantTranscriptEventSchema>;

// Voice output: one of Nasouj's answers read aloud (ElevenLabs). The text and audio are not
// stored; the worker keeps recent audio in memory only, so a replay costs no credits.
export const ASSISTANT_MAX_SPEAK_CHARS = 1500;
// 32 kbps MP3 in base64; must equal MAX_AUDIO_BYTES in ai-backend speech.py.
export const ASSISTANT_MAX_SPEECH_BYTES = 1_000_000;
export const assistantSpeakSchema = z
  .object({ text: z.string().trim().min(1).max(ASSISTANT_MAX_SPEAK_CHARS) })
  .strict();
export type AssistantSpeakInput = z.infer<typeof assistantSpeakSchema>;
export type AssistantSpeechView = { audio: string; mime: 'audio/mpeg' };
// API -> broker (queue nasouj.speak.v1) -> worker.
export const assistantSpeakRequestSchema = z
  .object({
    version: z.literal(1),
    requestId: z.uuid(),
    deadline: z.number().int().positive(),
    text: z.string().min(1).max(ASSISTANT_MAX_SPEAK_CHARS),
  })
  .strict();
// One reply per request. Must equal the speech events in ai-backend speech.py.
export const assistantSpeechEventSchema = z.discriminatedUnion('type', [
  z
    .object({
      ...base,
      type: z.literal('speech'),
      audio: base64Of(ASSISTANT_MAX_SPEECH_BYTES),
      format: z.literal('mp3'),
    })
    .strict(),
  z
    .object({
      ...base,
      type: z.literal('error'),
      code: z.enum(['ASSISTANT_UNAVAILABLE', 'ASSISTANT_TIMEOUT']),
    })
    .strict(),
]);
export type AssistantSpeechEvent = z.infer<typeof assistantSpeechEventSchema>;
