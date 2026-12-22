import test from "node:test";
import assert from "node:assert/strict";
import { available, blankConfig, columnLabel, duplicateRoom, exportConfig, newRoom, resizeRoom, toggleAisle, toggleSeat, mergeRoomLibrary, selectLibraryRooms, fileData } from "../../exam_seating_generator/web/static/js/model.js";

test("spreadsheet-style column labels include multi-letter columns", () => {
  assert.deepEqual([0, 25, 26, 51].map(columnLabel), ["A", "Z", "AA", "AZ"]);
});
test("blocking and unblocking preserve the original room", () => {
  const room = newRoom();
  const blocked = toggleSeat(room, "1A");
  assert.equal(available(blocked), 29);
  assert.deepEqual(room.blocked_seats, []);
  assert.deepEqual(toggleSeat(blocked, "1A").blocked_seats, []);
});
test("aisles toggle at physical column boundaries and remain sorted", () => {
  const room = newRoom();
  assert.deepEqual(toggleAisle(room, 3).aisles_after, [2, 3, 4]);
  assert.deepEqual(toggleAisle(room, 2).aisles_after, [4]);
  assert.deepEqual(room.aisles_after, [2, 4]);
});
test("resizing removes unavailable blocked seats and aisle boundaries", () => {
  const room = { ...newRoom(), blocked_seats: ["1A", "5F", "2D"] };
  const resized = resizeRoom(room, 2, 3);
  assert.deepEqual(resized.blocked_seats, ["1A"]);
  assert.deepEqual(resized.aisles_after, [2]);
  assert.equal(available(resized), 5);
  assert.deepEqual(room.blocked_seats, ["1A", "5F", "2D"]);
});
test("duplicated rooms have unique names and independent layouts", () => {
  const room = newRoom();
  const first = duplicateRoom(room, [room]);
  const second = duplicateRoom(room, [room, first]);
  first.blocked_seats.push("1A");
  assert.equal(first.name, "Room 1 (copy)");
  assert.equal(second.name, "Room 1 (copy 2)");
  assert.deepEqual(room.blocked_seats, []);
  assert.equal(newRoom([newRoom(), { ...newRoom(), name: "Room 3" }]).name, "Room 4");
});
test("files are sent as their original bytes", async () => {
  const windows = new Uint8Array([0x44, 0x6f, 0xf0, 0x61, 0x6e]); // Doğan in Windows-1254
  assert.equal(await fileData(new Blob([windows])), Buffer.from(windows).toString("base64"));
  const large = new Uint8Array(20000).map((_, i) => i % 256);
  assert.equal(await fileData(new Blob([large])), Buffer.from(large).toString("base64"));
});
test("new drafts are course-neutral and exports preserve explicit settings", () => {
  const draft = blankConfig();
  assert.equal(draft.course, "");
  draft.course = "BIO 202";
  draft.rooms[0].section = "1";
  draft.reuse_assignments_file = "saved.csv";
  draft.excluded_student_ids = ["001"];
  const exported = exportConfig(draft);
  assert.equal("filename_prefix" in exported, false);
  assert.equal(exported.rooms[0].section, "");
  assert.equal(draft.rooms[0].section, "1");
  assert.deepEqual(exported.excluded_student_ids, ["001"]);
  assert.equal(exported.reuse_assignments_file, "saved.csv");
  draft.section_policy = "keep_together";
  draft.filename_prefix = "Custom";
  assert.equal(exportConfig(draft).rooms[0].section, "1");
  assert.equal(exportConfig(draft).filename_prefix, "Custom");
});

test("library selection keeps exam adjustments and excludes unused rooms", () => {
  const existing = { ...newRoom(), name:"Hall A", student_count:17, blocked_seats:["1A"] };
  const library = [{ ...newRoom(), name:"Hall A" }, { ...newRoom(), name:"Hall B" }, { ...newRoom(), name:"Hall C" }];
  const selected = selectLibraryRooms([existing], library, ["Hall A","Hall C"]);
  assert.deepEqual(selected.map(r=>r.name),["Hall A","Hall C"]);
  assert.equal(selected[0].student_count,17);
  assert.deepEqual(selected[0].blocked_seats,["1A"]);
  assert.equal(selected[1].student_count,0);
  selected[0].blocked_seats.push("1B");
  assert.deepEqual(existing.blocked_seats,["1A"]);
});

test("library selection requires at least one existing definition", () => {
  assert.throws(()=>selectLibraryRooms([],[],[]),/at least one/);
  assert.throws(()=>selectLibraryRooms([],[],["missing"]),/no longer/);
});

test("choosing library rooms never removes rooms that are not in the library", () => {
  const custom = { ...newRoom(), name:"Lab 3", student_count:12, blocked_seats:["2B"] };
  const library = [{ ...newRoom(), name:"Hall A" }, { ...newRoom(), name:"Hall B" }];
  const chosen = selectLibraryRooms([library[1], custom], library, ["Hall A","Hall B"]);
  assert.deepEqual(chosen.map(r=>r.name),["Hall B","Lab 3","Hall A"]);
  assert.deepEqual(chosen[1],custom);
  assert.deepEqual(selectLibraryRooms(chosen,library,[]).map(r=>r.name),["Lab 3"]);
});

test("choosing library rooms replaces only an untouched starting room", () => {
  const library = [{ ...newRoom(), name:"Hall A" }];
  assert.deepEqual(selectLibraryRooms([newRoom()],library,["Hall A"]).map(r=>r.name),["Hall A"]);
  const edited = { ...newRoom(), rows:7 };
  assert.deepEqual(selectLibraryRooms([edited],library,["Hall A"]).map(r=>r.name),["Room 1","Hall A"]);
});

test("room libraries merge by name without sharing mutable layouts", () => {
  const old = { ...newRoom(), name:"A" };
  const updated = { ...newRoom(), name:"A", rows:3 };
  const merged = mergeRoomLibrary([old],[updated,{...newRoom(),name:"B"}]);
  assert.deepEqual(merged.map(r=>r.name),["A","B"]);
  assert.equal(merged[0].rows,3);
  merged[0].aisles_after.push(5);
  assert.deepEqual(updated.aisles_after,[2,4]);
  assert.equal(old.rows,5);
});
