import { fetchDomains, runRefresh } from "./api.js?v=provider-limits";
import {
  loadRuns, saveRun, clearRuns, loadRead, markRead, getTheme, setTheme,
  DEFAULT_DOMAIN, loadDomain, saveDomain, loadDiscovery, saveDiscovery,
} from "./store.js?v=provider-limits";
import {
  groupByProvider, renderFilters, renderBuckets, renderHistory, renderRankedFeed,
} from "./render.js?v=provider-limits";
import { providerName, runTime, plural } from "./format.js";
import { showSources, sourceSettings } from "./sources.js?v=discovery-providers";

const $ = (id) => document.getElementById(id);
const ui = {
  main: $("main"), run: $("run"), runLabel: $("run-label"),
  meta: $("stage-meta"), status: $("status"), filters: $("filters"), viewing: $("viewing"),
  buckets: $("buckets"), feedEmpty: $("feed-empty"), historyList: $("history-list"),
  historyEmpty: $("history-empty"), historyClear: $("history-clear"),
  theme: $("theme-toggle"),
  discovery: $("discover"), domain: $("domain-select"),
  sources: $("view-sources"),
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
const views = [...ui.main.querySelectorAll("[data-view]")];
const navLinks = [...document.querySelectorAll("[data-route]")];
const settingsSections = [...ui.sources.querySelectorAll("[aria-controls]")];
let activeView = views[0];
const currentRun = () => state.runs.find((r) => r.id === state.viewId) ?? null;
const latestId = () => state.runs[0]?.id ?? null;

/* ---------- rendering ---------- */
function setMainState(s) { ui.main.dataset.state = s; }

function paintEmptyState() {
  ui.feedEmpty.hidden = Boolean(currentRun() || state.running || ui.status.childElementCount);
}

function paint() {
  const run = currentRun();
  const theme = document.documentElement.dataset.theme;
  renderHistory(ui.historyList, ui.historyEmpty, ui.historyClear, state.runs, state.viewId, openRun, theme);
  paintEmptyState();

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

  renderFilters(ui.filters, groups, run.items.length, state.filter, (key) => {
    state.filter = key;
    paint();
    ui.filters.querySelector('[aria-pressed="true"]').focus();
  });
  const feedOptions = {
    coverage: run.coverage ?? {},
    active: state.filter, collapsed: state.collapsed, readSet: state.read,
    onToggle: (p) => {
      state.collapsed.has(p) ? state.collapsed.delete(p) : state.collapsed.add(p);
      paint();
      document.getElementById(`bucket-${p}`).previousElementSibling.focus();
    },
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
  if (text) {
    const p = document.createElement("p");
    p.className = "msg" + (kind === "error" ? " error" : "");
    p.textContent = text;
    ui.status.append(p);
  }
  paintEmptyState();
}

/* ---------- actions ---------- */
function openRun(id) {
  if (!id) return;
  state.viewId = id;
  state.filter = "all";
  setMainState("done");
  showStatus("");
  paint();
  if (activeView.dataset.view === "feed") $("feed-title").focus();
  else location.hash = "feed";
}

async function run() {
  if (state.running) return;
  state.running = true;
  ui.run.disabled = true;
  ui.domain.disabled = true;
  ui.runLabel.textContent = "Running";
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
      showStatus("No items returned. Check which providers and targets are active in Sources.", "error");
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
    paintEmptyState();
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
  if (activeView === ui.sources) paintSources();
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

function paintSources() {
  const profile = domains[state.domain];
  ui.settingsDomain.textContent = profile?.name ?? ui.domain.selectedOptions[0]?.text ?? "";
  const section = settingsSections.find((button) => button.getAttribute("aria-pressed") === "true");
  const active = section.getAttribute("aria-controls");
  if (active === "settings-sources") showSources(state.domain, profile?.discovery.queries);
  if (active === "settings-discovery") {
    paintDiscoveryProfile();
    showSources(state.domain, profile?.discovery.queries, true);
  }
}

function navigate(focusHeading = false) {
  const route = location.hash.slice(1);
  if (route === "main") return;
  activeView = views.find((view) => view.dataset.view === route) ?? views[0];
  for (const view of views) view.hidden = view !== activeView;
  for (const link of navLinks) {
    if (link.dataset.route === activeView.dataset.view) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  if (activeView === ui.sources) paintSources();
  if (focusHeading) {
    window.scrollTo(0, 0);
    activeView.querySelector("h1").focus({ preventScroll: true });
  }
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
window.addEventListener("hashchange", () => navigate(true));
document.querySelector(".skip-link").addEventListener("click", (event) => {
  event.preventDefault();
  ui.main.focus();
});
for (const button of settingsSections) {
  button.addEventListener("click", () => {
    const active = button.getAttribute("aria-controls");
    for (const section of settingsSections) {
      const id = section.getAttribute("aria-controls");
      section.setAttribute("aria-pressed", String(id === active));
      $(id).hidden = id !== active;
    }
    paintSources();
  });
}
ui.run.addEventListener("click", run);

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
  }
}

navigate();
initializeDomain();
