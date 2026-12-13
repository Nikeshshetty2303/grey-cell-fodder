import {
  providerName, timeAgo, runTime, cleanSnippet, compactCount, durationLabel, safeUrl, plural,
} from "./format.js?v=sources";
import { itemKey } from "./store.js?v=provider-limits";
import { glide, pop } from "./motion.js?v=visuals";

// All DOM is built with textContent / setAttribute, never innerHTML, since
// titles and snippets come from third-party feeds.
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v == null || v === false) continue;
    if (k === "class") node.className = v;
    else if (k === "text") node.textContent = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) if (c != null) node.append(c);
  return node;
}

function lineIcon(path, className) {
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  s.setAttribute("viewBox", "0 0 24 24"); s.setAttribute("width", "18"); s.setAttribute("height", "18");
  if (className) s.setAttribute("class", className);
  s.setAttribute("aria-hidden", "true");
  const p = document.createElementNS("http://www.w3.org/2000/svg", "path");
  p.setAttribute("d", path); p.setAttribute("fill", "none");
  p.setAttribute("stroke", "currentColor"); p.setAttribute("stroke-width", "2");
  p.setAttribute("stroke-linecap", "round"); p.setAttribute("stroke-linejoin", "round");
  s.append(p); return s;
}

export function groupByProvider(items) {
  const map = new Map();
  for (const it of items) {
    if (!map.has(it.provider)) map.set(it.provider, []);
    map.get(it.provider).push(it);
  }
  // Biggest bucket first; ties keep arrival order.
  return [...map.entries()].sort((a, b) => b[1].length - a[1].length);
}

export function renderFilters(container, groups, total, active, onPick) {
  container.replaceChildren();
  if (!groups.length) { container.hidden = true; return; }
  container.hidden = false;
  const chip = (key, label, n) =>
    el("button", {
      class: "chip", type: "button", "aria-pressed": String(active === key),
      onclick: () => onPick(key),
    }, label, el("span", { class: "n", text: String(n) }));
  container.append(chip("all", "All", total));
  for (const [provider, items] of groups) container.append(chip(provider, providerName(provider), items.length));
}

const SAVE_ICON = "M6.5 4.5h11v15l-5.5-3.75L6.5 19.5z";

export function updateSaveButton(button, saved) {
  button.setAttribute("aria-pressed", String(saved));
  button.title = saved ? "Remove bookmark" : "Bookmark for later";
  const label = button.querySelector(".act-label");
  if (label) label.textContent = saved ? "Saved" : "Save";
}

// Feather "thumbs-up" and "thumbs-down" paths (MIT).
const THUMB_UP = "M14 9V5a3 3 0 0 0-3-3l-4 9v11h11.28a2 2 0 0 0 2-1.7l1.38-9a2 2 0 0 0-2-2.3zM7 22H4a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2h3";
const THUMB_DOWN = "M10 15v4a3 3 0 0 0 3 3l4-9V2H5.72a2 2 0 0 0-2 1.7l-1.38 9a2 2 0 0 0 2 2.3zm7-13h2.67A2.31 2.31 0 0 1 22 4v7a2.31 2.31 0 0 1-2.33 2H17";
const DOWN_REASONS = [
  ["off_topic", "Off-topic"], ["clickbait", "Clickbait or hype"], ["seen_it", "Seen it"],
  ["too_basic", "Too basic"], ["too_advanced", "Too advanced"],
];
const reasonLabel = (reason) => DOWN_REASONS.find(([key]) => key === reason)?.[1] ?? "No reason given";

function action(label, title, icon, props = {}) {
  return el("button", { class: "act", type: "button", title, ...props },
    lineIcon(icon), el("span", { class: "act-label", text: label }));
}

// A rating says why an item was good or bad, which a bookmark or an open cannot say.
// A skipped item collapses to one line, and "Show" brings it back without undoing the rating.
function ratingControls(it, options, position) {
  const { rating, onRate } = options;
  if (!onRate) return { buttons: [], panel: null, hidden: null, skipped: false };
  const current = rating(it);
  const up = action("Useful", "Useful. Show me more like this", THUMB_UP, {
    "aria-label": `Useful: ${it.title}`, "aria-pressed": String(current?.verdict === "up"),
  });
  const down = action("Skip", "Not for me", THUMB_DOWN, {
    "aria-label": `Skip: ${it.title}`, "aria-pressed": String(current?.verdict === "down"),
    "aria-expanded": "false",
  });
  const note = el("span", {
    class: "item-hidden-note",
    text: current?.verdict === "down" ? `Skipped · ${reasonLabel(current.reason)}` : "",
  });
  const row = () => up.closest(".item");

  async function submit(verdict, reason) {
    const item = row();
    item.setAttribute("aria-busy", "true");
    try {
      await onRate(it, position, verdict, reason);
      up.setAttribute("aria-pressed", String(verdict === "up"));
      down.setAttribute("aria-pressed", String(verdict === "down"));
      down.setAttribute("aria-expanded", "false");
      if (verdict === "down") note.textContent = `Skipped · ${reasonLabel(reason)}`;
      else pop(up);
      glide(item, () => {
        item.classList.remove("rating-open");
        if (verdict === "down") item.classList.add("rated-down");
      });
    } catch { /* onRate reports the failure */ } finally {
      item.removeAttribute("aria-busy");
    }
  }
  up.addEventListener("click", () => submit("up", null));
  down.addEventListener("click", () => {
    const open = !row().classList.contains("rating-open");
    glide(row(), () => row().classList.toggle("rating-open", open));
    down.setAttribute("aria-expanded", String(open));
  });
  const panel = el("div", { class: "rate-reasons", role: "group", "aria-label": "Why skip this?" },
    el("span", { class: "rate-prompt", text: "Why skip it?" }),
    ...DOWN_REASONS.map(([reason, label]) =>
      el("button", { class: "chip", type: "button", text: label, onclick: () => submit("down", reason) })),
    el("button", { class: "text-btn", type: "button", text: "No reason", onclick: () => submit("down", null) }),
  );
  const hidden = el("div", { class: "item-hidden" },
    el("span", { class: "item-hidden-title", text: it.title }), note,
    el("button", { class: "text-btn", type: "button", text: "Show", onclick: () => glide(row(), () => row().classList.remove("rated-down")) }),
  );
  return { buttons: [up, down], panel, hidden, skipped: current?.verdict === "down" };
}

// Say who it is from when that is a named source. How a discovery matched stays in the tooltip.
const FOLLOW = /^You follow /;

function sourceBadge(it) {
  const first = it.reasons?.[0] ?? "";
  const tip = (it.reasons ?? []).join(" · ");
  if (first.startsWith("You follow") || first.startsWith("From a source you follow")) {
    const name = first.replace(FOLLOW, "");
    return el("span", {
      class: "badge followed", title: tip,
      text: FOLLOW.test(first) ? `Following ${name}` : "Following",
    });
  }
  if (first.startsWith("From ")) {
    return el("span", { class: "badge curated", title: tip, text: first });
  }
  return null;
}

// Cut-off descriptions float out in full on hover, over the card, so nothing moves.
function description(text, full, className) {
  const paragraph = el("p", { class: className, text });
  const box = el("div", { class: "snippet" }, paragraph);
  box.addEventListener("mouseenter", () => {
    const cut = paragraph.scrollHeight > paragraph.clientHeight + 1 || full !== text;
    if (cut) box.dataset.full = full;
    else delete box.dataset.full;
  });
  return box;
}

function signals(it) {
  const parts = [];
  const match = /([\d,]+) (?:points|upvotes)/.exec((it.reasons ?? []).join(" "));
  const points = it.signals?.points ?? Number(match?.[1]?.replace(/,/g, ""));
  const unit = it.provider === "hf_papers" ? "upvote" : "point";
  if (Number.isFinite(points) && points > 0) parts.push(`${compactCount(points)} ${unit}${points === 1 ? "" : "s"}`);
  const views = it.youtube_statistics?.view_count;
  if (Number.isInteger(views)) parts.push(`${compactCount(views)} views`);
  const seconds = it.signals?.duration_seconds;
  if (Number.isInteger(seconds) && seconds > 0) parts.push(durationLabel(seconds));
  return parts;
}

const DEPTH = { intro: "Intro", practitioner: "Practitioner", advanced: "Advanced" };
const FORMAT = {
  tutorial: "Tutorial", talk: "Talk", paper: "Paper", news: "News",
  release: "Release", opinion: "Opinion", promo: "Promo", other: null,
};

function renderItem(it, options, position) {
  const { readSet, onOpen, onSave, savedKeys, saveReady } = options;
  const key = itemKey(it);
  // A judged item shows why to read it. The raw description is mostly noise by comparison.
  const why = it.judgment?.why;
  const snippet = why ? "" : cleanSnippet(it.snippet);
  const meta = el("div", { class: "item-meta" },
    sourceBadge(it),
    it.judgment ? el("span", { class: "tag judged", text: DEPTH[it.judgment.depth] }) : null,
    it.judgment && FORMAT[it.judgment.format]
      ? el("span", { class: "tag judged", text: FORMAT[it.judgment.format] }) : null,
    it.signals?.author ? el("span", { text: it.signals.author }) : null,
    ...signals(it).map((text) => el("span", { text })),
  );
  // Where it came from and how old it is, readable at a glance by colour and initial.
  const source = el("div", { class: "item-source", "data-source": it.provider },
    el("b", { "aria-hidden": "true", text: providerName(it.provider).charAt(0).toUpperCase() }),
    el("span", { text: `${providerName(it.provider)} · ${timeAgo(it.published_at)}` }),
    it.isNew ? el("span", { class: "dot-new", title: "New since the previous run" }) : null);
  if (it.reasons?.length) source.title = it.reasons.join(" · ");
  const open = (event) => {
    if (event.currentTarget.getAttribute("href") === "#") {
      event.preventDefault();
      return;
    }
    event.currentTarget.closest(".item").classList.add("read");
    onOpen(it, position);
  };
  const link = el("a", {
    class: "item-link",
    href: safeUrl(it.url), target: "_blank", rel: "noopener noreferrer",
    onclick: open,
    onauxclick: (event) => { if (event.button === 1) open(event); },
  },
    el("div", { class: "item-main" },
      source,
      el("div", { class: "item-title", text: it.title }),
      meta,
      why ? description(why, why, "item-snippet item-judged") : null,
      snippet ? description(snippet, cleanSnippet(it.snippet, 700), "item-snippet") : null,
    ),
    it.cover_url ? el("img", { class: "thumb", src: safeUrl(it.cover_url), alt: "", loading: "lazy", referrerpolicy: "no-referrer" }) : null,
  );
  const button = action("Save", "Bookmark for later", SAVE_ICON, {
    class: "act save-item", "data-item-key": key,
    "aria-label": `Bookmark ${it.title}`, disabled: !saveReady,
    onclick: (event) => onSave(it, position, event.currentTarget),
  });
  updateSaveButton(button, savedKeys.has(key));
  const rating = ratingControls(it, options, position);
  return el("div", {
    class: "item" + (readSet.has(key) ? " read" : "") + (rating.skipped ? " rated-down" : ""),
  }, link, el("div", { class: "item-actions" }, ...rating.buttons, button), rating.panel, rating.hidden);
}

function coverageLabel([represented, total]) {
  return `${represented} of ${total} targets with results represented`;
}

export function coverageNotes(coverage) {
  return Object.entries(Array.isArray(coverage) ? {} : coverage).map(([provider, counts]) =>
    el("p", { class: "sources-note" }, `${providerName(provider)} · ${coverageLabel(counts)}`));
}

export function renderRankedFeed(container, items, options) {
  container.replaceChildren(...coverageNotes(options.coverage), el("article", { class: "bucket", "aria-label": "Ranked feed" },
    items.map((item, index) => renderItem(item, options, index + 1))));
}

export function renderSavedFeed(container, items, options) {
  container.replaceChildren(...items.map((item, index) => renderItem(item, options, index + 1)));
}

// Lanes appear in the order the domain profile defines. Unknown lanes follow.
export function laneGroups(items, lanes) {
  const byLane = new Map();
  for (const item of items) {
    const id = item.lane ?? "other";
    if (!byLane.has(id)) byLane.set(id, []);
    byLane.get(id).push(item);
  }
  const known = lanes.map((lane) => lane.id);
  const ids = [...known.filter((id) => byLane.has(id)), ...[...byLane.keys()].filter((id) => !known.includes(id))];
  return ids.map((id) => {
    const lane = lanes.find((entry) => entry.id === id);
    return {
      id, name: lane?.name ?? id.replace(/^\w/, (c) => c.toUpperCase()),
      description: lane?.description ?? "", items: byLane.get(id),
    };
  });
}

export function renderLaneTabs(container, groups, total, active, onPick) {
  container.replaceChildren();
  container.hidden = groups.length === 0;
  const tab = (key, label, n) =>
    el("button", {
      class: "lane-tab", type: "button", "aria-pressed": String(active === key),
      onclick: () => onPick(key),
    }, label, el("span", { class: "n", text: String(n) }));
  container.append(tab("all", "All", total), ...groups.map((group) => tab(group.id, group.name, group.items.length)));
}

export function renderLaneFeed(container, groups, active, options) {
  const visible = active === "all" ? groups : groups.filter((group) => group.id === active);
  let position = 0;
  container.replaceChildren(...visible.map((group) => {
    const fresh = group.items.filter((item) => item.isNew).length;
    return el("article", { class: "bucket cards", "aria-label": group.name },
      active === "all"
        ? el("header", { class: "lane-head" },
          el("div", {},
            el("h2", { class: "bucket-title", text: group.name }),
            group.description ? el("p", { class: "lane-purpose", text: group.description }) : null),
          el("span", { class: "bucket-count", text: String(group.items.length) }),
          fresh ? el("span", { class: "bucket-new", text: `${fresh} new` }) : null)
        : el("p", { class: "lane-note", text: group.description || `${plural(group.items.length, "item")} in ${group.name}` }),
      el("div", { class: "bucket-body" }, group.items.map((item) => renderItem(item, options, ++position))),
    );
  }));
}

export function retrievalDetails(run) {
  // The archive currently uses a YouTube-specific field. Normalize it at the UI boundary.
  const reports = [["youtube", run?.youtube_discovery]];
  return reports.filter(([, trace]) => trace).map(([provider, trace]) => searchDetails(provider, trace));
}

function searchDetails(provider, trace) {
  const label = providerName(provider);
  const count = trace.queries.length;
  const summary = `${label} search · ${plural(count, "query", "queries")} · ${plural(trace.unique_candidates, "candidate")}`;
  const body = el("div", { class: "retrieval-content" });
  const panel = el("details", { class: "run-retrieval" }, el("summary", { text: summary }), body);

  function populate() {
    if (!panel.open) return;
    body.append(...searchEvidence(label, trace));
    panel.removeEventListener("toggle", populate);
  }
  panel.addEventListener("toggle", populate);
  return panel;
}

function searchEvidence(label, trace) {
  const queries = trace.queries.map((query) =>
    el("li", {}, el("strong", { text: query.phrase }),
      [query.concepts?.join(", "), query.search_order === "relevance" ? "Relevance" : "Most viewed",
        query.status === "failed" ? "Search failed" : plural(query.result_count, "result")]
        .filter(Boolean).map((part) => ` · ${part}`)));
  const candidates = (trace.candidates ?? []).map((candidate) =>
    el("li", {}, el("a", { href: safeUrl(candidate.url), target: "_blank", rel: "noopener noreferrer", text: candidate.title }),
      el("p", { class: "sources-note", text: [
        candidate.concepts?.join(", "), candidate.queries?.join(" / "),
        candidate.from_selected_channel ? "Also from a selected target" : "",
        candidate.shown ? "In this feed" : "",
      ].filter(Boolean).join(" · ") })));
  return [
    el("ul", {}, queries),
    trace.selected_overlap ? el("p", { class: "sources-note", text: `${plural(trace.selected_overlap, "candidate")} also returned by selected targets.` }) : null,
    candidates.length ? el("ol", { "aria-label": `${label} candidates` }, candidates) : null,
    !candidates.length && trace.unique_candidates
      ? el("p", { class: "sources-note", text: "The archive keeps the search summary. The full candidate list is available with the live run." })
      : null,
  ].filter(Boolean);
}

export function renderBuckets(container, groups, options) {
  const { active, collapsed, onToggle, coverage } = options;
  container.replaceChildren();
  const visible = active === "all" ? groups : groups.filter(([p]) => p === active);
  let position = 0;
  for (const [provider, items] of visible) {
    const isOpen = !collapsed.has(provider);
    const fresh = items.filter((i) => i.isNew).length;
    const bodyId = `bucket-${provider}`;
    const coverageNote = Array.isArray(coverage)
      ? (coverage.includes(provider) ? "1 per target with results" : "")
      : (coverage[provider] ? coverageLabel(coverage[provider]) : "");
    container.append(el("article", { class: "bucket" },
      el("button", {
        class: "bucket-head", type: "button",
        "aria-expanded": String(isOpen), "aria-controls": bodyId,
        onclick: () => onToggle(provider),
      },
        el("span", { class: "bucket-title", text: providerName(provider) }),
        el("span", { class: "bucket-count", text: String(items.length) }),
        fresh ? el("span", { class: "bucket-new", text: `${fresh} new` }) : null,
        coverageNote ? el("span", { class: "bucket-new", text: coverageNote }) : null,
        lineIcon("M6 9l6 6 6-6", "chev"),
      ),
      el("div", { class: "bucket-body", id: bodyId }, isOpen
        ? items.map((item) => renderItem(item, options, ++position))
        : []),
    ));
  }
}

export function renderHistory(list, emptyEl, runs, currentId, onPick) {
  list.replaceChildren();
  emptyEl.hidden = runs.length > 0;
  for (const run of runs) {
    const groups = groupByProvider(run.items);
    const fresh = run.items.filter((i) => i.isNew).length;
    list.append(el("li", { class: "history-entry" },
      el("button", {
        class: "run-card", type: "button",
        "aria-current": String(run.id === currentId),
        onclick: () => onPick(run.id),
      },
        el("div", { class: "run-card-top" },
          el("span", { class: "run-card-time", text: runTime(run.at) }),
          el("span", { class: "run-card-count", text: plural(run.items.length, "item") }),
        ),
        el("div", { class: "run-card-sub", text: [
          fresh ? `${fresh} new` : "",
          groups.map(([provider, items]) => `${providerName(provider)} ${items.length}`).join(", "),
        ].filter(Boolean).join(" · ") }),
      ),
      ...retrievalDetails(run),
    ));
  }
}
