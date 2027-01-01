import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { createContext, runInContext } from "node:vm";
import "../prototype/policy.js";

function event() {
  return { addListener(listener) { this.emit = listener; } };
}

async function sidebar() {
  const runtime = { getURL: path => "moz-extension://clox/" + path, onConnect: event() };
  const open = new Map();
  const discarded = [];
  const tabs = {
    onCreated: event(), onActivated: event(), onUpdated: event(), onMoved: event(),
    onDetached: event(), onAttached: event(), onRemoved: event(),
    async query() { return structuredClone([...open.values()]); },
    async get(id) { return structuredClone(open.get(id)); },
    async create(properties) {
      const tab = {
        id: open.size + 1, windowId: 1, status: "complete", incognito: false, active: false,
        pinned: false, highlighted: false, audible: false, discarded: false, autoDiscardable: true,
        splitViewId: -1, sharingState: { camera: false, microphone: false, screen: undefined },
        ...properties,
      };
      open.set(tab.id, tab);
      return tab;
    },
    async discard(id) {
      discarded.push(id);
      if (!tabs.refuse) open.get(id).discarded = true;
    },
  };
  await tabs.create({ url: "https://example.test/", title: "Outside" });
  await tabs.create({ url: "https://private.test/", incognito: true });
  const port = {
    name: "sidebar", sender: { url: runtime.getURL("sidebar.html") },
    onMessage: event(), onDisconnect: event(),
    postMessage(state) { this.state = structuredClone(state); },
  };
  const ranker = {
    async rank(records, threshold) {
      this.records = structuredClone(records);
      if (this.failed) throw new Error("Disconnected");
      return CloxPolicy.rankSleep({ v: 1, kind: "rankSleep", epoch: 1, id: 1, threshold, tabs: records });
    },
  };
  // Step through immediate refreshes without advancing the idle clock or retry timers.
  const jobs = [];
  async function flush() {
    while (jobs.length) await jobs.shift()();
  }
  const context = createContext({
    browser: { tabs, runtime, windows: { get: async id => ({ id, incognito: false }) } },
    CloxPolicy, createRanker: () => ranker, performance: { now: () => 0 },
    setTimeout(fn, delay) {
      if (!delay) jobs.push(fn);
      return fn;
    },
    setInterval: () => 1, clearInterval() {}, clearTimeout() {},
  });
  for (const file of ["demo.js", "background.js"]) {
    const source = readFileSync(new URL("../prototype/" + file, import.meta.url), "utf8");
    runInContext(source, context, { filename: file });
  }
  runtime.onConnect.emit(port);
  await port.onMessage.emit({ type: "init", windowId: 1 });
  await port.onMessage.emit({ type: "demo" });
  await flush();
  const sleep = ({ id, rev }) => port.onMessage.emit({ type: "sleep", id, rev });
  const eligible = port.state.tabs.filter(tab => tab.eligible);
  assert.equal(eligible.length, 2);
  return { port, tabs, open, discarded, sleep, eligible, ranker, flush };
}

test("private tabs stay out of ranking and only idle demo articles can sleep", async () => {
  const { port, discarded, sleep, eligible, ranker, flush } = await sidebar();
  assert.deepEqual(ranker.records.map(row => row.id), [1, 3, 4, 5, 6]);
  assert.deepEqual(port.state.tabs.map(tab => tab.id), [1, 3, 4, 5, 6]);
  assert.deepEqual(eligible.map(tab => tab.id), [3, 4]);
  for (const tab of port.state.tabs) await sleep(tab);
  await flush();
  assert.deepEqual(discarded, [3, 4]);
  assert.deepEqual(port.state.tabs.filter(tab => tab.sleeping).map(tab => tab.id), [3, 4]);
});

test("an old click cannot put a re-ranked tab to sleep", async () => {
  const { tabs, sleep, eligible, discarded, flush, port } = await sidebar();
  const [old] = eligible;
  tabs.onUpdated.emit(old.id, { title: "Changed" });
  await flush();
  const current = port.state.tabs.find(tab => tab.id === old.id);
  assert.equal(current.eligible, true);
  assert.notEqual(current.rev, old.rev);
  await sleep(old);
  assert.deepEqual(discarded, []);
});

test("live tab checks catch audio and navigation before update events arrive", async () => {
  const { open, sleep, eligible, discarded } = await sidebar();
  const [first, second] = eligible;
  open.get(first.id).audible = true;
  open.get(second.id).url = "https://example.test/changed";
  await sleep(first);
  await sleep(second);
  assert.deepEqual(discarded, []);
});

test("a declined discard leaves the tab awake with feedback", async () => {
  const { tabs, port, sleep, eligible, discarded, flush } = await sidebar();
  tabs.refuse = true;
  const [tab] = eligible;
  await sleep(tab);
  await flush();
  assert.deepEqual(discarded, [tab.id]);
  const row = port.state.tabs.find(row => row.id === tab.id);
  assert.equal(row.sleeping, false);
  assert.equal(row.pending, false);
  assert.match(row.reason, /kept this tab open/);
});

test("helper failure invalidates the previous suggestions before retry", async () => {
  const { ranker, tabs, port, sleep, eligible, discarded, flush } = await sidebar();
  ranker.failed = true;
  tabs.onUpdated.emit(1, { title: "Changed" });
  await flush();
  assert.equal(port.state.status, "offline");
  assert.equal(port.state.tabs.some(tab => tab.eligible), false);
  await sleep(eligible[0]);
  assert.deepEqual(discarded, []);
});
