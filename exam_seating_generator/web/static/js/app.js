/** Start every part of the page, and redraw it whenever the draft or its plan changes. */

import { check, refresh, subscribe } from "./store.js";
import * as messages from "./toast.js";
import * as canvas from "./views/canvas.js";
import * as exam from "./views/exam.js";
import * as files from "./views/files.js";
import * as library from "./views/library.js";
import * as rooms from "./views/rooms.js";
import * as saving from "./views/saving.js";
import * as statusbar from "./views/statusbar.js";
import * as students from "./views/students.js";

for (const view of [exam, students, rooms, canvas, saving, files, library, statusbar]) view.start();
for (const view of [exam, students, rooms, canvas, saving, files, statusbar, messages]) subscribe(view.render);
for (const button of document.querySelectorAll("[data-close]")) {
  button.addEventListener("click", () => button.closest("dialog").close());
}
/** Without this, a file that is dropped beside its box replaces the page. */
for (const name of ["dragover", "drop"]) {
  document.addEventListener(name, event => {
    if (event.target.matches?.("input[type=file]")) return; // The target can also be plain text.
    event.preventDefault();
    event.dataTransfer.dropEffect = "none";
  });
}
refresh();
check();
