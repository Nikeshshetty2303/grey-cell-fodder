import { demoMode, fetchDomains, fetchRunHistory, deleteRunHistory, resetMemory, runRefresh } from "./api.js?v=memory";
import {
  loadRuns, saveDemoRun, clearRuns, loadRead, markRead, clearRead, itemKey, getTheme, setTheme,
  DEFAULT_DOMAIN, loadDomain, saveDomain,
} from "./store.js?v=reset";
import {
  groupByProvider, renderFilters, renderBuckets, renderRankedFeed,
  renderLaneFeed, renderResults, renderLaneTabs, renderBriefing, laneGroups, coverageNotes, renderSavedFeed,
  updateSaveButton, retrievalDetails,
} from "./render.js?v=classy";
import { renderRuns } from "./runs.js?v=classy";
import { DEFAULT_SORT, knownSort, selectItems, renderSourceToggles } from "./toolbar.js?v=classy";
import { enter, pop, segmented, crossfade } from "./motion.js?v=visuals";
import { providerName, runTime, plural } from "./format.js?v=sources";
import { showSources, sourceSettings } from "./sources.js?v=fill2";
import { selectSourcePreferences, setDiscovery, waitForPreferences } from "./source-preferences.js?v=v5";
import { showTopics } from "./topics.js?v=quiet";
import { loadSavedItems, savedItems, sendFeedback } from "./saved.js?v=saved-items";
import { loadRatings, ratingFor, sendRating, forgetRatings } from "./ratings.js?v=reset";
import { showUsage, loadBudgetCards, budgetWarning } from "./usage.js?v=visuals";
import { setupPersona } from "./persona.js?v=persona";

const $ = (id) => document.getElementById(id);
// "Today" reads lower-case inside a line; month names and PM must keep their capitals.
const midSentence = (when) => when.replace(/^(Today|Yesterday)/, (word) => word.toLowerCase());

const ui = {
  main: $("main"), run: $("run"), runLabel: $("run-label"),
  meta: $("stage-meta"), status: $("status"), filters: $("filters"), viewing: $("viewing"),
  buckets: $("buckets"), feedEmpty: $("feed-empty"), historyList: $("history-list"),
  historyEmpty: $("history-empty"), historyClear: $("history-clear"),
  historyStatus: $("history-status"),
  memoryReset: $("memory-reset"), memoryStatus: $("memory-status"),
  historyAttempt: $("history-attempt"), historyAttemptDetails: $("history-attempt-details"),
  feedbackStatus: $("feedback-status"),
  savedView: $("view-saved"), savedList: $("saved-list"), savedEmpty: $("saved-empty"),
  theme: $("theme-toggle"),
  discovery: $("discover"), domain: $("domain-select"),
  settings: $("view-settings"),
  settingsDomain: $("settings-domain"), settingsDiscovery: $("settings-discover"),
  laneTabs: $("lane-tabs"), details: $("feed-details"),
  feedBar: $("feed-bar"), search: $("feed-search"), sort: $("feed-sort"),
  sources: $("feed-sources"), resultNote: $("result-note"), resultText: $("result-text"),
  coverageNotes: $("coverage-notes"), hint: $("rating-hint"), hintDismiss: $("hint-dismiss"),
};

const state = {
  domain: DEFAULT_DOMAIN,
  runs: [],
  viewId: null,          // run currently on screen (null = nothing yet)
  filter: "all",
  lane: "all",           // lane tab on screen for runs ranked into lanes
  query: "",
  sort: DEFAULT_SORT,
  collapsed: new Set(),
  read: loadRead(),
  running: false,
  historyBusy: false,
  historyFailed: false,
  preferencesReady: false,
  emptyRun: null,
};

let domains = {};
let historyRequest = 0;
const views = [...ui.main.querySelectorAll("[data-view]")];
const navLinks = [...document.querySelectorAll("[data-route]")];
const tabRows = [...ui.main.querySelectorAll(".section-tabs")];
const historyView = $("view-history");
const feedLink = navLinks.find((link) => link.dataset.route === "feed");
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

// Free services have daily limits. Say so up front rather than let items quietly go unjudged.
async function paintBudgetNote(refresh = false) {
  if (demoMode) return;
  try {
    const message = budgetWarning(await loadBudgetCards(refresh));
    $("budget-text").textContent = message ?? "";
    $("budget-note").hidden = !message;
  } catch {
    $("budget-note").hidden = true;
  }
}

function paintEmptyState() {
  ui.feedEmpty.hidden = Boolean(currentRun() || state.running || ui.status.childElementCount);
}

function paint() {
  const run = currentRun();
  renderRuns(ui.historyList, ui.historyEmpty, state.runs, {
    currentId: state.viewId, lanes: domains[state.domain]?.lanes ?? [], onPick: openRun,
  });
  const attemptDetails = retrievalDetails(state.emptyRun);
  ui.historyAttempt.hidden = !attemptDetails.length;
  ui.historyAttemptDetails.replaceChildren(...attemptDetails);
  paintSaved();
  updateClearControl();
  if (state.historyBusy) ui.historyEmpty.hidden = true;
  paintEmptyState();

  if (!run) {
    ui.filters.hidden = true; ui.viewing.hidden = true; ui.meta.hidden = true;
    ui.feedBar.hidden = true; ui.resultNote.hidden = true;
    ui.details.hidden = true; ui.hint.hidden = true;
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
    ui.meta.append(strong, `${fresh ? ` · ${fresh} new` : ""} · ${midSentence(runTime(run.at))}`);
  } else {
    strong.textContent = plural(run.items.length, "item");
    ui.meta.append(strong, ` from ${plural(groups.length, "source")}, ${midSentence(runTime(run.at))}`);
  }

  // Runs without lanes keep their provider chips. The toolbar belongs to lane runs.
  if (!laneRun) {
    renderFilters(ui.filters, groups, run.items.length, state.filter, (key) => {
      state.filter = key;
      paint();
      rememberFeed();
      ui.filters.querySelector('[aria-pressed="true"]').focus();
    });
  }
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
  ui.feedBar.hidden = !laneRun;
  ui.resultNote.hidden = true;
  ui.details.hidden = true;
  ui.hint.hidden = !laneRun || hintDismissed();
  if (laneRun) {
    ui.filters.hidden = true;
    paintLanes(run, groups, feedOptions);
  } else if ((run.discover ?? run.discoverAI) && state.filter === "all") {
    renderRankedFeed(ui.buckets, run.items, feedOptions);
  } else renderBuckets(ui.buckets, groups, feedOptions);
  syncSaveButtons();
  enter(ui.buckets.querySelectorAll(".lane-head, .lane-note, .bucket-head, .item, .brief-list > *"),
    `${state.domain}|${run.id}|${state.lane}|${state.filter}`);

  const past = run.id !== latestId();
  ui.viewing.hidden = !past;
  if (past) {
    ui.viewing.replaceChildren();
    const msg = document.createElement("span");
    msg.textContent = `Viewing the run from ${midSentence(runTime(run.at))}.`;
    const back = document.createElement("button");
    back.className = "text-btn"; back.type = "button"; back.textContent = "Back to latest";
    back.addEventListener("click", () => openRun(latestId()));
    ui.viewing.append(msg, back);
  }
}

function paintLanes(run, groups, options) {
  const narrowed = Boolean(state.query.trim()) || state.filter !== "all" || state.sort !== DEFAULT_SORT;
  const picked = selectItems(run.items, { query: state.query, source: state.filter, sort: state.sort });
  // Tabs come from the whole run, so a search never drops the lane you are reading.
  const lanes = laneGroups(run.items, domains[state.domain]?.lanes ?? []);
  if (state.lane !== "all" && !lanes.some((lane) => lane.id === state.lane)) state.lane = "all";
  const tabs = lanes.map((lane) => (
    { ...lane, items: picked.filter((item) => (item.lane ?? "other") === lane.id) }));
  renderLaneTabs(ui.laneTabs, tabs, picked.length, state.lane, (key) => {
    state.lane = key;
    paint();
    rememberFeed();
    ui.laneTabs.querySelector('[aria-pressed="true"]').focus();
  });
  renderSourceToggles(ui.sources, groups, state.filter, (key) => {
    const clicked = document.activeElement?.dataset.provider;
    state.filter = key;
    paint();
    rememberFeed();
    ui.sources.querySelector(`[data-provider="${clicked}"]`)?.focus();
  });
  if (ui.search.value !== state.query) ui.search.value = state.query;
  ui.sort.value = state.sort;

  const onLane = state.lane === "all" ? picked : tabs.find((lane) => lane.id === state.lane).items;
  // The tabs already count the matches, so only an empty view needs a line of its own.
  ui.resultNote.hidden = !narrowed || onLane.length > 0;
  ui.resultText.textContent = ui.resultNote.hidden ? "" : "Nothing matches in this view.";
  if (!narrowed && state.lane === "all") renderBriefing(ui.buckets, lanes, options);
  else if (!onLane.length) ui.buckets.replaceChildren();
  else if (state.lane === "all") renderResults(ui.buckets, onLane, options);
  else renderLaneFeed(ui.buckets, tabs, state.lane, options);

  const notes = [...coverageNotes(run.coverage ?? {}), ...sourceNotes(run)];
  ui.coverageNotes.replaceChildren(...notes);
  ui.details.hidden = !notes.length;
}

// Keeps the toolbar's choices in step with each other and with the address.
function narrow(change) {
  Object.assign(state, change);
  paint();
  rememberFeed(true);
}

function resetNarrowing() {
  state.filter = "all";
  state.query = "";
  state.sort = DEFAULT_SORT;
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
    if (action === "save") pop(button);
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

function sourceWarning(result) {
  const failures = Object.entries(result?.sourceStatus ?? {})
    .filter(([, report]) => report.failed)
    .map(([key, report]) => `${providerName(key)} (${report.failed} of ${report.attempts} failed, ${report.error})`);
  return failures.length ? ` ${failures.join(" · ")}.` : "";
}

function sourceNotes(run) {
  return Object.entries(run.sourceStatus ?? {}).map(([key, report]) => {
    const note = document.createElement("p");
    note.className = "sources-note";
    note.textContent = `${providerName(key)} · ${report.fetched} fetched · ${report.shown} shown · ${report.duration_ms} ms`
      + (report.failed ? ` · ${report.failed} of ${report.attempts} failed (${report.error})` : "");
    return note;
  });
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
function rememberFeed(replace = false) {
  const params = new URLSearchParams();
  if (state.viewId && state.viewId !== latestId()) params.set("run", state.viewId);
  if (state.lane !== "all") params.set("lane", state.lane);
  if (state.filter !== "all") params.set("source", state.filter);
  if (state.query) params.set("q", state.query);
  if (state.sort !== DEFAULT_SORT) params.set("sort", state.sort);
  const hash = params.size ? `#feed?${params}` : "#feed";
  feedLink.hash = hash;
  if (activeView.dataset.view !== "feed" || hash === (location.hash || "#feed")) return;
  if (replace) history.replaceState(null, "", hash);
  else history.pushState(null, "", hash);
}

function restoreFeed() {
  const params = new URLSearchParams(location.hash.split("?")[1]);
  const id = params.get("run");
  const run = state.runs.find((entry) => entry.id === id) ?? state.runs[0];
  if (run && state.viewId !== run.id && !state.running) {
    const warning = sourceWarning(run);
    showStatus(warning ? `Partial results.${warning}` : "");
  }
  state.viewId = run?.id ?? null;
  state.lane = run?.items.some((item) => item.lane) ? params.get("lane") || "all" : "all";
  state.filter = params.get("source") || "all";
  state.query = params.get("q") ?? "";
  state.sort = knownSort(params.get("sort"));
  paint();
  // A missing run may still exist on the server. Keep its address for a retry.
  if (!state.historyFailed) rememberFeed(true);
}

function openRun(id) {
  if (!id) return;
  state.viewId = id;
  resetNarrowing();
  state.lane = "all";
  setMainState("done");
  const warning = sourceWarning(currentRun());
  showStatus(warning ? `Partial results.${warning}` : "");
  paint();
  rememberFeed();
  if (activeView.dataset.view === "feed") $("feed-title").focus();
  else location.hash = feedLink.hash;
}

async function run() {
  if (ui.run.disabled) return;
  state.running = true;
  state.emptyRun = null;
  updateRunControl();
  ui.historyClear.disabled = true;
  ui.domain.disabled = true;
  ui.runLabel.textContent = "Running";
  const hadRun = state.viewId !== null;
  const previous = hadRun ? " Still showing the previous run." : "";
  setMainState("running");
  showStatus("");

  try {
    const domain = state.domain;
    const discover = ui.discovery.checked;
    // The server reads the saved feed size and topics, so let a pending save land first.
    await waitForPreferences(domain);
    const result = await runRefresh(domain, sourceSettings(domain), discover);
    const warning = sourceWarning(result);
    if (!result?.items.length) {
      state.emptyRun = result;
      const empty = warning ? `No items to show from the sources that responded.${warning}`
        : "No items returned. Check which providers and targets are active in Settings.";
      showStatus(empty + previous, "error");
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
    resetNarrowing();
    state.lane = "all";
    // The header already counts picks and new items, so only problems need saying.
    showStatus(warning ? `Partial results.${warning}` : "");
    setMainState("done");
    paint();
    rememberFeed(true);
  } catch (err) {
    showStatus(`Run failed. ${err.message}${sourceWarning(err)}${previous}`, "error");
    setMainState(hadRun ? "done" : "idle");
  } finally {
    state.running = false;
    updateRunControl();
    updateClearControl();
    ui.domain.disabled = !Object.keys(domains).length;
    ui.runLabel.textContent = "Run";
    paintEmptyState();
    paintBudgetNote(true);
  }
}

function updateDiscovery(enabled) {
  ui.discovery.checked = enabled;
  ui.settingsDiscovery.checked = enabled;
}

function updateClearControl() {
  ui.historyClear.disabled = state.running || state.historyBusy || !state.runs.length;
}

function updateRunControl() {
  ui.run.disabled = state.running || state.historyBusy || !state.preferencesReady;
  ui.memoryReset.disabled = demoMode || ui.run.disabled;
}

async function changeDomain(domain) {
  const request = ++historyRequest;
  state.domain = domain;
  ui.memoryStatus.textContent = "";
  state.emptyRun = null;
  state.runs = loadRuns(domain, demoMode);
  state.viewId = latestId();
  resetNarrowing();
  state.lane = "all";
  state.collapsed.clear();
  ui.domain.value = domain;
  state.historyBusy = !demoMode;
  state.historyFailed = false;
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
  if (demoMode && activeView.dataset.view === "feed") restoreFeed();
  else paint();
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
    if (request !== historyRequest) return;
    state.historyFailed = true;
    ui.historyStatus.textContent = "Could not load saved runs. Reload the page to retry.";
    if (activeView.dataset.view === "feed") showStatus(ui.historyStatus.textContent, "error");
  } finally {
    if (request === historyRequest) {
      state.historyBusy = false;
      updateRunControl();
      setMainState(state.viewId ? "done" : "idle");
      // Validate the URL only once the saved runs and their lanes are available.
      if (activeView.dataset.view === "feed") restoreFeed();
      else paint();
    }
  }
}

function paintTopicsNote() {
  // Public Substack search only exists when the server has a Tavily key and the flag on.
  $("substack-discovery-note").textContent = domains[state.domain]?.discovery.queries.substack
    ? "Discover also searches recent public Substack posts. Manage publications you follow in Sources."
    : "Public Substack search is off. Substack uses only the publications you follow in Sources.";
}

function paintSettings() {
  const profile = domains[state.domain];
  ui.settingsDomain.textContent = profile?.name ?? ui.domain.selectedOptions[0]?.text ?? "";
  const active = activeSection(ui.settings);
  if (active === "settings-sources") showSources(
    state.domain, profile?.discovery.queries, profile?.topics,
  );
  if (active === "settings-topics") {
    paintTopicsNote();
    showTopics(state.domain, profile?.topics);
  }
  if (active === "settings-persona") showPersona();
}

const activeSection = (view) =>
  view.querySelector('.section-tabs [aria-pressed="true"]').getAttribute("aria-controls");

function paintActivity() {
  if (activeSection(historyView) === "activity-usage") showUsage($("usage-cards"), $("usage-status"));
}

function sectionName(button) {
  return button.getAttribute("aria-controls").split("-")[1];
}

function showSection(view, section) {
  const tabs = [...view.querySelectorAll(".section-tabs [aria-controls]")];
  const button = tabs.find((tab) => sectionName(tab) === section) ?? tabs[0];
  for (const tab of tabs) {
    tab.setAttribute("aria-pressed", String(tab === button));
    $(tab.getAttribute("aria-controls")).hidden = tab !== button;
  }
  if (view === historyView) paintActivity();
  else if (historyRequest) paintSettings();
}

function navigate(focusHeading = false) {
  const path = location.hash === "#sources" ? "settings" : location.hash.slice(1).split("?")[0];
  const [route, section] = path.split("/");
  if (route === "main" && !activeView.hidden) return;
  const previous = activeView;
  activeView = views.find((view) => view.dataset.view === route) ?? views[0];
  for (const view of views) view.hidden = view !== activeView;
  for (const link of navLinks) {
    if (link.dataset.route === activeView.dataset.view) {
      link.setAttribute("aria-current", "page");
      if (route === link.dataset.route) link.hash = location.hash;
    } else link.removeAttribute("aria-current");
  }
  if (activeView === ui.settings || activeView === historyView) showSection(activeView, section);
  if (activeView.dataset.view === "feed") {
    if (historyRequest && !state.historyBusy) restoreFeed();
    if (previous !== activeView) paintBudgetNote();
  }
  if (activeView === ui.savedView && !savedItems(state.domain)) loadLibrary(state.domain);
  if (focusHeading && previous !== activeView) {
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
  feedLink.hash = "feed";
  if (activeView.dataset.view === "feed") history.replaceState(null, "", "#feed");
  changeDomain(ui.domain.value);
  saveDomain(state.domain);
});
window.addEventListener("hashchange", () => navigate(true));
document.querySelector(".skip-link").addEventListener("click", (event) => {
  event.preventDefault();
  ui.main.focus();
});
for (const row of tabRows) {
  const route = row.closest("[data-view]").dataset.view;
  for (const button of row.querySelectorAll("[aria-controls]")) {
    button.addEventListener("click", () => {
      location.hash = button === row.firstElementChild ? route : `${route}/${sectionName(button)}`;
    });
  }
}
const showPersona = setupPersona(() => state.domain);
ui.run.addEventListener("click", run);
ui.search.addEventListener("input", () => narrow({ query: ui.search.value }));
ui.sort.addEventListener("change", () => narrow({ sort: ui.sort.value }));
$("result-clear").addEventListener("click", () => {
  resetNarrowing();
  narrow({});
  ui.search.focus();
});
$("usage-refresh").addEventListener("click", () => showUsage($("usage-cards"), $("usage-status"), true));
$("budget-link").addEventListener("click", () => { location.hash = "history/usage"; });
ui.hintDismiss.addEventListener("click", () => {
  try { localStorage.setItem(HINT_KEY, "1"); } catch { /* the hint just returns next visit */ }
  ui.hint.hidden = true;
});

$("memory-controls").hidden = demoMode;
ui.memoryReset.addEventListener("click", async () => {
  if (demoMode || state.running || state.historyBusy) return;
  if (!confirm("Reset recommendation memory for this domain? Earlier views, opens, saves and ratings will no longer count or show, and read marks are cleared. Your runs, bookmarks and settings stay. This cannot be undone.")) return;
  state.historyBusy = true;
  ui.domain.disabled = ui.historyClear.disabled = true;
  updateRunControl();
  ui.memoryStatus.textContent = "Resetting…";
  try {
    const domain = state.domain;
    await resetMemory(domain);
    ui.memoryStatus.textContent = "Memory reset. New activity will shape future runs.";
    clearRead(state.read);
    forgetRatings(domain);
    // A failed reload leaves no ratings on screen, which is what a reset should show.
    await loadRatings(domain).catch(() => {});
    paint();
  } catch (error) {
    ui.memoryStatus.textContent = error instanceof TypeError ? "Could not confirm the reset. Check your connection." : error.message;
  } finally {
    state.historyBusy = false;
    ui.domain.disabled = !Object.keys(domains).length;
    updateClearControl();
    updateRunControl();
  }
});

ui.historyClear.addEventListener("click", async () => {
  if (state.running || state.historyBusy) return;
  if (!confirm("Clear run history for this domain? Recommendation memory, saved items, ratings and read marks stay.")) return;
  state.historyBusy = true;
  ui.historyClear.disabled = true;
  ui.domain.disabled = true;
  updateRunControl();
  ui.memoryStatus.textContent = "Clearing…";
  try {
    if (!demoMode) await deleteRunHistory(state.domain);
    clearRuns(state.domain, demoMode);
    state.runs = [];
    feedLink.hash = "feed";
    state.emptyRun = null;
    state.viewId = null;
    ui.historyStatus.textContent = "";
    ui.memoryStatus.textContent = "Run history cleared.";
    setMainState("idle");
    showStatus("");
  } catch {
    ui.memoryStatus.textContent = "Could not clear run history. Try again.";
  } finally {
    state.historyBusy = false;
    ui.domain.disabled = !Object.keys(domains).length;
    updateRunControl();
    paint();
  }
});

ui.theme.addEventListener("click", () => {
  const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  crossfade(() => { document.documentElement.dataset.theme = next; });
  setTheme(next);
  ui.theme.setAttribute("aria-label", `Switch to ${next === "dark" ? "light" : "dark"} theme`);
});
ui.theme.setAttribute("aria-label",
  `Switch to ${getTheme() === "dark" ? "light" : "dark"} theme`);

async function initializeDomain() {
  try {
    domains = await fetchDomains();
    ui.domain.replaceChildren(...Object.entries(domains).map(([id, profile]) => new Option(profile.name, id)));
    const only = Object.keys(domains).length < 2;
    // A menu with one choice is just a label.
    ui.domain.closest("label").classList.toggle("single", only);
    ui.domain.tabIndex = only ? -1 : 0;
    const saved = loadDomain();
    changeDomain(Object.hasOwn(domains, saved) ? saved : DEFAULT_DOMAIN);
    ui.domain.disabled = !Object.keys(domains).length;
  } catch {
    changeDomain(DEFAULT_DOMAIN);
  }
}

segmented(ui.laneTabs);
tabRows.forEach(segmented);
// The collapsed sidebar keeps its icons, so every page stays one click away.
function paintSidebar() {
  const open = document.documentElement.dataset.sidebar !== "closed";
  const label = open ? "Close sidebar" : "Open sidebar";
  $("sidebar-toggle").title = label;
  $("sidebar-toggle").setAttribute("aria-label", label);
  $("sidebar-toggle").setAttribute("aria-expanded", String(open));
  for (const link of navLinks) link.title = open ? "" : link.textContent.trim();
}
$("sidebar-toggle").addEventListener("click", () => {
  const next = document.documentElement.dataset.sidebar === "closed" ? "open" : "closed";
  document.documentElement.dataset.sidebar = next;
  try { localStorage.setItem("gcf:sidebar", next); } catch { /* lasts until reload */ }
  paintSidebar();
});
paintSidebar();

navigate();
initializeDomain();
if (activeView.dataset.view === "feed") paintBudgetNote();
