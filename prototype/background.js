"use strict";

const flags = CloxPolicy.blockers;
const sidebars = new Map();
const demos = new Map();
const revisions = new Map();
const pending = new Set();
const refused = new Set();
const threshold = 30;
const ranker = createRanker(lostHelper);
let candidates = new Map();
let generation = 0;
let busy = false;
let scheduled = false;
let failures = 0;
let retryTimer;
let wakeTimer;

function describe(tab) {
  const demo = demos.get(tab.id);
  const idle = demo ? Math.floor((performance.now() - demo.lastUsed) / 60000) : 0;
  const sharing = tab.sharingState;
  let blockers = 0;
  let reason;
  function protect(flag, text) {
    blockers |= flag;
    reason ??= text;
  }

  if (tab.discarded) protect(flags.sleeping, "Sleeping");
  if (tab.audible) protect(flags.audio, "Playing audio");
  if (tab.active) protect(flags.active, "Current tab");
  if (tab.pinned) protect(flags.pinned, "Pinned");
  if (tab.highlighted || tab.splitViewId >= 0) protect(flags.visible, "Selected or in split view");
  if (sharing?.camera || sharing?.microphone || sharing?.screen) protect(flags.capture, "Sharing media");
  if (!demo || demo.url !== tab.url) protect(flags.protected, "Protected · outside demo");
  if (demo?.protection === "audio") protect(flags.audio, "Audio demo · protected");
  if (demo?.protection === "draft") protect(flags.draft, "Draft · protected");
  if (tab.autoDiscardable === false) protect(flags.protected, "Always keep open");
  if (tab.status !== "complete" || tab.incognito !== false || !sharing
      || [tab.active, tab.discarded, tab.pinned, tab.audible, tab.highlighted,
          sharing?.camera, sharing?.microphone].some(value => value !== false)
      || tab.autoDiscardable !== true || tab.splitViewId !== -1) {
    protect(flags.unknown, "Waiting for tab details");
  }

  const record = { id: tab.id, rev: revisions.get(tab.id) ?? 0, idle, blockers };
  if (pending.has(tab.id)) reason = "Putting to sleep…";
  else if (refused.has(tab.id)) reason = "Firefox kept this tab open";
  else if (!reason) reason = idle < threshold ? "Recently used" : `Demo · ${idle} min idle`;
  return { tab, record, reason };
}

function publish(rows, status) {
  for (const [port, windowId] of sidebars) {
    const tabs = rows.filter(row => row.tab.windowId === windowId).map(({ tab, record, reason }) => ({
      id: tab.id, rev: record.rev, title: tab.title, active: tab.active,
      sleeping: tab.discarded, pending: pending.has(tab.id), reason,
      eligible: candidates.get(tab.id) === record.rev,
    }));
    port.postMessage({ type: "state", status, engine: ranker.engine ?? "Blood", tabs });
  }
}

function lostHelper() {
  candidates.clear();
  failures++;
  clearTimeout(retryTimer);
  if (failures <= 3 && sidebars.size) {
    retryTimer = setTimeout(() => {
      retryTimer = undefined;
      refresh();
    }, 250 * 2 ** (failures - 1));
  }
  refresh();
}

function refresh() {
  generation++;
  if (scheduled || busy || !sidebars.size) return;
  scheduled = true;
  setTimeout(update, 0);
}

// Keep at most one request in flight and coalesce changes into a fresh query.
async function update() {
  scheduled = false;
  if (!sidebars.size) return;
  busy = true;
  const snapshot = generation;
  try {
    const windows = new Set(sidebars.values());
    const tabs = await browser.tabs.query({});
    if (snapshot !== generation) return;
    const rows = tabs.filter(tab => tab.incognito === false && windows.has(tab.windowId)).map(describe);
    if (retryTimer || failures > 3 || rows.length > 1000) {
      candidates.clear();
      publish(rows, "offline");
      return;
    }
    if (!candidates.size) publish(rows, "checking");
    const result = await ranker.rank(rows.map(row => row.record), threshold);
    failures = 0;
    if (snapshot !== generation) return;
    candidates = new Map(result.candidates.map(item => [item.id, item.rev]));
    publish(rows, "ready");
  } catch {
    lostHelper();
  } finally {
    busy = false;
    if (snapshot !== generation) refresh();
  }
}

function invalidate(id) {
  revisions.set(id, ((revisions.get(id) ?? 0) + 1) >>> 0);
  candidates.delete(id);
  refused.delete(id);
  refresh();
}

function used(id) {
  const demo = demos.get(id);
  if (demo) demo.lastUsed = performance.now();
  invalidate(id);
}

async function openDemo(windowId) {
  for (const page of demoPages) {
    const tab = await browser.tabs.create({ windowId, active: false, url: page.url });
    // Only extension-created, read-only demo pages can ever become eligible.
    demos.set(tab.id, { ...page, lastUsed: performance.now() - page.idle * 60000 });
    invalidate(tab.id);
  }
}

async function sleep(port, windowId, id, rev) {
  if (!Number.isInteger(rev) || candidates.get(id) !== rev || pending.has(id)) return;
  pending.add(id);
  try {
    const tab = await browser.tabs.get(id);
    const { record } = describe(tab);
    if (sidebars.get(port) !== windowId || tab.windowId !== windowId
        || candidates.get(id) !== rev || record.rev !== rev
        || record.blockers !== 0 || record.idle < threshold) return;

    candidates.delete(id);
    refresh();
    await browser.tabs.discard(id);
    if (!(await browser.tabs.get(id)).discarded) refused.add(id);
  } catch {
    if (demos.has(id)) refused.add(id);
  } finally {
    pending.delete(id);
    refresh();
  }
}

async function handle(port, message) {
  if (message.type === "init") {
    const win = await browser.windows.get(message.windowId);
    if (win.incognito !== false || !sidebars.has(port)) return;
    sidebars.set(port, win.id);
    if (!wakeTimer) wakeTimer = setInterval(refresh, 60000);
    refresh();
    return;
  }
  const windowId = sidebars.get(port);
  if (windowId == null) return;
  if (message.type === "demo") await openDemo(windowId);
  if (message.type === "retry") {
    clearTimeout(retryTimer);
    retryTimer = undefined;
    failures = 0;
    refresh();
  }
  if (message.type === "select") {
    const tab = await browser.tabs.get(message.id);
    if (tab.windowId === windowId && !tab.incognito) {
      used(tab.id);
      await browser.tabs.update(tab.id, { active: true });
    }
  }
  if (message.type === "sleep") await sleep(port, windowId, message.id, message.rev);
}

browser.runtime.onConnect.addListener(port => {
  if (port.name !== "sidebar" || port.sender.url !== browser.runtime.getURL("sidebar.html")) return;
  sidebars.set(port, null);
  port.onMessage.addListener(message => handle(port, message).catch(refresh));
  port.onDisconnect.addListener(() => {
    sidebars.delete(port);
    candidates.clear();
    if (!sidebars.size) {
      clearInterval(wakeTimer);
      wakeTimer = undefined;
      clearTimeout(retryTimer);
      retryTimer = undefined;
    }
    refresh();
  });
});

browser.tabs.onCreated.addListener(tab => invalidate(tab.id));
browser.tabs.onActivated.addListener(({ tabId, previousTabId }) => {
  if (previousTabId != null) used(previousTabId);
  used(tabId);
});
browser.tabs.onUpdated.addListener((id, change) => {
  const demo = demos.get(id);
  if (demo && change.url && change.url !== demo.url) demos.delete(id);
  invalidate(id);
});
browser.tabs.onMoved.addListener(invalidate);
browser.tabs.onDetached.addListener(used);
browser.tabs.onAttached.addListener(used);
browser.tabs.onRemoved.addListener(id => {
  demos.delete(id);
  revisions.delete(id);
  candidates.delete(id);
  refused.delete(id);
  refresh();
});
