# STM32_Learning

An offline learning website in Persian, built from the HTML books in `content/`.
Open `docs/index.html` with a double click. No server or internet is needed.

| Path | What it is |
|---|---|
| `content/` | The books, cheat sheets, fonts, `manifest.json`, `plan.json` and `course.json`. The build only reads them. |
| `content/course.json` | The order of the second path, "از صفر". |
| `content/plan.json` | The learning path and all teaching text that is not in the books. |
| `build.py` | Reads `content/` and writes `docs/`. |
| `src/` | The CSS, JavaScript and icon of the site itself. |
| `docs/` | The generated site. Do not edit it: every build replaces the whole folder. |

## Build

Needs Python 3.9 or newer and BeautifulSoup:

```bash
pip install beautifulsoup4
```

```bash
python3 build.py
```

For a quick preview of some books, give their slugs. The rest is left out of `docs/`:

```bash
python3 build.py --only uart,uart-codebook
```

The build stops at once if `plan.json` does not fit the books: a lesson that is
missing or listed twice, an unknown lesson, or counts that differ from `expected`.
Then it compares the result with `manifest.json` and with the source files:
number of lessons, exercises, solutions, panels and cheat sheets, the text of
every lesson and code line, and all links. If anything differs, it prints the
differences, stops, and leaves the old `docs/` as it was.

## plan.json

| Key | What it does |
|---|---|
| `stages` | Title, goal, books and final project of each stage, in order. |
| `books` | Outcome, hardware and parts of each book. Every lesson is in one part. |
| `symptoms`, `tasks` | The lists on the work page and the "quick answer" of the search. `also` holds other words for the same symptom. |
| `synonyms` | Words that the search treats as the same. |
| `book_names_in_text` | Names in the lesson text that become links, for example "فایل ۱، بخش ۳". |
| `hidden` | Lessons that are not published. |
| `expected` | Number of lessons of each kind, hidden ones included. |

A part has a `kind`:

- `core`: on the learning path. Only these count for progress, "continue" and next/previous.
- `extra`: in the closed group "فقط وقتی لازم شد" on the book page.
- `reference`: in the group "مرجع".

## course.json

`content/course.json` is the second path, "از صفر" (`zero.html`): the same lessons
in another order for a beginner. It has `stages` and optional `branches`; each has
parts with a list of lessons. A lesson can be in one place only. A lesson opened from
this path has `?from=zero` in its address, and its next/previous follow this path.
Learned marks are shared with the first path.

Core lessons that are not in this file do not stop the build; it prints a note.

## Add a book

1. Put the HTML file in `content/`, for example `content/24-usb.html`. It needs
   the same structure as the other books: each lesson is a
   `<section class="sec" id="...">`.
2. In `content/manifest.json`, add an entry to `books`, with every lesson in the
   order of the file, and update `totals` at the end:

   ```json
   {
     "order": 24, "group": "Communication", "slug": "usb",
     "file": "24-usb.html", "title": "USB",
     "exercises": 10, "solutions": 10, "code_panels": 25,
     "sections": [{"id": "s1", "number": "۱", "title": "..."}]
   }
   ```
3. In `content/plan.json`, add an entry to `books`, add the slug to the `books`
   of one stage, and update `expected`:

   ```json
   "usb": {
     "outcome": "...", "hardware": "...",
     "parts": [{"title": "...", "kind": "core", "lessons": ["s1"]}]
   }
   ```

   A slug that ends in `-codebook` goes in no stage. It is listed with the codebooks.
4. Run `python3 build.py`. If something is wrong, the message says what.

A new cheat sheet works the same way: add the file, an entry in `cheatsheets`,
and update `totals`. Give it the slug of its book to link the two.

Lessons appear under "quick reference", "checklist" and "troubleshooting" on the
work page because of their title. The patterns are in `REFERENCES` in `build.py`.

If a book prints part of an answer after its solution block, list the lesson in
`MORE_ANSWERS` in `build.py`. That part is then hidden together with the solution.

## Progress and marks

They are saved in the browser's `localStorage` under keys that start with
`stm32.`, so each browser and device has its own. Clearing the browser's data
removes them. The double-clicked site and a published copy also have separate
progress.

To move progress, use the two buttons at the bottom of the home page: save the
file on one device and open it on the other. Opening a file adds to the progress
that is already there; it does not replace it.

Review: the exercises of a newly learned lesson are due the next day. A known exercise returns after 3, 7, 21, then 60 days. An exercise marked
"دوباره ببینم" returns the next day and starts again at 3. The numbers are in
`STEPS` and `PER_DAY` in `src/app.js`.

## Publish on GitHub Pages

In Settings, Pages, choose the branch and the folder `/docs`. With the folder
`/ (root)` the site is at `.../docs/`, the books in `content/` are published too,
and the site's own 404 page is not used.
