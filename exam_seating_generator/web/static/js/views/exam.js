/** Exam details and options: every field that simply holds one setting. */

import { $, setValue } from "../dom.js";
import { draft, editExam, ui } from "../store.js";

const POLICY_HELP = {
  mixed: "Students from all sections share the rooms.",
  separate_rooms: "A large section may use several rooms, but never shares one.",
  keep_together: "Every section needs one room that is large enough for it.",
};
/** 2026-11-04 -> 4 Nov 2026 */
function shortDate(value) {
  const date = new Date(`${value}T00:00`);
  return Number.isNaN(date.getTime()) ? "" : date.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}

const fields = () => document.querySelectorAll("[data-exam]");

export function start() {
  for (const field of fields()) {
    const key = field.dataset.exam;
    // "Start time" -> "changing the start time", but "IDs" keeps its capitals.
    const name = field.dataset.name ?? field.labels[0].textContent.replace(/^[A-Z](?=[a-z])/, letter => letter.toLowerCase());
    field.addEventListener("input", () => editExam(exam => ({ ...exam, [key]: field.value }), `changing the ${name}`, key));
  }
}

export function render() {
  const { exam } = draft();
  for (const field of fields()) setValue(field, exam[field.dataset.exam]);
  $("filename_prefix").placeholder = ui.plan?.filename_prefix ?? "From the course name";
  $("policy-help").textContent = POLICY_HELP[exam.section_policy];
  $("exam-brief").textContent = [exam.course, shortDate(exam.date), exam.time].filter(Boolean).join(" · ");
}
