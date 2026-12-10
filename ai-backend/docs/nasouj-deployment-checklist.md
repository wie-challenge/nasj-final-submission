# Nasouj assistant: server checklist for the infrastructure owner

What the server needs so the live assistant works with everything built up to 7 Dec 2026: tools, files, voice input, gift images, agent mode and the women artisans' accounts. Everything here was checked against the code; the setting names are the ones the code reads.

## 0. Order of deployment

Both sides validate messages strictly. The website now sends a new persona (`ARTISAN`) and can offer a new tool (`get_my_artisane_work`) that an older worker rejects.

1. Deploy the **worker** first: push `ai-backend` to `main`, and the usual CI deploy installs it. The new worker also accepts the old website's messages.
2. Then deploy the **website**, including its migrations.

The queue name stays `nasouj.chat.v1`.

## 1. Website database migrations

Two new migrations, both additive (no data is changed or removed):

| Migration | What it adds |
|---|---|
| `20261206190000_assistant_uploads` | Table `AssistantUpload`: photos and PDFs attached in a chat, and gift idea images. Rows expire after 24 hours. |
| `20261207120000_artisane_login` | Column `Invitation.artisanProfileId`, with an index, a foreign key and a check that such an invitation can only grant the `ARTISAN` role. |

Apply them with the usual website deploy step (`prisma migrate deploy`).

## 2. Website settings (NestJS)

| Setting | Value | Notes |
|---|---|---|
| `ASSISTANT_LIVE_ENABLED` | `true` | Already exists. Turns on the live assistant. |
| `ASSISTANT_AMQP_URL` | existing broker URL | Unchanged. |
| `ASSISTANT_TIMEOUT_MS` | `60000` | Unchanged. The worker stops at 55 s, inside this limit. |
| `ASSISTANT_TOOLS_ENABLED` | `true` | New. Lets Nasouj read the user's own data through the internal tool endpoint. |
| `ASSISTANT_TOOL_TOKEN_SECRET` | random, 48 characters or more | New and secret. Signs the 90-second tool tokens. Generate it with `openssl rand -base64 48`. The worker does **not** need it. |
| `ASSISTANT_AGENT_ENABLED` | `false` for now | New. Lets buyers get "confirm" cards (cart quantity, cancel order, custom request). The user will decide whether to turn it on. Needs `ASSISTANT_TOOLS_ENABLED=true`. |

## 3. Worker settings (prefix `NASJ_CHAT_`)

Put them wherever `nasj-ai-worker.service` reads its environment. Secrets go in its credentials, never in the repository.

| Setting | Value | Notes |
|---|---|---|
| `NASJ_CHAT_AMQP_URL` | existing broker URL | Unchanged. |
| `NASJ_CHAT_PROVIDER` | `openai_compatible` | NVIDIA. `fake` gives scripted answers only. |
| `NASJ_CHAT_API_BASE_URL` | `https://integrate.api.nvidia.com/v1` | Default. |
| `NASJ_CHAT_API_KEY` | NVIDIA key | Secret. The user hands it over and will rotate it after the competition. |
| `NASJ_CHAT_MODEL` | `nvidia/nemotron-3-ultra-550b-a55b` | Main model. |
| `NASJ_CHAT_FALLBACK_MODEL` | `nvidia/nemotron-3.5-super-vl-120b-a12b` | Used when the main model is slow or down. |
| `NASJ_CHAT_PROVIDER_TIMEOUT_SECONDS` | `55` | New default (was 45). The whole answer must stay below the website's 60 s. |
| `NASJ_CHAT_TOOLS_URL` | `http://127.0.0.1:3001/internal/mcp` | The website API on the same host. Must end in `/internal/mcp`. Files (`/internal/files/…`) and gift images (`/internal/gift-ideas`) use the same address. |
| `NASJ_CHAT_VISION_MODEL` | `nvidia/nemotron-3.5-super-vl-120b-a12b` | Default. Reads attached photos and PDFs. |
| `NASJ_CHAT_VISION_FALLBACK_MODEL` | `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning` | Default. |
| `NASJ_CHAT_ELEVENLABS_API_KEY` | ElevenLabs key, or empty | Secret. Voice input in Derja. Without it, voice falls back to an NVIDIA model that is poor at Derja. The free plan does not allow commercial use. |
| `NASJ_CHAT_ELEVENLABS_STT_MODEL` | `scribe_v2` | Default. |
| `NASJ_CHAT_MAX_DAILY_VOICE_SECONDS` | `3600` | Default. Daily audio cap for all users. |
| `NASJ_CHAT_ELEVENLABS_TTS_MODEL` | `eleven_flash_v2_5` | Default. Reading answers aloud, 0.5 credit per character. |
| `NASJ_CHAT_ELEVENLABS_VOICE_ID` | `EXAVITQu4vr4xnSDxMaL` (Sarah) | Default. Free plans can use only default voices; they end on 31 Dec 2026. |
| `NASJ_CHAT_MAX_DAILY_SPEECH_CHARS` | `8000` | Default. Daily cap of characters read aloud for all users (cached replays are free). |
| `NASJ_CHAT_IMAGE_URL` | `https://ai.api.nvidia.com/v1/genai/black-forest-labs/flux.2-klein-4b` | Default. Gift idea images (FLUX.2 Klein). Empty turns drawing off. |
| `NASJ_CHAT_IMAGE_SAFETY_MODEL` | `nvidia/llama-3.1-nemotron-safety-guard-8b-v3` | Default. Checks each description before drawing; if it cannot answer, nothing is drawn. |
| `NASJ_CHAT_MAX_DAILY_IMAGES` | `100` | Default. Daily image cap for all users (the website also caps 5 per buyer). |
| `NASJ_CHAT_IMAGE_SAFETY_TIMEOUT_SECONDS` | `6` | New. Time limit for the safety check. |
| `NASJ_CHAT_IMAGE_TIMEOUT_SECONDS` | `22` | Changed meaning: now the time limit for the image alone. |
| `NASJ_CHAT_TOOL_ROUND_SECONDS` | `40` | New. How long the worker waits while a tool runs. |

The worker refuses to start if the drawing limits do not fit: safety (6) + image (22) + tool timeout (10) must be at most the tool round (40), and the tool round must be below the provider timeout (55). With the defaults above it starts.

## 4. Network

- Outbound HTTPS from the worker to `integrate.api.nvidia.com` and `ai.api.nvidia.com`, and to `api.elevenlabs.io` if voice is on.
- Worker to the website API on `127.0.0.1:3001` (the `/internal/*` paths).
- `/internal/*` must **stay private**. Today nginx and the Next.js rewrite forward only `/api/*`, so do not add a rule that forwards `/internal`.
- The website's mail delivery must work: women artisans receive their login invitation by email.

## 5. After deployment

1. Check that the worker is running and consuming: `sudo systemctl status nasj-ai-worker.service`, then `rabbitmqctl list_queues -p nasj-website name messages consumers` (`nasouj.chat.v1` should show one consumer).
2. The worker logs one line per answer, `NASJ_ASSISTANT_JOB outcome=…`, without any chat content.
3. Ask the user to check by eye in the browser:
   - a chat as a buyer, including a gift drawing;
   - an attached photo;
   - an association giving a woman a login, and her "My work" page.

## 6. Rollback

- **Worker:** the usual release switch in `ai-deployment-runbook.md`, section 4.
- **Website:** both migrations are additive, so an older website runs on the new database.
- **Quick switch-off without a deploy:**
  - `ASSISTANT_LIVE_ENABLED=false` turns the live assistant off;
  - `ASSISTANT_TOOLS_ENABLED=false` keeps the chat but removes data access;
  - `ASSISTANT_AGENT_ENABLED=false` removes the confirm cards.
