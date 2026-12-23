/** The bar at the bottom: what is missing, how to fix it, and the button that prints. */

import { $, h, icon, reveal } from "../dom.js";
import { unpin } from "../model.js";
import { nextStep } from "../status.js";
import { check, currentRevision, draft, editExam, fitRooms, redo, redoLabel, undo, undoLabel, ui } from "../store.js";
import { toast } from "../toast.js";
import { generate, openFiles } from "./files.js";
import { openLibrary } from "./library.js";
import { releasePublished } from "./students.js";

/** The buttons that nextStep() can ask for: a label, and what happens. */
const ACTIONS = {
  retry: ["Try again", check],
  field: ["Go to field", step => reveal($(step.field))],
  roster: ["Choose student list", () => $("roster-file").click()],
  rooms: ["Choose rooms", openLibrary],
  fit: ["Fit to the rooms", fitRooms],
  excluded: ["Show the IDs", () => reveal($("excluded_student_ids"))],
  unpin: ["Remove this pin", step => editExam(exam => unpin(exam, step.studentId), "removing a pin")],
  published: ["Choose that file", () => $("published-file").click()],
};

let step = null;

const travel = (change, word) => () => {
  const label = change();
  if (label) toast(`${word}: ${label}.`);
};
const goBack = travel(undo, "Undone"), goForward = travel(redo, "Done again");

export function start() {
  $("undo").addEventListener("click", goBack);
  $("redo").addEventListener("click", goForward);
  $("status-action").addEventListener("click", () => ACTIONS[step.action][1](step));
  $("status-extra").addEventListener("click", () => (step.action === "published" ? releasePublished() : openFiles()));
  $("generate").addEventListener("click", () => {
    if (step.tone === "ready" && !ui.working) { generate(); return; }
    if (!ui.working && step.action) $("status-action").focus();
  });
  document.addEventListener("keydown", event => {
    if (!(event.metaKey || event.ctrlKey) || event.altKey || document.querySelector("dialog[open]")) return;
    if (event.target.matches("input:not([type=number]), textarea")) return; // Text fields undo their own typing.
    const key = event.key.toLowerCase();
    if (key !== "z" && key !== "y") return;
    event.preventDefault();
    (key === "y" || event.shiftKey ? goForward : goBack)();
  });
}

function renderHistory() {
  for (const [id, label, word] of [["undo", undoLabel(), "Undo"], ["redo", redoLabel(), "Redo"]]) {
    $(id).disabled = !label;
    $(id).title = label ? `${word} ${label}` : "";
  }
  $("draft-note").textContent = ui.stored ? "Draft kept in this browser" : "This browser cannot keep the draft";
}

function renderSteps({ exam, roster }) {
  const problem = ui.plan?.problem?.kind;
  const done = {
    exam: !["course", "exam_title", "date", "time", "seed"].some(key => !String(exam[key]).trim()),
    students: Boolean(roster) && !["students", "published", "published_missing"].includes(problem),
    rooms: Boolean(roster) && Boolean(ui.plan) && !problem,
  };
  for (const badge of document.querySelectorAll("[data-step]")) badge.classList.toggle("done", done[badge.dataset.step]);
}

export function render() {
  step = nextStep({ ...draft(), plan: ui.plan, offline: ui.offline });
  const fresh = step.tone === "ready" && ui.files?.revision === currentRevision();
  const tone = ui.working ? "busy" : ui.failure ? "problem" : step.tone;
  const text = ui.working || ui.failure || (fresh ? "Your exam package is ready." : step.text);
  if ($("status").textContent !== text || $("status").dataset.tone !== tone) {
    $("status").dataset.tone = tone;
    $("status").replaceChildren(icon({ ready: "check", problem: "alert", todo: "arrow", busy: "shuffle" }[tone]), h("span", {}, text));
  }
  const action = !ui.working && !ui.failure && ACTIONS[step.action];
  $("status-action").hidden = !action;
  if (action) $("status-action").textContent = action[0];
  const extra = ui.working ? "" : step.action === "published" ? "Plan again" : fresh ? "Show files" : "";
  $("status-extra").hidden = !extra;
  $("status-extra").textContent = extra;
  $("status-action").classList.toggle("primary", Boolean(action));
  $("generate").classList.toggle("primary", !action);
  $("generate").setAttribute("aria-disabled", String(step.tone !== "ready" || Boolean(ui.working)));
  renderHistory();
  renderSteps(draft());
}
