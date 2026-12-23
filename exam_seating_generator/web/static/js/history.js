/** Undo and redo for whole drafts. Drafts are never changed in place, so keeping them is cheap. */

const TYPING_PAUSE = 1500; // Typing in one field without a longer pause is one step.

export function createHistory(initial, limit = 200) {
  let present = initial, past = [], future = [], lastField = null, lastTime = 0;
  return {
    get present() { return present; },
    get undoLabel() { return past.at(-1)?.label ?? null; },
    get redoLabel() { return future.at(-1)?.label ?? null; },
    /** Add a step. Steps that name the same field merge while someone is typing. */
    push(next, label, field = null, now = Date.now()) {
      const typing = field !== null && field === lastField && now - lastTime < TYPING_PAUSE;
      if (!typing) past = [...past, { state: present, label }].slice(-limit);
      present = next;
      future = [];
      lastField = field;
      lastTime = now;
    },
    /** Replace the current draft without a step, for values that follow from the last one. */
    amend(next) { present = next; },
    undo() {
      const step = past.at(-1);
      if (!step) return null;
      past = past.slice(0, -1);
      future = [...future, { state: present, label: step.label }];
      present = step.state;
      lastField = null;
      return step.label;
    },
    redo() {
      const step = future.at(-1);
      if (!step) return null;
      future = future.slice(0, -1);
      past = [...past, { state: present, label: step.label }];
      present = step.state;
      lastField = null;
      return step.label;
    },
  };
}
