import { providerName, timeAgo, runTime, plainText, safeUrl, plural } from "./format.js";
import { itemKey } from "./store.js?v=provider-limits";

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

export function updateSaveButton(button, saved) {
  button.setAttribute("aria-pressed", String(saved));
  button.title = saved ? "Remove bookmark" : "Bookmark for later";
}

function renderItem(it, options, position, showProvider = false) {
  const { readSet, onOpen, onSave, savedKeys, saveReady } = options;
  const key = itemKey(it);
  const snippet = plainText(it.snippet);
  const counts = [
    [it.youtube_statistics?.view_count, "view"],
    [it.youtube_statistics?.like_count, "like"],
    [it.youtube_statistics?.comment_count, "comment"],
  ].filter(([count]) => Number.isInteger(count)).map(([count, label]) =>
    el("span", { text: `${count.toLocaleString()} ${count === 1 ? label : `${label}s`}` }));
  const meta = el("div", { class: "item-meta" },
    it.isNew ? el("span", { class: "dot-new", title: "New since the previous run" }) : null,
    el("span", { text: timeAgo(it.published_at) }),
    el("span", { class: "tag", text: it.content_type }),
    showProvider ? el("span", { class: "tag", text: providerName(it.provider) }) : null,
    it.discovery_topic ? el("span", { class: "tag", text: `Discovered · ${it.discovery_topic}` }) : null,
    ...counts,
  );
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
    el("div", {},
      el("div", { class: "item-title", text: it.title }),
      meta,
      snippet ? el("p", { class: "item-snippet", text: snippet }) : null,
    ),
    it.cover_url ? el("img", { class: "thumb", src: safeUrl(it.cover_url), alt: "", loading: "lazy", referrerpolicy: "no-referrer" }) : null,
  );
  const button = el("button", {
    class: "save-item", type: "button", "data-item-key": key,
    "aria-label": `Bookmark ${it.title}`, disabled: !saveReady,
    onclick: (event) => onSave(it, position, event.currentTarget),
  }, lineIcon("M6.5 4.5h11v15l-5.5-3.75L6.5 19.5z"));
  updateSaveButton(button, savedKeys.has(key));
  return el("div", { class: "item" + (readSet.has(key) ? " read" : "") }, link, button);
}

export function renderRankedFeed(container, items, options) {
  const { coverage } = options;
  const notices = Object.entries(Array.isArray(coverage) ? {} : coverage).map(([provider, counts]) =>
    el("p", { class: "sources-note" }, `${providerName(provider)} · ${coverageLabel(counts)}`));
  container.replaceChildren(...notices, el("article", { class: "bucket", "aria-label": "Ranked feed" },
    items.map((item, index) => renderItem(item, options, index + 1, true))));
}

export function renderSavedFeed(container, items, options) {
  container.replaceChildren(...items.map((item, index) => renderItem(item, options, index + 1, true)));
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

function coverageLabel([represented, total]) {
  return `${represented} of ${total} targets with results represented`;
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

// Grey shades for the per-run source mix bar. Assigned by position so neighbours differ.
const SHADES = ["#ffffff", "#8c8c8c", "#cfcfcf", "#5e5e5e", "#a8a8a8", "#404040"];
const SHADES_LIGHT = ["#000000", "#757575", "#333333", "#a3a3a3", "#555555", "#c7c7c7"];

export function renderHistory(list, emptyEl, clearBtn, runs, currentId, onPick, theme) {
  list.replaceChildren();
  emptyEl.hidden = runs.length > 0;
  clearBtn.hidden = runs.length === 0;
  const shades = theme === "light" ? SHADES_LIGHT : SHADES;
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
        el("div", { class: "run-card-sub", text: `${plural(groups.length, "source")}${fresh ? `, ${fresh} new` : ""}` }),
        el("div", { class: "mix", "aria-hidden": "true" },
          groups.map(([, items], i) => el("i", {
            style: `flex:${items.length};background:${shades[i % shades.length]}`,
          })),
        ),
      ),
      ...retrievalDetails(run),
    ));
  }
}
