/** Make the exam package and offer its files. */

import { Offline, post } from "../api.js";
import { $, download, h, openDialog } from "../dom.js";
import { describeChanges } from "../plan.js";
import { currentRevision, edit, payload, settled, show, ui } from "../store.js";
import { toast } from "../toast.js";

const DOCUMENTS = [
  ["_Seating_Plans.pdf", "Seating plans", "For proctors, to check and sign"],
  ["_Door_Lists.pdf", "Door lists", "One for every room door"],
  ["_Room_Finder.pdf", "Room finder", "All students by surname, for a notice board"],
  ["_Assignments.csv", "Assignments", "Keep this file to add late students later"],
];
const pages = count => `${count} ${count === 1 ? "page" : "pages"}`;

export async function generate() {
  const plan = await settled();
  if (!plan || plan.problem) return; // The status bar already says why.
  const revision = currentRevision();
  show({ working: "Making the PDFs and checking every name in them…", failure: "" });
  try {
    const result = await post("/api/generate", payload());
    show({ working: "", files: { ...result, revision } });
    openFiles();
  } catch (error) {
    show(error instanceof Offline ? { working: "", offline: true } : { working: "", failure: error.message });
  }
}

function paperSummary(sizes) {
  const counts = {};
  for (const size of Object.values(sizes)) counts[size] = (counts[size] ?? 0) + 1;
  return Object.entries(counts).map(([size, count]) => `${pages(count)} on ${size}`).join(", ");
}

function details(report, suffix) {
  if (suffix === "_Seating_Plans.pdf") return paperSummary(report.seating_paper_sizes);
  if (suffix === "_Door_Lists.pdf") return pages(report.door_list_total_pages);
  if (suffix === "_Room_Finder.pdf") return pages(report.room_finder_pages);
  return "Spreadsheet";
}

function renderChanges(changes, finder) {
  $("files-changes").hidden = !changes;
  if (!changes) return;
  const reprint = [...changes.rooms_to_reprint, ...(finder ? ["the room finder"] : [])];
  $("files-changes").replaceChildren(
    h("p", {}, describeChanges(changes)),
    h("p", {}, changes.rooms_to_reprint.length ? `Print again: ${reprint.join(", ")}.` : "Nothing changed, so there is nothing to print again."));
}

export function openFiles() {
  const { report, files } = ui.files, find = suffix => files.find(file => file.name.endsWith(suffix));
  const rooms = Object.values(report.room_counts).filter(Boolean).length;
  $("files-summary").textContent = `${report.assigned_students} students in ${rooms} ${rooms === 1 ? "room" : "rooms"}, each in a different seat. Every name, ID, and seat was read back from the PDFs and matches.`;
  renderChanges(report.published_seats, Boolean(report.room_finder_file));
  $("files-list").replaceChildren(...DOCUMENTS.filter(([suffix]) => find(suffix)).map(([suffix, name, purpose]) => {
    const file = find(suffix);
    return h("li", {},
      h("div", {}, h("strong", {}, name), h("span", {}, `${purpose} · ${details(report, suffix)}`)),
      suffix.endsWith(".pdf") && h("a", { class: "link", href: `${file.url}?view`, target: "_blank", rel: "noopener", "aria-label": `Open ${name}` }, "Open"),
      h("a", { class: "link", href: file.url, download: file.name, "aria-label": `Download ${name}` }, "Download"));
  }));
  const archive = find("_Exam_Package.zip");
  $("files-all").href = archive.url;
  $("files-all").download = archive.name;
  openDialog("files-dialog");
}

/** Treat the seats that were just generated as published. */
async function keepSeats() {
  const file = ui.files.files.find(item => item.name.endsWith("_Assignments.csv"));
  let content;
  try {
    const response = await fetch(file.url);
    if (!response.ok) throw new Error();
    content = await response.text();
  } catch { toast("These files are no longer available. Generate the PDFs again.", null, "problem"); return; }
  $("files-dialog").close();
  edit(() => ({ published: { filename: file.name, content, seats: ui.files.report.assigned_students } }), "keeping these seats");
  show({ files: { ...ui.files, kept: true, revision: ui.files.revision + 1 } }); // Nobody moved, so these files stay valid.
  $("published-details").open = true;
  toast("These seats are kept from now on. Save the Assignments CSV: the editor asks for it when you open this page again.", {
    label: "Save it", run: () => download(file.name, `\ufeff${content}`, "text/csv"), // The mark helps Excel with Turkish letters.
  });
}

export function start() {
  $("keep-seats").addEventListener("click", keepSeats);
}

export function render() {
  $("keep-seats").disabled = Boolean(ui.files?.kept);
  $("keep-seats").textContent = ui.files?.kept ? "Seats are kept" : "Keep these seats";
}
