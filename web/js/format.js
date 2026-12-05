const NAMES = {
  youtube: "YouTube", substack: "Substack", arxiv: "arXiv", reddit: "Reddit",
  x: "X", github: "GitHub", hacker_news: "Hacker News",
};
export const providerName = (p) =>
  NAMES[p] ?? p.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());

export function timeAgo(iso) {
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 90) return "just now";
  const m = s / 60; if (m < 60) return `${Math.round(m)}m ago`;
  const h = m / 60; if (h < 24) return `${Math.round(h)}h ago`;
  const d = h / 24; if (d < 30) return `${Math.round(d)}d ago`;
  return new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
}

export function runTime(iso) {
  const d = new Date(iso), now = new Date();
  const t = d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  const same = d.toDateString() === now.toDateString();
  const y = new Date(now); y.setDate(now.getDate() - 1);
  if (same) return `Today, ${t}`;
  if (d.toDateString() === y.toDateString()) return `Yesterday, ${t}`;
  return `${d.toLocaleDateString([], { month: "short", day: "numeric" })}, ${t}`;
}

// Feed snippets can contain HTML; reduce them to plain text.
export function plainText(html) {
  if (!html) return "";
  const doc = new DOMParser().parseFromString(html, "text/html");
  return (doc.body.textContent || "").replace(/\s+/g, " ").trim();
}

export const safeUrl = (u) => (/^https?:\/\//i.test(u) ? u : "#");

export function plural(n, one, many = one + "s") { return `${n} ${n === 1 ? one : many}`; }
