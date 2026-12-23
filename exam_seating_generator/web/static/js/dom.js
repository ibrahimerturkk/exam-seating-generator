/** Small helpers for building and updating the page. */

export const $ = id => document.getElementById(id);

/** h("button", { class: "button", onclick: save }, "Save") */
export function h(tag, attributes = {}, ...children) {
  const element = document.createElement(tag);
  for (const [name, value] of Object.entries(attributes)) {
    if (value === undefined || value === null || value === false) continue;
    if (name === "class") element.className = value;
    else if (name === "data") Object.assign(element.dataset, value);
    else if (name === "style") for (const [key, setting] of Object.entries(value)) element.style.setProperty(key, setting);
    else if (name.startsWith("on")) element.addEventListener(name.slice(2), value);
    else element.setAttribute(name, value === true ? "" : value);
  }
  element.append(...children.flat().filter(child => child !== undefined && child !== null && child !== false));
  return element;
}

export function icon(name) {
  const space = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(space, "svg"), use = document.createElementNS(space, "use");
  svg.setAttribute("class", "icon");
  svg.setAttribute("aria-hidden", "true");
  use.setAttribute("href", `#i-${name}`);
  svg.append(use);
  return svg;
}

/** Show text, and hide its element when there is none. */
export function setText(id, text) {
  $(id).textContent = text ?? "";
  $(id).hidden = !text;
}

/** Open every closed part of the page around an element. */
export function unfold(element) {
  for (let part = element.closest("details"); part; part = part.parentElement.closest("details")) part.open = true;
}

export function reveal(field) {
  unfold(field);
  field.scrollIntoView({ block: "center" });
  field.focus({ preventScroll: true });
}

/** Open a dialog, without messages behind it that nobody could read or close. */
export function openDialog(id) {
  $("toasts").replaceChildren();
  if (!$(id).open) $(id).showModal();
}

/** Never overwrite a field while someone is typing in it. */
export function setValue(field, value) {
  if (field !== document.activeElement && field.value !== String(value ?? "")) field.value = value ?? "";
}

export function download(name, content, type) {
  const url = URL.createObjectURL(new Blob([content], { type }));
  const link = h("a", { href: url, download: name });
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Read one chosen file, and allow choosing the same file again afterwards. */
export function onFile(input, handle) {
  input.addEventListener("change", async () => {
    const file = input.files[0];
    if (!file) return;
    try { await handle(file); } finally { input.value = ""; }
  });
}
