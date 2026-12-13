// Browser storage for preferences, read marks, and legacy and demo runs.

export const DEFAULT_DOMAIN = "ai-engineering";
const READ_KEY = "gcf:read";
const MAX_RUNS = 25;
const MAX_READ = 2000;

function load(key, fallback) {
  try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch { return fallback; }
}
function save(key, value) {
  try { localStorage.setItem(key, JSON.stringify(value)); return true; } catch { return false; }
}

export const itemKey = (item) => `${item.provider}:${item.external_id}`;

// The first domain owns the original keys so existing data needs no copy or rewrite.
function domainKey(domain, setting, legacyKey) {
  return domain === DEFAULT_DOMAIN ? legacyKey : `gcf:domain:${domain}:${setting}`;
}

function runsKey(domain, demo) {
  return demo ? `gcf:demo:${domain}:runs` : domainKey(domain, "runs", "gcf:runs");
}
export function loadRuns(domain, demo = false) { return load(runsKey(domain, demo), []); }

export function saveDemoRun(domain, items, coverage, discover) {
  const runs = loadRuns(domain, true);
  const prev = runs[0] ? new Set(runs[0].items.map(itemKey)) : null;
  const stored = items.map((it) => ({
    provider: it.provider,
    external_id: it.external_id,
    content_type: it.content_type,
    title: it.title,
    url: it.url,
    published_at: it.published_at,
    cover_url: it.cover_url ?? null,
    snippet: it.snippet ? it.snippet.slice(0, 400) : null,
    discovery_topic: it.discovery_topic ?? null,
    isNew: prev ? !prev.has(itemKey(it)) : false, // first run has nothing to compare to
  }));
  const run = { id: String(Date.now()), at: new Date().toISOString(), items: stored, coverage, discover };
  const next = [run, ...runs].slice(0, MAX_RUNS);
  // If storage is full, drop the oldest runs until the write fits.
  while (next.length && !save(runsKey(domain, true), next)) next.pop();
  return { run, runs: next };
}

export function clearRuns(domain, demo = false) {
  try { localStorage.removeItem(runsKey(domain, demo)); } catch { /* ignore */ }
}

export function loadRead() { return new Set(load(READ_KEY, [])); }
export function clearRead(set) {
  set.clear();
  save(READ_KEY, []);
}
export function markRead(set, key) {
  set.add(key);
  save(READ_KEY, [...set].slice(-MAX_READ));
}

export function getTheme() { try { return localStorage.getItem("gcf:theme") || "dark"; } catch { return "dark"; } }
export function setTheme(t) { try { localStorage.setItem("gcf:theme", t); } catch { /* ignore */ } }
export function loadDomain() { return load("gcf:domain", DEFAULT_DOMAIN); }
export function saveDomain(domain) { save("gcf:domain", domain); }
export function loadLegacySourceSetup(domain) {
  return {
    providers: load(domainKey(domain, "sources", "gcf:sources"), {}),
    discover: load(domainKey(domain, "discover", "gcf:discover-ai"), null),
  };
}
export function loadDemoSourceSetup(domain) {
  return load(`gcf:demo:${domain}:sources`, { providers: {}, discover: false });
}
export function saveDemoSourceSetup(domain, setup) {
  return save(`gcf:demo:${domain}:sources`, setup);
}
