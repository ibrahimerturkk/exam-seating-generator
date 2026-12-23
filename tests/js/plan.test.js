import test from "node:test";
import assert from "node:assert/strict";
import {
  describeChanges, describeMoves, listName, movedStudents, placeOf, sectionColours, sectionLabel,
} from "../../exam_seating_generator/web/static/js/plan.js";

const student = (id, surname) => ({ id, surname, given_name: "Ada" });
const plan = (...rooms) => ({ rooms: rooms.map(([name, seats]) => ({ name, seats })) });

test("sections keep one colour each, in a natural order", () => {
  assert.deepEqual([...sectionColours({ 10: 1, 2: 1, 1: 1, "": 4 })], [["1", 1], ["2", 2], ["10", 3]]);
  assert.equal(sectionColours({ 1: 40 }).size, 0);
  assert.equal(sectionColours(undefined).size, 0);
  const many = sectionColours(Object.fromEntries(Array.from({ length: 10 }, (_, i) => [`${i + 1}`, 1])));
  assert.deepEqual([many.get("8"), many.get("9"), many.get("10")], [8, 0, 0]);
  assert.deepEqual([sectionLabel("2"), sectionLabel("")], ["Section 2", "No section"]);
});

test("students are found in any room, and planned seats without a name are skipped", () => {
  const now = plan(["A", { "1A": null, "1B": student("1", "Kaya") }], ["B", { "2C": student("2", "Er") }]);
  assert.deepEqual(placeOf(now, "2"), { room: "B", seat: "2C", student: student("2", "Er") });
  assert.equal(placeOf(now, "3"), null);
  assert.equal(placeOf(null, "1"), null);
  assert.equal(listName(student("1", "Kaya")), "Kaya, Ada");
});

test("only students who sat somewhere else before have moved", () => {
  const before = plan(["A", { "1A": student("1", "Kaya"), "1B": student("2", "Er") }]);
  const after = plan(["A", { "1A": student("2", "Er"), "1C": student("3", "Ak") }], ["B", { "1A": student("1", "Kaya") }]);
  const moves = movedStudents(before, after);
  assert.deepEqual(moves.map(move => [move.student.id, move.room, move.seat]), [["2", "A", "1A"], ["1", "B", "1A"]]);
  assert.equal(describeMoves(moves), "Er, Ada is now in A 1A; Kaya, Ada is now in B 1A.");
  assert.equal(describeMoves([...moves, ...moves]), "Er, Ada is now in A 1A; Kaya, Ada is now in B 1A; 2 more moved.");
  assert.equal(describeMoves([]), "");
});

test("changes since the seats were published read as a sentence", () => {
  const none = { kept: 3, added: [], moved: [], removed: [] };
  assert.equal(describeChanges(none), "3 students keep their seat.");
  assert.equal(describeChanges({ ...none, kept: 1, added: [1, 2], removed: [1] }), "1 student keeps their seat, 2 added, 1 removed.");
});
