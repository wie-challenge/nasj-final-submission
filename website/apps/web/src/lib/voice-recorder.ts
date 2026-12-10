import {
  ASSISTANT_MAX_VOICE_SECONDS,
  ASSISTANT_VOICE_RATE,
  type AssistantTranscriptView,
} from '@nasj/contracts';
import { apiFetch } from './api';

// Voice input for Nasouj. Browsers record WebM (Chrome, Firefox) or MP4 (Safari); the speech
// models want WAV, so the recording is decoded and resampled here to PCM 16-bit, mono, 16 kHz.
// The audio is sent once to be turned into text and is not stored anywhere.

export type VoiceProblem = 'MIC_BLOCKED' | 'NOT_HEARD' | 'VOICE_UNAVAILABLE' | 'VOICE_LIMIT';

/** PCM 16-bit mono WAV from samples in [-1, 1]. */
export function encodeWav(samples: Float32Array, rate = ASSISTANT_VOICE_RATE): ArrayBuffer {
  const out = new DataView(new ArrayBuffer(44 + samples.length * 2));
  const text = (at: number, value: string) => {
    for (let i = 0; i < value.length; i++) out.setUint8(at + i, value.charCodeAt(i));
  };
  text(0, 'RIFF');
  out.setUint32(4, 36 + samples.length * 2, true);
  text(8, 'WAVEfmt ');
  out.setUint32(16, 16, true);
  out.setUint16(20, 1, true); // PCM
  out.setUint16(22, 1, true); // mono
  out.setUint32(24, rate, true);
  out.setUint32(28, rate * 2, true);
  out.setUint16(32, 2, true);
  out.setUint16(34, 16, true);
  text(36, 'data');
  out.setUint32(40, samples.length * 2, true);
  samples.forEach((sample, i) => {
    const clamped = Math.max(-1, Math.min(1, sample));
    out.setInt16(44 + i * 2, clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff, true);
  });
  return out.buffer;
}

export function toBase64(buffer: ArrayBuffer): string {
  const bytes = new Uint8Array(buffer);
  let binary = '';
  for (let i = 0; i < bytes.length; i += 0x8000)
    binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(binary);
}

export const voiceSupported = () =>
  typeof window !== 'undefined' &&
  typeof MediaRecorder !== 'undefined' &&
  !!navigator.mediaDevices?.getUserMedia &&
  typeof OfflineAudioContext !== 'undefined';

/** Starts recording; call stop() to get the WAV. The microphone is released on stop. */
export async function startRecording() {
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true },
  });
  const recorder = new MediaRecorder(stream);
  const chunks: Blob[] = [];
  recorder.ondataavailable = (event) => {
    if (event.data.size) chunks.push(event.data);
  };
  const stopped = new Promise<Blob>((resolve) => {
    recorder.onstop = () => resolve(new Blob(chunks, { type: recorder.mimeType }));
  });
  recorder.start();
  const release = () => {
    for (const track of stream.getTracks()) track.stop();
  };
  return {
    /** Stops and returns a 16 kHz mono WAV, at most 30 seconds. */
    async stop(): Promise<ArrayBuffer> {
      if (recorder.state !== 'inactive') recorder.stop();
      release();
      const blob = await stopped;
      const context = new AudioContext();
      try {
        const decoded = await context.decodeAudioData(await blob.arrayBuffer());
        const seconds = Math.min(decoded.duration, ASSISTANT_MAX_VOICE_SECONDS);
        const offline = new OfflineAudioContext(
          1,
          Math.max(1, Math.ceil(seconds * ASSISTANT_VOICE_RATE)),
          ASSISTANT_VOICE_RATE,
        );
        const source = offline.createBufferSource();
        source.buffer = decoded;
        source.connect(offline.destination);
        source.start();
        const rendered = await offline.startRendering();
        return encodeWav(rendered.getChannelData(0));
      } finally {
        void context.close();
      }
    },
    /** Stops without sending anything. */
    cancel() {
      if (recorder.state !== 'inactive') recorder.stop();
      release();
    },
  };
}

/** Sends one recording to be turned into text. */
export async function transcribeVoice(
  wav: ArrayBuffer,
  language: 'en' | 'fr' | 'ar',
  // Only when the user chose the language: speech recognition then stops guessing it.
  force = false,
): Promise<{ text: string } | { problem: VoiceProblem }> {
  try {
    const { text } = await apiFetch<AssistantTranscriptView>('/api/v1/assistant/transcribe', {
      method: 'POST',
      body: { language, ...(force ? { force: true } : {}), audio: toBase64(wav) },
      timeoutMs: 30000,
    });
    return text.trim() ? { text: text.trim() } : { problem: 'NOT_HEARD' };
  } catch (error) {
    const code = (error as { detail?: { code?: string } }).detail?.code;
    if (code === 'VOICE_REJECTED') return { problem: 'NOT_HEARD' };
    if (code === 'VOICE_LIMIT') return { problem: 'VOICE_LIMIT' };
    return { problem: 'VOICE_UNAVAILABLE' };
  }
}
