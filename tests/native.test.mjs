import assert from "node:assert/strict";
import test from "node:test";
import "../prototype/policy.js";
import "../prototype/native.js";

function setup(t) {
  const ports = [];
  globalThis.browser = {
    runtime: {
      connectNative(name) {
        assert.equal(name, "org.clox.core");
        const port = {
          onMessage: { addListener(fn) { port.reply = fn; } },
          onDisconnect: { addListener(fn) { port.lost = fn; } },
          postMessage(request) { port.request = structuredClone(request); },
          disconnect() { port.closed = true; },
          respond() { port.reply(CloxPolicy.rankSleep(port.request)); },
        };
        ports.push(port);
        return port;
      },
    },
  };
  const idleDisconnect = t.mock.fn();
  const ranker = createRanker(idleDisconnect);
  t.after(() => {
    ranker.reset();
    delete globalThis.browser;
  });
  return { ...ranker, ports, idleDisconnect };
}

test("one connection serves multiple snapshots without retaining mutable tab records", async t => {
  const { rank, ports, idleDisconnect } = setup(t);
  const tab = { id: 4, rev: 3, idle: 40, blockers: 0 };
  const first = rank([tab], 30);
  tab.rev++;
  const firstRequest = ports[0].request;
  await assert.rejects(rank([tab], 30), /pending/);
  ports[0].respond();
  assert.deepEqual((await first).candidates, [{ id: 4, rev: 3, score: 40 }]);

  const second = rank([tab], 30);
  assert.equal(ports.length, 1);
  assert.equal(ports[0].request.epoch, firstRequest.epoch);
  assert.notEqual(ports[0].request.id, firstRequest.id);
  ports[0].reply(CloxPolicy.rankSleep(firstRequest));
  await assert.rejects(second, /Stale/);
  assert.equal(ports[0].closed, true);
  assert.equal(idleDisconnect.mock.callCount(), 0);
});

test("launch and warm deadlines retire the port and ignore late events", async t => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const { rank, ports, idleDisconnect } = setup(t);
  const first = rank([], 30);
  t.mock.timers.tick(1999);
  assert.ok(!ports[0].closed);
  t.mock.timers.tick(1);
  await assert.rejects(first, /timed out/);
  assert.equal(ports[0].closed, true);
  const second = rank([], 30);
  assert.notEqual(ports[1].request.epoch, ports[0].request.epoch);
  ports[0].respond();
  ports[0].lost();
  ports[1].respond();
  await second;
  const warm = rank([], 30);
  t.mock.timers.tick(100);
  await assert.rejects(warm, /timed out/);
  assert.equal(idleDisconnect.mock.callCount(), 0);
});

test("disconnects reject pending work or signal an idle failure exactly once", async t => {
  const { rank, ports, idleDisconnect } = setup(t);
  const first = rank([], 30);
  ports[0].lost();
  await assert.rejects(first, /disconnected/);
  assert.equal(idleDisconnect.mock.callCount(), 0);
  const second = rank([], 30);
  ports[1].respond();
  await second;
  ports[1].lost();
  ports[1].lost();
  assert.equal(idleDisconnect.mock.callCount(), 1);
});

test("reset cancels pending work quietly and oversize replies invalidate the port", async t => {
  const { rank, reset, ports, idleDisconnect } = setup(t);
  await assert.rejects(rank([{ id: 1, rev: 1, idle: 90 }], 30), /metadata/);
  assert.equal(ports.length, 0);
  const first = rank([], 30);
  reset();
  ports[0].lost();
  await assert.rejects(first, /cancelled/);
  const second = rank([], 30);
  ports[1].reply({ unexpected: "س".repeat(132000) });
  await assert.rejects(second, /256 KiB/);
  assert.equal(ports[1].closed, true);
  assert.equal(idleDisconnect.mock.callCount(), 0);
});
