import { loadPreferences, setConcepts } from "./source-preferences.js?v=youtube-concepts";

const form = document.getElementById("concept-form");
const list = document.getElementById("concept-list");
const status = document.getElementById("concept-status");
const add = document.getElementById("concept-add");
const cancel = document.getElementById("concept-cancel");
const nameField = form.elements.namedItem("name");
const phraseField = form.elements.namedItem("phrases");
const termsField = form.elements.namedItem("terms");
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
  form.hidden = true;
  form.reset();
  editing = -1;
}

function openEditor(index) {
  const concept = concepts[index];
  editing = index;
  nameField.value = concept?.name ?? "";
  phraseField.value = concept?.phrases.join("\n") ?? "";
  termsField.value = concept?.terms.join("\n") ?? "";
  status.textContent = "";
  form.hidden = false;
  nameField.focus();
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
    controls.append(toggle,
      action("Edit", concept.name, () => openEditor(index)),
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

const lines = (value) => [...new Set(value.split(/\r?\n/).map((line) => line.trim()).filter(Boolean))];

form.addEventListener("submit", (event) => {
  event.preventDefault();
  const name = nameField.value.trim();
  const phrases = lines(phraseField.value);
  const terms = lines(termsField.value);
  if (!name || !phrases.length) {
    status.textContent = "Enter a concept name and at least one search phrase.";
    return;
  }
  if (phrases.length > 8 || terms.length > 20 || [...phrases, ...terms].some((line) => line.length > 120)) {
    status.textContent = "Use up to 8 phrases and 20 related terms, with up to 120 characters per line.";
    return;
  }
  if (concepts.some((item, index) => index !== editing && item.name.toLowerCase() === name.toLowerCase())) {
    status.textContent = "A concept with that name already exists.";
    return;
  }
  const concept = { name, phrases, terms, enabled: concepts[editing]?.enabled ?? true };
  const next = editing < 0 ? [...concepts, concept] : concepts.with(editing, concept);
  closeEditor();
  status.textContent = "";
  write(next);
  add.focus();
});
add.addEventListener("click", () => openEditor(-1));
cancel.addEventListener("click", () => {
  closeEditor();
  status.textContent = "";
  add.focus();
});
