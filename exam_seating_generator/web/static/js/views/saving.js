/** Open and save the exam setup that the command line also understands. */

import { upload } from "../api.js";
import { $, download, onFile, openDialog, reveal, setText } from "../dom.js";
import { missingField } from "../status.js";
import { draft, edit, settled, show, ui } from "../store.js";
import { toast } from "../toast.js";

const TYPES = { toml: "application/toml", json: "application/json" };
const format = () => $("save-format").value;
const fileName = () => `${ui.plan.filename_prefix}_${draft().exam.date}.${format()}`;

async function openExam(file) {
  try {
    const { config } = await upload("/api/import", file);
    const exam = { roster_file: "", reuse_assignments_file: "", pinned_seats: [], ...config };
    edit(() => ({ exam, roster: null, published: null, room: 0 }), `opening ${file.name}`);
    show({ view: "layout", picked: null, files: null });
    const list = exam.roster_file ? ` Now load its student list, ${exam.roster_file}.` : "";
    toast(`${file.name} is open.${list}`);
  } catch (error) { toast(error.message, null, "problem"); }
}

async function openSave() {
  const missing = missingField(draft().exam);
  if (missing) {
    toast(`Enter the ${missing[1]} first. A setup cannot be opened again without it.`, null, "problem");
    reveal($(missing[0]));
    return;
  }
  const plan = await settled();
  if (!plan) return; // The status bar explains that the editor has stopped.
  if (!plan.toml) { toast(plan.problem.message, null, "problem"); return; }
  openDialog("save-dialog");
  render();
}

async function save() {
  const plan = await settled();
  if (!plan?.toml) return;
  download(fileName(), plan[format()], TYPES[format()]);
  $("save-dialog").close();
  toast(`Saved ${fileName()}.`);
}

export function start() {
  $("open-exam").addEventListener("click", () => $("open-file").click());
  onFile($("open-file"), openExam);
  $("save-exam").addEventListener("click", openSave);
  $("save-format").addEventListener("change", render);
  $("save-download").addEventListener("click", save);
}

export function render() {
  if (!$("save-dialog").open || !ui.plan?.toml) return;
  const { exam, published } = draft();
  $("save-preview").value = ui.plan[format()];
  $("save-name").textContent = fileName();
  setText("save-warning", ui.plan.problem ? `This setup is not complete yet: ${ui.plan.problem.message}` : "");
  $("reuse-field").hidden = !published && !exam.reuse_assignments_file;
  $("reuse_assignments_file").placeholder = `${ui.plan.filename_prefix}_Assignments.csv`;
}
