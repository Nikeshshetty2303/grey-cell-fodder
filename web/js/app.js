import { getJson } from "./api.js";

const statusEl = document.querySelector("#status");

/**
 * Prove the frontend/backend loop works before any feature exists.
 * @returns {Promise<void>}
 */
async function boot() {
  if (!statusEl) return;

  try {
    const health = await getJson("/api/health");
    statusEl.textContent = `backend ${health.status} · phase ${health.phase}`;
    statusEl.classList.add("ok");
  } catch (error) {
    statusEl.textContent = "backend offline";
    statusEl.classList.add("error");
    console.error(error);
  }
}

boot();
