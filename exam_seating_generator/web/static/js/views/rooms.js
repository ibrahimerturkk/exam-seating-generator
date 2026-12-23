/** The list of rooms with their student counts. */

import { $, h } from "../dom.js";
import { available, newRoom, replaceRooms, updateRoom } from "../model.js";
import { sectionColours, sectionLabel } from "../plan.js";
import { draft, edit, editExam, fitRooms, selectRoom, show, ui } from "../store.js";
import { toast } from "../toast.js";

const rows = []; // Rows stay on the page, so that a refresh never interrupts typing.

function createRow(index) {
  const name = h("button", { class: "room-name", onclick: () => choose(index) });
  const count = h("input", { type: "number", min: 0, step: 1, inputmode: "numeric" });
  const seats = h("span", { class: "room-seats" });
  const bar = h("div", { class: "fill", "aria-hidden": "true" });
  const root = h("li", { class: "room-row" }, name, h("span", { class: "room-count" }, count, seats), bar);
  count.addEventListener("change", () => {
    const room = draft().exam.rooms[index], limit = available(room);
    const wanted = Number(count.value), valid = count.value !== "" && Number.isInteger(wanted) && wanted >= 0;
    const value = valid ? Math.min(wanted, limit) : room.student_count;
    count.value = value;
    if (value !== room.student_count) {
      editExam(exam => updateRoom(exam, index, { student_count: value }), `changing the count of ${room.name}`);
    }
    if (valid && wanted > limit) toast(`${room.name} has only ${limit} seats, so its count is ${limit} now.`);
  });
  return { root, name, count, seats, bar };
}

function choose(index) {
  selectRoom(index);
  const below = $("canvas-heading").getBoundingClientRect().top > innerHeight - 200;
  if (below) $("canvas-heading").scrollIntoView(); // On a phone, the room is under this list.
}

export function addRoom() {
  edit(({ exam }) => ({ exam: replaceRooms(exam, [...exam.rooms, newRoom(exam.rooms)]), room: exam.rooms.length }), "adding a room");
  show({ view: "layout" });
  $("room-name").focus();
  $("room-name").select();
}

export function start() {
  $("add-room").addEventListener("click", addRoom);
  $("fit-rooms").addEventListener("click", fitRooms);
}

export function render() {
  const { exam, roster, published, room: selected } = draft(), { plan } = ui;
  const list = $("room-list"), colours = sectionColours(plan?.sections);
  while (rows.length < exam.rooms.length) rows.push(createRow(rows.length));
  while (rows.length > exam.rooms.length) rows.pop();
  if (list.children.length !== rows.length) list.replaceChildren(...rows.map(row => row.root));

  let planned = 0, seats = 0;
  exam.rooms.forEach((room, index) => {
    const row = rows[index], limit = available(room);
    const answer = plan?.rooms?.[index]?.name === room.name ? plan.rooms[index] : null;
    const count = published && answer ? answer.student_count : room.student_count;
    planned += count;
    seats += limit;
    row.name.textContent = room.name;
    row.name.setAttribute("aria-current", String(index === selected));
    row.root.classList.toggle("selected", index === selected);
    row.count.setAttribute("aria-label", `Students in ${room.name}`);
    row.count.max = limit;
    row.count.readOnly = Boolean(published);
    if (row.count !== document.activeElement) row.count.value = count;
    row.seats.textContent = `of ${limit}`;
    const sections = Object.entries(answer?.sections ?? {});
    const parts = sections.length && colours.size ? sections : [["", count]];
    row.bar.replaceChildren(...parts.filter(([, size]) => size).map(([name, size]) =>
      h("span", { class: colours.has(name) ? `s${colours.get(name)}` : "", title: name ? `${sectionLabel(name)}: ${size}` : null, style: { width: `${size / Math.max(limit, 1) * 100}%` } })));
  });
  $("rooms-total").textContent = published
    ? `${planned} of ${seats} seats used. The counts follow the published seats.`
    : `${planned} of ${seats} seats planned.`;
  $("fit-rooms").hidden = Boolean(published);
  $("fit-rooms").disabled = !roster;
}
