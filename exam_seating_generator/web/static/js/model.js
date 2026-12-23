/** Exam drafts and room layouts. Nothing here touches the page or the server. */

export function columnLabel(index) {
  let result = "";
  for (let n = index + 1; n; n = Math.floor((n - 1) / 26)) {
    result = String.fromCharCode(65 + (n - 1) % 26) + result;
  }
  return result;
}

export const seatCode = (row, column) => `${row}${columnLabel(column)}`;

export const rowSeats = (room, row) =>
  Array.from({ length: room.columns }, (_, column) => seatCode(row, column));

export const columnSeats = (room, column) =>
  Array.from({ length: room.rows }, (_, index) => seatCode(index + 1, column));

const allSeats = room =>
  Array.from({ length: room.rows }, (_, index) => rowSeats(room, index + 1)).flat();

export const available = room => room.rows * room.columns - room.blocked_seats.length;

export function newRoom(rooms = []) {
  let number = rooms.length + 1;
  while (rooms.some(room => room.name === `Room ${number}`)) number++;
  return {
    name: `Room ${number}`, rows: 5, columns: 6, student_count: 0, aisles_after: [2, 4],
    blocked_seats: [], seating_policy: "front_first", paper_size: "auto", section: "",
  };
}

export function duplicateRoom(room, rooms) {
  let name = `${room.name} (copy)`, number = 2;
  while (rooms.some(item => item.name === name)) name = `${room.name} (copy ${number++})`;
  return { ...structuredClone(room), name, student_count: 0 };
}

export function resizeRoom(room, rows, columns) {
  const resized = { ...room, rows, columns };
  const valid = new Set(allSeats(resized));
  return {
    ...resized,
    aisles_after: room.aisles_after.filter(boundary => boundary < columns),
    blocked_seats: room.blocked_seats.filter(code => valid.has(code)),
  };
}

/** Block these seats, or free them again when every one of them is blocked already. */
export function toggleSeats(room, codes) {
  const blocked = new Set(room.blocked_seats);
  const release = codes.every(code => blocked.has(code));
  for (const code of codes) release ? blocked.delete(code) : blocked.add(code);
  return { ...room, blocked_seats: allSeats(room).filter(code => blocked.has(code)) };
}

export function toggleAisle(room, boundary) {
  const aisles = new Set(room.aisles_after);
  if (!aisles.delete(boundary)) aisles.add(boundary);
  return { ...room, aisles_after: [...aisles].sort((a, b) => a - b) };
}

/** Short enough to read out loud, and without letters that look alike. */
export function newSeed() {
  const letters = "abcdefghjkmnpqrstuvwxyz23456789";
  const numbers = crypto.getRandomValues(new Uint32Array(8));
  return Array.from(numbers, number => letters[number % letters.length]).join("");
}

export function blankExam() {
  const now = new Date();
  const part = number => String(number).padStart(2, "0");
  return {
    course: "", exam_title: "Midterm Exam",
    date: `${now.getFullYear()}-${part(now.getMonth() + 1)}-${part(now.getDate())}`, time: "09:00",
    seed: newSeed(), filename_prefix: "", roster_file: "students.csv", reuse_assignments_file: "",
    sort_order: "turkish", section_policy: "mixed", posted_ids: "full",
    excluded_student_ids: [], pinned_seats: [], rooms: [newRoom()],
  };
}

/** Whether a room from the browser's storage can be drawn. */
export const drawable = room =>
  typeof room?.name === "string" && [room.rows, room.columns].every(Number.isInteger)
  && Array.isArray(room.blocked_seats) && Array.isArray(room.aisles_after);

/** Accept a draft from an earlier visit only if all its rooms can be drawn. */
export function restoreDraft(draft) {
  const usable = Array.isArray(draft?.rooms) && draft.rooms.length > 0
    && draft.rooms.every(room => drawable(room) && Number.isInteger(room.student_count));
  return usable ? { ...blankExam(), ...draft } : null;
}

/** The settings as the server expects them, without the ones that were left empty. */
export function exportExam(exam) {
  const result = structuredClone(exam);
  for (const key of ["filename_prefix", "roster_file", "reuse_assignments_file"]) {
    if (!result[key]) delete result[key];
  }
  if (result.section_policy === "mixed") result.rooms.forEach(room => { room.section = ""; });
  return result;
}

/** Drop pins and lower counts that the rooms can no longer hold. */
function reconcile(exam) {
  const seats = new Map(exam.rooms.map(room => {
    const blocked = new Set(room.blocked_seats);
    return [room.name, new Set(allSeats(room).filter(code => !blocked.has(code)))];
  }));
  return {
    ...exam,
    rooms: exam.rooms.map(room =>
      room.student_count > available(room) ? { ...room, student_count: available(room) } : room),
    pinned_seats: exam.pinned_seats.filter(pin => seats.get(pin.room)?.has(pin.seat)),
  };
}

export function updateRoom(exam, index, change) {
  const before = exam.rooms[index], after = { ...before, ...change };
  return reconcile({
    ...exam,
    rooms: exam.rooms.map((room, i) => (i === index ? after : room)),
    pinned_seats: exam.pinned_seats.map(pin =>
      pin.room === before.name ? { ...pin, room: after.name } : pin),
  });
}

export const replaceRooms = (exam, rooms) => reconcile({ ...exam, rooms });

export function withCounts(exam, rooms) {
  const counts = new Map(rooms.map(room => [room.name, room.student_count]));
  return {
    ...exam,
    rooms: exam.rooms.map(room =>
      ({ ...room, student_count: counts.get(room.name) ?? room.student_count })),
  };
}

/** Say what an edit took away besides what was asked for. */
export function sideEffects(before, after) {
  const notes = [];
  const lost = before.pinned_seats.length - after.pinned_seats.length;
  if (lost === 1) notes.push("One pinned seat is gone, so that pin was removed.");
  if (lost > 1) notes.push(`${lost} pinned seats are gone, so those pins were removed.`);
  for (const room of after.rooms) {
    const old = before.rooms.find(item => item.name === room.name);
    if (old && room.student_count < old.student_count) {
      notes.push(`${room.name} has only ${available(room)} seats now, so its count was lowered.`);
    }
  }
  return notes;
}

/** Fix students to seats. Older pins of the same students or the same seats give way. */
export function pinSeats(exam, pins) {
  const students = new Set(pins.map(pin => pin.student_id));
  const seats = new Set(pins.map(pin => `${pin.room} ${pin.seat}`));
  const others = exam.pinned_seats.filter(pin =>
    !students.has(pin.student_id) && !seats.has(`${pin.room} ${pin.seat}`));
  return { ...exam, pinned_seats: [...others, ...pins] };
}

export const unpin = (exam, studentId) =>
  ({ ...exam, pinned_seats: exam.pinned_seats.filter(pin => pin.student_id !== studentId) });

export function mergeRoomLibrary(current, imported) {
  const rooms = new Map(current.map(room => [room.name, structuredClone(room)]));
  for (const room of imported) rooms.set(room.name, structuredClone(room));
  return [...rooms.values()];
}

function isPlaceholder(room) {
  const blank = { ...newRoom(), name: room.name };
  return /^Room \d+$/.test(room.name) && JSON.stringify({ ...blank, ...room }) === JSON.stringify(blank);
}

/** Add and remove library rooms. Rooms that exist only in this exam always stay. */
export function selectLibraryRooms(current, library, names) {
  const selected = new Set(names), known = new Set(library.map(room => room.name));
  if (names.some(name => !known.has(name))) throw new Error("A selected room is no longer in the library.");
  const kept = current.filter(room =>
    known.has(room.name) ? selected.has(room.name) : !(names.length && isPlaceholder(room)));
  const present = new Set(kept.map(room => room.name));
  const added = library.filter(room => selected.has(room.name) && !present.has(room.name))
    .map(room => ({ ...room, student_count: 0, section: "" }));
  if (!kept.length && !added.length) throw new Error("Choose at least one room for this exam.");
  return structuredClone([...kept, ...added]);
}
