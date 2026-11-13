/**
 * Minimal API client. One place for the base URL, headers, and error handling.
 * The backend serves this page, so requests are same-origin: no base URL, no CORS.
 *
 * @typedef {object} Item
 * @property {string} source
 * @property {string} external_id
 * @property {string} title
 * @property {string} [canonical_url]
 */

/**
 * @param {string} path
 * @returns {Promise<any>}
 */
export async function getJson(path) {
  const response = await fetch(path, { headers: { accept: "application/json" } });
  if (!response.ok) {
    throw new Error(`${response.status} ${response.statusText} — ${path}`);
  }
  return response.json();
}

/**
 * @param {string} path
 * @param {unknown} body
 * @returns {Promise<any>}
 */
export async function postJson(path, body) {
  const response = await fetch(path, {
    method: "POST",
    headers: { "content-type": "application/json", accept: "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    throw new Error(`${response.status} ${response.statusText} — ${path}`);
  }
  return response.json();
}
