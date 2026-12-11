import { loadPreferences, setTopics } from "./source-preferences.js?v=topics";

const form = document.getElementById("topic-form");
const editor = document.getElementById("topic-editor");
const editorTitle = document.getElementById("topic-editor-title");
const formStatus = document.getElementById("topic-form-status");
const list = document.getElementById("topic-list");
const status = document.getElementById("topic-status");
const add = document.getElementById("topic-add");
const cancel = document.getElementById("topic-cancel");
const nameField = form.elements.namedItem("name");
const descriptionField = form.elements.namedItem("description");
const searchOrderField = form.elements.namedItem("search_order");
const arxivField = form.elements.namedItem("arxiv_query");
const phrases = {
  rows: document.getElementById("topic-phrases"),
  add: document.getElementById("topic-add-phrase"),
  label: "Search phrase",
  placeholder: "e.g. context management for LLMs",
  limit: 8,
};
const terms = {
  rows: document.getElementById("topic-terms"),
  add: document.getElementById("topic-add-term"),
  label: "Related term",
  placeholder: "e.g. context compaction",
  limit: 20,
};
let domain;
let topics = [];
let editing = -1;
let request = 0;

function action(label, name, click) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "text-btn";
  button.textContent = label;
  button.setAttribute("aria-label", `${label} ${name}`);
  button.addEventListener("click", click);
  return button;
}

function closeEditor() {
  if (editor.open) editor.close();
  formStatus.textContent = "";
  form.reset();
  editing = -1;
}

function openEditor(index) {
  const topic = topics[index];
  editing = index;
  editorTitle.textContent = topic ? "Edit topic" : "New topic";
  nameField.value = topic?.name ?? "";
  descriptionField.value = topic?.description ?? "";
  searchOrderField.value = topic?.search_order ?? "relevance";
  arxivField.value = topic?.arxiv_query ?? "";
  setRows(phrases, topic?.phrases ?? []);
  setRows(terms, topic?.terms ?? (topic ? [] : [""]));
  formStatus.textContent = "";
  editor.showModal();
  nameField.focus();
}

function updateRows(group) {
  [...group.rows.children].forEach((row, index) => {
    const label = `${group.label} ${index + 1}`;
    row.firstElementChild.setAttribute("aria-label", label);
    row.lastElementChild.setAttribute("aria-label", `Remove ${label.toLowerCase()}`);
  });
  group.add.disabled = group.rows.children.length >= group.limit;
}

function appendRow(group, value = "") {
  const row = document.createElement("div");
  row.className = "concept-input-row";
  const input = document.createElement("input");
  input.maxLength = 120;
  input.placeholder = group.placeholder;
  input.value = value;
  row.append(input, action("Remove", group.label, () => {
    const next = row.nextElementSibling ?? row.previousElementSibling;
    row.remove();
    updateRows(group);
    (next?.firstElementChild ?? group.add).focus();
  }));
  group.rows.append(row);
  return input;
}

function setRows(group, values) {
  group.rows.replaceChildren();
  for (const value of values) appendRow(group, value);
  updateRows(group);
}

for (const group of [phrases, terms]) {
  group.add.addEventListener("click", () => {
    const input = appendRow(group);
    updateRows(group);
    input.focus();
  });
}

function write(next) {
  topics = next;
  setTopics(domain, next);
  render();
}

function line(text, hidden = false) {
  const p = document.createElement("p");
  p.textContent = text;
  p.hidden = hidden || !text;
  return p;
}

function render() {
  add.disabled = topics.length >= 20;
  status.textContent = topics.length ? "" : "No topics yet. Add one so Discover has something to look for.";
  list.replaceChildren(...topics.map((topic, index) => {
    const row = document.createElement("li");
    row.className = "concept-row source-card";
    const description = document.createElement("div");
    const heading = document.createElement("strong");
    heading.textContent = topic.name;
    description.append(
      heading,
      line(topic.description),
      line(topic.terms.length ? `Related terms: ${topic.terms.join(", ")}` : ""),
      line(topic.phrases.length
        ? `YouTube: ${topic.phrases.join(" · ")}`
        : "Not searched on YouTube. Add a search phrase to include it."),
    );
    const controls = document.createElement("div");
    controls.className = "source-target-controls";
    const toggle = document.createElement("input");
    toggle.type = "checkbox";
    toggle.className = "source-switch";
    toggle.setAttribute("role", "switch");
    toggle.setAttribute("aria-label", `Activate ${topic.name}`);
    toggle.checked = topic.enabled;
    toggle.addEventListener("change", () => {
      const next = topics.with(index, { ...topic, enabled: toggle.checked });
      topics = next;
      setTopics(domain, next);
    });
    const edit = action("Edit", topic.name, () => openEditor(index));
    edit.classList.add("concept-edit");
    controls.append(toggle, edit,
      action("Remove", topic.name, () => {
        closeEditor();
        write(topics.filter((_, position) => position !== index));
        add.focus();
      }));
    row.append(description, controls);
    return row;
  }));
}

export async function showTopics(selectedDomain, defaults = []) {
  const current = ++request;
  domain = selectedDomain;
  closeEditor();
  list.replaceChildren();
  add.disabled = true;
  status.textContent = "Loading topics…";
  try {
    const setup = await loadPreferences(selectedDomain);
    if (current !== request) return;
    topics = setup.topics ?? defaults;
    render();
  } catch {
    if (current === request) status.textContent = "Could not load topics.";
  }
}

const values = (group) => [...new Set([...group.rows.querySelectorAll("input")]
  .map((input) => input.value.trim()).filter(Boolean))];

form.addEventListener("submit", (event) => {
  event.preventDefault();
  const name = nameField.value.trim();
  if (!name) {
    formStatus.textContent = "Enter a topic name.";
    return;
  }
  if (topics.some((item, index) => index !== editing && item.name.toLowerCase() === name.toLowerCase())) {
    formStatus.textContent = "A topic with that name already exists.";
    return;
  }
  const index = editing < 0 ? topics.length : editing;
  const topic = {
    name,
    description: descriptionField.value.trim(),
    phrases: values(phrases),
    terms: values(terms),
    enabled: topics[index]?.enabled ?? true,
    search_order: searchOrderField.value,
    arxiv_query: arxivField.value.trim() || null,
  };
  const next = index === topics.length ? [...topics, topic] : topics.with(index, topic);
  closeEditor();
  write(next);
  list.children[index].querySelector(".concept-edit").focus();
});
add.addEventListener("click", () => openEditor(-1));
cancel.addEventListener("click", closeEditor);
editor.addEventListener("cancel", (event) => {
  event.preventDefault();
  closeEditor();
});
