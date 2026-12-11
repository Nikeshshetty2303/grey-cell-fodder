// Settings → Usage: what each service allows, how much is used, and when it resets.

const STATUS = { warn: "Running low", unavailable: "Unavailable", untracked: "No limit" };

function node(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text != null) element.textContent = text;
  return element;
}

function resetLabel(iso) {
  if (!iso) return "";
  const minutes = Math.max(0, Math.round((new Date(iso).getTime() - Date.now()) / 60000));
  const when = new Date(iso).toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit" });
  if (minutes >= 48 * 60) return `Resets ${when}`;
  const hours = Math.floor(minutes / 60);
  return `Resets in ${hours ? `${hours} h ` : ""}${minutes % 60} min (${when})`;
}

function card(entry) {
  const article = node("article", "usage-card");
  article.dataset.status = entry.status;
  const head = node("header", "usage-card-head");
  head.append(node("strong", "", entry.label));
  if (STATUS[entry.status]) head.append(node("span", "usage-pill", STATUS[entry.status]));
  article.append(head);

  if (Number.isInteger(entry.used) && Number.isInteger(entry.limit) && entry.limit > 0) {
    const share = Math.min(1, entry.used / entry.limit);
    const bar = node("div", "usage-bar");
    bar.setAttribute("role", "meter");
    bar.setAttribute("aria-label", entry.label);
    bar.setAttribute("aria-valuemin", "0");
    bar.setAttribute("aria-valuemax", String(entry.limit));
    bar.setAttribute("aria-valuenow", String(entry.used));
    const fill = node("i");
    fill.style.width = `${Math.max(share * 100, entry.used ? 2 : 0)}%`;
    bar.append(fill);
    const prefix = entry.estimated ? "About " : "";
    article.append(
      bar,
      node("p", "usage-numbers",
        `${prefix}${entry.used.toLocaleString()} of ${entry.limit.toLocaleString()} ${entry.unit}` +
        ` · ${(entry.limit - entry.used).toLocaleString()} left`),
    );
  }
  const reset = resetLabel(entry.resets_at);
  if (reset) article.append(node("p", "sources-note", reset));
  if (entry.note) article.append(node("p", "sources-note", entry.note));
  return article;
}

const clock = (iso) =>
  new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });

// A sentence for the feed header when a budget needs attention, or null when all is well.
export function budgetWarning(cards) {
  const judge = cards.find((entry) => entry.service === "judge");
  const router = cards.find((entry) => entry.service === "openrouter");
  const parts = [];
  if (judge?.status === "warn") {
    parts.push(judge.used >= judge.limit
      ? `Today's judge budget is used up (${judge.used} of ${judge.limit}), so new items stay unjudged until it resets at ${clock(judge.resets_at)}.`
      : `The judge has used ${judge.used} of ${judge.limit} requests today. New items may go unjudged until it resets at ${clock(judge.resets_at)}.`);
  } else if (router?.status === "warn") {
    parts.push(`The free OpenRouter quota is nearly used (${router.used} of ${router.limit} today, shared with anything else using this key).`);
  }
  return parts.length ? parts.join(" ") : null;
}

export async function loadBudgetCards(refresh = false) {
  const response = await fetch(`/api/usage${refresh ? "?refresh=true" : ""}`, { cache: "no-store" });
  if (!response.ok) throw new Error("Usage unavailable");
  return response.json();
}

export async function showUsage(container, status, refresh = false) {
  status.textContent = "Loading usage…";
  try {
    const cards = await loadBudgetCards(refresh);
    container.replaceChildren(...cards.map(card));
    status.textContent = `Checked at ${new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}.`;
  } catch {
    status.textContent = "Could not load usage. Try Refresh.";
  }
}
