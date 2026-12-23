import test from "node:test";
import assert from "node:assert/strict";
import {
  available, blankExam, columnLabel, columnSeats, duplicateRoom, exportExam, mergeRoomLibrary, newRoom, newSeed,
  pinSeats, replaceRooms, resizeRoom, restoreDraft, rowSeats, seatCode, selectLibraryRooms, sideEffects,
  toggleAisle, toggleSeats, unpin, updateRoom, withCounts,
} from "../../exam_seating_generator/web/static/js/model.js";

const named = (name, change = {}) => ({ ...newRoom(), name, ...change });
const exam = (rooms, change = {}) => ({ ...blankExam(), rooms, ...change });
const pin = (student_id, room, seat) => ({ student_id, room, seat });

test("spreadsheet-style column labels include multi-letter columns", () => {
  assert.deepEqual([0, 25, 26, 51].map(columnLabel), ["A", "Z", "AA", "AZ"]);
  assert.equal(seatCode(12, 27), "12AB");
});

test("blocking and unblocking preserve the original room", () => {
  const room = newRoom();
  const blocked = toggleSeats(room, ["1A"]);
  assert.equal(available(blocked), 29);
  assert.deepEqual(room.blocked_seats, []);
  assert.deepEqual(toggleSeats(blocked, ["1A"]).blocked_seats, []);
});

test("a whole row or column is blocked first, and freed once all of it is blocked", () => {
  const room = named("A", { rows: 2, columns: 3, blocked_seats: ["1B"] });
  assert.deepEqual(columnSeats(room, 1), ["1B", "2B"]);
  assert.deepEqual(rowSeats(room, 2), ["2A", "2B", "2C"]);
  const column = toggleSeats(room, columnSeats(room, 1));
  assert.deepEqual(column.blocked_seats, ["1B", "2B"]);
  assert.deepEqual(toggleSeats(column, columnSeats(room, 1)).blocked_seats, []);
  assert.deepEqual(toggleSeats(column, rowSeats(room, 1)).blocked_seats, ["1A", "1B", "1C", "2B"]);
});

test("aisles toggle at physical column boundaries and remain sorted", () => {
  const room = newRoom();
  assert.deepEqual(toggleAisle(room, 3).aisles_after, [2, 3, 4]);
  assert.deepEqual(toggleAisle(room, 2).aisles_after, [4]);
  assert.deepEqual(room.aisles_after, [2, 4]);
});

test("resizing removes unavailable blocked seats and aisle boundaries", () => {
  const room = named("A", { blocked_seats: ["1A", "5F", "2D"] });
  const resized = resizeRoom(room, 2, 3);
  assert.deepEqual(resized.blocked_seats, ["1A"]);
  assert.deepEqual(resized.aisles_after, [2]);
  assert.equal(available(resized), 5);
  assert.deepEqual(room.blocked_seats, ["1A", "5F", "2D"]);
});

test("duplicated rooms have unique names, independent layouts, and no students yet", () => {
  const room = named("Room 1", { student_count: 20 });
  const first = duplicateRoom(room, [room]);
  const second = duplicateRoom(room, [room, first]);
  first.blocked_seats.push("1A");
  assert.deepEqual([first.name, first.student_count], ["Room 1 (copy)", 0]);
  assert.equal(second.name, "Room 1 (copy 2)");
  assert.deepEqual(room.blocked_seats, []);
  assert.equal(newRoom([newRoom(), named("Room 3")]).name, "Room 4");
});

test("new drafts are course-neutral and exports preserve explicit settings", () => {
  const draft = blankExam();
  assert.equal(draft.course, "");
  assert.match(draft.seed, /^[a-z2-9]{8}$/);
  assert.notEqual(newSeed(), newSeed());
  draft.course = "BIO 202";
  draft.rooms[0].section = "1";
  draft.reuse_assignments_file = "saved.csv";
  draft.excluded_student_ids = ["001"];
  const exported = exportExam(draft);
  assert.equal("filename_prefix" in exported, false);
  assert.equal(exported.rooms[0].section, "");
  assert.equal(draft.rooms[0].section, "1");
  assert.deepEqual(exported.excluded_student_ids, ["001"]);
  assert.equal(exported.reuse_assignments_file, "saved.csv");
  draft.section_policy = "keep_together";
  draft.filename_prefix = "Custom";
  assert.equal(exportExam(draft).rooms[0].section, "1");
  assert.equal(exportExam(draft).filename_prefix, "Custom");
});

test("drafts from an earlier version open, and unusable ones do not", () => {
  const old = { course: "BIO 202", rooms: [newRoom()] };
  const restored = restoreDraft(old);
  assert.equal(restored.course, "BIO 202");
  assert.deepEqual([restored.posted_ids, restored.pinned_seats], ["full", []]);
  for (const broken of [null, {}, { rooms: [] }, { rooms: [{ name: "A" }] }, { rooms: [named("A", { rows: "5" })] }]) {
    assert.equal(restoreDraft(broken), null);
  }
});

test("renaming a room keeps its pins", () => {
  const before = exam([named("A"), named("B")], { pinned_seats: [pin("1", "A", "1A"), pin("2", "B", "1A")] });
  const after = updateRoom(before, 0, { name: "Hall" });
  assert.deepEqual(after.pinned_seats.map(item => item.room), ["Hall", "B"]);
  assert.deepEqual(sideEffects(before, after), []);
});

test("rooms that shrink lose pins and lower their count, and the user is told", () => {
  const before = exam([named("A", { student_count: 30 }), named("B")], { pinned_seats: [pin("1", "A", "5F"), pin("2", "A", "1A")] });
  const after = updateRoom(before, 0, resizeRoom(before.rooms[0], 2, 6));
  assert.deepEqual(after.pinned_seats, [pin("2", "A", "1A")]);
  assert.equal(after.rooms[0].student_count, 12);
  assert.deepEqual(sideEffects(before, after), [
    "One pinned seat is gone, so that pin was removed.",
    "A has only 12 seats now, so its count was lowered.",
  ]);
  const without = replaceRooms(before, [before.rooms[1]]);
  assert.deepEqual(without.pinned_seats, []);
  assert.deepEqual(sideEffects(before, without), ["2 pinned seats are gone, so those pins were removed."]);
});

test("a student and a seat have one pin each, and the newest one counts", () => {
  const start = exam([named("A")], { pinned_seats: [pin("1", "A", "1A"), pin("2", "A", "1B"), pin("3", "A", "1C")] });
  const traded = pinSeats(start, [pin("1", "A", "1B")]);
  assert.deepEqual(traded.pinned_seats, [pin("3", "A", "1C"), pin("1", "A", "1B")]);
  assert.deepEqual(unpin(traded, "3").pinned_seats, [pin("1", "A", "1B")]);
  assert.equal(start.pinned_seats.length, 3);
});

test("counts follow the rooms by name", () => {
  const next = withCounts(exam([named("A"), named("B", { student_count: 4 })]), [{ name: "A", student_count: 9 }]);
  assert.deepEqual(next.rooms.map(room => room.student_count), [9, 4]);
});

test("library selection keeps exam adjustments and excludes unused rooms", () => {
  const existing = named("Hall A", { student_count: 17, blocked_seats: ["1A"] });
  const library = [named("Hall A"), named("Hall B"), named("Hall C")];
  const selected = selectLibraryRooms([existing], library, ["Hall A", "Hall C"]);
  assert.deepEqual(selected.map(room => room.name), ["Hall A", "Hall C"]);
  assert.equal(selected[0].student_count, 17);
  assert.deepEqual(selected[0].blocked_seats, ["1A"]);
  assert.equal(selected[1].student_count, 0);
  selected[0].blocked_seats.push("1B");
  assert.deepEqual(existing.blocked_seats, ["1A"]);
});

test("library selection requires at least one existing definition", () => {
  assert.throws(() => selectLibraryRooms([], [], []), /at least one/);
  assert.throws(() => selectLibraryRooms([], [], ["missing"]), /no longer/);
});

test("choosing library rooms never removes rooms that are not in the library", () => {
  const custom = named("Lab 3", { student_count: 12, blocked_seats: ["2B"] });
  const library = [named("Hall A"), named("Hall B")];
  const chosen = selectLibraryRooms([library[1], custom], library, ["Hall A", "Hall B"]);
  assert.deepEqual(chosen.map(room => room.name), ["Hall B", "Lab 3", "Hall A"]);
  assert.deepEqual(chosen[1], custom);
  assert.deepEqual(selectLibraryRooms(chosen, library, []).map(room => room.name), ["Lab 3"]);
});

test("choosing library rooms replaces only an untouched starting room", () => {
  const library = [named("Hall A")];
  assert.deepEqual(selectLibraryRooms([newRoom()], library, ["Hall A"]).map(room => room.name), ["Hall A"]);
  const edited = { ...newRoom(), rows: 7 };
  assert.deepEqual(selectLibraryRooms([edited], library, ["Hall A"]).map(room => room.name), ["Room 1", "Hall A"]);
});

test("room libraries merge by name without sharing mutable layouts", () => {
  const old = named("A"), updated = named("A", { rows: 3 });
  const merged = mergeRoomLibrary([old], [updated, named("B")]);
  assert.deepEqual(merged.map(room => room.name), ["A", "B"]);
  assert.equal(merged[0].rows, 3);
  merged[0].aisles_after.push(5);
  assert.deepEqual(updated.aisles_after, [2, 4]);
  assert.equal(old.rows, 5);
});
