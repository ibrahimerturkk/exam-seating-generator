/** Decide what to tell the user next: one thing at a time, with the button that solves it. */

import { available } from "./model.js";
import { describeChanges } from "./plan.js";

const REQUIRED = [["course", "course name"], ["exam_title", "exam title"], ["date", "exam date"], ["time", "start time"], ["seed", "seating code"]];

const people = count => `${count} ${count === 1 ? "student" : "students"}`;
const rooms = count => `${count} ${count === 1 ? "room" : "rooms"}`;

export const missingField = exam => REQUIRED.find(([key]) => !String(exam[key] ?? "").trim()) ?? null;

function countsStep(exam, { active, planned }) {
  const seats = exam.rooms.reduce((sum, room) => sum + available(room), 0);
  if (active > seats) {
    return { text: `${people(active)}, but only ${seats} seats. Add a room or unblock seats.`, action: "rooms" };
  }
  const gap = active - planned;
  const text = gap > 0
    ? `${people(active)}, ${planned} planned: ${gap} without a seat.`
    : `${people(active)}, ${planned} planned: ${-gap} too many.`;
  return { text, action: "fit" };
}

const ACTIONS = { fit: "rooms", students: "excluded", sections: "fit", pins: "unpin", published_missing: "published", print: null, published: null, settings: null };

/**
 * Tones: "todo" is a normal next step, "problem" needs a decision, and "ready" can print.
 * An action is the name of a button that the status bar knows how to show.
 */
export function nextStep({ exam, roster, plan, offline }) {
  if (offline) {
    return { tone: "problem", action: "retry", text: "The editor has stopped. Start it again in the terminal, then try again here." };
  }
  const missing = missingField(exam);
  if (missing) return { tone: "todo", action: "field", field: missing[0], text: `Enter the ${missing[1]}.` };
  if (!roster) return { tone: "todo", action: "roster", text: "Load your student list to see who sits where." };
  if (!plan) return { tone: "todo", action: null, text: "Checking…" };
  const { problem, students } = plan;
  if (problem?.kind === "counts") return { tone: "problem", ...countsStep(exam, students) };
  if (problem) return { tone: "problem", action: ACTIONS[problem.kind] ?? null, text: problem.message, studentId: problem.student_id };
  const used = plan.rooms.filter(room => room.student_count > 0).length;
  const text = plan.changes
    ? `${people(students.active)} in ${rooms(used)}. ${describeChanges(plan.changes)}`
    : `${people(students.active)} in ${rooms(used)}. Everyone has a seat.`;
  return { tone: "ready", action: null, text };
}
