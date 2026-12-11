import { demoMode, fetchDomains, fetchRunHistory, deleteRunHistory, runRefresh } from "./api.js?v=sqlite-history";
import {
  loadRuns, saveDemoRun, clearRuns, loadRead, markRead, itemKey, getTheme, setTheme,
  DEFAULT_DOMAIN, loadDomain, saveDomain,
} from "./store.js?v=sqlite-preferences";
import {
  groupByProvider, renderFilters, renderBuckets, renderHistory, renderRankedFeed,
  renderLaneFeed, renderLaneTabs, laneGroups, coverageNotes, renderSavedFeed,
  updateSaveButton, retrievalDetails,
} from "./render.js?v=briefing";
import { providerName, runTime, plural } from "./format.js?v=briefing";
import { showSources, sourceSettings } from "./sources.js?v=run-details";
import { selectSourcePreferences, setDiscovery, waitForPreferences } from "./source-preferences.js?v=youtube-concepts";
import { showConcepts } from "./concepts.js?v=concept-search-order";
import { loadSavedItems, savedItems, sendFeedback } from "./saved.js?v=saved-items";
import { loadRatings, ratingFor, sendRating } from "./ratings.js?v=lanes";

const $ = (id) => document.getElementById(id);
const ui = {
  main: $("main"), run: $("run"), runLabel: $("run-label"),
  meta: $("stage-meta"), status: $("status"), filters: $("filters"), viewing: $("viewing"),
  buckets: $("buckets"), feedEmpty: $("feed-empty"), historyList: $("history-list"),
  historyEmpty: $("history-empty"), historyClear: $("history-clear"),
  historyStatus: $("history-status"),
  historyAttempt: $("history-attempt"), historyAttemptDetails: $("history-attempt-details"),
  feedbackStatus: $("feedback-status"),
  savedView: $("view-saved"), savedList: $("saved-list"), savedEmpty: $("saved-empty"),
  theme: $("theme-toggle"),
  discovery: $("discover"), domain: $("domain-select"),
  settings: $("view-settings"),
  settingsDomain: $("settings-domain"), settingsDiscovery: $("settings-discover"),
  discoveryProfile: $("discovery-profile"),
  laneTabs: $("lane-tabs"), details: $("feed-details"), detailFilters: $("detail-filters"),
  coverageNotes: $("coverage-notes"), hint: $("rating-hint"), hintDismiss: $("hint-dismiss"),
};

const state = {
  domain: DEFAULT_DOMAIN,
  runs: [],
  viewId: null,          // run currently on screen (null = nothing yet)
  filter: "all",
  lane: "all",           // lane tab on screen for runs ranked into lanes
  collapsed: new Set(),
  read: loadRead(),
  running: false,
  historyBusy: false,
  preferencesReady: false,
  emptyRun: null,
  timer: null,
};

let domains = {};
let historyRequest = 0;
const views = [...ui.main.querySelectorAll("[data-view]")];
const navLinks = [...document.querySelectorAll("[data-route]")];
const settingsSections = [...ui.settings.querySelectorAll("[aria-controls]")];
let activeView = views[0];
const pendingSaves = new Set();
const currentRun = () => state.runs.find((r) => r.id === state.viewId) ?? null;
const latestId = () => state.runs[0]?.id ?? null;

/* ---------- rendering ---------- */
function setMainState(s) { ui.main.dataset.state = s; }

const HINT_KEY = "gcf:hint-ratings";
function hintDismissed() {
  try { return localStorage.getItem(HINT_KEY) === "1"; } catch { return false; }
}

function paintEmptyState() {
  ui.feedEmpty.hidden = Boolean(currentRun() || state.running || ui.status.childElementCount);
}

function paint() {
  const run = currentRun();
  const theme = document.documentElement.dataset.theme;
  renderHistory(ui.historyList, ui.historyEmpty, ui.historyClear, state.runs, state.viewId, openRun, theme);
  const attemptDetails = retrievalDetails(state.emptyRun);
  ui.historyAttempt.hidden = !attemptDetails.length;
  ui.historyAttemptDetails.replaceChildren(...attemptDetails);
  paintSaved();
  ui.historyClear.disabled = state.running || state.historyBusy;
  if (state.historyBusy) ui.historyEmpty.hidden = true;
  paintEmptyState();

  if (!run) {
    ui.filters.hidden = true; ui.viewing.hidden = true; ui.meta.hidden = true;
    ui.laneTabs.hidden = true; ui.details.hidden = true; ui.hint.hidden = true;
    ui.buckets.replaceChildren();
    return;
  }

  const groups = groupByProvider(run.items);
  if (state.filter !== "all" && !groups.some(([p]) => p === state.filter)) state.filter = "all";
  // Runs ranked into lanes read by intent. Older runs keep the provider view.
  const laneRun = run.items.some((item) => item.lane);
  const fresh = run.items.filter((item) => item.isNew).length;

  ui.meta.hidden = false;
  ui.meta.replaceChildren();
  const strong = document.createElement("strong");
  if (laneRun) {
    strong.textContent = plural(run.items.length, "pick");
    ui.meta.append(strong, `${fresh ? ` · ${fresh} new` : ""} · ${runTime(run.at).toLowerCase()}`);
  } else {
    strong.textContent = plural(run.items.length, "item");
    ui.meta.append(strong, ` from ${plural(groups.length, "source")}, ${runTime(run.at).toLowerCase()}`);
  }

  const providerChips = laneRun ? ui.detailFilters : ui.filters;
  renderFilters(providerChips, groups, run.items.length, state.filter, (key) => {
    state.filter = key;
    paint();
    providerChips.querySelector('[aria-pressed="true"]').focus();
  });
  const feedOptions = {
    ...itemOptions("feed", run.id),
    coverage: run.coverage ?? {},
    active: state.filter, collapsed: state.collapsed,
    onToggle: (p) => {
      state.collapsed.has(p) ? state.collapsed.delete(p) : state.collapsed.add(p);
      paint();
      document.getElementById(`bucket-${p}`).previousElementSibling.focus();
    },
  };
  ui.laneTabs.hidden = !laneRun;
  ui.details.hidden = !laneRun;
  ui.hint.hidden = !laneRun || hintDismissed();
  if (laneRun) {
    ui.filters.hidden = true;
    const shown = state.filter === "all" ? run.items : run.items.filter((item) => item.provider === state.filter);
    const lanes = laneGroups(shown, domains[state.domain]?.lanes ?? []);
    if (state.lane !== "all" && !lanes.some((lane) => lane.id === state.lane)) state.lane = "all";
    renderLaneTabs(ui.laneTabs, lanes, shown.length, state.lane, (key) => {
      state.lane = key;
      paint();
      ui.laneTabs.querySelector('[aria-pressed="true"]').focus();
    });
    renderLaneFeed(ui.buckets, lanes, state.lane, feedOptions);
    ui.coverageNotes.replaceChildren(...coverageNotes(run.coverage ?? {}));
  } else if ((run.discover ?? run.discoverAI) && state.filter === "all") {
    renderRankedFeed(ui.buckets, run.items, feedOptions);
  } else renderBuckets(ui.buckets, groups, feedOptions);
  syncSaveButtons();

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

function paintSaved() {
  const items = savedItems(state.domain);
  ui.savedEmpty.hidden = !items || items.length > 0;
  ui.savedList.hidden = !items?.length;
  renderSavedFeed(ui.savedList, items ?? [], itemOptions("saved"));
}

function syncSaveButtons() {
  const items = savedItems(state.domain);
  const keys = new Set((items ?? []).map(itemKey));
  for (const button of ui.main.querySelectorAll(".save-item")) {
    const key = button.dataset.itemKey;
    updateSaveButton(button, keys.has(key));
    button.disabled = !items;
    button.setAttribute("aria-busy", String(pendingSaves.has(`${state.domain}:${key}`)));
  }
}

function itemOptions(surface, runId = null) {
  const domain = state.domain;
  const items = savedItems(domain);
  const context = { surface, run_id: runId, source_filter: surface === "feed" ? state.filter : "all" };
  return {
    readSet: state.read,
    savedKeys: new Set((items ?? []).map(itemKey)),
    saveReady: Boolean(items),
    onOpen(item, position) {
      markRead(state.read, itemKey(item));
      sendFeedback(domain, "open", item, { ...context, position }).catch(() => {
        if (state.domain === domain) ui.feedbackStatus.textContent = "Could not record this open.";
      });
    },
    onSave(item, position, button) {
      toggleSavedItem(domain, item, { ...context, position }, button);
    },
    // Ratings apply to the feed only. Saved items were already judged worth keeping.
    ...(surface === "feed" ? {
      rating: (item) => ratingFor(domain, item),
      async onRate(item, position, verdict, reason) {
        ui.feedbackStatus.textContent = "";
        try {
          await sendRating(domain, item, verdict, reason, { run_id: runId, position });
        } catch (error) {
          if (state.domain === domain) ui.feedbackStatus.textContent = "Could not record your rating. Try again.";
          throw error;
        }
      },
    } : {}),
  };
}

async function toggleSavedItem(domain, item, context, button) {
  const key = itemKey(item);
  const pendingKey = `${domain}:${key}`;
  if (pendingSaves.has(pendingKey)) return;
  const action = savedItems(domain).some((entry) => itemKey(entry) === key) ? "unsave" : "save";
  pendingSaves.add(pendingKey);
  button.setAttribute("aria-busy", "true");
  ui.feedbackStatus.textContent = "";
  try {
    await sendFeedback(domain, action, item, context);
    if (state.domain !== domain) return;
    const restoreFocus = activeView === ui.savedView && document.activeElement === button;
    paintSaved();
    if (restoreFocus) {
      const buttons = ui.savedList.querySelectorAll(".save-item:not(:disabled)");
      (buttons[Math.min(context.position - 1, buttons.length - 1)] ?? $("saved-title")).focus();
    }
  } catch {
    if (state.domain === domain) ui.feedbackStatus.textContent = "Could not update Saved. Try again.";
  } finally {
    pendingSaves.delete(pendingKey);
    button.removeAttribute("aria-busy");
    syncSaveButtons();
  }
}

async function loadLibrary(domain) {
  try {
    await loadSavedItems(domain);
    if (state.domain === domain) {
      if (ui.feedbackStatus.textContent.startsWith("Could not load Saved")) {
        ui.feedbackStatus.textContent = "";
      }
      paintSaved();
      syncSaveButtons();
    }
  } catch {
    if (state.domain === domain) ui.feedbackStatus.textContent = "Could not load Saved. Reopen Saved to retry.";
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
  state.lane = "all";
  setMainState("done");
  showStatus("");
  paint();
  if (activeView.dataset.view === "feed") $("feed-title").focus();
  else location.hash = "feed";
}

async function run() {
  if (ui.run.disabled) return;
  state.running = true;
  state.emptyRun = null;
  ui.run.disabled = true;
  ui.historyClear.disabled = true;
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
    if (discover) await waitForPreferences(domain);
    const result = await runRefresh(domain, sourceSettings(domain), discover);
    if (!result?.items.length) {
      state.emptyRun = result;
      showStatus("No items returned. Check which providers and targets are active in Settings.", "error");
      setMainState(hadRun ? "done" : "idle");
      paint();
      return;
    }
    let saved = result;
    if (demoMode) {
      const { run, runs } = saveDemoRun(domain, result.items, result.coverage, discover);
      saved = run;
      state.runs = runs.length ? runs : [run];
    } else {
      state.runs = [saved, ...state.runs];
    }
    state.viewId = saved.id;
    state.filter = "all";
    state.lane = "all";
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
    updateRunControl();
    ui.historyClear.disabled = false;
    ui.domain.disabled = !Object.keys(domains).length;
    ui.runLabel.textContent = "Run";
    paintEmptyState();
  }
}

function updateDiscovery(enabled) {
  ui.discovery.checked = enabled;
  ui.settingsDiscovery.checked = enabled;
}

function updateRunControl() {
  ui.run.disabled = state.running || state.historyBusy || !state.preferencesReady;
}

async function changeDomain(domain) {
  const request = ++historyRequest;
  state.domain = domain;
  state.emptyRun = null;
  state.runs = loadRuns(domain, demoMode);
  state.viewId = latestId();
  state.filter = "all";
  state.lane = "all";
  state.collapsed.clear();
  ui.domain.value = domain;
  state.historyBusy = !demoMode;
  state.preferencesReady = false;
  ui.discovery.disabled = ui.settingsDiscovery.disabled = true;
  updateRunControl();
  ui.historyStatus.textContent = state.historyBusy ? "Loading saved runs…" : "";
  ui.feedbackStatus.textContent = "";
  loadLibrary(domain);
  loadRatings(domain).then(() => { if (state.domain === domain) paint(); }).catch(() => {
    if (state.domain === domain) ui.feedbackStatus.textContent = "Could not load your ratings.";
  });
  updateDiscovery(false);
  selectSourcePreferences(domain).then((setup) => {
    if (request !== historyRequest) return;
    updateDiscovery(setup.discover);
    state.preferencesReady = true;
    ui.discovery.disabled = ui.settingsDiscovery.disabled = false;
    updateRunControl();
  }).catch(() => {
    // The shared preferences status explains the failure.
  });
  showStatus("");
  setMainState(state.viewId ? "done" : "idle");
  paint();
  if (activeView === ui.settings) paintSettings();
  if (demoMode) return;

  const localLatest = state.viewId;
  try {
    const saved = await fetchRunHistory(domain);
    if (request !== historyRequest) return;
    state.runs = [...saved, ...state.runs].sort((a, b) => Date.parse(b.at) - Date.parse(a.at));
    if (state.viewId === localLatest) state.viewId = latestId();
    ui.historyStatus.textContent = "";
  } catch {
    if (request === historyRequest) ui.historyStatus.textContent = "Could not load saved runs. Reload the page to retry.";
  } finally {
    if (request === historyRequest) {
      state.historyBusy = false;
      updateRunControl();
      setMainState(state.viewId ? "done" : "idle");
      paint();
    }
  }
}

function paintDiscoveryProfile() {
  const config = domains[state.domain]?.discovery;
  $("substack-discovery-note").textContent = config?.queries.substack
    ? "Discover searches recent public Substack posts. Manage publications you follow in Sources & limits."
    : "Substack uses the publications you select in Sources & limits. Public search is unavailable.";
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

function paintSettings() {
  const profile = domains[state.domain];
  ui.settingsDomain.textContent = profile?.name ?? ui.domain.selectedOptions[0]?.text ?? "";
  const section = settingsSections.find((button) => button.getAttribute("aria-pressed") === "true");
  const active = section.getAttribute("aria-controls");
  if (active === "settings-sources") showSources(
    state.domain, profile?.discovery.queries, profile?.youtube_concepts,
  );
  if (active === "settings-concepts") showConcepts(state.domain, profile?.youtube_concepts);
  if (active === "settings-discovery") paintDiscoveryProfile();
}

function navigate(focusHeading = false) {
  const route = location.hash === "#sources" ? "settings" : location.hash.slice(1);
  if (route === "main") return;
  activeView = views.find((view) => view.dataset.view === route) ?? views[0];
  for (const view of views) view.hidden = view !== activeView;
  for (const link of navLinks) {
    if (link.dataset.route === activeView.dataset.view) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  if (activeView === ui.settings) paintSettings();
  if (activeView === ui.savedView && !savedItems(state.domain)) loadLibrary(state.domain);
  if (focusHeading) {
    window.scrollTo(0, 0);
    activeView.querySelector("h1").focus({ preventScroll: true });
  }
}

/* ---------- wiring ---------- */
for (const toggle of [ui.discovery, ui.settingsDiscovery]) {
  toggle.addEventListener("change", () => {
    updateDiscovery(toggle.checked);
    setDiscovery(state.domain, toggle.checked);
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
    paintSettings();
  });
}
ui.run.addEventListener("click", run);
ui.hintDismiss.addEventListener("click", () => {
  try { localStorage.setItem(HINT_KEY, "1"); } catch { /* the hint just returns next visit */ }
  ui.hint.hidden = true;
});

ui.historyClear.addEventListener("click", async () => {
  if (state.running || state.historyBusy) return;
  if (!confirm("Clear run history for this domain? Saved items and read marks stay.")) return;
  state.historyBusy = true;
  ui.historyClear.disabled = true;
  ui.domain.disabled = true;
  ui.run.disabled = true;
  try {
    if (!demoMode) await deleteRunHistory(state.domain);
    clearRuns(state.domain, demoMode);
    state.runs = [];
    state.emptyRun = null;
    state.viewId = null;
    ui.historyStatus.textContent = "";
    setMainState("idle");
    showStatus("");
  } catch {
    ui.historyStatus.textContent = "Could not clear run history. Try again.";
  } finally {
    state.historyBusy = false;
    ui.domain.disabled = !Object.keys(domains).length;
    updateRunControl();
    paint();
  }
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
  }
}

navigate();
initializeDomain();
