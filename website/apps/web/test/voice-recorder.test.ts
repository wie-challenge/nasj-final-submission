import assert from 'node:assert/strict';
import { test } from 'node:test';
import { assistantTranscribeSchema } from '@nasj/contracts';
import { encodeWav, toBase64 } from '../src/lib/voice-recorder';

test('recordings become PCM 16-bit mono 16 kHz WAV, the only format the server accepts', () => {
  const samples = new Float32Array([0, 0.5, -0.5, 2, -2]);
  const wav = Buffer.from(encodeWav(samples));
  assert.equal(wav.toString('latin1', 0, 4), 'RIFF');
  assert.equal(wav.toString('latin1', 8, 16), 'WAVEfmt ');
  assert.equal(wav.readUInt16LE(20), 1); // PCM
  assert.equal(wav.readUInt16LE(22), 1); // mono
  assert.equal(wav.readUInt32LE(24), 16000);
  assert.equal(wav.readUInt16LE(34), 16);
  assert.equal(wav.toString('latin1', 36, 40), 'data');
  assert.equal(wav.readUInt32LE(40), samples.length * 2);
  // Loud samples are clipped, not wrapped around.
  assert.equal(wav.readInt16LE(44 + 3 * 2), 0x7fff);
  assert.equal(wav.readInt16LE(44 + 4 * 2), -0x8000);
});

test('30 seconds fits the upload limit and base64 round-trips', () => {
  const wav = encodeWav(new Float32Array(16000 * 30));
  const audio = toBase64(wav);
  assert.deepEqual(Buffer.from(audio, 'base64'), Buffer.from(wav));
  assert.equal(assistantTranscribeSchema.safeParse({ language: 'ar', audio }).success, true);
});
