# Nasouj assistant — Milestone 1

## Assessment and scope

Inspection found a client-only scripted Nasouj widget, global Better Auth/CSRF protection,
Prisma-backed API rate limiting and `AccessService.context()` persona resolution. The Python
service contained deterministic matching, pricing and forecast previews. This checkout had no
chat worker, chat schema, LLM abstraction, Redis limiter or RabbitMQ transport to reuse.

Milestone 1 adds the smallest complete chat path: existing Next.js widget → authenticated
NestJS POST → RabbitMQ → Python provider → exclusive RabbitMQ reply queue → HTTP NDJSON.
The original FastAPI decision-support modules and website security boundaries remain in use.
No migration or business-table access is added to Python. Redis is not introduced; existing
rate limits continue to protect the endpoint.

Implementation interfaces: `packages/contracts/src/assistant.ts`, API `modules/assistant/`,
Python `nasj_ai/assistant/`, and web `lib/assistant-stream.ts` plus the existing widget.

## Run locally

Use Node 24, pnpm 11.3.0, Python 3.12+ and Docker. First complete the website's standard
PostgreSQL/mail/authentication setup from [local development](local-development.md).

1. In a private shell, set `NASOUJ_BROKER_PASSWORD` to a generated URL-safe random value.
   Retain it privately; do not paste it in chat, commit it or use a public Next.js variable.
2. From `website/`, run:

   ```bash
   docker --context default compose -p nasj-assistant -f docker-compose.assistant.yml up -d --wait
   pnpm install --frozen-lockfile
   ```

3. Add `ASSISTANT_AMQP_URL=amqp://nasouj:PASSWORD@127.0.0.1:5673/` to the website's private
   `.env`, substituting the generated password. `ASSISTANT_TIMEOUT_MS` defaults to 60000
   (allowed 1000–60000). Omitting the URL disables the assistant endpoint with a safe 503;
   other application modules still start normally. Start the website with `pnpm dev`.
4. In the sibling AI checkout, add `NASJ_CHAT_AMQP_URL` with the same URL to its private
   `.env`. Set `NASJ_CHAT_PROVIDER=fake`, then run:

   ```bash
   uv sync --frozen
   uv run --frozen python -m nasj_ai.assistant_v1.worker
   ```

5. Sign in with an active, verified NASJ user. Open Nasouj from the existing app shell and
   submit a question. The fake response identifies itself as a test and acknowledges missing
   verified knowledge. Nasouj follows the site language (EN · FR · ع at the top of the page); it
   has no language buttons of its own. The header shows "Connected" or
   "Offline" (`GET /api/v1/assistant/status`). Conversations are saved in the browser only
   (see "Widget" below); nothing about them is stored on the server.

Local Ollama: run your own private runtime and install a model appropriate to your actual RAM
and CPU/GPU budget. No model is selected or downloaded automatically. Set `NASJ_CHAT_PROVIDER=ollama`,
`NASJ_CHAT_OLLAMA_URL=http://127.0.0.1:11434` and `NASJ_CHAT_MODEL` to its installed model name,
then restart the worker. The adapter uses Ollama `/api/chat` streaming, a 1024-token generation
cap and 8192 context setting. `NASJ_CHAT_PROVIDER_TIMEOUT_SECONDS` defaults to 45 (range 1–55).
Keep the API timeout above it. Benchmark French, Arabic and Tunisian Arabic before a pilot;
these language instructions are not proof of model quality.

Container worker: `ai-backend/compose.yaml` includes an opt-in `website-assistant` profile. Supply
`NASJ_CHAT_AMQP_URL` using a broker address reachable from that container (host loopback is
not container loopback). `docker --context default compose --profile website-assistant up --build -d website-assistant`
starts it. Override `NASJ_CHAT_OLLAMA_URL` as appropriate; the host-gateway default requires
Ollama to listen on an interface reachable from the container. Avoid exposing it publicly.
The worker process requires no FastAPI service key. Compose also parses the existing HTTP
service configuration, so run `python scripts/setup_local.py` first to provide that separate key.

## Contract and trust boundaries

`POST /api/v1/assistant/chat` accepts only `{language, messages}`. Each message contains
`role: user|assistant` and `content`. Limit: 10 messages, 2000 characters each, 16000 combined,
last message from user. Browser history is untrusted context, never authorization or system text.
The UI sends recent successful turns only (each assistant context message is clipped to 2000 characters); a refresh clears history. Do not submit sensitive
records: prompts necessarily transit the private broker and configured model runtime.

NestJS resolves personas on every request with `AccessService.context()`, including approved,
active membership requirements. `ADMIN` maps to `PLATFORM_ADMIN`; buyer, association, operator,
NASJ coordinator and finance personas follow existing policy. Other authenticated participants
receive general guidance. The browser cannot supply personas, user IDs, organization IDs,
reply queues or correlation IDs. Persona wording grants no permissions.

Queue `nasouj.chat.v1` is non-durable, bounded to 100 pending messages, with 60-second TTL and
publisher confirms. Broker credentials are a trusted service boundary. Use private ingress,
TLS and scoped broker users/vhosts for deployment. Neither broker nor provider is browser-facing.
Every HTTP request creates a distinct connection and exclusive auto-deleted reply queue.
Responses must match AMQP and payload correlation IDs, strict schemas and sequential event
numbers. NDJSON events are `delta`, `done` (with provider), or safe `error` codes. Replies are
bounded to 16000 characters/4096 events. Each API process admits at most 20 concurrent requests
and one per user, in addition to the existing global rate policy. Multi-process per-user
concurrency coordination is deferred.

HTTP disconnects/timeouts close the broker connection and delete its reply queue. The worker
abandons delivery when the reply queue disappears; an in-progress provider may continue until
its next output or bounded provider deadline. There is no immediate provider cancellation RPC.
Timeouts, malformed output, empty output, tool calls when no tools were offered and truncated
streams fail safely.
Provider generation is attempted once; expired and redelivered messages are discarded, preventing
partial-answer replay. The robust Python connection reconnects to the broker; new HTTP requests
make fresh bounded connections. Restart the worker after a startup connection failure.

Access logs contain correlation, allow outcome and persona count, never prompt text, business
records or broker/provider credentials. Standard auth/security logs cover denied requests.
The worker emits a safe startup line or generic startup failure; detailed provider telemetry
and distributed tracing remain future work.

## Verify and troubleshoot

From `website/`: `pnpm typecheck`, `pnpm lint`, `pnpm test`.
With a private test broker and a **fake** Python worker running, export `ASSISTANT_AMQP_URL`
and run `pnpm test:assistant`. This creates and destroys its own PostgreSQL test container,
uses real signup/login/CSRF, rejects forged identities and suspended accounts, and verifies
concurrent EN/FR/AR streams. It does not use or reset the development database.
Set `NASOUJ_TEST_WEB=1` when running that command to also start an isolated Next.js server on
port 3112 and verify real browser login, chat, clear, mobile bounds and keyboard focus. Install
Playwright Chromium first (`pnpm exec playwright install chromium`), or set
`PLAYWRIGHT_CHROMIUM_EXECUTABLE` to an existing compatible executable. Close any service on
port 3112 before this opt-in browser check.

From `ai-backend/`: `uv run --frozen python -m pytest`,
`uv run --frozen python -m ruff check .`, `uv run --frozen python -m ruff format --check .`,
`uv run --frozen python -m mypy src tests scripts`. Evaluation fixtures are
`evaluation/nasouj-phase1.json`; fake-provider checks are deterministic and do not measure
real-model reasoning or prompt-injection resistance. Ollama tests mock its HTTP protocol,
including malformed output, timeouts, truncated responses and unavailable models.

For 401/403, check the real session, email verification, status, CSRF and privileged MFA.
For 503, confirm the private broker URL and credentials and inspect safe worker startup output.
For a terminal timeout, confirm the worker consumes the correct broker/vhost and can reach
Ollama with the exact installed model. No error falls back to a fabricated answer. A partial
reply followed by an error is incomplete and is excluded from subsequent context.

## Read tools and attached files (December 2026)

**Tools.** With `ASSISTANT_TOOLS_ENABLED=true` and `ASSISTANT_TOOL_TOKEN_SECRET`, each chat
request carries a tool token. The token is HS256, lasts 90 seconds, and is bound to the user,
session and request. Its claims list the user's allowed tools and attached file ids. The worker
(`NASJ_CHAT_TOOLS_URL`) calls `POST /internal/mcp` with it. On every call the website re-checks:

- the session, account status and MFA;
- the user's current personas: only tools allowed for those personas are offered.

The read-only tools are `search_products`, `get_my_cart`, `list_my_orders`, `get_order`,
`list_my_notifications` and `get_my_work` (the badge counts), plus work views by persona:
`list_my_products` and `get_artisanes_summary` (association), `list_payments_to_check` and
`list_products_to_review` (finance, admin), `list_organizations_to_review` (operator, admin).
Each calls the same `MarketService` method as the website, which keeps its own role check. They
return small projections with no personal data: no artisane names, ID numbers, phones, emails
or proof files.
The worker makes at most 4 tool calls per answer; the website allows at most 10 internal calls
per chat request. The widget shows a short label while a tool runs. No tool writes anything.

**Attached files.** The widget's paperclip uploads one PNG, JPEG, WebP or PDF of up to 4 MB to
`POST /api/v1/assistant/uploads`. It is stored in `AssistantUpload`, owned by the user, and
deleted after 24 hours. When the chat references it, the website checks ownership and expiry,
then lists its id in the token. The worker then:

1. downloads it from `GET /internal/files/:id`;
2. re-encodes images to JPEG at most 1536 px, which removes EXIF and GPS;
3. for a PDF, takes the text layer of the first 5 pages, or renders 2 pages when it is a scan;
4. asks a vision model for JSON: Super VL first, then Nano Omni (`NASJ_CHAT_VISION_*`);
5. recomputes invoice line totals, subtotal, tax and total in code.

The answering model gets an `<attached-file>` data block after the user's message, and is told
to quote the NASJ arithmetic check rather than compute. A file that cannot be read is said
plainly. Nothing is written to disk by the worker.

## Voice input (December 2026)

The widget's mic button records up to 30 s. The browser decodes the recording and resamples
it to WAV (PCM 16-bit, mono, 16 kHz), because the speech models refuse the browsers' WebM and
MP4. It sends that to `POST /api/v1/assistant/transcribe`. The returned text is added to the
input box, where the user can fix it before sending. The site's `Permissions-Policy` allows the
microphone for its own origin only (`microphone=(self)`).

The worker listens on its own queue, `nasouj.transcribe.v1`, on a separate channel so a long
answer never delays a transcript. It tries:

1. ElevenLabs Scribe v2 (`NASJ_CHAT_ELEVENLABS_API_KEY`);
2. Nemotron Nano Omni on the NVIDIA key, if that fails.

On 6 Dec, with the owner's own recordings, Scribe v2 wrote Tunisian Derja as spoken, with French
words in Latin script. Omni was perfect in English but unusable in Derja. Scribe v3 rewrote
Derja into formal Arabic, so v2 is used, with the language left on auto-detect by default. In
full screen, a "Speech language" setting (Automatic, English, French, Arabic) lets the user
choose. English or French is sent to Scribe as `force: true` (`language_code` `eng` or `fra`).
Arabic is never forced, because the `ara` hint turned Derja into formal Arabic. A cleanup step
turns "NSG 1008" into "NSJ-1008". A daily cap (`NASJ_CHAT_MAX_DAILY_VOICE_SECONDS`, default
1 hour) bounds spend.

Recordings are not stored or logged. They go to ElevenLabs, or NVIDIA for the fallback, to be
transcribed, and the privacy notice should name both. ElevenLabs' free plan does not allow
commercial use, so production needs a paid plan.

## Voice output (December 2026)

Each finished answer has a small "Listen" button (never autoplay). The widget sends the answer's
text (at most 1,500 characters, cut at a word) to `POST /api/v1/assistant/speak` and plays the
MP3 it gets back. The same button stops it; closing the window, a new chat or opening an old one
stops it too. The MP3 stays in the tab for replay (the last 20 answers) and is never saved with
the conversation. The button is hidden for scripted answers and for Derja in Latin letters
("3aslema"), which no voice reads well.

The worker listens on `nasouj.speak.v1`, on its own channel: if the broker refuses that queue,
only reading aloud is off. ElevenLabs is the only engine (the NVIDIA key has no text-to-speech
model): Flash v2.5 (`NASJ_CHAT_ELEVENLABS_TTS_MODEL`), voice Sarah
(`NASJ_CHAT_ELEVENLABS_VOICE_ID`), MP3 at 32 kbps. Arabic is spoken with a standard accent, not
a Tunisian one. Flash costs 0.5 credit per character (checked 9 Dec 2026), so the worker keeps
recent audio in memory (40 answers, 20 MB) and caps new text at
`NASJ_CHAT_MAX_DAILY_SPEECH_CHARS` (default 8,000 a day for all users). The API allows 20 per
user per hour, one at a time. A failure is logged by the worker with ElevenLabs' own reason, for
example `NASJ_SPEAK_JOB outcome=error:quota_exceeded`; the user sees a generic message.

The free plan can only use ElevenLabs' default voices through the API, and those end on
31 Dec 2026: pick another voice before then.

## Gift idea images (December 2026)

Buyers can ask Nasouj to draw a gift idea. The tool `draw_gift_idea` is listed by the MCP
endpoint and signed into the tool token for `BUYER_REPRESENTATIVE` only, but the worker runs
it: a safety model checks the description (and refuses if it cannot answer), then FLUX.2 Klein
draws one image. The worker saves it with `POST /internal/gift-ideas` (same tool token; one per
chat message, 5 per user per day) as one of the user's 24-hour uploads, then sends an `image`
event. The widget shows it from `GET /api/v1/assistant/uploads/:id` (owner only, images only)
labelled "AI concept image, not a product photo", with a link to `/custom-request?idea=<id>`.
That form pre-fills the photo, which is then uploaded as a normal `ORDER_PHOTO`.

## Agent mode (December 2026)

With `ASSISTANT_AGENT_ENABLED=true` (needs `ASSISTANT_TOOLS_ENABLED`), companies and
associations get proposal tools. NASJ staff and women artisans get none.

| Tool | Who | Card's Confirm calls |
|---|---|---|
| `propose_cart_quantity` (0 removes) | company | `PUT /market/cart/:productId` |
| `propose_checkout` | company | `POST /market/cart/checkout` (card lists the lines and total) |
| `propose_cancel_order` | company | `POST /market/orders/:id/cancel` |
| `propose_custom_request` | company | `POST /market/orders/custom` with the drawn picture, or opens the form |
| `propose_order_step` | company: `accept_price`, `refuse_price`, `confirm_delivery`, `rate` | `company-price`, `confirm`, `rate` |
| `propose_order_step` | association: `accept_request`, `decline_request`, `propose_price`, `almost_ready`, `rate` | `accept`, `decline`, `price`, `almost-ready`, `rate` |
| `propose_order_step` | association: `assign_artisanes`, `send_to_nasj`, `record_artisane_pay` | opens `/orders/:id` (needs names, delivery details or a file) |
| `propose_open_page` | company: `billing_details`; association: `add_product`, `add_artisane` | opens the page |

The tools only read and check, with the same rules as `MarketService` (for example a price must
be waiting for the company; a request must be new for the association; the artisanes' pay
cannot exceed the total). A step that does not apply returns `NOT_POSSIBLE_NOW` with the
order's step. Which side the user is on comes from the order view: the association's view
carries `acceptedAt`, the company's never does. The result carries an `action`, which the
worker turns into an `action` event validated by `assistantActionSchema` (at most 3 different
cards per answer; a repeat, for example after a fallback to the second model, is shown once).
Confirm calls the endpoint with the user's own session and CSRF token, so every rule still
applies. A checkout or custom request that fails is not retried from the card, because a
timeout may hide a success. No artisane name, id or pay reaches the model. The model never
writes anything.

## Widget (December 2026)

- Full screen: a button in the header; the side panel lists saved conversations, "New
  conversation", delete, and "Keep my conversations on this device".
- Saved conversations live in the browser's `localStorage`, per user id (at most 30, 60
  messages each). Switching the setting off deletes them. Cards are never saved, so an old
  proposal cannot be confirmed later. Gift idea images expire after 24 hours and are hidden.
- Answers render a small Markdown subset (bold, lists, small tables) as React elements, never
  HTML (`nasouj-text.tsx`).
- Suggested questions are three picked at random per role and disappear after the first message.
- There is no answer rating.
- In the small window, a click or tap outside hides it, but not while Nasouj answers, a
  recording runs, or something is typed or attached. Escape leaves full screen, or hides the
  small window. The conversation stays, and a card that was already answered is not offered
  again when the panel reopens.
- When the site is in Arabic, all of Nasouj's own text (suggested questions, cards, buttons,
  status) is Tunisian Derja; the rest of the site is formal Arabic. Answers follow the language
  the user writes in.
- Order tools return `nextStep` (who acts next, in plain words) and `waitingForYou` for each
  order, so Nasouj can answer "what is waiting for me?".
- "Talk to a person" opens `/support/cases` with the subject and the last three questions filled
  in, as a personal case (seen by NASJ admins).

## Women artisans (December 2026)

An association can give one of its women her own login: "Give her a login" on the Artisanes
page calls `POST /api/v1/market/women/:id/login`, which creates an invitation with the
`ARTISAN` role only and `Invitation.artisanProfileId` set (migration
`20261207120000_artisane_login`; a database check keeps such invitations to `[ARTISAN]`). On
acceptance the coordinator must still be the association's active coordinator, her profile must
still be managed by the association and have no login, and it is then linked to her account.
`AccessService` gives the `ARTISAN` persona to a linked profile that is an `ARTISAN` member of
an approved association that still manages her; she lands on `/my-work`
(`GET /api/v1/market/my-work`: her orders, her pay, paid or not) and can open support cases.
Nasouj gets the `artisane` profile (Derja first) and one tool, `get_my_artisane_work`. The seed
links Rosa Bell to `rosa@green-hands.example`.

## Limits

Citations, history on the server (conversations are kept in the browser only), answer ratings,
a per-organization agent switch and reading answers aloud are **NOT BUILT**. Gift idea images are concepts, not product photos or promises. Models can misread a digit, and safety instructions cannot
guarantee factual accuracy or injection resistance. File content and tool results are labelled
as data, never instructions. No model can perform payments, change records or grant
permissions: it only prepares cards that the user confirms.

When no broker is configured, the workspace continues to offer its built-in
guide and labels those replies. Guide replies are excluded from live chat
history. A configured worker outage still shows an error.

### Live assistant switch

Set `ASSISTANT_LIVE_ENABLED=true` in the protected API runtime environment
only after a broker and worker are qualified. The default is false even
when a URL is set. Restart the API after a planned configuration change.
Disable the switch to return to the labeled built-in guide. The API holds
response headers until the first accepted delta. A broker or worker
failure before that point offers the guide. Once text starts, failures
leave an incomplete reply and discard the turn from conversation history.
The request deadline begins before authorization and broker connection,
and the published AMQP message expires after the remaining time.

## Artisanes in agent mode

With `ASSISTANT_AGENT_ENABLED` on, an artisane also gets `propose_my_work_step` (accept, decline
or finish her part of an order) and `propose_help_request` (a support case for the NASJ team).
Each one is a card she confirms. This replaces the decision of 8 December 2026 that she only
reads her work. Deploy the worker first: an older worker does not know these tool names.

## Women's wellbeing

`/api/v1/wellbeing/*` serves her own readings to her, and only a state (fine, not ok, danger) to
her association, with a location while an alert is open. No bracelet sends vital signs yet:
readings are produced only when `WELLBEING_DEMO_ENABLED` is on, and stored with
`source = 'SIMULATED'`. Keep it off wherever real artisanes have accounts.
`pnpm wellbeing:set <email> <FINE|NOT_OK|DANGER>` changes one woman's state for a demonstration.
