/** One keyboard stop for a whole room: arrow keys move between its seats. */

import { h } from "../dom.js";

/** A grid with one track per seat and a narrow track between seats, wider for an aisle. */
export function buildGrid(grid, room, { corner, column, between, row, seat }) {
  const aisles = new Set(room.aisles_after), tracks = ["var(--label)"], cells = [corner?.()];
  const put = (cell, y, x) => {
    if (!cell) return;
    cell.style.gridArea = `${y} / ${x}`;
    cells.push(cell);
  };
  for (let index = 0; index < room.columns; index++) {
    if (index) {
      tracks.push(aisles.has(index) ? "var(--aisle)" : "var(--gap)");
      put(between?.(index, aisles.has(index)), 1, 1 + index * 2);
    }
    tracks.push("minmax(var(--seat), 1fr)");
    put(column(index), 1, 2 + index * 2);
  }
  for (let y = 1; y <= room.rows; y++) {
    put(row(y), y + 1, 1);
    for (let index = 0; index < room.columns; index++) put(seat(y, index), y + 1, 2 + index * 2);
  }
  grid.style.gridTemplateColumns = tracks.join(" ");
  const focused = grid.contains(document.activeElement) ? document.activeElement.dataset.key : null;
  grid.replaceChildren(...cells.filter(Boolean));
  setTabStop(grid);
  if (focused) find(grid, focused)?.focus({ preventScroll: true });
}

const buttons = grid => [...grid.querySelectorAll("button")];
const find = (grid, key) => buttons(grid).find(button => button.dataset.key === key);

export function gridButton(kind, y, x, attributes, ...children) {
  const key = `${kind} ${y} ${x}`;
  return h("button", { ...attributes, tabindex: -1, data: { key, kind, y, x } }, ...children);
}

function setTabStop(grid, target = find(grid, grid.dataset.stop)) {
  const cells = buttons(grid);
  const stop = target ?? cells.find(cell => cell.dataset.kind === "seat") ?? cells[0];
  for (const cell of cells) cell.tabIndex = cell === stop ? 0 : -1;
}

function neighbour(grid, from, key) {
  const y = Number(from.dataset.y), x = Number(from.dataset.x);
  const cells = buttons(grid).map(cell => ({ cell, y: Number(cell.dataset.y), x: Number(cell.dataset.x) }));
  const nearest = (candidates, distance) =>
    candidates.reduce((best, item) => (!best || distance(item) < distance(best) ? item : best), null)?.cell;
  const line = cells.filter(item => item.y === y);
  switch (key) {
    case "ArrowRight": return nearest(line.filter(item => item.x > x), item => item.x);
    case "ArrowLeft": return nearest(line.filter(item => item.x < x), item => -item.x);
    case "ArrowDown": return nearest(cells.filter(item => item.y > y), item => (item.y - y) * 1000 + Math.abs(item.x - x));
    case "ArrowUp": return nearest(cells.filter(item => item.y < y), item => (y - item.y) * 1000 + Math.abs(item.x - x));
    case "Home": return nearest(line, item => item.x);
    case "End": return nearest(line, item => -item.x);
    default: return null;
  }
}

export function startGrid(grid, onPress) {
  grid.addEventListener("click", event => {
    const button = event.target.closest("button");
    if (button) onPress(button.dataset.kind, Number(button.dataset.y), Number(button.dataset.x));
  });
  grid.addEventListener("focusin", event => {
    if (!event.target.dataset.key) return;
    grid.dataset.stop = event.target.dataset.key;
    setTabStop(grid, event.target);
  });
  grid.addEventListener("keydown", event => {
    const target = event.target.closest("button") && neighbour(grid, event.target.closest("button"), event.key);
    if (!target) return;
    event.preventDefault();
    target.focus();
  });
}
