# STM32_Learning

An offline learning website in Persian, built from the HTML books in `content/`.
Open `docs/index.html` with a double click. No server or internet is needed.

| Path | What it is |
|---|---|
| `content/` | The books, cheat sheets, fonts and `manifest.json`. The build only reads them. |
| `build.py` | Reads `content/` and writes `docs/`. |
| `src/` | The CSS and JavaScript of the site itself. |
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

The build compares the result with `manifest.json` and with the source files:
number of lessons, exercises, solutions, panels and cheat sheets, the text of
every lesson and code line, and all links. If anything differs, it prints the
differences, stops, and leaves the old `docs/` as it was.

## Add a book

1. Put the HTML file in `content/`, for example `content/24-usb.html`. It needs
   the same structure as the other books: each lesson is a
   `<section class="sec" id="...">`.
2. In `content/manifest.json`, add an entry to `books`:

   ```json
   {
     "order": 24, "group": "Communication", "slug": "usb",
     "file": "24-usb.html", "title": "USB", "stage": 4,
     "exercises": 10, "solutions": 10, "code_panels": 25,
     "sections": [{"id": "s1", "number": "۱", "title": "..."}]
   }
   ```

   - `sections` lists every lesson, in the order of the file.
   - `stage` is optional: the stage (1 to 6) of the learning path. The book goes
     to the end of that stage. Without it, the book gets a new last stage. To
     choose the exact place, edit `STAGES` at the top of `build.py`.
   - A slug that ends in `-codebook` stays outside the path and is listed with
     the codebooks.
3. Update `totals` at the end of `manifest.json`.
4. Run `python3 build.py`. If a number is wrong, the message shows both numbers.

A new cheat sheet works the same way: add the file, an entry in `cheatsheets`,
and update `totals`. Give it the slug of its book to link the two.

Lessons appear under "quick reference", "checklist" and "troubleshooting" on the
work page because of their title. The patterns are in `REFERENCES` in `build.py`.

If a book prints part of an answer after its solution block, list the lesson in
`MORE_ANSWERS` in `build.py`. That part is then hidden together with the solution.

## Progress and marks

They are saved in the browser's `localStorage`, so each browser and device has
its own. Clearing the browser's data removes them.
The double-clicked site and a published copy also have separate progress.
