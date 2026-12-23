/** Rooms that are used again and again, kept in this browser without any exam data. */

import { get, post, upload } from "../api.js";
import { $, download, h, onFile, openDialog, setText } from "../dom.js";
import { available, drawable, mergeRoomLibrary, replaceRooms, selectLibraryRooms, sideEffects } from "../model.js";
import { draft, edit } from "../store.js";
import { toast, undoable } from "../toast.js";

const STORAGE = "exam-room-library-v1";
let library = [], chosen = new Set();

function store(rooms) {
  library = mergeRoomLibrary(library, rooms);
  try { localStorage.setItem(STORAGE, JSON.stringify(library)); } catch { /* Files still work. */ }
}

async function attempt(action) {
  setText("library-error", "");
  try { await action(); } catch (error) { setText("library-error", error.message); }
  render();
}

export function openLibrary() {
  const names = new Set(draft().exam.rooms.map(room => room.name));
  chosen = new Set(library.map(room => room.name).filter(name => names.has(name)));
  setText("library-error", "");
  render();
  openDialog("library-dialog");
}

function useRooms() {
  const { exam } = draft();
  let next;
  try { next = replaceRooms(exam, selectLibraryRooms(exam.rooms, library, [...chosen])); }
  catch (error) { setText("library-error", error.message); return; }
  $("library-dialog").close();
  edit(() => ({ exam: next, room: 0 }), "choosing rooms");
  const notes = sideEffects(exam, next);
  if (notes.length) toast(notes.join(" "), undoable);
}

export function start() {
  $("open-library").addEventListener("click", openLibrary);
  $("library-use").addEventListener("click", useRooms);
  $("library-add").addEventListener("click", () => attempt(async () => {
    const { rooms } = await post("/api/library/save", { rooms: draft().exam.rooms });
    store(rooms);
    chosen = new Set([...chosen, ...rooms.map(room => room.name)]);
  }));
  $("library-import").addEventListener("click", () => $("library-file").click());
  onFile($("library-file"), file => attempt(async () => store((await upload("/api/library/import", file)).rooms)));
  $("library-export").addEventListener("click", () =>
    download("room_library.json", `${JSON.stringify({ version: 1, rooms: library }, null, 2)}\n`, "application/json"));
  let stored = [];
  try { stored = JSON.parse(localStorage.getItem(STORAGE)) ?? []; } catch { /* Start with the built-in rooms. */ }
  store(Array.isArray(stored) ? stored.filter(drawable) : []);
  // Rooms saved in this browser win over the ones that come with the editor.
  get("/api/library").then(({ rooms }) => { library = mergeRoomLibrary(rooms, library); }, () => {});
}

export function render() {
  $("library-rooms").replaceChildren(...library.map((room, index) => {
    const box = h("input", { type: "checkbox", checked: chosen.has(room.name), autofocus: index === 0 });
    box.addEventListener("change", () => {
      if (box.checked) chosen.add(room.name); else chosen.delete(room.name);
      count();
    });
    return h("li", {}, h("label", {}, box, h("strong", {}, room.name), " ", h("span", {}, `${room.rows} rows of ${room.columns}, ${available(room)} seats`)));
  }));
  count();
}

function count() {
  $("library-count").textContent = `${chosen.size} chosen`;
}
