// Talks to the FastAPI backend. Add ?demo to the URL to use sample data without a backend.

export const demoMode = new URLSearchParams(location.search).has("demo");

export async function fetchDomains() {
  const response = await fetch("/api/feed/domains");
  if (!response.ok) throw new Error("Could not load domains.");
  return response.json();
}

export async function fetchRunHistory(domain) {
  const response = await fetch(`/api/feed/runs?${new URLSearchParams({ domain })}`, { cache: "no-store" });
  if (!response.ok) throw new Error("Could not load run history from the server.");
  return response.json();
}

export async function deleteRunHistory(domain) {
  const response = await fetch(`/api/feed/runs?${new URLSearchParams({ domain })}`, { method: "DELETE" });
  if (!response.ok) throw new Error("Could not clear run history on the server.");
}

export async function resetMemory(domain) {
  const response = await fetch(`/api/feed/memory?${new URLSearchParams({ domain })}`, { method: "DELETE" });
  if (!response.ok) throw new Error(response.status === 409
    ? "Wait for the feed run to finish, then try again."
    : "Could not confirm the reset. Try again.");
}

export async function runRefresh(domain, settings, discover) {
  if (demoMode) return { items: await demoRefresh(), coverage: {} };

  let res;
  try {
    const query = new URLSearchParams({ domain, discover });
    res = await fetch(`/api/feed/runs?${query}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(settings),
    });
  } catch {
    throw new Error("Can't reach the backend. Check that the server is running.");
  }
  const sourceStatus = JSON.parse(res.headers.get("X-Source-Status") || "{}");
  if (!res.ok) {
    let detail = "";
    try { detail = (await res.json()).detail; } catch { /* body wasn't JSON */ }
    const error = new Error(typeof detail === "string" && detail ? detail : `The server returned ${res.status}.`);
    error.sourceStatus = sourceStatus;
    throw error;
  }
  return { ...((await res.json()) ?? { items: [] }), sourceStatus };
}

// ---- demo data (only used with ?demo) ----
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function demoRefresh() {
  await sleep(1800);
  const now = Date.now();
  const mk = (provider, content_type, title, hoursAgo, snippet, id) => ({
    provider, content_type, title, external_id: id,
    url: `https://example.com/${provider}/${id}`,
    published_at: new Date(now - hoursAgo * 3600e3).toISOString(),
    cover_url: null, snippet: snippet ?? null,
  });
  // Shuffle which items appear so consecutive runs show "new" markers.
  const bump = Math.floor((now / 1000) % 3);
  return [
    mk("youtube", "video", "Let's build GPT: from scratch, in code", 5, "We build a Generatively Pretrained Transformer following the paper.", "y" + (1 + bump)),
    mk("youtube", "video", "Why agents keep failing in production", 30, "A walkthrough of the failure modes.", "y9"),
    mk("arxiv", "paper", "Scaling Test-Time Compute for Small Reasoning Models", 3, "<p>We study how <b>inference-time</b> compute trades off against model size.</p>", "a" + (1 + bump)),
    mk("arxiv", "paper", "A Survey of Retrieval-Augmented Generation Evaluation", 9, "Evaluation of RAG systems remains fragmented.", "a8"),
    mk("arxiv", "paper", "Sparse Mixture of Experts, Revisited", 20, null, "a7"),
    mk("substack", "article", "The AI Engineer's guide to evals", 12, "What to measure before you ship.", "s" + (1 + bump)),
    mk("hacker_news", "post", "Show HN: A tiny vector store in 200 lines", 2, null, "h" + (1 + bump)),
    mk("hacker_news", "post", "LLM inference is memory-bound, and here is why", 7, null, "h9"),
  ];
}
