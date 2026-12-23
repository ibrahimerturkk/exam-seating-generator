import test from "node:test";
import assert from "node:assert/strict";
import { createHistory } from "../../exam_seating_generator/web/static/js/history.js";

test("steps can be undone and done again, with their names", () => {
  const history = createHistory("a");
  assert.equal(history.undo(), null);
  history.push("b", "first");
  history.push("c", "second");
  assert.deepEqual([history.present, history.undoLabel, history.redoLabel], ["c", "second", null]);
  assert.equal(history.undo(), "second");
  assert.deepEqual([history.present, history.undoLabel, history.redoLabel], ["b", "first", "second"]);
  assert.equal(history.redo(), "second");
  assert.equal(history.present, "c");
  assert.equal(history.redo(), null);
});

test("a new step after an undo forgets what was undone", () => {
  const history = createHistory(1);
  history.push(2, "two");
  history.undo();
  history.push(3, "three");
  assert.equal(history.redoLabel, null);
  history.undo();
  assert.equal(history.present, 1);
});

test("typing in one field is one step until there is a pause or another field", () => {
  const history = createHistory("");
  history.push("M", "typing", "course", 1000);
  history.push("MA", "typing", "course", 1200);
  history.push("MAT", "typing", "course", 9000);
  history.push("MAT!", "typing", "title", 9100);
  assert.equal(history.undo() && history.present, "MAT");
  assert.equal(history.undo() && history.present, "MA");
  assert.equal(history.undo() && history.present, "");
  assert.equal(history.undo(), null);
});

test("typing after an undo never changes the step before it", () => {
  const history = createHistory("");
  history.push("a", "typing", "course", 0);
  history.push("b", "other");
  history.undo();
  history.push("ab", "typing", "course", 10);
  assert.equal(history.undo() && history.present, "a");
});

test("values that only follow from a step are not a step of their own", () => {
  const history = createHistory({ rooms: 0 });
  history.push({ rooms: 1 }, "adding a room");
  history.amend({ rooms: 1, count: 5 });
  assert.equal(history.undo(), "adding a room");
  assert.deepEqual(history.present, { rooms: 0 });
  history.redo();
  assert.deepEqual(history.present, { rooms: 1, count: 5 });
});

test("old steps are dropped at the limit", () => {
  const history = createHistory(0, 3);
  for (let step = 1; step <= 5; step++) history.push(step, String(step));
  while (history.undo());
  assert.equal(history.present, 2);
});
