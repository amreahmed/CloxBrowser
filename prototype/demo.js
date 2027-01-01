"use strict";

globalThis.demoPages = [
  { url: browser.runtime.getURL("demo.html?coast"), idle: 72 },
  { url: browser.runtime.getURL("demo.html?forest"), idle: 45 },
  { url: browser.runtime.getURL("demo.html?audio"), idle: 90, protection: "audio" },
  { url: browser.runtime.getURL("demo.html?draft"), idle: 90, protection: "draft" },
];
