/** Short messages about the last edit, with a way to take it back. */

import { $, h, icon } from "./dom.js";
import { currentRevision, undo } from "./store.js";

const SECONDS = 8;
let about = 0; // The draft that the current message describes.

export const undoable = { label: "Undo", run: undo };

export function toast(text, action = null, tone = "info") {
  if (!text) return;
  const close = () => { clearTimeout(timer); box.remove(); };
  let timer = 0;
  const wait = () => { clearTimeout(timer); timer = setTimeout(close, SECONDS * 1000); };
  const box = h("div", { class: `toast ${tone}`, onpointerenter: () => clearTimeout(timer), onpointerleave: wait, onfocusin: () => clearTimeout(timer), onfocusout: wait },
    h("p", {}, text),
    action && h("button", { class: "link", onclick: () => { close(); action.run(); } }, action.label),
    h("button", { class: "close", "aria-label": "Dismiss", onclick: close }, icon("close")));
  $("toasts").replaceChildren(box); // One message at a time, so that nothing piles up.
  wait();
}

/** After another edit the message is old, and its Undo would take back the wrong step. */
export function render() {
  if (about === currentRevision()) return;
  about = currentRevision();
  $("toasts").replaceChildren();
}
