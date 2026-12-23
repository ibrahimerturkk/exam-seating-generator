/** The current draft, its undo history, and the server's latest answer about it. */

import { Offline, post } from "./api.js";
import { createHistory } from "./history.js";
import { blankExam, exportExam, restoreDraft, withCounts } from "./model.js";

const DRAFT = "exam-room-planner-v2", OLD_DRAFT = "exam-room-planner-v1";
const PAUSE = 150; // Milliseconds without a change before the server checks the draft.

/** Only settings are stored. Student lists and published seats stay in memory. */
function savedExam() {
  try {
    return restoreDraft(JSON.parse(localStorage.getItem(DRAFT) ?? localStorage.getItem(OLD_DRAFT)));
  } catch { return null; }
}

const history = createHistory({ exam: savedExam() ?? blankExam(), roster: null, published: null, room: 0 });
const listeners = new Set();
let revision = 0, answered = -1, timer = 0;

/** What the page shows right now. It never becomes part of the draft or of undo. */
export const ui = {
  view: "layout", plan: null, picked: null, offline: false, working: "", failure: "",
  files: null, stored: true,
};

/** After a reload the editor has to ask for published seats again, or everyone would move. */
const storable = ({ exam, published }) =>
  (published && !exam.reuse_assignments_file ? { ...exam, reuse_assignments_file: published.filename } : exam);

export const draft = () => history.present;
export const undoLabel = () => history.undoLabel;
export const redoLabel = () => history.redoLabel;
export const currentRevision = () => revision;
/** Whether the plan on screen is still about an older draft. */
export const waiting = () => answered !== revision;
export const subscribe = listener => listeners.add(listener);
export const refresh = () => listeners.forEach(listener => listener());

export function show(change) {
  Object.assign(ui, change);
  refresh();
}

function changed() {
  revision++;
  ui.failure = "";
  try { localStorage.setItem(DRAFT, JSON.stringify(storable(history.present))); ui.stored = true; } catch { ui.stored = false; }
  refresh();
  clearTimeout(timer);
  timer = setTimeout(check, PAUSE);
}

/** Change the draft. The label names the step for undo; edits to one field merge. */
export function edit(change, label, field = null) {
  history.push({ ...history.present, ...change(history.present) }, label, field);
  changed();
}

export const editExam = (change, label, field = null) =>
  edit(({ exam }) => ({ exam: change(exam) }), label, field);

export function selectRoom(index) {
  history.amend({ ...history.present, room: index });
  refresh();
}

export function undo() {
  const label = history.undo();
  if (label) changed();
  return label;
}

export function redo() {
  const label = history.redo();
  if (label) changed();
  return label;
}

export function payload(fit = false) {
  const { exam, roster, published } = history.present;
  return { config: exportExam(exam), roster: roster?.content ?? null, published: published?.content ?? null, fit };
}

/** Until someone sets a count, the rooms simply share all the students. */
function countsAreOpen({ exam, roster, published }) {
  return Boolean(roster) && !published && exam.rooms.every(room => room.student_count === 0);
}

export async function check() {
  clearTimeout(timer);
  const asked = revision, fit = countsAreOpen(history.present);
  let plan = null, offline = false;
  try { plan = await post("/api/plan", payload(fit)); }
  catch (error) {
    offline = error instanceof Offline;
    if (!offline) plan = { problem: { kind: "settings", message: error.message } };
  }
  if (asked !== revision) return; // A newer draft is being checked already.
  answered = revision;
  if (fit && plan?.rooms && plan.problem?.kind !== "fit") {
    history.amend({ ...history.present, exam: withCounts(history.present.exam, plan.rooms) });
  }
  if (plan) ui.plan = plan;
  ui.offline = offline;
  refresh();
}

/** Wait for the server's answer about the draft as it is now. */
export async function settled() {
  while (answered !== revision) {
    await check();
    if (ui.offline) return null;
  }
  return ui.plan;
}

export async function fitRooms() {
  const asked = revision;
  let plan;
  try { plan = await post("/api/plan", payload(true)); }
  catch (error) { show(error instanceof Offline ? { offline: true } : { failure: error.message }); return; }
  if (asked !== revision) return;
  if (plan.problem?.kind === "fit" || !plan.rooms) { show({ plan }); return; }
  editExam(exam => withCounts(exam, plan.rooms), "fitting students to rooms");
}
