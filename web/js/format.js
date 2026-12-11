const NAMES = {
  youtube: "YouTube", substack: "Substack", arxiv: "arXiv", reddit: "Reddit",
  x: "X", github: "GitHub", hacker_news: "Hacker News", hf_papers: "HF Papers", blogs: "Blogs",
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

// Video descriptions are mostly links, chapter lists, and promotion. Keep the opening summary.
const PROMO = /\b(timestamps?|chapters?|speaker info|follow us|subscribe|join (here|us|my|the|our)|sponsored|get tickets|read the transcript)\b/i;
export function cleanSnippet(html, max = 190) {
  let text = plainText(html).replace(/https?:\/\/\S+/g, "").replace(/\s+/g, " ").trim();
  const cut = text.search(PROMO);
  if (cut > 40) text = text.slice(0, cut).trim();
  if (text.length > max) text = `${text.slice(0, text.lastIndexOf(" ", max))}…`;
  return text;
}

export function compactCount(n) {
  const trim = (v) => v.toFixed(1).replace(/\.0$/, "");
  if (n >= 1e6) return `${trim(n / 1e6)}M`;
  if (n >= 1e3) return `${trim(n / 1e3)}k`;
  return String(n);
}

export function durationLabel(seconds) {
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${Math.max(1, minutes)} min`;
  return `${Math.floor(minutes / 60)} h${minutes % 60 ? ` ${minutes % 60} min` : ""}`;
}

export const safeUrl = (u) => (/^https?:\/\//i.test(u) ? u : "#");

export function plural(n, one, many = one + "s") { return `${n} ${n === 1 ? one : many}`; }
