import {
  assistantChatSchema,
  assistantEventSchema,
  ASSISTANT_MAX_ACTIONS_PER_ANSWER,
  ASSISTANT_MAX_UPLOAD_BYTES,
  assistantUploadMimes,
  type AssistantAction,
  type AssistantChat,
  type AssistantToolName,
  type AssistantUploadView,
  type MeView,
} from '@nasj/contracts';
import { apiFetch } from './api';

// What Nasouj is doing before it starts writing: one of its tools, or reading an attached file.
export type AssistantActivity = AssistantToolName | 'reading';

export async function readAssistantStream(
  response: Response,
  onText: (text: string) => void,
  onStatus: (activity: AssistantActivity) => void = () => {},
  onImage: (id: string) => void = () => {},
  onAction: (action: AssistantAction) => void = () => {},
) {
  if (
    response.status === 503 &&
    response.headers.get('content-type')?.startsWith('application/json')
  ) {
    const body: unknown = await response.json().catch(() => null);
    if (
      body &&
      typeof body === 'object' &&
      'code' in body &&
      (body.code === 'ASSISTANT_NOT_CONFIGURED' || body.code === 'ASSISTANT_UNAVAILABLE')
    ) {
      throw new Error('ASSISTANT_GUIDE_FALLBACK');
    }
  }
  if (
    !response.ok ||
    !response.headers.get('content-type')?.startsWith('application/x-ndjson') ||
    !response.body
  )
    throw new Error('ASSISTANT_UNAVAILABLE');
  const reader = response.body.getReader();
  const decoder = new TextDecoder('utf-8', { fatal: true });
  let buffer = '';
  let requestId: string | undefined;
  let seq = 0;
  let length = 0;
  let done = false;
  let actions = 0;
  const line = (text: string) => {
    const event = assistantEventSchema.parse(JSON.parse(text));
    requestId ??= event.requestId;
    if (done || event.requestId !== requestId || event.seq !== seq++)
      throw new Error('INVALID_STREAM');
    // Nothing shown yet (only tool progress): the scripted guide is still the best answer.
    if (event.type === 'error')
      throw new Error(
        length === 0 && event.code === 'ASSISTANT_UNAVAILABLE'
          ? 'ASSISTANT_GUIDE_FALLBACK'
          : event.code,
      );
    if (event.type === 'status') {
      if (length === 0) onStatus(event.stage === 'tool' && event.tool ? event.tool : 'reading');
      return;
    }
    if (event.type === 'done') {
      done = true;
      return;
    }
    if (event.type === 'image') {
      onImage(event.id);
      return;
    }
    if (event.type === 'action') {
      if (++actions > ASSISTANT_MAX_ACTIONS_PER_ANSWER) throw new Error('INVALID_STREAM');
      onAction(event.action);
      return;
    }
    length += event.text.length;
    if (length > 16000) throw new Error('INVALID_STREAM');
    onText(event.text);
  };
  try {
    while (!done) {
      const chunk = await reader.read();
      buffer += decoder.decode(chunk.value, { stream: !chunk.done });
      const lines = buffer.split('\n');
      buffer = lines.pop() ?? '';
      for (const value of lines) {
        if (value.length > 20000) throw new Error('INVALID_STREAM');
        if (value.trim()) line(value);
      }
      if (buffer.length > 20000) throw new Error('INVALID_STREAM');
      if (chunk.done) {
        if (buffer.trim()) line(buffer);
        if (!done) throw new Error('INCOMPLETE_STREAM');
      }
    }
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}

export async function streamAssistant(
  chat: AssistantChat,
  signal: AbortSignal,
  onText: (text: string) => void,
  onStatus?: (activity: AssistantActivity) => void,
  onImage?: (id: string) => void,
  onAction?: (action: AssistantAction) => void,
) {
  assistantChatSchema.parse(chat);
  const { csrfToken } = await apiFetch<MeView>('/api/v1/me');
  signal.throwIfAborted();
  const response = await fetch('/api/v1/assistant/chat', {
    method: 'POST',
    credentials: 'same-origin',
    redirect: 'error',
    cache: 'no-store',
    headers: {
      Accept: 'application/x-ndjson',
      'Content-Type': 'application/json',
      'X-CSRF-Token': csrfToken,
    },
    body: JSON.stringify(chat),
    signal: AbortSignal.any([signal, AbortSignal.timeout(65000)]),
  });
  await readAssistantStream(response, onText, onStatus, onImage, onAction);
}

export type UploadProblem = 'FILE_TOO_LARGE' | 'FILE_TYPE_REJECTED' | 'UPLOAD_FAILED';

const asBase64 = (file: File) =>
  new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(',', 2)[1] ?? '');
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(file);
  });

/** Uploads one photo or PDF for Nasouj to read; the server keeps it for 24 hours. */
export async function uploadAssistantFile(
  file: File,
): Promise<AssistantUploadView | { problem: UploadProblem }> {
  if (file.size > ASSISTANT_MAX_UPLOAD_BYTES) return { problem: 'FILE_TOO_LARGE' };
  const mime = assistantUploadMimes.find((type) => type === file.type);
  if (!mime || file.size === 0) return { problem: 'FILE_TYPE_REJECTED' };
  try {
    return await apiFetch<AssistantUploadView>('/api/v1/assistant/uploads', {
      method: 'POST',
      body: { filename: file.name.slice(0, 120) || 'file', mime, base64: await asBase64(file) },
      timeoutMs: 60000,
    });
  } catch (error) {
    const code = (error as { detail?: { code?: string } }).detail?.code;
    return {
      problem: code === 'FILE_TOO_LARGE' || code === 'FILE_TYPE_REJECTED' ? code : 'UPLOAD_FAILED',
    };
  }
}
