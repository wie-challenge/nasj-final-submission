import { ASSISTANT_MAX_SPEAK_CHARS, type AssistantSpeechView } from '@nasj/contracts';
import { apiFetch } from './api';

// Voice output for Nasouj: one answer read aloud. The MP3 is kept in this tab only (an object
// URL per answer), so listening again costs nothing; it is never saved with the conversation.

export type SpeakProblem = 'SPEAK_UNAVAILABLE' | 'SPEAK_LIMIT';

export const speechSupported = () =>
  typeof window !== 'undefined' && typeof Audio !== 'undefined' && typeof URL !== 'undefined';

/** The text that will be read: the answer, shortened to the limit at a word boundary. */
export function speakableText(text: string): string {
  const clean = text.replace(/\s+/g, ' ').trim();
  if (clean.length <= ASSISTANT_MAX_SPEAK_CHARS) return clean;
  const cut = clean.slice(0, ASSISTANT_MAX_SPEAK_CHARS);
  const space = cut.lastIndexOf(' ');
  return space > ASSISTANT_MAX_SPEAK_CHARS * 0.8 ? cut.slice(0, space) : cut;
}

// Derja in Latin letters uses digits for Arabic sounds ("3aslema", "7aja", "ba9i"). No voice
// reads it well, so the Listen button is hidden for such answers.
const ARABIC = /[\u0600-\u06ff]/;
const ARABIZI = /\b[a-z]*[a-z][2-9][a-z]+\b|\b[3579][a-z]{2,}\b/gi;
export function isLatinDerja(text: string): boolean {
  if (ARABIC.test(text)) return false;
  return (text.match(ARABIZI) ?? []).length >= 2;
}

export function base64ToBlob(base64: string, mime: string): Blob {
  const binary = atob(base64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
  return new Blob([bytes], { type: mime });
}

/** Asks for one answer as speech; the result is an object URL the caller must revoke. */
export async function speakAnswer(
  text: string,
): Promise<{ url: string } | { problem: SpeakProblem }> {
  const speakable = speakableText(text);
  if (!speakable) return { problem: 'SPEAK_UNAVAILABLE' };
  try {
    const { audio, mime } = await apiFetch<AssistantSpeechView>('/api/v1/assistant/speak', {
      method: 'POST',
      body: { text: speakable },
      timeoutMs: 30000,
    });
    return { url: URL.createObjectURL(base64ToBlob(audio, mime)) };
  } catch (error) {
    const code = (error as { detail?: { code?: string } }).detail?.code;
    if (code === 'SPEAK_LIMIT') return { problem: 'SPEAK_LIMIT' };
    return { problem: 'SPEAK_UNAVAILABLE' };
  }
}
