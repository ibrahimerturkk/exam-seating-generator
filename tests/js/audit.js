/** Runs inside the page: list texts that are hard to read, and controls that are hard to use. */
() => {
  const colour = value => {
    const [r, g, b, a = 1] = value.match(/[\d.]+/g).map(Number);
    return { r, g, b, a };
  };
  const blend = (top, below) => {
    const mix = key => top[key] * top.a + below[key] * (1 - top.a);
    return { r: mix("r"), g: mix("g"), b: mix("b"), a: 1 };
  };
  const light = ({ r, g, b }) => {
    const part = value => (value / 255 <= 0.03928 ? value / 255 / 12.92 : ((value / 255 + 0.055) / 1.055) ** 2.4);
    return 0.2126 * part(r) + 0.7152 * part(g) + 0.0722 * part(b);
  };
  const contrast = (one, two) => {
    const [high, low] = [light(one), light(two)].sort((a, b) => b - a);
    return (high + 0.05) / (low + 0.05);
  };
  /** Every colour that can be behind an element, so that all stripes of a pattern count. */
  const behind = element => {
    const layers = [];
    let base = [{ r: 255, g: 255, b: 255, a: 1 }];
    for (let part = element; part; part = part.parentElement) {
      const style = getComputedStyle(part);
      if (style.backgroundImage.includes("gradient")) {
        base = style.backgroundImage.match(/rgba?\([^)]+\)/g).map(colour);
        break;
      }
      const fill = colour(style.backgroundColor);
      if (fill.a > 0) layers.unshift(fill);
      if (fill.a === 1) break;
    }
    return base.map(start => layers.reduce((below, layer) => blend(layer, below), start));
  };
  const top = document.querySelector("dialog[open]") ?? document.body, problems = [];
  const visible = element => element.checkVisibility() && !element.closest(".sprite")
    && (top !== document.body || !element.closest("dialog"));
  const describe = element => element.getAttribute("aria-label") ?? (element.id || element.textContent.trim().slice(0, 40));

  const texts = document.createTreeWalker(top, NodeFilter.SHOW_TEXT), readable = [];
  while (texts.nextNode()) {
    const element = texts.currentNode.parentElement;
    if (texts.currentNode.textContent.trim() && visible(element) && !element.closest("select")) readable.push(element);
  }
  readable.push(...[...top.querySelectorAll("input:not([type=file], [type=checkbox]), select, textarea")].filter(visible));
  for (const element of readable) {
    const style = getComputedStyle(element), size = parseFloat(style.fontSize);
    if (size < 12) problems.push(`${describe(element)}: only ${size}px`);
    if (element.closest(":disabled, [aria-disabled=true]")) continue;
    const ratio = Math.min(...behind(element).map(fill => contrast(blend(colour(style.color), fill), fill)));
    if (ratio < 4.5) problems.push(`${describe(element)}: contrast ${ratio.toFixed(2)}`);
  }

  const controls = [...top.querySelectorAll("button, a[href], input, select, textarea, summary")].filter(visible);
  for (const control of controls) {
    const name = control.getAttribute("aria-label") || control.textContent.trim() || control.labels?.[0]?.textContent.trim();
    if (!name) problems.push(`no name: ${control.outerHTML.slice(0, 80)}`);
    const { width, height } = control.getBoundingClientRect();
    if (control.type !== "checkbox" && Math.min(width, height) < 24) problems.push(`${name}: ${Math.round(width)} by ${Math.round(height)}`);
  }
  for (const group of top.querySelectorAll(".topbar, .tools, .room-row, .file-row, .statusbar, .dialog-actions, .files-list li")) {
    const boxes = controls.filter(control => group.contains(control)).map(control => [control, control.getBoundingClientRect()]);
    boxes.forEach(([one, a], index) => boxes.slice(index + 1).forEach(([two, b]) => {
      const across = Math.min(a.right, b.right) - Math.max(a.left, b.left);
      const down = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
      if (across > 1 && down > 1) problems.push(`${describe(one)} covers ${describe(two)}`);
    }));
  }
  const sideways = document.documentElement.scrollWidth - innerWidth;
  if (sideways > 0) problems.push(`the page is ${sideways}px too wide`);
  return problems;
}
