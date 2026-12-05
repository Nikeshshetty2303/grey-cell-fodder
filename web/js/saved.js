import { demoMode } from "./api.js?v=sqlite-history";
import { itemKey } from "./store.js?v=sqlite-preferences";

const libraries = new Map();
const loading = new Map();

export function savedItems(domain) {
  return libraries.get(domain);
}

function demoKey(domain) {
  return `gcf:demo:${domain}:saved`;
}

export async function loadSavedItems(domain) {
  if (libraries.has(domain)) return;
  if (!loading.has(domain)) {
    const request = (async () => {
      if (demoMode) {
        let items = [];
        try { items = JSON.parse(localStorage.getItem(demoKey(domain))) ?? []; } catch { /* use memory */ }
        libraries.set(domain, items);
      } else {
        const response = await fetch(`/api/feed/saved?${new URLSearchParams({ domain })}`, { cache: "no-store" });
        if (!response.ok) throw new Error("Could not load saved items.");
        libraries.set(domain, await response.json());
      }
    })();
    loading.set(domain, request);
  }
  try {
    await loading.get(domain);
  } finally {
    loading.delete(domain);
  }
}

export async function sendFeedback(domain, action, item, context) {
  let saved = item;
  if (!demoMode) {
    const response = await fetch(`/api/feed/feedback?${new URLSearchParams({ domain })}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id: crypto.randomUUID(), action, item, ...context }),
    });
    if (!response.ok) throw new Error("Could not record feedback.");
    if (action === "save") saved = await response.json();
  }
  if (action === "open") return;
  const existing = libraries.get(domain);
  const next = existing.filter((entry) => itemKey(entry) !== itemKey(item));
  if (action === "save" && saved) next.unshift(saved);
  libraries.set(domain, next);
  if (demoMode) {
    try { localStorage.setItem(demoKey(domain), JSON.stringify(next)); } catch { /* use memory */ }
  }
}
