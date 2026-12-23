import test from "node:test";
import assert from "node:assert/strict";
import { blankExam, newRoom } from "../../exam_seating_generator/web/static/js/model.js";
import { missingField, nextStep } from "../../exam_seating_generator/web/static/js/status.js";

const exam = { ...blankExam(), course: "MATH 101", rooms: [{ ...newRoom(), student_count: 20 }] };
const ready = { problem: null, students: { active: 20, planned: 20 }, rooms: [{ student_count: 20 }, { student_count: 0 }], changes: null };
const step = change => nextStep({ exam, roster: {}, plan: ready, offline: false, ...change });
const problem = (kind, students = { active: 20, planned: 20 }) => step({ plan: { ...ready, students, problem: { kind, message: "Why.", student_id: "7" } } });

test("the first empty field comes before everything else", () => {
  assert.equal(missingField(exam), null);
  assert.deepEqual(missingField({ ...exam, course: " ", date: "" }), ["course", "course name"]);
  const empty = step({ exam: { ...exam, time: "" }, roster: null, plan: null });
  assert.deepEqual([empty.tone, empty.action, empty.field, empty.text], ["todo", "field", "time", "Enter the start time."]);
});

test("then a student list is needed, and then an answer from the server", () => {
  assert.equal(step({ roster: null }).action, "roster");
  assert.deepEqual(step({ plan: null }), { tone: "todo", action: null, text: "Checking…" });
  assert.deepEqual([step({ offline: true }).tone, step({ offline: true }).action], ["problem", "retry"]);
});

test("wrong counts say how many students are affected", () => {
  assert.equal(problem("counts", { active: 27, planned: 20 }).text, "27 students, 20 planned: 7 without a seat.");
  assert.equal(problem("counts", { active: 19, planned: 20 }).text, "19 students, 20 planned: 1 too many.");
  assert.equal(problem("counts", { active: 19, planned: 20 }).action, "fit");
  const full = problem("counts", { active: 31, planned: 20 });
  assert.deepEqual([full.text, full.action], ["31 students, but only 30 seats. Add a room or unblock seats.", "rooms"]);
});

test("every other problem keeps its explanation and offers a way out where there is one", () => {
  const actions = { fit: "rooms", sections: "fit", students: "excluded", pins: "unpin", published_missing: "published", print: null, published: null, settings: null };
  for (const [kind, action] of Object.entries(actions)) {
    const { tone, text, action: offered, studentId } = problem(kind);
    assert.deepEqual([tone, text, offered, studentId], ["problem", "Why.", action, "7"], kind);
  }
});

test("a finished plan can be printed", () => {
  assert.deepEqual(step({}), { tone: "ready", action: null, text: "20 students in 1 room. Everyone has a seat." });
  const changes = { kept: 19, added: [1], moved: [], removed: [] };
  assert.equal(step({ plan: { ...ready, changes } }).text, "20 students in 1 room. 19 students keep their seat, 1 added.");
});
