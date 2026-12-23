/** The student list, students who are left out, and seats that were published earlier. */

import { get, post, upload } from "../api.js";
import { $, h, onFile, setText, setValue, unfold } from "../dom.js";
import { withCounts } from "../model.js";
import { describeChanges, sectionLabel } from "../plan.js";
import { missingField } from "../status.js";
import { draft, edit, editExam, show, ui } from "../store.js";

async function load(request, errorId, use) {
  setText(errorId, "");
  try { use(await request()); } catch (error) {
    setText(errorId, error.message);
    unfold($(errorId));
  }
}

function useRoster(roster) {
  edit(({ exam }) => ({ roster, exam: { ...exam, roster_file: roster.filename } }), "loading the student list");
  show({ view: "seating", picked: null });
  if (!missingField(draft().exam)) $("exam-card").open = false; // Make room for the list of rooms.
  $("replace-roster").focus({ preventScroll: true });
}

function usePublished(published) {
  edit(() => ({ published }), "keeping published seats");
  $("remove-published").focus({ preventScroll: true });
}

/** Keep the counts that everyone is used to, so that nothing jumps when the seats are released. */
export function releasePublished() {
  const rooms = ui.plan?.rooms;
  edit(({ exam, published }) => ({
    published: null,
    exam: { ...(published && rooms ? withCounts(exam, rooms) : exam), reuse_assignments_file: "" },
  }), "planning the seats again");
}

export function start() {
  onFile($("roster-file"), file => load(() => upload("/api/roster", file), "roster-error", useRoster));
  onFile($("published-file"), file => load(() => upload("/api/published", file), "published-error", usePublished));
  $("nearby-roster").addEventListener("click", () => load(() => post("/api/nearby-roster", {}), "roster-error", useRoster));
  $("replace-roster").addEventListener("click", () => $("roster-file").click());
  $("remove-roster").addEventListener("click", () => {
    edit(() => ({ roster: null }), "removing the student list");
    show({ picked: null });
    $("roster-file").focus({ preventScroll: true });
  });
  $("remove-published").addEventListener("click", releasePublished);
  $("excluded_student_ids").addEventListener("input", event => {
    const ids = [...new Set(event.target.value.split(/[\s,;]+/).filter(Boolean))];
    editExam(exam => ({ ...exam, excluded_student_ids: ids }), "leaving students out", "excluded");
  });
  get("/api/nearby-roster").then(({ found }) => { $("nearby-roster").hidden = !found; }, () => {});
}

function changeList(changes) {
  const name = item => item.name || item.student_id;
  return [
    ...changes.added.map(item => [`${name(item)}`, `added in ${item.room} ${item.seat}`]),
    ...changes.moved.map(item => [name(item), `moved from ${item.from_room} ${item.from_seat} to ${item.room} ${item.seat}`]),
    ...changes.removed.map(item => [name(item), `no longer in ${item.room} ${item.seat}`]),
    ...changes.renamed.map(item => [name(item), `was listed as ${item.from_name}`]),
  ].map(([who, what]) => h("li", {}, h("strong", {}, who), ` ${what}`));
}

export function render() {
  const { exam, roster, published } = draft(), { plan } = ui;
  $("roster-empty").hidden = Boolean(roster);
  $("roster-loaded").hidden = !roster;
  $("students-brief").textContent = roster ? `${roster.students} students` : "No list yet";
  if (roster) {
    const sections = Object.entries(roster.sections).filter(([name]) => name);
    const parts = sections.map(([name, count]) => `${sectionLabel(name)}: ${count}`);
    $("roster-name").textContent = roster.filename;
    $("roster-summary").textContent = [`${roster.students} students`, ...parts].join(" · ");
    $("roster-names").textContent = `Check the letters: ${roster.names.join("; ")}`;
    $("roster-names").hidden = roster.notes.length > 0; // The notes already show these names.
    $("roster-notes").replaceChildren(...roster.notes.map(note => h("li", {}, note)));
    $("roster-notes").hidden = !roster.notes.length;
  }
  const excluded = exam.excluded_student_ids;
  setValue($("excluded_student_ids"), excluded.join("\n"));
  setText("excluded-count", excluded.length ? String(excluded.length) : "");
  $("published-empty").hidden = Boolean(published);
  $("published-loaded").hidden = !published;
  setText("published-count", published ? "On" : "");
  if (published) {
    const changes = plan?.changes;
    $("published-name").textContent = published.filename;
    $("published-summary").textContent = changes ? describeChanges(changes) : `${published.seats} seats.`;
    $("published-changes").replaceChildren(...(changes ? changeList(changes) : []));
  }
  if (plan?.problem?.kind === "published_missing") $("published-details").open = true;
}
