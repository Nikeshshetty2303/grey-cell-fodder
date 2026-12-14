// Activity → Usage: what each service allows, how much is used, and when it resets.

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
  const isRouter = entry.service === "openrouter";
  const article = node("article", "usage-card");
  article.dataset.status = entry.status;
  const head = node("header", "usage-card-head");
  head.append(node("strong", "", entry.label));
  if (STATUS[entry.status]) head.append(node("span", "usage-pill", STATUS[entry.status]));
  article.append(head);

  if (Number.isInteger(entry.used) && Number.isInteger(entry.limit) && entry.limit > 0) {
    const share = Math.min(1, entry.used / entry.limit);
    const percent = `${Math.round(share * 100)}%`;
    const bar = node("div", "usage-ring", percent);
    bar.style.setProperty("--share", percent);
    bar.setAttribute("role", "meter");
    bar.setAttribute("aria-label", entry.label);
    bar.setAttribute("aria-valuemin", "0");
    bar.setAttribute("aria-valuemax", String(entry.limit));
    bar.setAttribute("aria-valuenow", String(entry.used));
    const prefix = entry.estimated ? "About " : "";
    const unit = isRouter ? "free requests today" : entry.unit;
    const remaining = Math.max(0, entry.limit - entry.used);
    const left = `${remaining.toLocaleString()} left`;
    article.append(
      bar,
      node("p", "usage-numbers",
        `${prefix}${entry.used.toLocaleString()} of ${entry.limit.toLocaleString()} ${unit} · ${left}`),
    );
  } else if (isRouter && entry.status !== "unavailable") {
    article.append(node("p", "sources-note", "OpenRouter did not report a daily request limit."));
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
  // The judge spends OpenRouter's free requests, so their count is the one that matters.
  const router = cards.find((entry) => entry.service === "openrouter");
  if (router?.status !== "warn") return null;
  const reset = clock(router.resets_at);
  return router.used >= router.limit
    ? `Today's free OpenRouter requests are used up (${router.used} of ${router.limit}), so new items stay unjudged until they reset at ${reset}.`
    : `${router.used} of ${router.limit} free OpenRouter requests are used today. New items may go unjudged until they reset at ${reset}.`;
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
