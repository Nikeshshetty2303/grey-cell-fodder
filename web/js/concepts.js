import { loadPreferences, setConcepts } from "./source-preferences.js?v=youtube-concepts";

const form = document.getElementById("concept-form");
const editor = document.getElementById("concept-editor");
const editorTitle = document.getElementById("concept-editor-title");
const formStatus = document.getElementById("concept-form-status");
const list = document.getElementById("concept-list");
const status = document.getElementById("concept-status");
const add = document.getElementById("concept-add");
const cancel = document.getElementById("concept-cancel");
const nameField = form.elements.namedItem("name");
const searchOrderField = form.elements.namedItem("search_order");
const phrases = {
  rows: document.getElementById("concept-phrases"),
  add: document.getElementById("concept-add-phrase"),
  label: "Search phrase",
  placeholder: "e.g. context management for LLMs",
  limit: 8,
};
const terms = {
  rows: document.getElementById("concept-terms"),
  add: document.getElementById("concept-add-term"),
  label: "Related term",
  placeholder: "e.g. context compaction",
  limit: 20,
};
let domain;
let concepts = [];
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
  const concept = concepts[index];
  editing = index;
  editorTitle.textContent = concept ? "Edit concept" : "New concept";
  nameField.value = concept?.name ?? "";
  searchOrderField.value = concept?.search_order ?? "relevance";
  setRows(phrases, concept?.phrases ?? [""]);
  setRows(terms, concept?.terms ?? []);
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
  concepts = next;
  setConcepts(domain, next);
  render();
}

function render() {
  add.disabled = concepts.length >= 20;
  list.replaceChildren(...concepts.map((concept, index) => {
    const row = document.createElement("li");
    row.className = "concept-row source-card";
    const description = document.createElement("div");
    const heading = document.createElement("strong");
    heading.textContent = concept.name;
    const phrases = document.createElement("p");
    phrases.textContent = concept.phrases.join(" · ");
    const terms = document.createElement("p");
    terms.textContent = concept.terms.length ? `Related terms: ${concept.terms.join(", ")}` : "";
    terms.hidden = !concept.terms.length;
    description.append(heading, phrases, terms);
    const controls = document.createElement("div");
    controls.className = "source-target-controls";
    const toggle = document.createElement("input");
    toggle.type = "checkbox";
    toggle.className = "source-switch";
    toggle.setAttribute("role", "switch");
    toggle.setAttribute("aria-label", `Activate ${concept.name}`);
    toggle.checked = concept.enabled;
    toggle.addEventListener("change", () => {
      const next = concepts.with(index, { ...concept, enabled: toggle.checked });
      concepts = next;
      setConcepts(domain, next);
    });
    const edit = action("Edit", concept.name, () => openEditor(index));
    edit.classList.add("concept-edit");
    controls.append(toggle, edit,
      action("Remove", concept.name, () => {
        closeEditor();
        write(concepts.filter((_, position) => position !== index));
        add.focus();
      }));
    row.append(description, controls);
    return row;
  }));
}

export async function showConcepts(selectedDomain, defaults = []) {
  const current = ++request;
  domain = selectedDomain;
  closeEditor();
  list.replaceChildren();
  add.disabled = true;
  status.textContent = "Loading concepts…";
  try {
    const setup = await loadPreferences(selectedDomain);
    if (current !== request) return;
    concepts = setup.concepts ?? defaults;
    status.textContent = "";
    render();
  } catch {
    if (current === request) status.textContent = "Could not load concepts.";
  }
}

const values = (group) => [...new Set([...group.rows.querySelectorAll("input")]
  .map((input) => input.value.trim()).filter(Boolean))];

form.addEventListener("submit", (event) => {
  event.preventDefault();
  const name = nameField.value.trim();
  const searchPhrases = values(phrases);
  if (!name || !searchPhrases.length) {
    formStatus.textContent = "Enter a concept name and at least one search phrase.";
    return;
  }
  if (concepts.some((item, index) => index !== editing && item.name.toLowerCase() === name.toLowerCase())) {
    formStatus.textContent = "A concept with that name already exists.";
    return;
  }
  const index = editing < 0 ? concepts.length : editing;
  const concept = {
    name, phrases: searchPhrases, terms: values(terms),
    enabled: concepts[index]?.enabled ?? true,
    search_order: searchOrderField.value,
  };
  const next = index === concepts.length ? [...concepts, concept] : concepts.with(index, concept);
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
