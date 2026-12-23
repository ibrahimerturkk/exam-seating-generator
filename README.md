# Exam seating generator

Give every student a seat, then print what an exam needs: a seating plan for every room
with space for signatures, a list for every door, and one list of all students for a
notice board.

Plan in your browser or on the command line. Both give the same seats. Once installed,
everything runs on your computer, without an account or an internet connection.

## Install

You need Python 3.10 or newer. With [uv](https://docs.astral.sh/uv/), run this in the
project folder:

```sh
uv tool install .
exam-seating-editor
```

If the second command is not found, run `uv tool update-shell` and open a new terminal.

Without uv:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
exam-seating-editor
```

On Windows, use `python` instead of `python3` and activate with `.venv\Scripts\activate`.

To update, get the new files and run the same install command again. To start the editor from
this folder without installing it, use `uv run --no-dev exam-seating-editor`.

## Plan an exam in the editor

`exam-seating-editor` opens `http://127.0.0.1:8765` in your browser. Stop it with Ctrl+C.
Use `--port 8766` if the port is taken, and `--no-browser` to open the page yourself.

1. **Exam:** enter the course, title, date, and time.
2. **Students:** choose your student list.
3. **Rooms:** take rooms from the library or add your own. The students are shared out so
   that all rooms are about equally full. You can change every count.
4. **Seating:** see who sits where. Choose a student, then another seat to move them, or
   another student to trade places. **Pin here** keeps someone in a seat, and
   **Reshuffle** seats everyone else again.
5. **Generate PDFs:** open or download the files.

The bar at the bottom names the next step and has a button that takes you there. Every
change can be undone. Your browser keeps the draft but not the student list, so choose the
list again after you reload the page.

**Save…** writes a setup file with the exam, rooms, and pinned seats. **Open…** loads it
again, and the [command line](#command-line) understands it too.

### Student lists

The list is a CSV file with a header row. The order of the columns does not matter, and
`section` is optional:

```csv
student_id,given_name,surname,section
00123456,Çağrı,Öztürk,1
00123457,İpek,Işık,2
```

- Commas, semicolons, and tabs all work, and so do Turkish headers such as
  `Öğrenci No;Ad;Soyad;Şube`.
- Exports that group the students under `Section: 1` headings work as they are. Each line
  holds a number, surname, given name, and student ID.
- A CSV from Turkish Excel is usually saved as Windows-1254 instead of UTF-8. Both work.
  The editor shows a few names, so that you can check the letters.
- Save an `.xlsx` workbook as CSV first. Names need separate columns for given name and
  surname, because the lists are sorted by surname.

A list with repeated IDs, missing names, or damaged letters is refused with an explanation.

### After you publish the seats

Students who know their seat should keep it, even if the list changes later.

1. After you generate the PDFs, choose **Keep these seats** and save the Assignments CSV.
2. When someone joins or leaves, load the new student list. If you closed the page in
   between, the editor asks for the saved CSV. You can also choose it yourself under
   **Keep seats you already published**.

Everyone keeps their seat, and new students get free ones. If a seat was blocked or its room
was removed, only the students who sat there move. The editor lists every change and the
rooms to print again.

### Rooms

In the **Layout** view, choose a seat to block it, or a row number or column letter to block
the whole line. Use **+** between two columns to add an aisle. Blocked seats also describe
rooms that are not a full rectangle.

| Fill seats | In a setup file | What it does |
| --- | --- | --- |
| From the front | `front_first` | Fills the rows from the board. The last row is shared across the table blocks. |
| Spread over all rows | `spread` | Balances the rows and table blocks, but students may sit side by side. |
| Keep gaps between students | `gaps` | Leaves as few students side by side as the room allows, then avoids seats directly in front and behind. |
| Anywhere | `random` | Uses any free seat. |

The planner picks the smallest paper on which names stay readable: A4, A3, or A2. A room can
have up to 17 rows of 17 seats, or up to 20 shorter rows. Split a larger hall into two rooms.

The **room library** keeps layouts in your browser for the next exam. It can also be saved
to a file and imported on another computer. A setup file works as a library, too; only its
rooms are used.

### Sections

| Sections | In a setup file | What it does |
| --- | --- | --- |
| Mix sections in every room | `mixed` | Students from all sections share the rooms. |
| One section per room | `separate_rooms` | A large section may use several rooms, but never shares one. |
| Each section in a single room | `keep_together` | Every section needs one room that is large enough for it. |

## What you get

The names start with the course, or with the prefix that you choose.

| File | For |
| --- | --- |
| `…_Seating_Plans.pdf` | Proctors. One page per room with names, IDs, and space for signatures. Blocked seats are hatched. |
| `…_Door_Lists.pdf` | Every room door. Sorted by surname, in the order of the Turkish alphabet. |
| `…_Room_Finder.pdf` | A notice board. All students with their room and seat. Left out when the exam uses one room. |
| `…_Assignments.csv` | You. Keep it to add late students or to print the same seats again. |
| `…_Exam_Package.zip` | All files together. |
| `Validation_Report.json`, `manifest.json` | Checks, room counts, changes, and the complete setup. |

Before you get the files, every PDF is read back. Each name, ID, and seat must appear
exactly once in the right place, and the CSV must give the same seats again.

The same seed, students, and rooms always give the same seats, whatever the order of the
list. The seed is called **Seating code** in the editor. Reshuffle changes it.

## Privacy

- The editor accepts connections only from your own computer and sends nothing to the
  internet.
- Your browser stores the setup and the room library, but not student names. The setup
  includes the IDs of students you pinned or left out.
- Generated files stay in the editor's memory for up to one hour, or until you stop it. They
  hold names and IDs, so share only the lists that you want to post.
- Lists that everyone can read can show only the last four characters of each ID. Students
  who share a name get more, so that they can tell their entries apart.
- Keep real exams in `private/`. Git ignores that folder, and every CSV, Excel, PDF, and ZIP
  file outside `examples/`. The students in `examples/` are made up.

## Command line

```sh
exam-seating --config examples/current_exam.toml --output generated/current_exam
```

| Option | What it does |
| --- | --- |
| `--roster FILE` | Use this student list instead of the one in the setup. |
| `--reuse-assignments CSV` | Print published seats again. The students and rooms must still match. |
| `--update-assignments CSV` | Keep published seats, and give new students free ones. |
| `--fresh` | Ignore the published seats that the setup names, and plan from the seed. |
| `--overwrite` | Replace a folder that this program made. The old one stays beside it as a backup. |

To add a student who joined late:

```sh
exam-seating --config my_exam.toml --update-assignments old/MATH101_Assignments.csv --output new
```

It prints who was added, moved, or removed, and which rooms to print again.

In this folder, `python generate.py` does the same as `exam-seating`, and
`python configure.py` does the same as `exam-seating-editor`.

### Setup files

A setup is a TOML file. JSON with the same keys works too. Copy
[`examples/config_template.toml`](examples/config_template.toml), or save one from the
editor:

```toml
course = "MATH 101"
exam_title = "Midterm Exam"
date = "2026-11-04"           # Dates and times need quotes.
time = "09:00"
seed = "math101-midterm-1"
roster_file = "students.csv"  # Paths start at the folder of this file.

[room_defaults]               # Every room uses these unless it says otherwise.
rows = 7
columns = 6
aisles_after = [2, 4]
student_count = 27

[[rooms]]
name = "EE03"

[[rooms]]
name = "EE04"
student_count = 26
blocked_seats = ["1A", "7F"]

[[pinned_seats]]
student_id = "00123456"
room = "EE03"
seat = "1A"
```

Exam settings go above the first table:

| Setting | Meaning |
| --- | --- |
| `course`, `exam_title`, `date`, `time`, `seed` | Required. |
| `roster_file` | The student list. |
| `reuse_assignments_file` | Published seats to print again. |
| `section_policy` | `mixed` (default), `separate_rooms`, or `keep_together`. |
| `posted_ids` | `full` (default), or `masked` for lists that everyone can read. |
| `excluded_student_ids` | Students on the list who do not take the exam. |
| `sort_order` | `turkish` (default) or `unicode`. |
| `filename_prefix` | Start of the file names. Made from the course if you leave it out. |

Room settings go in `[room_defaults]` or in a `[[rooms]]` table, which wins:

| Setting | Meaning |
| --- | --- |
| `name` | Required, and different for every room. |
| `rows`, `columns` | Rows counted from the board, and seats per row. |
| `student_count` | Students in this room. All counts together must match the student list. |
| `aisles_after` | Aisles after these columns: `[2, 4]` gives the blocks AB, CD, and EF. |
| `blocked_seats` | Seats that stay empty, such as `["1A", "7F"]`. |
| `seating_policy` | `front_first` (default), `spread`, `gaps`, or `random`. |
| `paper_size` | `auto` (default), `A4`, `A3`, or `A2`. |
| `section` | Reserve the room for one section. Needs a separate `section_policy`. |

Unknown settings and counts that do not add up stop the program with an explanation.
Nobody is left out silently.

### Examples

| Setup | Shows |
| --- | --- |
| `examples/current_exam.toml` | 81 students in three rooms, printed again from saved seats |
| `examples/config_template.toml` | The same exam, planned from its seed |
| `examples/mixed_rooms.toml` | Two different rooms and a blocked seat |
| `examples/sectioned_exam.toml` | One section per room |

## Development

Install [uv](https://docs.astral.sh/uv/) and Node.js 20 or newer.

| Command | What it does |
| --- | --- |
| `make init` | Installs the tools and the commit hooks. |
| `make check` | Checks format, lint, and types, then runs all tests. Commits run it, too. |
| `make browser` | Installs the browser for the editor tests. They are skipped without it. |
| `make format` | Formats the code and fixes lint. |
| `make ui` | Starts the editor from this folder. |

Without Make, run the commands from the [Makefile](Makefile) yourself. `uv run --locked tox`
tests all supported Python versions, 3.10 to 3.15, and so does GitHub Actions.

| Where | What |
| --- | --- |
| `allocation.py`, `seats.py`, `fitting.py` | Who sits where, which seats a room uses, and how many students it gets |
| `published.py` | Keeping seats that students already know |
| `roster.py`, `text.py`, `config.py` | Reading student lists, encodings, and setups |
| `pdf/`, `package.py` | Drawing the pages, reading them back, and bundling the files |
| `web/` | The local server, and the page in `web/static/` as plain modules without a build step |

Seats must never change between versions, because someone may print an old exam again.
`tests/test_seats.py` compares them with fixed results. Give a new way of seating
students a new name instead of changing an existing one.

The PDFs use the bundled [Noto Sans](https://github.com/notofonts/noto-fonts) fonts. Their
license is in `exam_seating_generator/fonts/OFL.txt`.
