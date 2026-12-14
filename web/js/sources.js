import { providerName } from "./format.js?v=sources";
import { loadPreferences, preferencesFor, savePreferences } from "./source-preferences.js?v=v5";

const sourceCards = document.querySelector("#source-cards");
const sourceStatus = document.querySelector("#sources-status");
const template = document.querySelector("#source-card");
const feedSize = document.querySelector("#feed-size");
const fields = {
  youtube: ["Channel handle", "@AndrejKarpathy", "@[^\\s/@?#]+"],
  arxiv: ["arXiv query", "cat:cs.CL OR cat:cs.LG"],
  substack: ["Publication URL or slug", "example.substack.com or newsletter.example.com"],
  hacker_news: ["Search terms", "LLM evaluations"],
  hf_papers: ["Topic", "daily"],
  blogs: ["Feed address", "https://example.com/feed.xml", "https://\\S+"],
  github: ["Repository", "owner/name", "[\\w.-]+/[\\w.-]+"],
};
// Sources that bring the same kind of thing sit under one heading. Each keeps its own
// switch, limit and targets.
const groups = {
  youtube: "Video, news and code", hacker_news: "Video, news and code",
  github: "Video, news and code", arxiv: "Papers", hf_papers: "Papers", substack: "Articles", blogs: "Articles",
};

const draftsByDomain = new Map();
const catalogs = new Map();
let displayedDomain;

export function sourceSettings(domain) {
  const preferences = preferencesFor(domain);
  const drafts = draftsByDomain.get(domain) ?? {};
  return Object.fromEntries(
    [...new Set([...Object.keys(preferences), ...Object.keys(drafts)])].map((provider) => {
      const { enabled, weight, defaults, custom = [] } = preferences[provider] ?? {};
      const serialize = ({ id, name, target, enabled }) => ({ id, name, target, enabled });
      return [provider, {
        enabled, weight, defaults,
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

// How much of a source to show. It moves the source's items up or down; it never cuts them.
function weightControl(name, value, onChange) {
  const control = node("label", "source-limit");
  const select = node("select", "");
  select.setAttribute("aria-label", `How much to show from ${name}`);
  for (const [option, label] of [["more", "More"], ["normal", "Normal"], ["less", "Less"]]) {
    select.append(new Option(label, option, false, option === value));
  }
  select.addEventListener("change", () => onChange(select.value));
  control.append("Show", select);
  return control;
}

// The same company logo the feed cards use, so a source looks the same everywhere.
function icon(name, provider) {
  const mark = node("span", "item-source");
  mark.dataset.source = provider;
  mark.setAttribute("aria-hidden", "true");
  mark.append(node("b", "", name.charAt(0).toUpperCase()));
  return mark;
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
  card.querySelector(".source-icon").append(icon(name, provider));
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
  if (isSubstack) {
    card.querySelector(".source-add summary").textContent = "Add publication";
  }
  body.prepend(weightControl(name, settings.weight ?? source.weight ?? "normal", (value) => {
    settings.weight = value;
    persist(domain, status);
  }));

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

feedSize.addEventListener("change", async () => {
  const domain = displayedDomain;
  const setup = await loadPreferences(domain);
  setup.feed_size = Number(feedSize.value);
  savePreferences(domain);
});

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
    feedSize.value = String(setup.feed_size ?? 40);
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
