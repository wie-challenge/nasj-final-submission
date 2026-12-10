import assert from 'node:assert/strict';
import { test } from 'node:test';
import { ASSISTANT_MAX_SPEAK_CHARS, assistantSpeakSchema } from '@nasj/contracts';
import { base64ToBlob, isLatinDerja, speakableText } from '../src/lib/nasouj-speech';

test('long answers are shortened at a word, within the server limit', () => {
  const answer = 'كلمة '.repeat(600);
  const text = speakableText(answer);
  assert.ok(text.length <= ASSISTANT_MAX_SPEAK_CHARS);
  assert.ok(text.endsWith('كلمة'));
  assert.equal(assistantSpeakSchema.safeParse({ text }).success, true);
  assert.equal(speakableText('  one\n\ntwo  '), 'one two');
});

test('the MP3 from the server becomes a playable blob', async () => {
  const bytes = Buffer.from([0x49, 0x44, 0x33, 0, 1, 2, 255]);
  const blob = base64ToBlob(bytes.toString('base64'), 'audio/mpeg');
  assert.equal(blob.type, 'audio/mpeg');
  assert.deepEqual(Buffer.from(await blob.arrayBuffer()), bytes);
});

test('Derja written in Latin letters is recognised, other answers are not', () => {
  assert.equal(isLatinDerja('3aslema! Chnowa n7eb n3awnek lyoum?'), true);
  assert.equal(isLatinDerja('Ba9i 3andek commande wa7da.'), true);
  assert.equal(isLatinDerja('Your order NSJ-1008 costs 150 TND for 2 items.'), false);
  assert.equal(isLatinDerja('Votre commande arrive le 12/12, merci.'), false);
  assert.equal(isLatinDerja('عسلامة، 3 commandes'), false);
});
