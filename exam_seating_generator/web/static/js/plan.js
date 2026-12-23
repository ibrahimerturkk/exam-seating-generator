/** Read the plan that the server returns for the current draft. */

const COLOURS = 8;

/** Each section keeps one colour. The ninth and later ones share a neutral look. */
export function sectionColours(sections) {
  const names = Object.keys(sections ?? {}).filter(Boolean).sort((a, b) => a.localeCompare(b, "tr", { numeric: true }));
  if (names.length < 2) return new Map(); // One section needs no colour.
  return new Map(names.map((name, index) => [name, index < COLOURS ? index + 1 : 0]));
}

export const sectionLabel = name => (name ? `Section ${name}` : "No section");

export function placeOf(plan, studentId) {
  for (const room of plan?.rooms ?? []) {
    for (const [seat, student] of Object.entries(room.seats)) {
      if (student?.id === studentId) return { room: room.name, seat, student };
    }
  }
  return null;
}

function places(plan) {
  const result = new Map();
  for (const room of plan?.rooms ?? []) {
    for (const [seat, student] of Object.entries(room.seats)) {
      if (student) result.set(student.id, { room: room.name, seat, student });
    }
  }
  return result;
}

export const listName = student => `${student.surname}, ${student.given_name}`;

/** Everyone who sits somewhere else in the new plan. */
export function movedStudents(before, after) {
  const old = places(before);
  return [...places(after).values()].filter(({ room, seat, student }) => {
    const previous = old.get(student.id);
    return previous && (previous.room !== room || previous.seat !== seat);
  });
}

export function describeMoves(moves) {
  const named = moves.slice(0, 2).map(({ room, seat, student }) => `${listName(student)} is now in ${room} ${seat}`);
  if (moves.length > 2) named.push(`${moves.length - 2} more moved`);
  return named.length ? `${named.join("; ")}.` : "";
}

export function describeChanges(changes) {
  const counts = [["added", "added"], ["moved", "moved"], ["removed", "removed"]]
    .filter(([key]) => changes[key].length).map(([key, word]) => `${changes[key].length} ${word}`);
  const kept = `${changes.kept} ${changes.kept === 1 ? "student keeps" : "students keep"} their seat`;
  return `${[kept, ...counts].join(", ")}.`;
}
