import test from 'node:test';
import assert from 'node:assert/strict';
import {streamAnswer, restoreComposerQuestion} from './streaming.js';

test('cancellation recovery preserves a newly typed draft and restores only unsaved submissions', () => {
  const saved = [{role:'user', content:'original'}, {role:'assistant', content:'final answer'}];
  assert.equal(restoreComposerQuestion('next question', 'original', []), 'next question');
  assert.equal(restoreComposerQuestion('next question', 'original', saved), 'next question');
  assert.equal(restoreComposerQuestion('', 'original', []), 'original');
  assert.equal(restoreComposerQuestion('', 'original', saved), '');
});

test('stream handles split UTF-8 and a final event without a trailing newline', async () => {
  const originalFetch = globalThis.fetch;
  const bytes = new TextEncoder().encode('{"type":"token","text":"café"}\n{"type":"final","answer":"café"}');
  globalThis.fetch = async () => new Response(new ReadableStream({start(controller) {
    for (const byte of bytes) controller.enqueue(Uint8Array.of(byte));
    controller.close();
  }}));
  const events = [];
  try {
    const result = await streamAnswer('', '/test', {}, new AbortController(), event => events.push(event));
    assert.equal(result.answer, 'café');
    assert.deepEqual(events.map(event => event.type), ['token', 'final']);
  } finally { globalThis.fetch = originalFetch; }
});

test('an interrupted stream never promotes its provisional answer', async () => {
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async () => new Response('{"type":"token","text":"draft"}\n');
  try {
    await assert.rejects(streamAnswer('', '/test', {}, new AbortController(), () => {}), /before finalization/);
  } finally { globalThis.fetch = originalFetch; }
});
