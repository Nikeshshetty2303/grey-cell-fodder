// Settings → Persona: what the judge is told about the reader, in the reader's own words.

const MAX = 2000;
let loaded;

function when(iso) {
  return new Date(iso).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}

function paint(view, ui) {
  loaded = view;
  ui.text.value = view.stated;
  ui.topics.textContent = view.topics;
  ui.activity.textContent = view.activity;
  ui.updated.textContent = `File updated ${when(view.updated_at)}.`;
  ui.count.textContent = `${view.stated.length.toLocaleString()} of ${MAX.toLocaleString()} characters`;
  ui.save.disabled = true;
  ui.reset.disabled = view.stated === view.default;
}

async function request(domain, options = {}) {
  const response = await fetch(`/api/feed/persona?${new URLSearchParams({ domain })}`, {
    cache: "no-store", ...options,
  });
  if (!response.ok) {
    let detail = "";
    try { detail = (await response.json()).detail?.[0]?.msg ?? ""; } catch { /* not JSON */ }
    throw new Error(detail || "Could not reach the persona.");
  }
  return response.json();
}

export function setupPersona(domainOf) {
  const ui = {
    text: document.getElementById("persona-text"),
    activity: document.getElementById("persona-activity"),
    topics: document.getElementById("persona-topics"),
    updated: document.getElementById("persona-updated"),
    count: document.getElementById("persona-count"),
    status: document.getElementById("persona-status"),
    save: document.getElementById("persona-save"),
    reset: document.getElementById("persona-reset"),
  };
  ui.text.maxLength = MAX;
  ui.text.addEventListener("input", () => {
    ui.count.textContent = `${ui.text.value.length.toLocaleString()} of ${MAX.toLocaleString()} characters`;
    ui.save.disabled = ui.text.value === loaded?.stated;
  });

  async function send(stated, message) {
    ui.save.disabled = ui.reset.disabled = true;
    ui.status.textContent = "Saving…";
    try {
      paint(await request(domainOf(), {
        method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ stated }),
      }), ui);
      ui.status.textContent = message;
    } catch (error) {
      ui.status.textContent = error.message;
      ui.save.disabled = ui.text.value === loaded?.stated;
      ui.reset.disabled = false;
    }
  }
  ui.save.addEventListener("click", () => send(ui.text.value, "Saved. It shapes items judged from now on."));
  ui.reset.addEventListener("click", () => send("", "Restored the default."));

  return async function show() {
    ui.status.textContent = "Loading…";
    try {
      paint(await request(domainOf()), ui);
      ui.status.textContent = "";
    } catch (error) {
      ui.status.textContent = error.message;
    }
  };
}
