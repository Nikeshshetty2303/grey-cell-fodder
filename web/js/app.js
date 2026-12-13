import { demoMode, fetchDomains, fetchRunHistory, deleteRunHistory, resetMemory, runRefresh } from "./api.js?v=memory";
import {
  loadRuns, saveDemoRun, clearRuns, loadRead, markRead, clearRead, itemKey, getTheme, setTheme,
  DEFAULT_DOMAIN, loadDomain, saveDomain,
} from "./store.js?v=reset";
import {
  groupByProvider, renderFilters, renderBuckets, renderHistory, renderRankedFeed,
  renderLaneFeed, renderLaneTabs, laneGroups, coverageNotes, renderSavedFeed,
  updateSaveButton, retrievalDetails,
} from "./render.js?v=tidy";
import { enter, pop, segmented, crossfade } from "./motion.js?v=visuals";
import { providerName, runTime, plural } from "./format.js?v=sources";
import { showSources, sourceSettings } from "./sources.js?v=grouped";
import { selectSourcePreferences, setDiscovery, waitForPreferences } from "./source-preferences.js?v=quiet";
import { showTopics } from "./topics.js?v=quiet";
import { loadSavedItems, savedItems, sendFeedback } from "./saved.js?v=saved-items";
import { loadRatings, ratingFor, sendRating, forgetRatings } from "./ratings.js?v=reset";
import { showUsage, loadBudgetCards, budgetWarning } from "./usage.js?v=visuals";
import { setupPersona } from "./persona.js?v=persona";

const $ = (id) => document.getElementById(id);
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
const tabRows = [...ui.main.querySelectorAll(".section-tabs")];
const historyView = $("view-history");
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
  renderHistory(ui.historyList, ui.historyEmpty, state.runs, state.viewId, openRun);
  const attemptDetails = retrievalDetails(state.emptyRun);
  ui.historyAttempt.hidden = !attemptDetails.length;
  ui.historyAttemptDetails.replaceChildren(...attemptDetails);
  paintSaved();
  updateClearControl();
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
    ui.coverageNotes.replaceChildren(...coverageNotes(run.coverage ?? {}), ...sourceNotes(run));
  } else if ((run.discover ?? run.discoverAI) && state.filter === "all") {
    renderRankedFeed(ui.buckets, run.items, feedOptions);
  } else renderBuckets(ui.buckets, groups, feedOptions);
  syncSaveButtons();
  enter(ui.buckets.querySelectorAll(".lane-head, .lane-note, .bucket-head, .item"),
    `${state.domain}|${run.id}|${state.lane}|${state.filter}`);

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
function openRun(id) {
  if (!id) return;
  state.viewId = id;
  state.filter = "all";
  state.lane = "all";
  setMainState("done");
  const warning = sourceWarning(currentRun());
  showStatus(warning ? `Partial results.${warning}` : "");
  paint();
  if (activeView.dataset.view === "feed") $("feed-title").focus();
  else location.hash = "feed";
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
    state.filter = "all";
    state.lane = "all";
    const fresh = saved.items.filter((i) => i.isNew).length;
    const summary = warning ? "Partial results." : "Run complete.";
    showStatus(summary + (fresh ? ` ${plural(fresh, "new item")} since the previous run.` : "") + warning);
    setMainState("done");
    paint();
  } catch (err) {
    showStatus(`Run failed. ${err.message}${sourceWarning(err)}${previous}`, "error");
    setMainState(hadRun ? "done" : "idle");
  } finally {
    clearInterval(state.timer);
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

function paintTopicsNote() {
  // Public Substack search only exists when the server has a Tavily key and the flag on.
  $("substack-discovery-note").textContent = domains[state.domain]?.discovery.queries.substack
    ? "Discover also searches recent public Substack posts. Manage publications you follow in Sources & limits."
    : "Public Substack search is off. Substack uses only the publications you follow in Sources & limits.";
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

function showSection(button) {
  for (const tab of button.parentElement.querySelectorAll("[aria-controls]")) {
    tab.setAttribute("aria-pressed", String(tab === button));
    $(tab.getAttribute("aria-controls")).hidden = tab !== button;
  }
  if (ui.settings.contains(button)) paintSettings();
  else paintActivity();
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
  if (activeView === historyView) paintActivity();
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
for (const row of tabRows) {
  for (const button of row.querySelectorAll("[aria-controls]")) {
    button.addEventListener("click", () => showSection(button));
  }
}
const showPersona = setupPersona(() => state.domain);
ui.run.addEventListener("click", run);
$("usage-refresh").addEventListener("click", () => showUsage($("usage-cards"), $("usage-status"), true));
$("budget-link").addEventListener("click", () => {
  location.hash = "history";
  showSection(historyView.querySelector('[aria-controls="activity-usage"]'));
});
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
navigate();
initializeDomain();
paintBudgetNote();
