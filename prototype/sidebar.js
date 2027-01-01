"use strict";

const list = document.querySelector("#tabs");
const template = document.querySelector("#row");
const count = document.querySelector("#count");
const asleep = document.querySelector("#asleep");
const indicator = document.querySelector("#status");
const demo = document.querySelector("#demo");
const retry = document.querySelector("#retry");
let port;

function showStatus(engine, status) {
  const label = status === "checking" ? "Checking tabs…" : `${engine} ${status}`;
  if (indicator.textContent !== label) indicator.textContent = label;
  indicator.dataset.status = status;
  retry.hidden = status !== "offline";
}

function updateRow(row, tab, ready) {
  const select = row.querySelector(".select");
  const sleep = row.querySelector(".sleep");
  const title = tab.title || "Untitled tab";
  const reason = tab.sleeping ? "Sleeping" : tab.reason;
  row.dataset.sleeping = String(tab.sleeping);
  row.querySelector(".title").textContent = title;
  row.querySelector(".reason").textContent = reason;
  select.title = `${title}\n${reason}`;
  select.disabled = false;
  if (tab.active) select.setAttribute("aria-current", "true");
  else select.removeAttribute("aria-current");
  sleep.hidden = !ready || !tab.eligible || tab.pending || tab.active || tab.sleeping;
  sleep.setAttribute("aria-label", `Sleep ${title}`);
}

function render({ type, engine, status, tabs }) {
  if (type !== "state") return;
  showStatus(engine, status);
  demo.disabled = false;
  count.textContent = tabs.length === 1 ? "1 tab" : `${tabs.length} tabs`;
  const sleeping = tabs.filter(tab => tab.sleeping).length;
  asleep.textContent = sleeping ? `${sleeping} sleeping` : "";

  const focused = document.activeElement;
  const currentRow = focused.closest("li");
  const rows = new Map(Array.from(list.children, row => [Number(row.dataset.id), row]));
  const currentIndex = currentRow ? Array.from(list.children).indexOf(currentRow) : -1;
  for (const [index, tab] of tabs.entries()) {
    let row = rows.get(tab.id);
    // Never retarget a click in progress to a different page revision.
    if (!row || row.dataset.rev !== String(tab.rev)) {
      row?.remove();
      row = template.content.firstElementChild.cloneNode(true);
      row.dataset.id = tab.id;
      row.dataset.rev = tab.rev;
      row.querySelector(".select").onclick = () => port.postMessage({ type: "select", id: tab.id });
      row.querySelector(".sleep").onclick = () => {
        port.postMessage({ type: "sleep", id: tab.id, rev: tab.rev });
      };
    }
    rows.delete(tab.id);
    updateRow(row, tab, status === "ready");
    if (list.children[index] !== row) list.insertBefore(row, list.children[index] ?? null);
  }
  for (const row of rows.values()) row.remove();

  if (currentRow && (!focused.isConnected || focused.hidden || focused !== document.activeElement)) {
    const sameTab = list.querySelector(`li[data-id="${currentRow.dataset.id}"]`);
    const neighbor = list.children[Math.min(currentIndex, tabs.length - 1)];
    const next = (sameTab || neighbor)?.querySelector(".select") ?? demo;
    next.focus();
  } else if (focused === retry && retry.hidden) {
    (list.querySelector("[aria-current]") ?? demo).focus();
  }
}

list.addEventListener("keydown", event => {
  if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
  const row = event.target.closest("li");
  if (!row) return;
  let target;
  switch (event.key) {
    case "ArrowUp": target = row.previousElementSibling; break;
    case "ArrowDown": target = row.nextElementSibling; break;
    case "Home": target = list.firstElementChild; break;
    case "End": target = list.lastElementChild; break;
    default: return;
  }
  event.preventDefault();
  target?.querySelector(".select").focus();
});

function disconnected() {
  port = null;
  demo.disabled = true;
  for (const button of list.querySelectorAll(".select")) button.disabled = true;
  for (const button of list.querySelectorAll(".sleep")) button.hidden = true;
  showStatus("Clox", "offline");
}

async function connect() {
  showStatus("Clox", "checking");
  try {
    const { id: windowId } = await browser.windows.getCurrent();
    port = browser.runtime.connect({ name: "sidebar" });
    port.onMessage.addListener(render);
    port.onDisconnect.addListener(disconnected);
    port.postMessage({ type: "init", windowId });
  } catch {
    disconnected();
  }
}

demo.onclick = () => port.postMessage({ type: "demo" });
retry.onclick = () => port ? port.postMessage({ type: "retry" }) : connect();
connect();
