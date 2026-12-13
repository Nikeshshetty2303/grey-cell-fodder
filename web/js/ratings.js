import { demoMode } from "./api.js?v=sqlite-history";
import { itemKey } from "./store.js?v=sqlite-preferences";

// Latest verdict per item, per domain: Map<domain, Map<itemKey, { verdict, reason }>>.
const ratings = new Map();
const loading = new Map();

export function ratingFor(domain, item) {
  return ratings.get(domain)?.get(itemKey(item)) ?? null;
}

export async function loadRatings(domain) {
  if (ratings.has(domain)) return;
  if (demoMode) {
    ratings.set(domain, new Map());
    return;
  }
  if (!loading.has(domain)) {
    loading.set(domain, (async () => {
      const response = await fetch(`/api/feed/ratings?${new URLSearchParams({ domain })}`, { cache: "no-store" });
      if (!response.ok) throw new Error("Could not load ratings.");
      const rated = await response.json();
      ratings.set(domain, new Map(rated.map((entry) => [itemKey(entry), entry])));
    })());
  }
  try {
    await loading.get(domain);
  } finally {
    loading.delete(domain);
  }
}

// After a memory reset the server no longer counts earlier ratings, so drop the cached copy.
export function forgetRatings(domain) {
  ratings.delete(domain);
}

export async function sendRating(domain, item, verdict, reason, context) {
  if (!demoMode) {
    const response = await fetch(`/api/feed/ratings?${new URLSearchParams({ domain })}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id: crypto.randomUUID(), item, verdict, reason, ...context }),
    });
    if (!response.ok) throw new Error("Could not record the rating.");
  }
  if (!ratings.has(domain)) ratings.set(domain, new Map());
  ratings.get(domain).set(itemKey(item), { verdict, reason });
}
