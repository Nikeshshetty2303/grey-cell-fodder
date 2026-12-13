import { demoMode } from "./api.js?v=sqlite-history";
import { loadLegacySourceSetup, loadDemoSourceSetup, saveDemoSourceSetup } from "./store.js?v=sqlite-preferences";

const domains = new Map();
const status = document.getElementById("preferences-status");
const statusText = document.getElementById("preferences-message");
const retry = document.getElementById("preferences-retry");
let activeDomain;
let slow;

function paintStatus(domain, entry) {
  if (domain !== activeDomain) return;
  clearTimeout(slow);
  const show = (text) => {
    statusText.textContent = text;
    status.hidden = !text;
  };
  show(entry.error ?? "");
  // Most saves finish at once, so only a slow one is worth mentioning.
  if (entry.saving && !entry.error) slow = setTimeout(() => show("Saving source settings…"), 700);
  retry.hidden = !entry.pending || entry.saving || entry.conflict;
}

async function requestPreferences(domain, method = "GET", setup) {
  const path = method === "POST" ? "preferences/import" : "preferences";
  const response = await fetch(`/api/feed/${path}?${new URLSearchParams({ domain })}`, {
    method, cache: "no-store",
    headers: setup ? { "Content-Type": "application/json" } : undefined,
    body: setup ? JSON.stringify(setup) : undefined,
  });
  if (!response.ok) {
    const error = new Error("Source settings request failed.");
    error.status = response.status;
    throw error;
  }
  return response.json();
}

async function loadSetup(domain) {
  if (demoMode) return loadDemoSourceSetup(domain);
  const saved = await requestPreferences(domain);
  if (saved.revision) return saved;
  const legacy = loadLegacySourceSetup(domain);
  if (!Object.keys(legacy.providers).length && legacy.discover === null) return saved;
  return requestPreferences(domain, "POST", { ...legacy, discover: legacy.discover ?? false });
}

export function loadPreferences(domain) {
  if (!domains.has(domain)) {
    const entry = {};
    entry.ready = loadSetup(domain).then((setup) => {
      entry.setup = setup;
      return setup;
    }).catch((error) => {
      entry.error = error.status === 422
        ? "Could not import the browser’s source settings. The original settings are still in this browser."
        : "Could not load saved source settings. Reload the page to retry.";
      paintStatus(domain, entry);
      throw error;
    });
    domains.set(domain, entry);
  }
  return domains.get(domain).ready;
}

export function selectSourcePreferences(domain) {
  activeDomain = domain;
  const ready = loadPreferences(domain);
  paintStatus(domain, domains.get(domain));
  return ready;
}

export function preferencesFor(domain) {
  return domains.get(domain).setup.providers;
}

export function setDiscovery(domain, enabled) {
  domains.get(domain).setup.discover = enabled;
  savePreferences(domain);
}

export function setTopics(domain, topics) {
  domains.get(domain).setup.topics = topics;
  savePreferences(domain);
}

export async function waitForPreferences(domain) {
  const entry = domains.get(domain);
  await entry.write;
  if (entry.pending) throw new Error("Save your source settings before running Discover.");
}

export function savePreferences(domain) {
  const entry = domains.get(domain);
  if (demoMode) {
    entry.error = saveDemoSourceSetup(domain, entry.setup) ? "" : "Could not save demo settings in this browser.";
    paintStatus(domain, entry);
    return;
  }
  entry.pending = structuredClone(entry.setup);
  if (!entry.saving && !entry.conflict) entry.write = flush(domain, entry);
}

async function flush(domain, entry) {
  entry.saving = true;
  entry.error = "";
  paintStatus(domain, entry);
  try {
    while (entry.pending) {
      const snapshot = entry.pending;
      const saved = await requestPreferences(domain, "PUT", { ...snapshot, revision: entry.setup.revision });
      entry.setup.revision = saved.revision;
      if (entry.pending === snapshot) entry.pending = null;
    }
  } catch (error) {
    entry.conflict = error.status === 409;
    entry.error = entry.conflict
      ? "Source settings changed in another tab or browser. Reload to see the saved settings."
      : "Could not save source settings. Your changes are only in this tab.";
  } finally {
    entry.saving = false;
    paintStatus(domain, entry);
  }
}

retry.addEventListener("click", () => {
  const entry = domains.get(activeDomain);
  if (entry?.pending && !entry.saving && !entry.conflict) entry.write = flush(activeDomain, entry);
});
