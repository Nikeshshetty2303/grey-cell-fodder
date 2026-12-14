// Activity → Runs: one card per run, with how it was picked inside the card.
import { providerName, plural } from "./format.js?v=sources";
import { el, groupByProvider, laneGroups, retrievalDetails } from "./render.js?v=classy";

// The list is repainted often, so remember which cards the reader opened or closed.
const opened = new Map();

const counts = (map) => Object.entries(map ?? {}).sort((a, b) => b[1] - a[1]);
const total = (map) => Object.values(map ?? {}).reduce((sum, n) => sum + n, 0);
const sentence = (text) => text.replace(/^\w/, (c) => c.toUpperCase());

function dayLabel(date) {
  const yesterday = new Date();
  yesterday.setDate(yesterday.getDate() - 1);
  if (date.toDateString() === new Date().toDateString()) return "Today";
  if (date.toDateString() === yesterday.toDateString()) return "Yesterday";
  const year = date.getFullYear() === new Date().getFullYear() ? undefined : "numeric";
  return date.toLocaleDateString([], { weekday: "short", month: "short", day: "numeric", year });
}

function breakdown(title, rows) {
  if (!rows.length) return null;
  return el("div", {}, el("h4", { text: title }),
    el("dl", {}, rows.map(([term, value]) =>
      el("div", {}, el("dt", { text: term }), el("dd", { text: String(value) })))));
}

function funnel(f) {
  const found = total(f.found);
  const steps = [
    ["Found", found],
    ["Passed filters", f.passed],
    ["Fit a lane", f.passed - f.no_lane],
    ["Shown", f.shown],
  ];
  const strong = (f.cut_fit?.["4"] ?? 0) + (f.cut_fit?.["5"] ?? 0);
  const removed = total(f.dropped);
  const leftOut = f.no_lane + total(f.cut);
  return [
    el("ul", { class: "run-steps" }, steps.map(([label, n]) => {
      const bar = el("span", { class: "run-bar", "aria-hidden": "true" });
      bar.style.width = `${found ? Math.round((n / found) * 100) : 0}%`;
      return el("li", {}, el("span", { text: label }), el("span", { class: "run-track" }, bar),
        el("span", { class: "run-step-count", text: String(n) }));
    })),
    el("div", { class: "run-breakdowns" },
      breakdown(`Removed (${removed})`, counts(f.dropped).map(([reason, n]) => [sentence(reason), n])),
      breakdown(`Left out (${leftOut})`, [
        ["Too old or wrong format", f.no_lane],
        ...counts(f.cut).map(([reason, n]) => [sentence(reason), n]),
      ]),
      breakdown("Found by source", counts(f.found).map(([key, n]) => [providerName(key), n]))),
    el("p", { class: "sources-note", text:
      `The judge read ${f.judged} of the ${f.passed} that passed. `
      + `${plural(strong, "item")} rated 4 or 5 ${strong === 1 ? "was" : "were"} not shown.` }),
  ];
}

function stat(value, label) {
  return el("div", {}, el("strong", { text: String(value) }), el("span", { text: label }));
}

function runCard(run, { open, onScreen, latest, lanes, onPick }) {
  const date = new Date(run.at);
  const time = date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  const fresh = run.items.filter((item) => item.isNew).length;
  // Runs from before lanes existed can only be split by source.
  const split = run.items.some((item) => item.lane)
    ? laneGroups(run.items, lanes).map((lane) => `${lane.name} ${lane.items.length}`)
    : groupByProvider(run.items).map(([key, items]) => `${providerName(key)} ${items.length}`);
  const searches = retrievalDetails(run);
  const summary = el("summary", { text: "How it was picked" });
  const details = run.funnel || searches.length
    ? el("details", { class: "run-more", open }, summary, run.funnel ? funnel(run.funnel) : null, searches)
    : null;
  // The click lands before the panel flips.
  summary.addEventListener("click", () => opened.set(run.id, !details.open));

  return el("li", { class: "run-card", "aria-current": onScreen ? "true" : null },
    el("div", { class: "run-card-top" },
      el("div", {},
        el("h3", { text: time }),
        el("p", { class: "run-card-kind", text: [
          run.discover ?? run.discoverAI ? "With discovery" : "Saved targets",
          latest ? "Latest run" : null, onScreen ? "In your feed" : null,
        ].filter(Boolean).join(" · ") })),
      el("button", {
        class: "sources-button", type: "button", text: "Open in feed",
        "aria-label": `Open in feed, run from ${dayLabel(date)} ${time}`,
        onclick: () => onPick(run.id),
      })),
    el("div", { class: "run-stats" },
      stat(run.items.length, "shown"), stat(fresh, "new"),
      run.funnel ? stat(total(run.funnel.found), "found") : null),
    el("p", { class: "run-split", text: split.join(" · ") }),
    details,
  );
}

export function renderRuns(list, emptyEl, runs, { currentId, lanes, onPick }) {
  emptyEl.hidden = runs.length > 0;
  const days = Map.groupBy(runs, (run) => dayLabel(new Date(run.at)));
  list.replaceChildren(...[...days].map(([day, entries]) =>
    el("li", { class: "run-day" }, el("h2", { text: day }),
      el("ol", { class: "history-list" }, entries.map((run) => runCard(run, {
        open: opened.get(run.id) ?? run === runs[0],
        latest: run === runs[0],
        onScreen: run.id === currentId,
        lanes, onPick,
      }))))));
}
