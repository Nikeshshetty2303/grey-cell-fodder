import { providerName } from "./format.js?v=sources";
import { loadPreferences, preferencesFor, savePreferences } from "./source-preferences.js?v=quiet";

const sourceCards = document.querySelector("#source-cards");
const sourceStatus = document.querySelector("#sources-status");
const template = document.querySelector("#source-card");
const fields = {
  youtube: ["Channel handle", "@AndrejKarpathy", "@[^\\s/@?#]+"],
  arxiv: ["arXiv query", "cat:cs.CL OR cat:cs.LG"],
  substack: ["Publication URL or slug", "example.substack.com or newsletter.example.com"],
  hacker_news: ["Search terms", "LLM evaluations"],
  hf_papers: ["Topic", "daily"],
  blogs: ["Feed address", "https://example.com/feed.xml", "https://\\S+"],
  github: ["Repository", "owner/name", "[\\w.-]+/[\\w.-]+"],
};
const icons = {
  youtube: "M5 5h14a3 3 0 0 1 3 3v8a3 3 0 0 1-3 3H5a3 3 0 0 1-3-3V8a3 3 0 0 1 3-3Zm5 4 5 3-5 3Z",
  arxiv: "M5 3h9l5 5v13H5ZM14 3v6h5M8 13h8m-8 4h6",
  substack: "M4 4h16M4 8h16M4 12h16v9l-8-4-8 4Z",
  hacker_news: "M3 3h18v18H3ZM8 7l4 6 4-6m-4 6v5",
  hf_papers: "M5 3h14v18H5ZM9 8h6M9 12h6M9 16h4",
  blogs: "M4 11a9 9 0 0 1 9 9M4 4a16 16 0 0 1 16 16M5 19h.01",
  github: "M9 19c-4 1.5-4-2-6-2m12 4v-3.5c0-1 .1-1.4-.5-2 2.8-.3 5.5-1.4 5.5-6a4.6 4.6 0 0 0-1.3-3.2 4.2 4.2 0 0 0-.1-3.2s-1.1-.3-3.5 1.3a12.3 12.3 0 0 0-6.2 0C6.5 2.8 5.4 3.1 5.4 3.1a4.2 4.2 0 0 0-.1 3.2A4.6 4.6 0 0 0 4 9.5c0 4.6 2.7 5.7 5.5 6-.6.6-.6 1.2-.5 2V21",
};

// Sources that bring the same kind of thing sit under one heading. Each keeps its own
// switch, limit and targets.
const groups = { arxiv: "Papers", hf_papers: "Papers", substack: "Articles", blogs: "Articles" };

const draftsByDomain = new Map();
const catalogs = new Map();
let displayedDomain;

export function sourceSettings(domain) {
  const preferences = preferencesFor(domain);
  const drafts = draftsByDomain.get(domain) ?? {};
  return Object.fromEntries(
    [...new Set([...Object.keys(preferences), ...Object.keys(drafts)])].map((provider) => {
      const { enabled, display_limit, defaults, custom = [] } = preferences[provider] ?? {};
      const serialize = ({ id, name, target, enabled }) => ({ id, name, target, enabled });
      return [provider, {
        enabled, display_limit, defaults,
        custom: [...custom, ...(drafts[provider] ?? [])].map(serialize),
      }];
    }),
  );
}

const substackSlug = /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/i;

function parseSubstackTarget(value) {
  if (substackSlug.test(value) && value.toLowerCase() !== "www") {
    const slug = value.toLowerCase();
    return { host: `${slug}.substack.com`, name: slug };
  }
  const handle = /^@([a-z0-9]+)$/i.exec(value)?.[1];
  if (handle) return { profile: `https://substack.com/@${handle}` };

  let url;
  try {
    url = new URL(value.includes("://") ? value : `https://${value}`);
  } catch {
    return {};
  }
  if (!["https:", "http:"].includes(url.protocol) || url.username || url.password || url.port) {
    return {};
  }
  if (["substack.com", "www.substack.com"].includes(url.hostname)) {
    const profileHandle = /^\/(?:@|%40)([a-z0-9]{1,64})\/?$/i.exec(url.pathname)?.[1];
    return profileHandle ? { profile: `https://substack.com/@${profileHandle}` } : {};
  }
  const labels = url.hostname.split(".");
  if (url.hostname === "target.substack-custom-domains.com" || url.hostname.length > 253
    || labels.length < 2 || !/^[a-z]/i.test(labels.at(-1))
    || !labels.every((label) => substackSlug.test(label))) return {};
  const hosted = labels.length === 3 && url.hostname.endsWith(".substack.com");
  return { host: url.hostname, name: hosted ? labels[0] : url.hostname.slice(0, 80) };
}

function persist(domain, status) {
  status.textContent = "";
  savePreferences(domain);
}

function node(tag, className, text) {
  const element = document.createElement(tag);
  element.className = className;
  if (text) element.textContent = text;
  return element;
}

function action(label, description, onClick) {
  const button = node("button", "text-btn", label);
  button.type = "button";
  button.setAttribute("aria-label", description);
  button.addEventListener("click", onClick);
  return button;
}

function limitControl(label, name, value, onChange, status) {
  const control = node("label", "source-limit");
  const input = node("input", "");
  input.type = "number";
  input.min = "1";
  input.max = String(Number.MAX_SAFE_INTEGER);
  input.required = true;
  input.value = String(value);
  input.setAttribute("aria-label", `${label} for ${name}`);
  input.addEventListener("change", () => {
    if (!input.checkValidity()) {
      input.value = String(value);
      status.textContent = `${label} must be a positive whole number.`;
      return;
    }
    value = input.valueAsNumber;
    status.textContent = "";
    onChange(value);
  });
  control.append(label, input);
  return control;
}

function icon(provider) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  const path = document.createElementNS(ns, "path");
  path.setAttribute("d", icons[provider]);
  svg.append(path);
  return svg;
}

function renderCard(source, domain, hasDiscovery) {
  const provider = source.name;
  const name = providerName(provider);
  const status = sourceStatus;
  const settings = preferencesFor(domain)[provider] ??= { defaults: {}, custom: [] };
  const saved = settings.custom;
  const temporary = draftsByDomain.get(domain)[provider] ??= [];
  const card = template.content.firstElementChild.cloneNode(true);
  const header = card.querySelector(".source-expand");
  const body = card.querySelector(".source-body");
  const count = card.querySelector(".source-count");
  const list = card.querySelector(".source-targets");
  const toggle = card.querySelector(".source-switch");
  const form = card.querySelector("form");
  const nameInput = form.elements.namedItem("name");
  const targetInput = form.elements.namedItem("target");
  const isSubstack = provider === "substack";
  const [label, placeholder, pattern] = fields[provider];
  body.id = `source-${provider}`;
  header.setAttribute("aria-controls", body.id);
  header.querySelector("strong").textContent = name;
  card.querySelector(".source-icon").append(icon(provider));
  // Daily Papers is one fixed feed, so there is nothing to add.
  if (provider === "hf_papers") card.querySelector(".source-add").hidden = true;
  form.querySelector("label span").textContent = label;
  targetInput.placeholder = placeholder;
  targetInput.addEventListener("input", () => targetInput.setCustomValidity(""));
  const profileLink = isSubstack
    ? node("a", "sources-note", "Open profile to choose a publication")
    : null;
  const profileResults = isSubstack ? node("div", "source-profile-results") : null;
  const submit = form.querySelector("button[type='submit']");
  let profileLookup;
  if (profileLink) {
    nameInput.required = false;
    nameInput.placeholder = "Optional";
    const help = node("small", "sources-note", "Paste a writer profile, publication link, or Substack slug.");
    help.id = `${body.id}-target-help`;
    targetInput.setAttribute("aria-describedby", help.id);
    targetInput.after(help);
    profileLink.hidden = true;
    profileLink.target = "_blank";
    profileLink.rel = "noopener noreferrer";
    targetInput.closest("label").after(profileLink);
    profileLink.after(profileResults);
    targetInput.addEventListener("input", () => {
      profileLookup?.abort();
      profileResults.replaceChildren();
      const { profile } = parseSubstackTarget(targetInput.value.trim());
      profileLink.hidden = true;
      submit.textContent = profile ? "Find publications" : "Add for this session";
      submit.disabled = false;
    });
  }
  toggle.setAttribute("aria-label", `Activate ${name}`);
  toggle.checked = settings.enabled ?? source.enabled;
  const limitNote = node("p", "sources-note source-coverage-note");
  limitNote.setAttribute("role", "status");
  if (isSubstack) {
    card.querySelector(".source-add summary").textContent = "Add publication";
  }
  body.prepend(limitControl("Items per run", name, settings.display_limit ?? source.display_limit ?? 10, (value) => {
    settings.display_limit = value;
    persist(domain, status);
    updateCount();
  }, status), limitNote);

  function updateCount() {
    const active = list.querySelectorAll("input:checked").length;
    const total = list.children.length;
    const targetSummary = total
      ? `${active} of ${total} active`
      : (isSubstack ? "No publications" : "No saved targets");
    count.textContent = toggle.checked
      ? (!total && hasDiscovery ? "Discovery only" : targetSummary)
      : "Off";
    card.classList.toggle("source-inactive", !toggle.checked);
    const limit = settings.display_limit ?? source.display_limit ?? 10;
    limitNote.hidden = !toggle.checked || active <= limit;
    limitNote.textContent = `${active} active targets share ${limit} result slots. Some targets may be left out.`;
  }

  function addRow(target, kind) {
    const row = node("li", "source-target");
    const details = node("div", "source-target-info");
    const address = isSubstack ? target.target.replace(/\/feed\/?$/, "") : target.target;
    details.append(node("strong", "", target.name), node("small", "", address));
    const controls = node("div", "source-target-controls");
    const input = node("input", "source-switch");
    input.type = "checkbox";
    input.setAttribute("role", "switch");
    input.setAttribute("aria-label", `Activate ${target.name}`);
    input.checked = kind === "Default" ? (settings.defaults[target.id] ?? target.enabled) : target.enabled;
    input.addEventListener("change", () => {
      if (kind === "Default") settings.defaults[target.id] = input.checked;
      else target.enabled = input.checked;
      if (kind !== "This session") persist(domain, status);
      updateCount();
    });
    controls.append(node("span", "source-target-kind", kind), input);
    if (kind === "This session") {
      controls.append(action("Keep", `Keep ${target.name}`, () => {
        temporary.splice(temporary.indexOf(target), 1);
        saved.push(target);
        persist(domain, status);
        addRow(target, "Saved").querySelector("input").focus();
        row.remove();
        updateCount();
      }));
    }
    if (kind !== "Default") {
      controls.append(action("Delete", `Delete ${target.name}`, () => {
        const targets = kind === "Saved" ? saved : temporary;
        targets.splice(targets.indexOf(target), 1);
        if (kind === "Saved") persist(domain, status);
        row.remove();
        updateCount();
        card.querySelector(".source-add summary").focus();
      }));
    }
    row.append(details, controls);
    list.append(row);
    return row;
  }

  for (const [targets, kind] of [
    [source.targets, "Default"], [saved, "Saved"], [temporary, "This session"],
  ]) {
    for (const target of targets) addRow(target, kind);
  }
  updateCount();
  header.addEventListener("click", () => {
    body.hidden = !body.hidden;
    header.setAttribute("aria-expanded", String(!body.hidden));
  });
  toggle.addEventListener("change", () => {
    settings.enabled = toggle.checked;
    persist(domain, status);
    updateCount();
  });
  function addTarget(name, target) {
    const targetLimit = isSubstack ? 50 : 25;
    if (saved.length + temporary.length >= targetLimit) {
      status.textContent = `This list can have up to ${targetLimit} added targets.`;
      return;
    }
    const added = { id: crypto.randomUUID(), name, target, enabled: true };
    temporary.push(added);
    const row = addRow(added, "This session");
    row.classList.add("source-target-added");
    form.reset();
    submit.textContent = "Add for this session";
    if (profileResults) profileResults.replaceChildren();
    if (profileLink) profileLink.hidden = true;
    form.closest("details").open = false;
    status.textContent = `Added ${name} for this session.`;
    row.querySelector("input").focus();
    updateCount();
  }

  async function findPublications(profile) {
    profileLookup?.abort();
    const request = new AbortController();
    profileLookup = request;
    const handle = profile.split("@")[1];
    const message = node("p", "sources-note", "Looking for publications…");
    message.setAttribute("role", "status");
    profileResults.replaceChildren(message);
    profileLink.hidden = true;
    submit.disabled = true;
    try {
      const query = new URLSearchParams({ handle });
      const response = await fetch(`/api/feed/substack/publications?${query}`, { signal: request.signal });
      if (!response.ok) throw new Error("Publication lookup failed");
      const results = await response.json();
      if (request.signal.aborted) return;
      message.textContent = results.length
        ? "Choose a publication to add."
        : "No public publications found for this profile.";
      profileLink.hidden = results.length > 0;
      for (const publication of results) {
        const selection = action(`Add ${publication.name}`, `Add ${publication.name}`, () => {
          const target = parseSubstackTarget(publication.url);
          if (target.host) {
            addTarget(nameInput.value.trim() || publication.name, `https://${target.host}/feed`);
          }
        });
        selection.className = "sources-button";
        profileResults.append(selection);
      }
    } catch {
      if (request.signal.aborted) return;
      message.textContent = "Could not find publications. Try again or open the profile.";
      profileLink.hidden = false;
    } finally {
      if (!request.signal.aborted) submit.disabled = false;
    }
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    let name = nameInput.value.trim();
    let target = targetInput.value.trim();
    if (isSubstack) {
      const publication = parseSubstackTarget(target);
      if (publication.profile) {
        profileLink.href = publication.profile;
        await findPublications(publication.profile);
        return;
      }
      if (!publication.host) {
        targetInput.setCustomValidity("Enter a Substack profile link, publication link, or slug.");
        targetInput.reportValidity();
        return;
      }
      target = `https://${publication.host}/feed`;
      name ||= publication.name;
    }
    if (!name || !target) {
      status.textContent = "Enter a name and target.";
      (name ? targetInput : nameInput).focus();
      return;
    }
    if (pattern && !new RegExp(`^(?:${pattern})$`, "i").test(target)) {
      targetInput.setCustomValidity(`Enter a value like ${placeholder}.`);
      targetInput.reportValidity();
      return;
    }
    addTarget(name, target);
  });
  return card;
}

// A group takes the place of its first source, so the provider order otherwise holds.
function grouped(entries) {
  const blocks = new Map();
  for (const [provider, card] of entries) {
    const title = groups[provider];
    if (!title) {
      blocks.set(provider, card);
      continue;
    }
    if (!blocks.has(title)) {
      const block = node("section", "source-group");
      block.append(node("h2", "", title));
      blocks.set(title, block);
    }
    blocks.get(title).append(card);
  }
  return [...blocks.values()];
}

export async function showSources(domain, queries = {}, defaultTopics = []) {
  displayedDomain = domain;
  if (!draftsByDomain.has(domain)) draftsByDomain.set(domain, {});
  sourceCards.replaceChildren();
  sourceStatus.textContent = "Loading sources…";
  try {
    const setup = await loadPreferences(domain);
    if (!catalogs.has(domain)) {
      const response = await fetch(`/api/feed/sources?${new URLSearchParams({ domain })}`);
      if (!response.ok) throw new Error("Sources unavailable");
      const sources = (await response.json()).filter((source) => Object.hasOwn(fields, source.name));
      catalogs.set(domain, sources);
    }
    if (displayedDomain !== domain) return;
    const active = (setup.topics ?? defaultTopics).filter((topic) => topic.enabled);
    sourceCards.replaceChildren(...grouped(catalogs.get(domain).map((source) => [source.name, renderCard(
      source, domain, source.name === "youtube"
        ? active.some((topic) => topic.phrases.length > 0)
        : active.length > 0 && Object.keys(queries[source.name] ?? {}).length > 0,
    )])));
    sourceStatus.textContent = "";
  } catch {
    if (displayedDomain === domain) sourceStatus.textContent = "Could not load sources. Reopen Settings to retry.";
  }
}
