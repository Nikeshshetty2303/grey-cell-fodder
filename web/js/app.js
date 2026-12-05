import { fetchDomains, runRefresh } from "./api.js?v=provider-limits";
import {
  loadRuns, saveRun, clearRuns, loadRead, markRead, getTheme, setTheme,
  DEFAULT_DOMAIN, loadDomain, saveDomain, loadDiscovery, saveDiscovery,
} from "./store.js?v=provider-limits";
import {
  groupByProvider, renderFilters, renderBuckets, renderHistory, renderRankedFeed,
} from "./render.js?v=provider-limits";
import { providerName, runTime, plural } from "./format.js";
import { showSources, sourceSettings } from "./sources.js?v=substack-profile";

const $ = (id) => document.getElementById(id);
const ui = {
  main: $("main"), run: $("run"), runLabel: $("run-label"), hint: $("stage-hint"),
  meta: $("stage-meta"), status: $("status"), filters: $("filters"), viewing: $("viewing"),
  buckets: $("buckets"), history: $("history"), historyList: $("history-list"),
  historyEmpty: $("history-empty"), historyClear: $("history-clear"),
  historyToggle: $("history-toggle"), scrim: $("scrim"), theme: $("theme-toggle"),
  discovery: $("discover"), domain: $("domain-select"),
  settings: $("settings-dialog"), settingsOpen: $("settings-open"),
  settingsDomain: $("settings-domain"), settingsDiscovery: $("settings-discover"),
  discoveryProfile: $("discovery-profile"),
};

const state = {
  domain: DEFAULT_DOMAIN,
  runs: [],
  viewId: null,          // run currently on screen (null = nothing yet)
  filter: "all",
  collapsed: new Set(),
  read: loadRead(),
  running: false,
  timer: null,
};

let domains = {};
const settingsSections = [...ui.settings.querySelectorAll("[aria-controls]")];
const currentRun = () => state.runs.find((r) => r.id === state.viewId) ?? null;
const latestId = () => state.runs[0]?.id ?? null;

/* ---------- rendering ---------- */
function setMainState(s) { ui.main.dataset.state = s; }

function paint() {
  const run = currentRun();
  const theme = document.documentElement.dataset.theme;
  renderHistory(ui.historyList, ui.historyEmpty, ui.historyClear, state.runs, state.viewId, openRun, theme);

  if (!run) {
    ui.filters.hidden = true; ui.viewing.hidden = true; ui.meta.hidden = true;
    ui.buckets.replaceChildren();
    return;
  }

  const groups = groupByProvider(run.items);
  if (state.filter !== "all" && !groups.some(([p]) => p === state.filter)) state.filter = "all";

  ui.meta.hidden = false;
  ui.meta.replaceChildren();
  const strong = document.createElement("strong");
  strong.textContent = plural(run.items.length, "item");
  ui.meta.append(strong, ` from ${plural(groups.length, "source")}, ${runTime(run.at).toLowerCase()}`);

  renderFilters(ui.filters, groups, run.items.length, state.filter, (key) => { state.filter = key; paint(); });
  const feedOptions = {
    coverage: run.coverage ?? {},
    active: state.filter, collapsed: state.collapsed, readSet: state.read,
    onToggle: (p) => { state.collapsed.has(p) ? state.collapsed.delete(p) : state.collapsed.add(p); paint(); },
    onOpen: (key) => { markRead(state.read, key); },
  };
  if ((run.discover ?? run.discoverAI) && state.filter === "all") {
    renderRankedFeed(ui.buckets, run.items, feedOptions);
  }
  else renderBuckets(ui.buckets, groups, feedOptions);

  const past = run.id !== latestId();
  ui.viewing.hidden = !past;
  if (past) {
    ui.viewing.replaceChildren();
    const msg = document.createElement("span");
    msg.textContent = `Viewing the run from ${runTime(run.at).toLowerCase()}.`;
    const back = document.createElement("button");
    back.className = "text-btn"; back.type = "button"; back.textContent = "Back to latest";
    back.addEventListener("click", () => openRun(latestId()));
    ui.viewing.append(msg, back);
  }
}

function showStatus(text, kind = "info") {
  ui.status.replaceChildren();
  if (!text) return;
  const p = document.createElement("p");
  p.className = "msg" + (kind === "error" ? " error" : "");
  p.textContent = text;
  ui.status.append(p);
}

/* ---------- actions ---------- */
function openRun(id) {
  if (!id) return;
  state.viewId = id;
  state.filter = "all";
  setMainState("done");
  showStatus("");
  paint();
  closeDrawer();
}

async function run() {
  if (state.running) return;
  state.running = true;
  ui.run.disabled = true;
  ui.domain.disabled = true;
  ui.runLabel.textContent = "Running";
  ui.hint.textContent = "Fetching from your sources…";
  const hadRun = state.viewId !== null;
  setMainState("running");
  showStatus("Fetching from your sources…");

  const t0 = performance.now();
  state.timer = setInterval(() => {
    const s = Math.floor((performance.now() - t0) / 1000);
    if (s >= 3) showStatus(`Fetching from your sources… ${s}s. Some sources are rate-limited, so this can take a moment.`);
  }, 1000);

  try {
    const domain = state.domain;
    const discover = ui.discovery.checked;
    const { items, coverage } = await runRefresh(domain, sourceSettings(domain), discover);
    if (!Array.isArray(items) || items.length === 0) {
      showStatus("No items returned. Check which sources and targets are active in Settings.", "error");
      setMainState(hadRun ? "done" : "idle");
      return;
    }
    const { run: saved, runs } = saveRun(domain, items, coverage, discover);
    state.runs = runs;
    state.viewId = saved.id;
    state.filter = "all";
    const fresh = saved.items.filter((i) => i.isNew).length;
    showStatus(fresh ? `Run complete. ${plural(fresh, "new item")} since the previous run.` : "Run complete.");
    setMainState("done");
    paint();
  } catch (err) {
    showStatus(`Run failed. ${err.message}`, "error");
    setMainState(hadRun ? "done" : "idle");
  } finally {
    clearInterval(state.timer);
    state.running = false;
    ui.run.disabled = false;
    ui.domain.disabled = !Object.keys(domains).length;
    ui.runLabel.textContent = "Run";
    ui.hint.textContent = "Pulls the latest from your sources. Nothing runs in the background.";
  }
}

function updateDiscovery(enabled) {
  ui.discovery.checked = enabled;
  ui.settingsDiscovery.checked = enabled;
}

function changeDomain(domain) {
  state.domain = domain;
  state.runs = loadRuns(domain);
  state.viewId = latestId();
  state.filter = "all";
  state.collapsed.clear();
  ui.domain.value = domain;
  updateDiscovery(loadDiscovery(domain));
  showStatus("");
  setMainState(state.viewId ? "done" : "idle");
  paint();
}

function paintDiscoveryProfile() {
  const config = domains[state.domain]?.discovery;
  ui.discoveryProfile.replaceChildren();
  const summary = document.createElement("p");
  summary.className = "sources-note";
  summary.textContent = config
    ? "Discoveries share each provider’s item limit with saved targets."
    : "The domain profile is unavailable.";
  ui.discoveryProfile.append(summary);
  if (!config) return;

  const details = document.createElement("dl");
  details.className = "settings-details";
  const addDetail = (label, value) => {
    const title = document.createElement("dt");
    const description = document.createElement("dd");
    title.textContent = label;
    description.textContent = value;
    details.append(title, description);
  };
  for (const [topic, terms] of Object.entries(config.topics)) addDetail(topic, terms.join(", "));
  for (const [provider, searches] of Object.entries(config.queries)) {
    for (const [label, query] of Object.entries(searches)) addDetail(`${providerName(provider)} · ${label}`, query);
  }
  ui.discoveryProfile.append(details);
}

/* ---------- drawer (mobile) ---------- */
function openDrawer() {
  ui.history.classList.add("open"); ui.scrim.hidden = false;
  ui.historyToggle.setAttribute("aria-expanded", "true");
}
function closeDrawer() {
  ui.history.classList.remove("open"); ui.scrim.hidden = true;
  ui.historyToggle.setAttribute("aria-expanded", "false");
}

/* ---------- wiring ---------- */
for (const toggle of [ui.discovery, ui.settingsDiscovery]) {
  toggle.addEventListener("change", () => {
    updateDiscovery(toggle.checked);
    saveDiscovery(state.domain, toggle.checked);
  });
}
ui.domain.addEventListener("change", () => {
  changeDomain(ui.domain.value);
  saveDomain(state.domain);
});
ui.settingsOpen.addEventListener("click", () => {
  ui.settingsDomain.textContent = domains[state.domain]?.name ?? ui.domain.selectedOptions[0]?.text;
  ui.settings.showModal();
  settingsSections.find((button) => button.getAttribute("aria-pressed") === "true").click();
});
for (const button of settingsSections) {
  button.addEventListener("click", () => {
    const active = button.getAttribute("aria-controls");
    for (const section of settingsSections) {
      const id = section.getAttribute("aria-controls");
      section.setAttribute("aria-pressed", String(id === active));
      $(id).hidden = id !== active;
    }
    if (active === "settings-sources") {
      showSources(state.domain, domains[state.domain]?.discovery.queries);
    }
    if (active === "settings-discovery") paintDiscoveryProfile();
  });
}
ui.run.addEventListener("click", run);
ui.historyToggle.addEventListener("click", () =>
  ui.history.classList.contains("open") ? closeDrawer() : openDrawer());
ui.scrim.addEventListener("click", closeDrawer);
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeDrawer(); });

ui.historyClear.addEventListener("click", () => {
  if (!confirm("Clear run history for this domain? Read marks stay.")) return;
  clearRuns(state.domain);
  state.runs = []; state.viewId = null;
  setMainState("idle");
  showStatus("");
  paint();
});

ui.theme.addEventListener("click", () => {
  const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  document.documentElement.dataset.theme = next;
  setTheme(next);
  ui.theme.setAttribute("aria-label", `Switch to ${next === "dark" ? "light" : "dark"} theme`);
  paint(); // history mix bar shades depend on theme
});
ui.theme.setAttribute("aria-label",
  `Switch to ${getTheme() === "dark" ? "light" : "dark"} theme`);

async function initializeDomain() {
  try {
    domains = await fetchDomains();
    ui.domain.replaceChildren(...Object.entries(domains).map(([id, profile]) => new Option(profile.name, id)));
    const saved = loadDomain();
    changeDomain(Object.hasOwn(domains, saved) ? saved : DEFAULT_DOMAIN);
    ui.domain.disabled = !Object.keys(domains).length;
  } catch {
    changeDomain(DEFAULT_DOMAIN);
  } finally {
    ui.run.disabled = false;
    ui.settingsOpen.disabled = false;
  }
}

initializeDomain();
