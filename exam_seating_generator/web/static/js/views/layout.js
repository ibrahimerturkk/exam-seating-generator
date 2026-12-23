/** Draw the room itself: size, aisles, and seats that must stay empty. */

import { h, icon } from "../dom.js";
import { columnLabel, columnSeats, rowSeats, seatCode, toggleAisle, toggleSeats } from "../model.js";
import { buildGrid, gridButton } from "./grid.js";

export const HELP = "Click a seat to block it, or a row number or column letter to block the whole line. Use + between two columns to add an aisle.";

export function drawLayout(grid, room) {
  const blocked = new Set(room.blocked_seats);
  const allBlocked = codes => codes.every(code => blocked.has(code));
  const line = (kind, y, x, name, codes, label) => {
    const action = allBlocked(codes) ? "Unblock" : "Block";
    return gridButton(kind, y, x, { class: `line ${kind}`, "aria-label": `${action} ${name}`, title: `${action} ${name}` }, label);
  };
  buildGrid(grid, room, {
    column: index => line("column", 0, index, `column ${columnLabel(index)}`, columnSeats(room, index), columnLabel(index)),
    between: (index, isAisle) => {
      const label = `${isAisle ? "Remove" : "Add"} aisle after column ${columnLabel(index - 1)}`;
      return gridButton("aisle", 0, index - 0.5, { class: "aisle", "aria-pressed": String(isAisle), "aria-label": label, title: label }, icon(isAisle ? "close" : "plus"));
    },
    row: number => line("row", number, -1, `row ${number}`, rowSeats(room, number), String(number)),
    seat: (y, index) => {
      const code = seatCode(y, index), isBlocked = blocked.has(code);
      return gridButton("seat", y, index, { class: `seat${isBlocked ? " blocked" : ""}`, "aria-pressed": String(isBlocked), "aria-label": `${code}, ${isBlocked ? "blocked" : "in use"}`, title: isBlocked ? `Unblock ${code}` : `Block ${code}` }, code);
    },
  });
}

/** The edit for one press on the grid, with the words that undo shows. */
export function layoutEdit(room, kind, y, x) {
  if (kind === "aisle") {
    const boundary = Math.ceil(x);
    return [toggleAisle(room, boundary), `changing the aisle after column ${columnLabel(boundary - 1)}`];
  }
  const codes = { seat: () => [seatCode(y, x)], row: () => rowSeats(room, y), column: () => columnSeats(room, x) }[kind]();
  const name = { seat: codes[0], row: `row ${y}`, column: `column ${columnLabel(x)}` }[kind];
  const next = toggleSeats(room, codes);
  return [next, `${next.blocked_seats.length > room.blocked_seats.length ? "blocking" : "unblocking"} ${name}`];
}

export const LEGEND = () => [
  h("li", {}, h("span", { class: "key seat" }), "In use"),
  h("li", {}, h("span", { class: "key seat blocked" }), "Blocked"),
];
