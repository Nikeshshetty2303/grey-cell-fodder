// Search, source and sort controls for the feed, on the same line as the lane tabs.
import { providerName, plural, plainText } from "./format.js?v=sources";
import { el } from "./render.js?v=classy";

export const DEFAULT_SORT = "recommended";

const byDate = (a, b) => Date.parse(b.published_at) - Date.parse(a.published_at);
const rating = (item, key) => item.judgment?.[key] ?? -1;
// Source points are not listed: they are live only, so a reloaded run has none to sort by.
const SORTS = {
  [DEFAULT_SORT]: null,
  newest: byDate,
  rating: (a, b) => rating(b, "fit") - rating(a, "fit")
    || rating(b, "substance") - rating(a, "substance") || byDate(a, b),
  title: (a, b) => a.title.localeCompare(b.title),
};

export const knownSort = (sort) => (Object.hasOwn(SORTS, sort) ? sort : DEFAULT_SORT);

// Every word has to appear somewhere in what the card can show.
function matches(item, words) {
  const text = [
    item.title, plainText(item.snippet), item.judgment?.why, item.channel, item.signals?.author,
    item.discovery_topic, providerName(item.provider), ...(item.reasons ?? []),
  ].filter(Boolean).join(" ").toLowerCase();
  return words.every((word) => text.includes(word));
}

export function selectItems(items, { query, source, sort }) {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  const picked = items.filter((item) =>
    (source === "all" || item.provider === source) && (!words.length || matches(item, words)));
  return SORTS[sort] ? picked.sort(SORTS[sort]) : picked;
}

// One logo per source in the run. Pressing the chosen one again shows every source.
export function renderSourceToggles(container, groups, active, onPick) {
  container.replaceChildren(...groups.map(([provider, items]) => {
    const name = providerName(provider);
    return el("button", {
      class: "source-toggle", type: "button", "data-provider": provider,
      "aria-pressed": String(active === provider), "aria-label": `Only ${name}`,
      title: `${name} · ${plural(items.length, "item")}`,
      onclick: () => onPick(active === provider ? "all" : provider),
    }, el("span", { class: "item-source", "data-source": provider },
      el("b", { "aria-hidden": "true", text: name.charAt(0).toUpperCase() })));
  }));
}
