"use strict";

// Firefox handles the four-byte header. Bound the UTF-8 JSON payload on both sides.
globalThis.createRanker = function createRanker(onDisconnect) {
  const encoder = new TextEncoder();
  let epoch = crypto.getRandomValues(new Uint32Array(1))[0];
  let requestId = 0;
  let port = null;
  let pending = null;

  function checkSize(message) {
    if (encoder.encode(JSON.stringify(message)).byteLength > 256 * 1024) {
      throw new Error("Clox message exceeds 256 KiB");
    }
  }

  function close(error, notify = true) {
    const previous = port;
    port = null;
    previous?.disconnect();
    if (pending) {
      clearTimeout(pending.timer);
      pending.reject(error);
      pending = null;
    } else if (notify) {
      onDisconnect();
    }
  }

  function connect() {
    const connection = browser.runtime.connectNative("org.clox.core");
    port = connection;
    connection.onDisconnect.addListener(() => {
      if (connection === port) close(connection.error ?? new Error("Clox helper disconnected"));
    });
    connection.onMessage.addListener(reply => {
      // Late events from a retired connection must never affect its successor.
      if (connection !== port) return;
      if (!pending) {
        close(new Error("Unsolicited Clox reply"));
        return;
      }
      try {
        checkSize(reply);
        CloxPolicy.validateReply(pending.request, reply);
      } catch (error) {
        close(error);
        return;
      }
      clearTimeout(pending.timer);
      pending.resolve(reply);
      pending = null;
    });
  }

  async function rank(tabs, threshold) {
    if (pending) throw new Error("A Clox request is already pending");
    const launching = !port;
    if (launching) epoch = (epoch + 1) >>> 0;
    requestId = (requestId + 1) >>> 0;
    const request = {
      v: 1, id: requestId, epoch, kind: "rankSleep", threshold, tabs: structuredClone(tabs),
    };
    CloxPolicy.validateRequest(request);
    checkSize(request);
    if (launching) connect();
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => close(new Error("Clox helper timed out")), launching ? 2000 : 100);
      pending = { request, timer, resolve, reject };
      try {
        port.postMessage(request);
      } catch (error) {
        close(error);
      }
    });
  }

  function reset() {
    close(new Error("Clox request cancelled"), false);
  }

  return { rank, reset };
};
