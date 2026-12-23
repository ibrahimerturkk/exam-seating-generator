/** Show who sits where, and let two students trade places. */

import { $, h, icon } from "../dom.js";
import { columnLabel, pinSeats, seatCode, unpin } from "../model.js";
import { describeMoves, listName, movedStudents, placeOf, sectionColours, sectionLabel } from "../plan.js";
import { currentRevision, draft, editExam, settled, show, ui, undo } from "../store.js";
import { toast, undoable } from "../toast.js";
import { buildGrid, gridButton } from "./grid.js";

const colourClass = (colours, section) => (colours.has(section) ? `s${colours.get(section)}` : "");

function seatLabel(code, student) {
  if (!student) return `${code}, ${student === null ? "will be used" : "free"}`;
  const parts = [code, listName(student)];
  if (student.section) parts.push(sectionLabel(student.section));
  if (student.pinned) parts.push("pinned");
  if (student.change) parts.push(student.change === "added" ? "new" : "moved");
  return parts.join(", ");
}

/** "Sec 1", or only "S1" on a narrow seat. */
function sectionMark(name) {
  if (!name) return ["No sec"];
  return /^\d+$/.test(name) ? ["S", h("span", { class: "roomy" }, "ec "), name] : [h("span", { class: "roomy" }, "Sec "), name];
}

function occupant(code, student, colours) {
  return [
    h("span", { class: "seat-top" },
      h("span", {}, code),
      student.pinned && icon("pin"),
      colours.size > 0 && h("span", { class: "seat-section" }, ...sectionMark(student.section))),
    h("span", { class: "seat-surname" }, student.surname),
    h("span", { class: "seat-given" }, h("span", {}, student.given_name),
      student.change && h("span", { class: "badge" }, student.change === "added" ? "New" : "Moved")),
  ];
}

export function drawSeating(grid, room, answer) {
  const colours = sectionColours(ui.plan?.sections);
  const blocked = new Set(room.blocked_seats), seats = answer?.seats ?? {};
  buildGrid(grid, room, {
    column: index => h("div", { class: "line" }, columnLabel(index)),
    row: number => h("div", { class: "line" }, String(number)),
    seat: (y, index) => {
      const code = seatCode(y, index), student = seats[code];
      if (blocked.has(code)) return h("div", { class: "seat person blocked" }, code);
      const picked = student && student.id === ui.picked?.id;
      const kind = student ? "taken" : student === null ? "planned" : "free";
      return gridButton("seat", y, index, {
        class: `seat person ${kind} ${student ? colourClass(colours, student.section) : ""}`,
        "aria-pressed": student ? String(Boolean(picked)) : null,
        "aria-label": seatLabel(code, student),
        title: student ? `${listName(student)} · ${student.id}` : null,
      }, ...(student ? occupant(code, student, colours) : [h("span", { class: "seat-top" }, h("span", {}, code))]));
    },
  });
}

export function legend(answer) {
  const colours = sectionColours(ui.plan?.sections);
  return Object.entries(answer?.sections ?? {}).filter(() => colours.size).map(([name, count]) =>
    h("li", {}, h("span", { class: `key ${colourClass(colours, name)}` }), `${sectionLabel(name)}: ${count}`));
}

/** Show the result of an edit to the pins, or take it back when it breaks a rule. */
async function report(before) {
  const revision = currentRevision(), plan = await settled();
  if (!plan || revision !== currentRevision()) return; // Undo would take back a newer edit.
  if (["pins", "sections", "published"].includes(plan.problem?.kind)) {
    undo();
    toast(plan.problem.message, null, "problem");
  } else {
    toast(describeMoves(movedStudents(before, plan)), undoable);
  }
}

function moveTo(room, seat, other) {
  const { picked } = ui, before = ui.plan, from = placeOf(before, picked.id);
  const pins = [{ student_id: picked.id, room, seat }];
  if (other) pins.push({ student_id: other.id, room: from.room, seat: from.seat });
  show({ picked: null });
  editExam(exam => pinSeats(exam, pins), other ? "trading two seats" : `moving ${picked.name}`);
  report(before);
}

export function pressSeat(y, x) {
  const { exam, room: index } = draft(), { picked, plan } = ui;
  const seat = seatCode(y, x), student = plan?.rooms?.[index]?.seats[seat];
  if (picked && picked.id !== student?.id && placeOf(plan, picked.id)) moveTo(exam.rooms[index].name, seat, student);
  else show({ picked: student && picked?.id !== student.id ? { id: student.id, name: listName(student) } : null });
}

export function renderPicked() {
  const place = ui.picked && ui.view === "seating" ? placeOf(ui.plan, ui.picked.id) : null;
  $("picked").hidden = !place;
  if (!place) return;
  const { student, room, seat } = place, before = ui.plan;
  $("picked").replaceChildren(
    h("p", {}, h("strong", {}, listName(student)), ` (${student.id}) sits in ${room} ${seat}. Choose another seat to move them, or another student to trade places. You can switch rooms first.`),
    h("div", { class: "picked-actions" },
      student.pinned
        ? h("button", { class: "button small", onclick: () => { show({ picked: null }); editExam(exam => unpin(exam, student.id), `unpinning ${listName(student)}`); report(before); } }, "Unpin")
        : h("button", { class: "button small", onclick: () => { show({ picked: null }); editExam(exam => pinSeats(exam, [{ student_id: student.id, room, seat }]), `pinning ${listName(student)}`); toast(`${listName(student)} now stays in ${room} ${seat}, even after a reshuffle.`, undoable); } }, icon("pin"), "Pin here"),
      h("button", { class: "button small", onclick: () => show({ picked: null }) }, "Cancel")));
}
