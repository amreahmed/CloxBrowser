import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { createHash } from 'node:crypto';
import { once } from 'node:events';
import { readFileSync } from 'node:fs';
import { cpus, endianness } from 'node:os';
import { fileURLToPath } from 'node:url';
import { fixture } from '../fixtures/rank.mjs';
import '../prototype/policy.js';

const { rankSleep, validateReply } = globalThis.CloxPolicy;
const binary = process.platform === 'win32' ? 'clox-core.exe' : 'clox-core';
const helper = fileURLToPath(new URL(`../build/${binary}`, import.meta.url));
const maxBytes = 256 * 1024;
const maxU32 = 0xffff_ffff;
const warmup = 20;
const samples = 100;

function header(length) {
  const prefix = Buffer.alloc(4);
  prefix[`writeUInt32${endianness()}`](length);
  return prefix;
}

function frame(request) {
  const bytes = Buffer.from(JSON.stringify(request));
  return Buffer.concat([header(bytes.length), bytes]);
}

async function* responses(stdout) {
  let pending = Buffer.alloc(0);
  for await (const chunk of stdout) {
    pending = pending.length ? Buffer.concat([pending, chunk]) : chunk;
    while (pending.length >= 4) {
      const length = pending[`readUInt32${endianness()}`](0);
      assert(length > 0 && length <= maxBytes, 'Invalid reply length');
      if (pending.length < 4 + length) break;
      const reply = JSON.parse(pending.toString('utf8', 4, 4 + length));
      pending = pending.subarray(4 + length);
      yield { reply, bytes: 4 + length };
    }
  }
  assert.equal(pending.length, 0, 'Truncated reply');
}

function checkReplyValidation() {
  const { request, expected } = fixture(20);
  const [first, second, ...rest] = expected.candidates;
  assert.deepEqual(validateReply(request, expected), expected);
  for (const change of [
    { v: 2 }, { epoch: 8 }, { id: 21 },
    { candidates: [second, first, ...rest] },
    { candidates: [first, first, second, ...rest] },
    { candidates: [first, ...rest] },
    { candidates: [{ ...first, rev: first.rev + 1 }, second, ...rest] },
    { candidates: [{ ...first, score: 91 }, second, ...rest] },
    { candidates: [{ id: 21, rev: 1, score: 120 }, ...expected.candidates] },
    { candidates: [{ id: 6, rev: 1, score: 120 }, ...expected.candidates] }, // Playing audio
  ]) {
    assert.throws(() => validateReply(request, { ...expected, ...change }), JSON.stringify(change));
  }
}

async function expectRejection(label, input, keepOpen = false) {
  const child = spawn(helper, [], { timeout: 5000, stdio: ['pipe', 'pipe', 'inherit'] });
  let bytes = 0;
  child.stdout.on('data', chunk => { bytes += chunk.length; });
  child.stdin.write(input);
  if (!keepOpen) child.stdin.end();
  assert.deepEqual(await once(child, 'close'), [1, null], `Expected rejection for ${label}`);
  assert.equal(bytes, 0, `Unexpected reply for ${label}`);
}

async function checkInvalidRequests() {
  const { request } = fixture(20);
  const tab = request.tabs[0];
  const invalid = {
    version: { v: 2 },
    operation: { kind: 'other' },
    extraField: { tabs: [{ ...tab, url: 'unexpected' }] },
    duplicate: { tabs: [tab, { ...tab, rev: 2 }] },
    missingBlockers: { tabs: [{ id: 1, idle: 90, rev: 1 }] },
    negative: { threshold: -1 },
    overflow: { epoch: maxU32 + 1 },
    fractional: { tabs: [{ ...tab, idle: 1.5 }] },
    invalidType: { tabs: [{ ...tab, blockers: null }] },
    tooMany: { tabs: [...fixture(1000).request.tabs, { ...tab, id: 1001 }] },
  };
  for (const [label, change] of Object.entries(invalid)) {
    const value = { ...request, ...change };
    assert.throws(() => rankSleep(value), label);
    await expectRejection(label, frame(value));
  }
  // Reject the length immediately, without waiting for a body or EOF.
  await expectRejection('oversized frame', header(maxBytes + 1), true);
  await expectRejection('malformed JSON', Buffer.concat([header(1), Buffer.from('{')]));
  await expectRejection('truncated header', header(10).subarray(0, 2));
  await expectRejection('truncated body', frame(request).subarray(0, -1));
}

async function checkStream(child, replies) {
  const { request } = fixture(20);
  const maxTab = { id: maxU32, rev: maxU32, idle: maxU32, blockers: 0 };
  const cases = [
    { ...request, tabs: [] },
    { ...request, id: 21, threshold: 0 },
    { ...request, id: 22, tabs: [{ ...maxTab, blockers: 0x8000_0000 }] },
    { ...request, id: maxU32, epoch: maxU32, threshold: maxU32, tabs: [maxTab] },
  ];
  // Split the first header and send multiple messages before reading any replies.
  const stream = Buffer.concat(cases.map(frame));
  child.stdin.write(stream.subarray(0, 2));
  await new Promise(resolve => setTimeout(resolve, 10));
  child.stdin.write(stream.subarray(2));
  for (const item of cases) {
    const { v, id, epoch } = item;
    const candidates = id === maxU32 ? [{ id: maxU32, rev: maxU32, score: maxU32 }] : [];
    const expected = { v, id, epoch, candidates };
    assert.deepEqual(rankSleep(item), expected);
    const { value } = await replies.next();
    assert.deepEqual(value?.reply, expected);
  }
}

function stats(times) {
  times.sort((a, b) => a - b);
  const median = (times[samples / 2 - 1] + times[samples / 2]) / 2;
  const p95 = times[Math.ceil(samples * 0.95) - 1];
  return { medianUs: Number(median.toFixed(3)), p95Us: Number(p95.toFixed(3)) };
}

async function measure(child, replies, count) {
  const { request, expected } = fixture(count);
  const js = [];
  const native = [];
  let replyBytes;
  for (let i = 0; i < warmup + samples; i++) {
    const startJs = performance.now();
    const local = rankSleep(request);
    const jsUs = (performance.now() - startJs) * 1000;
    assert.deepEqual(local, expected);

    const startNative = performance.now();
    child.stdin.write(frame(request));
    const { value } = await replies.next();
    assert(value, 'Helper exited before replying');
    const accepted = validateReply(request, value.reply);
    const nativeUs = (performance.now() - startNative) * 1000;
    assert.deepEqual(accepted, expected);
    replyBytes = value.bytes;
    if (i >= warmup) {
      js.push(jsUs);
      native.push(nativeUs);
    }
  }
  return {
    tabs: count, candidates: expected.candidates.length,
    requestBytes: frame(request).length, replyBytes,
    js: stats(js), bloodRoundTrip: stats(native),
  };
}

checkReplyValidation();
await checkInvalidRequests();
const child = spawn(helper, [], { stdio: ['pipe', 'pipe', 'inherit'], timeout: 30000 });
const closed = once(child, 'close');
const replies = responses(child.stdout);
const results = [];
try {
  await checkStream(child, replies);
  for (const count of [20, 100, 1000]) results.push(await measure(child, replies, count));
  child.stdin.end();
  assert((await replies.next()).done, 'Unrequested response');
  assert.deepEqual(await closed, [0, null], 'Helper failed on clean EOF');
} finally {
  if (child.exitCode === null) child.kill();
}

console.log(JSON.stringify({
  platform: process.platform, arch: process.arch, cpu: cpus()[0].model, node: process.version,
  helperSha256: createHash('sha256').update(readFileSync(helper)).digest('hex'),
  warmup, samples,
  js: 'In-process validation and ranking of prepared records.',
  bloodRoundTrip: 'JSON encoding, native framing, pipes, Blood validation and ranking, reply decoding and JS validation. Excludes process launch and Firefox.',
  bytes: 'UTF-8 payload plus four-byte prefix in each direction.',
  results,
}, null, 2));
