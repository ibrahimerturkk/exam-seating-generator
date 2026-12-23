/** The large panel for one room: its layout, or its seating. */

import { $, h, setText, setValue } from "../dom.js";
import { available, duplicateRoom, newSeed, replaceRooms, resizeRoom, sideEffects, updateRoom } from "../model.js";
import { sectionLabel } from "../plan.js";
import { draft, edit, editExam, show, ui, waiting } from "../store.js";
import { toast, undoable } from "../toast.js";
import { startGrid } from "./grid.js";
import { drawLayout, HELP, layoutEdit, LEGEND } from "./layout.js";
import { drawSeating, legend, pressSeat, renderPicked } from "./seating.js";

const selected = () => draft().exam.rooms[draft().room];
let drawn = ""; // What the grid shows, so that it is only rebuilt when something changed.

function changeRoom(change, label, field = null) {
  const { exam, room: index } = draft();
  const next = updateRoom(exam, index, change);
  editExam(() => next, label, field);
  const notes = sideEffects(exam, next);
  if (notes.length) toast(notes.join(" "), undoable);
}

function rename() {
  const input = $("room-name"), name = input.value.trim().replace(/\s+/g, " "), room = selected();
  const taken = draft().exam.rooms.some(other => other !== room && other.name === name);
  setText("room-error", !name ? "Every room needs a name." : taken ? `Another room is already called ${name}.` : "");
  const valid = name && !taken;
  input.value = valid ? name : room.name;
  if (valid && name !== room.name) changeRoom({ name }, "renaming a room");
}

function resize(key) {
  const input = $(key), room = selected(), wanted = Number(input.value), limit = Number(input.max);
  const valid = Number.isInteger(wanted) && wanted >= 1 && wanted <= limit && input.value !== "";
  setText("room-error", valid ? "" : `${input.labels[0].textContent} must be a whole number from 1 to ${limit}.`);
  if (!valid || wanted === room[key]) { input.value = room[key]; return; }
  const size = { rows: room.rows, columns: room.columns, [key]: wanted };
  changeRoom(resizeRoom(room, size.rows, size.columns), `changing the size of ${room.name}`);
}

/** Most exams use the same setting everywhere, so offer that instead of one room at a time. */
function changeOption(key, value, label) {
  changeRoom({ [key]: value }, label);
  const { exam } = draft();
  if (exam.rooms.length > 1 && exam.rooms.some(room => room[key] !== value)) {
    toast(`Changed for ${selected().name}.`, {
      label: "Use in all rooms",
      run: () => editExam(now => ({ ...now, rooms: now.rooms.map(room => ({ ...room, [key]: value })) }), `${label} in all rooms`),
    });
  }
}

export function start() {
  $("view-layout").addEventListener("click", () => show({ view: "layout", picked: null }));
  $("view-seating").addEventListener("click", () => show({ view: "seating" }));
  $("room-name").addEventListener("change", rename);
  for (const key of ["rows", "columns"]) $(key).addEventListener("change", () => resize(key));
  $("seating_policy").addEventListener("change", event => changeOption("seating_policy", event.target.value, "changing how seats are filled"));
  $("paper_size").addEventListener("change", event => changeOption("paper_size", event.target.value, "changing the paper"));
  $("section").addEventListener("change", event => changeRoom({ section: event.target.value }, "choosing the section of a room"));
  $("duplicate-room").addEventListener("click", () => {
    const { exam, room: index } = draft(), copy = duplicateRoom(selected(), exam.rooms);
    edit(() => ({ exam: { ...exam, rooms: [...exam.rooms.slice(0, index + 1), copy, ...exam.rooms.slice(index + 1)] }, room: index + 1 }), "duplicating a room");
    $("room-name").focus();
    $("room-name").select();
  });
  $("remove-room").addEventListener("click", () => {
    const { exam, room: index } = draft(), { name } = selected();
    const next = replaceRooms(exam, exam.rooms.filter((_, i) => i !== index));
    edit(() => ({ exam: next, room: Math.min(index, next.rooms.length - 1) }), `removing ${name}`);
    toast([`${name} was removed.`, ...sideEffects(exam, next)].join(" "), undoable);
  });
  $("reshuffle").addEventListener("click", () => {
    editExam(exam => ({ ...exam, seed: newSeed() }), "reshuffling the seats");
    const pins = draft().exam.pinned_seats.length;
    toast(`The seats are shuffled again.${pins ? " Pinned students stay where they are." : ""}`, undoable);
  });
  $("canvas-help").addEventListener("click", event => {
    if (event.target.id !== "release-pins") return;
    editExam(exam => ({ ...exam, pinned_seats: [] }), "removing all pins");
    toast("All pins were removed.", undoable);
  });
  startGrid($("grid"), (kind, y, x) => {
    if (ui.view === "seating") { pressSeat(y, x); return; }
    const [room, label] = layoutEdit(selected(), kind, y, x);
    changeRoom(room, label);
  });
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && ui.picked && !document.querySelector("dialog[open]")) show({ picked: null });
  });
}

function renderSectionChoice(exam, room) {
  $("section-field").hidden = exam.section_policy === "mixed";
  const names = Object.keys(ui.plan?.sections ?? {}).filter(Boolean);
  if (room.section && !names.includes(room.section)) names.push(room.section);
  const options = [["", "Automatic"], ...names.map(name => [name, sectionLabel(name)])];
  $("section").replaceChildren(...options.map(([value, text]) => h("option", { value }, text)));
  $("section").value = room.section;
}

function facts(room, answer, published) {
  const count = published && answer ? answer.student_count : room.student_count;
  const parts = [`${count} of ${available(room)} seats`];
  if (answer?.paper) parts.push(`prints on ${answer.paper}`);
  return parts.join(" · ");
}

export function render() {
  const { exam, published, room: index } = draft(), room = exam.rooms[index], seating = ui.view === "seating";
  const answer = ui.plan?.rooms?.[index]?.name === room.name ? ui.plan.rooms[index] : null;
  $("canvas-heading").replaceChildren(`${room.name} `, h("span", {}, facts(room, answer, published)));
  $("view-layout").setAttribute("aria-pressed", String(!seating));
  $("view-seating").setAttribute("aria-pressed", String(seating));
  $("layout-tools").hidden = seating;
  $("seating-tools").hidden = !seating;
  setValue($("room-name"), room.name);
  for (const key of ["rows", "columns", "seating_policy", "paper_size"]) setValue($(key), room[key]);
  $("remove-room").disabled = exam.rooms.length === 1;
  $("reshuffle").disabled = Boolean(published);
  $("reshuffle").title = published ? "Published seats stay where they are" : "Give everyone another seat. Pinned students stay.";
  renderSectionChoice(exam, room);
  renderPicked();
  $("grid").setAttribute("aria-busy", String(waiting()));

  const picture = JSON.stringify([ui.view, room, seating && [answer?.seats, ui.plan?.sections, ui.picked?.id]]);
  if (picture === drawn) return;
  drawn = picture;
  setText("room-error", ""); // It was about the room as it looked before.
  $("grid").className = `grid ${ui.view}`;
  $("grid").setAttribute("aria-label", `${seating ? "Seating" : "Layout"} of ${room.name}. Use the arrow keys to move between seats.`);
  if (seating) drawSeating($("grid"), room, answer); else drawLayout($("grid"), room);
  $("legend").replaceChildren(...(seating ? legend(answer) : LEGEND()));
  const pins = exam.pinned_seats.length, seats = Object.values(answer?.seats ?? {});
  const hint = seats.some(Boolean) ? "Choose a student to move them or to trade places. "
    : seats.length ? "Names appear here once every student has a seat. Shaded seats will be used. "
      : "No students are planned for this room yet. ";
  const help = seating ? hint : HELP;
  $("canvas-help").replaceChildren(help, ...(seating && pins ? [h("button", { class: "link", id: "release-pins" }, `Remove ${pins === 1 ? "the pin" : `all ${pins} pins`}`)] : []));
}
