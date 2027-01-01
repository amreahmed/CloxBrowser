"use strict";

globalThis.CloxPolicy = (() => {
  const blockers = Object.freeze({
    active: 1, audio: 2, sleeping: 4, pinned: 8, call: 16, draft: 32, private: 64,
    visible: 128, capture: 256, transfer: 512, protected: 1024, unknown: 2048,
    pictureInPicture: 4096,
  });

  function uint(value) {
    return Number.isInteger(value) && value >= 0 && value <= 0xffff_ffff;
  }

  function fields(object, count) {
    return object && typeof object === "object" && !Array.isArray(object)
      && Object.keys(object).length === count;
  }

  function validateRequest(request) {
    if (!fields(request, 6) || request.v !== 1 || request.kind !== "rankSleep"
        || !uint(request.id) || !uint(request.epoch) || !uint(request.threshold)
        || !Array.isArray(request.tabs) || request.tabs.length > 1000) {
      throw new Error("Invalid ranking request");
    }
    const tabs = new Map();
    for (const tab of request.tabs) {
      if (!fields(tab, 4) || !uint(tab.id) || tabs.has(tab.id)
          || !uint(tab.rev) || !uint(tab.idle) || !uint(tab.blockers)) {
        throw new Error("Invalid tab metadata");
      }
      tabs.set(tab.id, tab);
    }
    return tabs;
  }

  function eligible(tab, threshold) {
    return threshold > 0 && tab.blockers === 0 && tab.idle >= threshold;
  }

  function compare(a, b) {
    return b.score - a.score || a.id - b.id;
  }

  function rankSleep(request) {
    validateRequest(request);
    const { v, id, epoch, threshold, tabs } = request;
    const candidates = tabs.filter(tab => eligible(tab, threshold))
      .map(tab => ({ id: tab.id, rev: tab.rev, score: tab.idle }))
      .sort(compare);
    return { v, id, epoch, candidates };
  }

  function validateReply(request, reply) {
    const tabs = validateRequest(request);
    if (!fields(reply, 4) || reply.v !== request.v || reply.id !== request.id
        || reply.epoch !== request.epoch || !Array.isArray(reply.candidates)
        || reply.candidates.length > tabs.size) {
      throw new Error("Stale or invalid ranking reply");
    }
    let previous;
    for (const item of reply.candidates) {
      const tab = tabs.get(item?.id);
      if (!fields(item, 3) || !tab || item.rev !== tab.rev || item.score !== tab.idle
          || !eligible(tab, request.threshold) || (previous && compare(previous, item) >= 0)) {
        throw new Error("Unexpected sleep candidate");
      }
      tabs.delete(item.id);
      previous = item;
    }
    for (const tab of tabs.values()) {
      if (eligible(tab, request.threshold)) throw new Error("Incomplete ranking reply");
    }
    return reply;
  }

  return Object.freeze({ blockers, rankSleep, validateRequest, validateReply });
})();
