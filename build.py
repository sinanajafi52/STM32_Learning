#!/usr/bin/env python3
"""Build the learning website: reads ./content, writes ./docs.

    python3 build.py                            all books and cheat sheets
    python3 build.py --only uart,uart-codebook  a preview with only these slugs

The text of the books is never changed. The learning path, the goals, the
symptoms and the tasks come from content/plan.json. The site is built in a
temporary folder, checked against content/manifest.json, content/plan.json and
the source files, and only replaces ./docs when every check passes. See README.md.
"""
import argparse
import collections
import colorsys
import html
import json
import re
import shutil
import sys
import tempfile
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote

try:
    from bs4 import BeautifulSoup
except ImportError:
    sys.exit("BeautifulSoup is missing. Install it with: pip install beautifulsoup4")

ROOT = Path(__file__).resolve().parent
CONTENT, SRC, DOCS = ROOT / "content", ROOT / "src", ROOT / "docs"

# ---------------------------------------------------------------- settings

CODEBOOK = "-codebook"  # the slug ending that makes a book a codebook

# Lessons that are one click away on the "at work" page, found by their title.
REFERENCES = [
    ("مرجع سریع", r"مرجع سریع|برگه‌ی تقلب|کلیدها و پنجره‌ها|قانون‌های .+ روی F103|"
                  r"تابع‌ها، callback|جدول مقایسه|تنظیمات CubeMX|^پیوست$"),
    ("چک‌لیست", r"چک‌لیست"),
    ("عیب‌یابی", r"^عیب‌یابی|^تله‌ها|^علامت، "),
]

# Answers that the book prints after the solution block: how many elements after
# the block belong to it. They are hidden together with the solution.
MORE_ANSWERS = {"python/s1": 1, "python/s4": 2, "python/s5": 2, "python/s6": 2}

# The three kinds of lessons in plan.json. Only "core" is on the learning path.
KINDS = ["core", "extra", "reference"]
EXTRA, REFERENCE = "فقط وقتی لازم شد", "مرجع"      # group titles on a book page
TOC_FROM = 4      # a lesson with this many headings gets a list of them

INLINE = {"span", "b", "i", "strong", "code", "em", "small", "a", "br"}
FA = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


def fa(n):
    return str(n).translate(FA)


def esc(s):
    return html.escape(s, quote=True)


def bdi(s):
    """A name inside a Persian line: Latin names must not change the order."""
    return f'<bdi dir="rtl">{esc(s)}</bdi>'


def said(s):
    """A sentence of plan.json; a C name such as &huart1 keeps its order."""
    return re.sub(r"&amp;\w+", r'<bdi dir="ltr">\g<0></bdi>', esc(s))


def soup_of(text):
    """Parse without losing one space: "html" covers every tag of the page."""
    return BeautifulSoup(text, "html.parser",
                         preserve_whitespace_tags={"html", "pre", "textarea", "span"})


def classes(el):
    return el.get("class") or []


def squash(s):
    return re.sub(r"\s+", " ", s).strip()


# ---------------------------------------------------------------- CSS and colors

def css_rules(css):
    """Split flat CSS into (selector, body)."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    out, i = [], 0
    while (j := css.find("{", i)) >= 0:
        depth, k = 1, j + 1
        while depth:
            depth += {"{": 1, "}": -1}.get(css[k], 0)
            k += 1
        out.append((squash(css[i:j]), css[j + 1:k - 1].strip()))
        i = k
    return out


def split_selectors(sel):
    return [s.strip() for s in re.split(r",(?![^()]*\))", sel)]


# Hand-picked dark colors; every other color is derived in dark().
DARK = {
    ("b", "ffffff"): "#171b22", ("m", "ffffff"): "#171b22", ("f", "000000"): "#e3e7ee", ("f", "1f2733"): "#dde2ea",
    ("f", "3f7f5f"): "#7fbf9c", ("f", "2a00ff"): "#8fb4ff", ("f", "7f0055"): "#e58fc6",
    ("f", "a31515"): "#f0a08c", ("l", "f5c33b"): "#f5c33b",
}


def full_hex(color):
    h = color.lstrip("#").lower()
    return "".join(c * 2 for c in h) if len(h) == 3 else h


def dark(role, color):
    """Dark version. Roles: b background, f text, l line, m filled SVG shape."""
    h = full_hex(color)
    if (role, h) in DARK:
        return DARK[role, h]
    hue, lum, sat = colorsys.rgb_to_hls(*(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)))
    if role == "b" or (role == "m" and lum > .7):
        if lum < .6:
            return "#" + h                      # already dark: terminal, headers
        lum, sat = min(.32, .13 + (1 - lum) * .8), sat * .4
    elif role == "m":
        if lum < .1:
            return "#" + h                      # an OLED screen stays black
        lum, sat = max(lum, .39), min(sat, .65)
    elif role == "l":
        if lum > .6:
            lum, sat = max(.27, .2 + (1 - lum) * .6), sat * .5
        else:
            lum, sat = max(lum, .66), min(sat, .6)
    else:
        lum, sat = max(lum, .84 - lum * .35), min(sat, .65)
    return "#" + "".join(f"{round(c * 255):02x}" for c in colorsys.hls_to_rgb(hue, lum, sat))


class Theme:
    """Turns every color in CSS into a variable with a light and a dark value."""

    def __init__(self):
        self.colors = {}

    def var(self, role, color):
        name = f"--{role}-{full_hex(color)}"
        self.colors[name] = ("#" + full_hex(color), dark(role, color))
        return f"var({name})"

    def body(self, body):
        out = []
        for decl in re.split(r";(?![^()]*\))", body):
            prop, _, value = decl.partition(":")
            prop = prop.strip().lower()
            if not value or prop.startswith("break-") or prop in ("orphans", "widows"):
                continue
            role = "b" if prop.startswith("background") else "f" if prop in ("color", "fill") else "l"
            value = re.sub(r"#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b",
                           lambda m: self.var(role, m[0]), value)
            out.append(f"{prop}:{value.strip()}")
        return ";".join(out)

    def text(self, css):
        """Theme a whole stylesheet, including rules inside @media."""
        return re.sub(r"\{([^{}]*)\}", lambda m: "{" + self.body(m[1]) + "}", css)

    def variables(self):
        def block(i):
            return ";".join(f"{k}:{v[i]}" for k, v in sorted(self.colors.items()))
        return (f":root{{{block(0)}}}\n@media screen{{html[data-theme=dark]"
                f"{{color-scheme:dark;{block(1)}}}}}\n")


def scale(body, per_pt):
    """Print points to screen rems."""
    return re.sub(r"(-?\d*\.?\d+)pt\b", lambda m: f"{float(m[1]) * per_pt:.4g}rem", body)


PDF_ONLY = re.compile(r"\.(cover|toc|toch|tocp|how|ct|cs|cn|tn|td|tp|tt|tpart)(?![\w-])|"
                      r"nav\b|#|html\b|body\b|\*")


def book_css(sources, theme):
    """The books' own rules, without the PDF parts, valid inside .doc only."""
    seen, out = set(), []
    for css in sources:
        for sel, body in css_rules(css):
            if sel.startswith("@"):
                continue
            keep = [s for s in split_selectors(sel) if not PDF_ONLY.match(s)]
            body = scale(theme.body(body), .0925)
            rule = ",".join(".doc " + s for s in keep) + "{" + body + "}"
            if keep and body and rule not in seen:
                seen.add(rule)
                out.append(rule)
    return "\n".join(out)


def cheat_css(css, theme):
    """Screen version of a cheat sheet. For print the original CSS is used."""
    out = []
    for sel, body in css_rules(css):
        if sel.startswith("@") or sel in ("*", "body"):
            continue
        body = scale(theme.body(body), .115)
        out.append(",".join(".cheat " + s for s in split_selectors(sel)) + "{" + body + "}")
    return "\n".join(out)


def svg_dark_css(colors, inline):
    """Dark colors for SVG attributes. :where() keeps the class rules stronger."""
    out = [":where(.doc svg,.cheat svg){fill:currentColor}"]
    for prop, color in sorted(colors):
        if not re.fullmatch(r"#[0-9a-fA-F]{3}|#[0-9a-fA-F]{6}", color):
            continue
        attr = f'[{prop}="{color}"]'
        if prop == "stroke":
            out.append(f":where(svg {attr}:not(.trap *)){{stroke:{dark('l', color)}}}")
        else:
            out.append(f":where(svg :not(text,tspan,g){attr}){{fill:{dark('m', color)}}}")
            if full_hex(color) != "ffffff":     # white text sits on a filled shape
                out.append(f":where(svg :is(text,tspan,g){attr}){{fill:{dark('f', color)}}}")
    for color in sorted(inline):
        out.append(f'svg [style*="fill:{color}"]{{fill:{dark("f", color)}!important}}')
    return "\n".join("html[data-theme=dark] " + r if not r.startswith(":where") else
                     r.replace(":where(", ":where(html[data-theme=dark]) :where(", 1)
                     for r in out)


# ---------------------------------------------------------------- content

def tab_name(ide):
    tab = ide.select_one(".tab")
    if not tab:
        return ""
    return squash("".join(t for t in tab.find_all(string=True)
                          if not t.find_parent(class_=["fico", "cl"])))


def ui(soup, tag, text, **attrs):
    """An element that belongs to the site and not to the book."""
    el = soup.new_tag(tag, attrs={"data-ui": "", **{k.rstrip("_"): v for k, v in attrs.items()}})
    if tag == "button":
        el["type"] = "button"
    el.string = text
    return el


def index_blocks(root, mark=True):
    """List of [kind, anchor, text]; gives each block an id.

    Every text node ends up in one block, so nothing is missing from the search.
    Kinds: p problem, x text, r trap or rule, c code.
    """
    groups, order = {}, []
    for node in root.find_all(string=True):
        if not node.strip() or node.find_parent(class_=["g", "cl", "fico"]) \
                or node.find_parent(attrs={"data-ui": True}) or node.find_parent("h1"):
            continue
        parents = [p for p in node.parents if p is not None]
        parents = parents[:next((i for i, p in enumerate(parents) if p is root), len(parents))]
        box = next((p for p in parents
                    if p.name in ("svg", "pre", "tr") or "ln" in classes(p)), None)
        box = box or next((p for p in parents if p.name not in INLINE), root)
        if id(box) not in groups:
            groups[id(box)] = (box, [])
            order.append(id(box))
        groups[id(box)][1].append(node)

    out, count = [], 0
    for key in order:
        box, nodes = groups[key]
        in_ide = box.find_parent(class_="ide")
        target = in_ide if "ln" in classes(box) else box
        if not target.get("id"):
            count += 1
            target["id"] = f"b{count}"
        anchor = target["id"]
        if "ln" in classes(box):
            anchor += f".{target.select('.ln').index(box) + 1}"
            out.append(["c", anchor, squash(box.select_one(".x").get_text())])
        elif box.name == "pre":
            out += [["c", anchor, squash(line)] for line in box.get_text().split("\n") if line.strip()]
        elif box.name == "tr":
            cells = [squash(c.get_text()) for c in box.find_all(["td", "th"])]
            out.append(["x", anchor, " | ".join(c for c in cells if c)])
        elif box.name == "svg":
            out.append(["c", anchor, squash(" ".join(nodes))])
        else:
            kind = ("p" if "problem" in classes(box) else
                    "c" if in_ide else
                    "r" if box.find_parent(class_=["trap", "rule"]) else "x")
            sep = " " if any(c in classes(box) for c in ("exh", "hd", "tab")) else ""
            out.append([kind, anchor, squash(sep.join(nodes))])
    return out


def prepare(section, soup, more=0):
    """Add the site's buttons and scroll boxes. The text stays as it is."""
    for ide in section.select(".ide"):
        # Long listings are cut in two for the PDF; one box scrolls as one piece.
        first, *rest = ide.select(".ed") or [None]
        for ed in rest:
            for child in list(ed.contents):
                first.append(child.extract())
            keep = ed.parent
            ed.decompose()
            if "keep" in classes(keep):
                keep.unwrap()
        if ide.select_one(".ed") and re.search(r"\.\w+", tab_name(ide)):
            ide.select_one(".tabs").append(ui(soup, "button", "کپی", class_="copy", dir="rtl"))
    for table in section.select("table"):
        if not {"cols", "pair", "two"} & set(classes(table.parent)):
            table.wrap(soup.new_tag("div", attrs={"class": "tw", "data-w": ""}))
    if more:
        sol = section.select(".solution")[-1]
        box = soup.new_tag("div", attrs={"class": "more", "data-w": ""})
        for el in sol.find_next_siblings()[:more]:
            box.append(el.extract())
        sol.insert_after(box)
    for sol in section.select(".solution"):
        sol.insert_before(ui(soup, "button", "نمایش راه‌حل", class_="solbtn",
                             **{"aria-expanded": "false"}))


def add_toc(section, soup):
    """A list of links to the headings, after the problem of the lesson."""
    heads = [h for h in section.select("h2, h3") if h.get("id")]
    if len(heads) < TOC_FROM:
        return False
    toc = soup.new_tag("nav", attrs={"data-ui": "", "class": "toc", "aria-label": "در این درس"})
    toc.append(ui(soup, "strong", "در این درس"))
    ul = soup.new_tag("ul")
    for h in heads:
        li = soup.new_tag("li", attrs={"class": "sub"} if h.name == "h3" and section.h2 else {})
        li.append(ui(soup, "a", squash(h.get_text()), href="#" + h["id"], dir="rtl"))
        ul.append(li)
    toc.append(ul)
    (section.select_one("p.problem") or section.h1).insert_after(toc)
    return True


def digits(s):
    """Lesson numbers compared as text: Persian digits become ASCII."""
    return s.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")).upper()


class BookLinks:
    """Links the book names of plan.json in the text: "فایل ۱، بخش ۳" -> c-basics/s3."""

    def __init__(self, names, numbers):
        self.names, self.numbers, self.count = names, numbers, 0
        either = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
        self.pattern = re.compile(
            rf"(?<![\w])({either})(?![\w])"
            r"(?:(\s*[،,]?\s*\(?)(?:بخش|کتاب کد)\s+([A-Za-z]?[0-9۰-۹]+(?:\.[0-9۰-۹]+)?)(?![\w])(\))?)?")

    def target(self, m):
        slug = self.names[m[1]]
        if slug not in self.numbers:                # not in this preview
            return None
        lesson = self.numbers[slug].get(digits(m[3])) if m[3] else None
        return f"../{slug}/{lesson or 'index'}.html"

    def add(self, section, soup):
        for node in list(section.find_all(string=self.pattern)):
            if node.find_parent(["a", "pre", "svg", "button", "nav", "h1"]) or node.find_parent(class_="ide"):
                continue
            text, at, parts = str(node), 0, []
            for m in self.pattern.finditer(text):
                href = self.target(m)
                if not href:
                    continue
                # the closing ")" belongs to the link only when its "(" does
                end = m.end(1) if not m[3] else m.end() if "(" in m[2] else m.end(3)
                a = soup.new_tag("a", attrs={"data-w": "", "class": "ref", "href": href})
                a.string = text[m.start():end]
                parts += [text[at:m.start()], a]
                at = end
                self.count += 1
            if parts:
                for part in parts + [text[at:]]:
                    if part:
                        node.insert_before(part)
                node.extract()


def split_columns(body, soup):
    """A sheet whose rows run over four methods gets a place for each cell.

    The screen CSS can then show the methods in fewer, wider columns: --m is the
    method, --p the pair it belongs to and --r the row. A title bar over all
    methods is repeated for the screen; print hides the copies.
    """
    for grid in body.select(".g"):
        cells = grid.find_all(True, recursive=False)
        if not cells or grid.select_one(":scope > .col"):
            continue
        n = next(i for i, c in enumerate(cells) if "hd" not in classes(c))
        row, m = 0, 0
        for cell in cells:
            if "bar" in classes(cell):
                assert m == 0, "a cheat sheet row is not complete"
                row += 1
                last = cell
                for k in range(n):
                    bar = cell
                    if k:
                        bar = ui(soup, "div", cell.get_text(), class_="bar", dir="ltr")
                        last.insert_after(bar)
                        last = bar
                    bar["style"] = f"--m:{k};--p:{k // 2};--r:{row}"
                    if k % 2:
                        bar["class"] = ["bar", "one"]
                continue
            if m == 0:
                row += 1
            cell["style"] = f"{cell.get('style', '')};--m:{m};--p:{m // 2};--r:{row}".lstrip(";")
            m = (m + 1) % n
        assert m == 0, "a cheat sheet row is not complete"
        grid["class"] = classes(grid) + ["rows4"]


def clone_html(el):
    """HTML of an element without ids, for use on another page."""
    return re.sub(r'(<[^<>]*?) id="[^"]*"', r"\1", str(el))


def exercises_of(section):
    """[title, exercise html, solution html or '', shared] for each exercise.

    The text between an exercise and its solution belongs to the exercise.
    In the Python book several exercises share one solution.
    """
    out = []
    for ex in section.select(".ex"):
        extra, node, shared, sol = [], ex.find_next_sibling(), False, None
        while node is not None:
            if "solution" in classes(node):
                sol = node
                break
            if "ex" in classes(node):
                shared, extra = True, []
            elif not shared and "solbtn" not in classes(node):
                extra.append(node)
            node = node.find_next_sibling()
        body = "".join(clone_html(e) for e in [ex] + (extra if sol else []))
        title = " · ".join(squash(s.get_text()) for s in ex.select(".exh > span"))
        answer = clone_html(sol) if sol else ""
        after = sol.find_next_sibling() if sol else None
        if after is not None and "more" in classes(after):
            answer += clone_html(after)
        out.append([title, body, answer, shared and bool(sol)])
    return out


# ---------------------------------------------------------------- templates

SVG_STAR = ('<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M10 2.4l2.35 4.76 5.25.77-3.8 3.7.9 '
            '5.23L10 14.4l-4.7 2.46.9-5.23-3.8-3.7 5.25-.77z"/></svg>')
SVG_MARK = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3 8.5l3.2 3.2L13 5"/></svg>'


# Runs before the page is drawn. Chromium sometimes gives a file:// page an empty
# localStorage: it reads nothing and what it writes is lost, until the next load.
# The key "stm32.ok" shows that the storage is real. Without it: set it and load
# the page again. On a first visit this happens once.
HEAD_JS = """(function(d){d.classList.add("js");var t;try{
if(location.protocol==="file:"){var s=sessionStorage,n=+s.getItem("stm32.try")||0;
if(localStorage.getItem("stm32.ok"))s.removeItem("stm32.try");
else if(n<10){localStorage.setItem("stm32.ok","1");s.setItem("stm32.try",n+1);d.dataset.reload="1";d.style.visibility="hidden";location.reload();return}}
t=localStorage.getItem("stm32.theme")}catch(e){}
d.dataset.theme=t||(matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light")})(document.documentElement)"""


def page(title, body, root="", active="", kind="", head="", first=""):
    def link(href, text, key):
        cur = ' aria-current="page"' if key == active else ""
        return f'<a href="{root}{href}"{cur}>{text}</a>'
    return f"""<!DOCTYPE html>
<html lang="fa" dir="rtl" data-root="{root}" data-page="{kind}">
<head>
<meta charset="utf-8">
{first}<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>{esc(title)}</title>
<link rel="icon" href="{root}assets/favicon.svg" type="image/svg+xml">
<link rel="alternate icon" href="{root}assets/favicon.png" type="image/png">
<script>{HEAD_JS}</script>
<link rel="stylesheet" href="{root}assets/site.css">
{head}</head>
<body>
<a class="skip" href="#main">برو به متن</a>
<header class="top"><div class="bar-in">
<a class="home" href="{root}index.html" dir="ltr">STM32</a>
<nav aria-label="بخش‌ها">{link("learn.html", "یادگیری", "learn")}{link("zero.html", "از صفر", "zero")}{link("review.html", "مرور", "review")}{link("work.html", "سر کار", "work")}</nav>
<button type="button" class="find" id="find">جستجو <kbd>/</kbd></button>
<button type="button" class="theme" id="theme" aria-label="حالت روشن یا تاریک">تاریک</button>
</div></header>
{body}
<script src="{root}data/site.js"></script>
<script src="{root}assets/app.js"></script>
</body>
</html>
"""


def progress(attr):
    return f'<span class="prog" {attr}><span class="track"><span></span></span><span class="num"></span></span>'


# GitHub Pages shows 404.html for a wrong address at any depth, so relative links
# need the site's own folder as their base: on github.io that is the repository.
BASE_JS = """(function(l){if(l.protocol==="file:"||/\\/404\\.html$/.test(l.pathname))return;
var m=/\\.github\\.io$/.test(l.hostname)&&l.pathname.match(/^\\/[^\\/]+\\//);
document.write('<base href="'+(m?m[0]:"/")+'">')})(location)"""


class Site:
    def __init__(self, only=None):
        self.manifest = json.loads((CONTENT / "manifest.json").read_text(encoding="utf-8"))
        self.all_books = sorted(self.manifest["books"], key=lambda b: b["order"])
        known = {b["slug"] for b in self.all_books}
        if only and only - known:
            sys.exit(f"Unknown slug: {', '.join(sorted(only - known))}")
        self.full = not only
        self.books = [b for b in self.all_books if not only or b["slug"] in only]
        self.cheats = [c for c in self.manifest["cheatsheets"] if not only or c["slug"] in only]
        self.by_slug = {b["slug"]: b for b in self.books}
        self.theme = Theme()
        self.svg_colors, self.svg_inline = set(), set()
        self.index, self.css, self.toc = [], [], 0
        self.read_plan()

    def read_plan(self):
        """content/plan.json: stages, parts, kinds, symptoms, tasks, hidden lessons."""
        plan = self.plan = json.loads((CONTENT / "plan.json").read_text(encoding="utf-8"))
        real = {f"{b['slug']}/{s['id']}" for b in self.all_books for s in b["sections"]}
        self.hidden = set(plan["hidden"])
        self.kind, errors, seen = {}, [], collections.Counter()
        for slug, book in plan["books"].items():
            for part in book["parts"]:
                if part["kind"] not in KINDS:
                    errors.append(f"{slug}: unknown kind {part['kind']!r}")
                for lid in part["lessons"]:
                    self.kind[f"{slug}/{lid}"] = part["kind"]
                    seen[f"{slug}/{lid}"] += 1
        errors += [f"{k} is in two parts" for k, n in seen.items() if n > 1]
        errors += [f"{k} is in plan.json but not in manifest.json" for k in sorted(set(seen) - real)]
        errors += [f"{k} is in manifest.json but not in plan.json" for k in sorted(real - set(seen))]
        used = [x for group in ("symptoms", "tasks") for e in plan[group] for x in e["lessons"]]
        used += [st["project"] for st in plan["stages"]]
        errors += [f"{k} is used in plan.json but it is not a published lesson"
                   for k in sorted(set(used) - (real - self.hidden))]
        slugs = {b["slug"] for b in self.all_books}
        in_stages = [s for st in plan["stages"] for s in st["books"]]
        errors += [f"{s}: unknown book in plan.json" for s in
                   sorted((set(in_stages) | set(plan["book_names_in_text"].values())) - slugs)]
        errors += [f"{s}: the book is in no stage or in two stages of plan.json"
                   for s in sorted(slugs) if in_stages.count(s) != (not s.endswith(CODEBOOK))]
        if collections.Counter(self.kind.values()) != plan["expected"]:
            errors.append(f"plan.json: expected {plan['expected']}, found {dict(collections.Counter(self.kind.values()))}")
        if errors:
            sys.exit("content/plan.json:\n  - " + "\n  - ".join(errors))
        self.stages = [st["books"] for st in plan["stages"]]
        self.stage_of = {s: i for i, st in enumerate(self.stages, 1) for s in st}
        self.names = BookLinks(plan["book_names_in_text"], {
            b["slug"]: {digits(s["number"]): s["id"] for s in b["sections"]
                        if f"{b['slug']}/{s['id']}" not in self.hidden} for b in self.books})
        for b in self.books:
            b["plan"] = plan["books"][b["slug"]]
        self.read_course(real)

    def read_course(self, real):
        """content/course.json: the same lessons in another order, for a beginner."""
        self.course = json.loads((CONTENT / "course.json").read_text(encoding="utf-8"))
        groups = self.course["stages"] + self.course["branches"]
        used = collections.Counter(k for g in groups for p in g["parts"] for k in p["lessons"])
        errors = [f"{k} is not a published lesson" for k in sorted(set(used) - (real - self.hidden))]
        errors += [f"{k} is in two places" for k, n in used.items() if n > 1]
        errors += [f"{g['title']}: 'after' is not a stage" for g in self.course["branches"]
                   if not 1 <= g["after"] <= len(self.course["stages"])]
        if errors:
            sys.exit("content/course.json:\n  - " + "\n  - ".join(errors))
        core = {k for k, kind in self.kind.items() if kind == "core"} - self.hidden
        self.not_in_course = sorted(core - set(used))       # a new book: not an error

    def built(self, key):
        """True when this lesson has a page in this build."""
        return key.split("/")[0] in self.by_slug and key not in self.hidden

    # -- reading

    def collect_svg(self, soup):
        for el in soup.select("svg, svg *"):
            for prop in ("fill", "stroke"):
                if el.get(prop):
                    self.svg_colors.add((prop, el[prop]))
            self.svg_inline.update(re.findall(r"fill:\s*(#[0-9a-fA-F]+)", el.get("style", "")))

    def read_book(self, book):
        soup = soup_of((CONTENT / book["file"]).read_text(encoding="utf-8"))
        self.css.append("\n".join(s.get_text() for s in soup.find_all("style")))
        by_id = {s["id"]: s for s in soup.select("section.sec")}
        if list(by_id) != [s["id"] for s in book["sections"]]:
            sys.exit(f"{book['file']}: the lessons differ from manifest.json\n"
                     f"  file:     {list(by_id)}\n  manifest: {[s['id'] for s in book['sections']]}")
        book["lessons"] = []
        for meta in book["sections"]:
            key = f"{book['slug']}/{meta['id']}"
            if key in self.hidden:
                continue
            sec = by_id[meta["id"]]
            self.collect_svg(sec)
            prepare(sec, soup, MORE_ANSWERS.get(key, 0))
            blocks = index_blocks(sec)
            problem = sec.select_one("p.problem")
            if problem:
                # The bold question is the same in every lesson; the list shows the answer.
                nodes = list(problem.contents)
                while nodes and (getattr(nodes[0], "name", None) == "strong" or not str(nodes[0]).strip()):
                    strong = nodes.pop(0)
                    if getattr(strong, "name", None):
                        break
                problem = "".join(str(n) for n in nodes).strip() or problem.decode_contents()
            self.toc += add_toc(sec, soup)
            self.names.add(sec, soup)
            book["lessons"].append({
                "key": key, "kind": self.kind[key],
                "id": meta["id"], "number": meta["number"], "title": meta["title"], "el": sec,
                "problem": problem, "code": bool(sec.select_one(".ide .ed")),
                "ex": exercises_of(sec),
                "notes": [clone_html(n) for n in sec.select(".trap, .rule")],
            })
            self.index.append(["l", book["slug"], meta["id"], blocks])
        book["by_id"] = {x["id"]: x for x in book["lessons"]}
        book["parts"] = [{**p, "n": i, "lessons": [book["by_id"][x] for x in p["lessons"] if x in book["by_id"]]}
                         for i, p in enumerate(book["plan"]["parts"], 1)]
        book["core"] = [x for p in book["parts"] if p["kind"] == "core" for x in p["lessons"]]

    def read_cheat(self, cheat):
        soup = soup_of((CONTENT / cheat["file"]).read_text(encoding="utf-8"))
        cheat["css"] = "\n".join(s.get_text() for s in soup.find_all("style"))
        self.collect_svg(soup)
        body = soup.body
        blocks = []
        for h1 in body.select("h1"):          # the h1 holds text that is not a site title
            blocks.append(["x", "", squash(h1.get_text())])
        blocks += index_blocks(body)
        split_columns(body, soup)
        cheat["html"] = body.decode_contents()
        self.index.append(["c", cheat["slug"], "", blocks])

    # -- helpers for pages

    def path(self):
        """The core lessons of all stages, in order, as (book, lesson)."""
        return [(self.by_slug[s], les) for stage in self.stages for s in stage
                if s in self.by_slug for les in self.by_slug[s]["core"]]

    def codebooks(self):
        return [b for b in self.books if b["slug"].endswith(CODEBOOK)]

    def work_order(self):
        """Path order, with each codebook right after its topic."""
        order = [s for stage in self.stages for s in stage if s in self.by_slug]
        for b in self.codebooks():
            topic = b["slug"][:-len(CODEBOOK)]
            order.insert(order.index(topic) + 1 if topic in order else len(order), b["slug"])
        return [self.by_slug[s] for s in order]

    # -- writing

    def write(self, out):
        self.out = out
        for b in self.books:
            self.read_book(b)
        for c in self.cheats:
            self.read_cheat(c)
        (out / "assets").mkdir(parents=True)
        (out / "data").mkdir()
        shutil.copytree(CONTENT / "fonts", out / "assets/fonts")
        shutil.copy(SRC / "app.js", out / "assets/app.js")
        for icon in ("favicon.svg", "favicon.png"):
            shutil.copy(SRC / icon, out / "assets" / icon)
        (out / ".nojekyll").touch()
        self.write_home()
        self.write_learn()
        self.write_zero()
        for b in self.books:
            self.write_book(b)
        self.write_review()
        self.write_work()
        for c in self.cheats:
            self.write_cheat(c)
        self.write_404()
        self.write_data()
        content = book_css(self.css, self.theme)
        own = self.theme.text((SRC / "site.css").read_text(encoding="utf-8"))
        self.save("assets/site.css", "/* Generated by build.py. Edit src/site.css instead. */\n"
                  + self.theme.variables() + content + "\n" + own
                  + "\n@media screen{\n" + svg_dark_css(self.svg_colors, self.svg_inline) + "\n}\n")

    def save(self, name, text):
        path = self.out / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")

    def write_home(self):
        rows = "".join(
            f'<li><a href="learn.html#stage{i}"><strong>{esc(st["title"])}</strong>'
            f'<span>{said(st["goal"])}</span></a>{progress(f"""data-stage="{i}" """)}</li>'
            for i, st in enumerate(self.plan["stages"], 1))
        self.save("index.html", page("یادگیری STM32", f"""<main class="wide narrow" id="main">
<h1 class="pt">یادگیری STM32</h1>
<p class="lead">از زبان C تا محصول واقعی: درس، تمرین با راه‌حل، و کد آماده برای کار.</p>
<section class="go"><p id="next-label"></p><a class="btn main" id="continue" href="learn.html">شروع</a></section>
<section class="today" aria-labelledby="h-today"><h2 id="h-today">مرور امروز</h2><p id="today">تمرین‌های درس‌هایی که یاد گرفتی اینجا میان.</p></section>
<section aria-labelledby="h-path"><h2 id="h-path">مسیر</h2><ol class="path">{rows}</ol></section>
<section class="move" aria-labelledby="h-move"><h2 id="h-move">بردن پیشرفت به یه دستگاه دیگه</h2>
<p class="hint">پیشرفت فقط توی همین مرورگره. فایلش رو بگیر و توی دستگاه دیگه باز کن.</p>
<p class="btns"><button type="button" class="btn" id="export">گرفتن فایل پیشرفت</button><button type="button" class="btn" id="import">باز کردن فایل پیشرفت</button><input type="file" id="import-file" accept=".json,application/json" aria-label="فایل پیشرفت" hidden></p>
<p id="move-msg" class="hint" role="status"></p></section>
</main>""", active="home", kind="home"))

    def title_of(self, slug):
        return next((b["title"].split(":")[0] for b in self.all_books if b["slug"] == slug), slug)

    def write_learn(self):
        def row(slug):
            info = self.plan["books"][slug]
            title = next(b["title"] for b in self.all_books if b["slug"] == slug)
            built = slug in self.by_slug
            name = (f'<a href="{slug}/index.html">{esc(title)}</a>' if built else
                    f'<span>{esc(title)}</span> <span class="meta">هنوز ساخته نشده</span>')
            bar = progress(f'data-book="{slug}"') if built and self.by_slug[slug]["core"] else ""
            hard = f'<p class="meta">سخت‌افزار: {esc(info["hardware"])}</p>' if info["hardware"] else ""
            return f'<li><div><h3>{name}</h3>{bar}</div><p>{said(info["outcome"])}</p>{hard}</li>'

        parts = []
        for i, st in enumerate(self.plan["stages"], 1):
            slug, lid = st["project"].split("/")
            meta = next(s for b in self.all_books if b["slug"] == slug for s in b["sections"] if s["id"] == lid)
            name = f'{bdi(self.title_of(slug))}: {bdi(meta["title"])}'
            if self.built(st["project"]):
                name = f'<a href="{st["project"]}.html">{name}</a>'
            parts.append(f'<section class="stage" id="stage{i}"><p class="meta">مرحله‌ی {fa(i)}</p>'
                         f'<div class="head"><h2>{esc(st["title"])}</h2>{progress(f"""data-stage="{i}" """)}</div>'
                         f'<p class="lead">{said(st["goal"])}</p>'
                         f'<ul class="books">{"".join(row(s) for s in st["books"])}</ul>'
                         f'<p class="project"><span class="meta">پروژه‌ی پایانی</span> {name}</p></section>')
        books = [b["slug"] for b in self.codebooks()]
        if books:
            parts.append('<section class="stage" id="codebooks"><div class="head"><h2>کتاب‌های کد</h2></div>'
                         '<p class="lead">بیرون از مسیر. وقتی لازم شد برو سراغشون.</p>'
                         f'<ul class="books">{"".join(row(s) for s in books)}</ul></section>')
        self.save("learn.html", page("یادگیری", f"""<main class="wide narrow" id="main">
<h1 class="pt">یادگیری</h1>
<p class="lead">هیچ درسی قفل نیست؛ از هر جا خواستی شروع کن.</p>
{"".join(parts)}
</main>""", active="learn", kind="learn"))

    def course_groups(self):
        """[group, its parts with the lessons of this build]; stages first, then branches."""
        out = []
        for g in self.course["stages"] + self.course["branches"]:
            parts = [(p["title"], [k for k in p["lessons"] if self.built(k)]) for p in g["parts"]]
            out.append((g, [p for p in parts if p[1]]))
        return out

    def write_zero(self):
        def lessons(parts):
            n, out = 0, ""
            for title, keys in parts:
                li = ""
                for key in keys:
                    n += 1
                    slug, lid = key.split("/")
                    x = self.by_slug[slug]["by_id"][lid]
                    li += (f'<li data-lesson="{key}"><a href="{key}.html?from=zero"><span class="n">{fa(n)}</span>'
                           f'<span class="t">{esc(x["title"])}</span><span class="has">{bdi(self.title_of(slug))}</span>{SVG_MARK}</a></li>')
                out += f'<section class="part">{f"<h3>{esc(title)}</h3>" if title else ""}<ol class="lessons">{li}</ol></section>'
            return (f'<details class="group"><summary>درس‌ها <span class="meta">{fa(n)} درس</span></summary>{out}</details>'
                    if n else '<p class="meta">هنوز ساخته نشده</p>')

        stages, branches, n = "", "", len(self.course["stages"])
        for i, (g, parts) in enumerate(self.course_groups(), 1):
            bar = progress(f'data-course="{i}"')
            if i <= n:
                stages += (f'<section class="stage" id="s{i}"><p class="meta">مرحله‌ی {fa(i)}</p>'
                           f'<div class="head"><h2>{esc(g["title"])}</h2>{bar}</div><p class="lead">{said(g["goal"])}</p>'
                           f'<p class="project"><span class="meta">دستگاهت آخر این مرحله</span> {said(g["device"])}</p>'
                           f'<p class="meta">سخت‌افزار: {esc(g["hardware"])}</p>{lessons(parts)}</section>')
            else:
                branches += (f'<section class="branch" id="s{i}"><div class="head"><h3>{esc(g["title"])}</h3>{bar}</div>'
                             f'<p>{said(g["goal"])}</p><p class="meta">بعد از مرحله‌ی {fa(g["after"])}</p>{lessons(parts)}</section>')
        self.save("zero.html", page("از صفر", f"""<main class="wide narrow" id="main">
<h1 class="pt">{esc(self.course["title"])}</h1>
<p class="lead">{said(self.course["lead"])}</p>
<section class="go"><p id="next-label"></p><p class="start">{progress('data-course="all"')}<a class="btn main" id="continue" href="learn.html">شروع</a></p>
<p class="hint">قبل از شروع، STM32CubeIDE رو نصب کن. علامت‌های «یاد گرفتم» با بخش یادگیری یکی هستن.</p></section>
{stages}
<section class="stage" id="branches"><div class="head"><h2>شاخه‌ها</h2></div><p class="lead">هر کدوم رو خواستی، طبق هدف خودت. لازم نیست همه رو بخونی.</p>{branches}</section>
</main>""", active="zero", kind="zero"))

    def lesson_groups(self, b, level, current=None):
        """The lessons under their part titles: core, then extra (closed), then reference."""
        def items(p):
            return "".join(
                f'<li data-lesson="{x["key"]}"><a href="{x["id"]}.html"'
                f'{" aria-current=page" if x["id"] == current else ""}>'
                f'<span class="n">{esc(x["number"])}</span><span class="t">{esc(x["title"])}</span>'
                f'{"<span class=has>تمرین</span>" if x["ex"] else ""}{SVG_MARK}</a></li>' for x in p["lessons"])

        side = current is not None
        def part(p, group=""):
            anchor = "" if side else f' id="part{p["n"]}"'
            h = level + bool(group and kinds["core"])
            head = "" if group and p["title"].endswith(group) else f"<h{h}>{esc(p['title'])}</h{h}>"
            return f'<section class="part"{anchor}>{head}<ol class="lessons">{items(p)}</ol></section>'

        kinds = {k: [p for p in b["parts"] if p["kind"] == k and p["lessons"]] for k in KINDS}
        out = "".join(part(p) for p in kinds["core"])
        extra = "".join(part(p, EXTRA) for p in kinds["extra"])
        if extra and kinds["core"]:
            here = side and b["by_id"][current]["kind"] == "extra"
            extra = (f'<details class="group"{"" if side else " id=extra"}{" open" if here else ""}><summary>{EXTRA} '
                     f'<span class="meta">{fa(sum(len(p["lessons"]) for p in kinds["extra"]))} درس</span></summary>'
                     f'{extra}</details>')
        ref = "".join(part(p, REFERENCE) for p in kinds["reference"])
        if ref:
            ref = f'<section class="group"><h{level} class="gt">{REFERENCE}</h{level}>{ref}</section>'
        return out + extra + ref

    def write_book(self, b):
        slug, lessons, info = b["slug"], b["lessons"], b["plan"]
        path = self.path()
        where = {y["key"]: i for i, (_, y) in enumerate(path)}
        stage = self.stage_of.get(slug)
        up = (f'<a href="../learn.html#stage{stage}">مرحله‌ی {fa(stage)}: {esc(self.plan["stages"][stage - 1]["title"])}</a>'
              if stage else '<a href="../learn.html#codebooks">کتاب‌های کد</a>')

        b["has_notes"] = has_notes = any(x["notes"] for x in lessons)
        links = '<a href="notes.html">تله‌ها و قانون‌ها</a>' if has_notes else ""
        links += "".join(f'<a href="../cheat/{c["slug"]}.html">{esc(c["title"])}</a>'
                         for c in self.cheats if c["slug"] == slug)
        hard = f'<p class="meta">سخت‌افزار: {esc(info["hardware"])}</p>' if info["hardware"] else ""
        start = (f'<p class="start">{progress(f"""data-book="{slug}" """)}<a class="btn main" id="continue" data-book="{slug}" '
                 f'href="{b["core"][0]["id"]}.html">شروع</a></p>' if b["core"] else "")
        self.save(f"{slug}/index.html", page(b["title"], f"""<main class="wide narrow" id="main">
<nav class="crumb" aria-label="مسیر صفحه">{up}</nav>
<h1 class="pt">{esc(b["title"])}</h1>
<p class="lead">{said(info["outcome"])}</p>
{hard}{start}
<p class="links">{links}</p>
{self.lesson_groups(b, 2)}
</main>""", "../", "learn", "book"))

        def step(j, rel, label):
            if not 0 <= j < len(path):
                return f'<a class="{rel}" href="../learn.html"><small>{label}</small>همه‌ی مرحله‌ها</a>'
            bk, le = path[j]
            name = bdi(le["title"]) if bk is b else f'{bdi(self.title_of(bk["slug"]))}: {bdi(le["title"])}'
            return (f'<a class="{rel}" rel="{rel}" href="../{le["key"]}.html">'
                    f'<small>{label}</small>{name}</a>')

        part_of = {x["id"]: p for p in b["parts"] for x in p["lessons"]}
        for x in lessons:
            part, i = part_of[x["id"]], where.get(x["key"])
            if i is not None:
                pos = f'درس {fa(b["core"].index(x) + 1)} از {fa(len(b["core"]))}'
                after = f'../{path[i + 1][1]["key"]}.html' if i + 1 < len(path) else "../index.html"
                done = (f'<button type="button" class="btn main" id="learned" data-lesson="{x["key"]}" data-next="{after}">'
                        f'{"یاد گرفتم، بعدی" if i + 1 < len(path) else "یاد گرفتم، پایان مسیر"}</button>'
                        '<button type="button" class="plain" id="unlearn" hidden>علامت «یاد گرفتم» رو بردار</button>')
                steps = (f'<nav class="steps" aria-label="درس قبلی و بعدی">{step(i - 1, "prev", "درس قبلی")}'
                         f'{step(i + 1, "next", "درس بعدی")}</nav>')
            else:
                pos = REFERENCE if x["kind"] == "reference" else EXTRA
                done = (f'<button type="button" class="btn main" id="learned" data-lesson="{x["key"]}">یاد گرفتم</button>'
                        '<button type="button" class="plain" id="unlearn" hidden>علامت «یاد گرفتم» رو بردار</button>')
                steps = f'<nav class="steps"><a class="prev" href="index.html"><small>برگرد به کتاب</small>{bdi(b["title"])}</a></nav>'
            crumb = "" if part["title"] == pos else f'<a href="index.html#part{part["n"]}">{bdi(part["title"])}</a>'
            self.save(f"{slug}/{x['id']}.html", page(f'{x["title"]} | {b["title"]}', f"""<div class="cols2">
<main id="main">
<nav class="crumb" aria-label="مسیر صفحه">{up}<a href="index.html">{bdi(self.title_of(slug))}</a>{crumb}</nav>
<p class="pos"><span>{pos}</span><a class="tolist" href="#lessons">درس‌های این کتاب</a><button type="button" class="star" id="star" data-lesson="{x["key"]}" aria-pressed="false">{SVG_STAR}<span>ستاره</span></button></p>
<article class="doc">{x["el"]}</article>
<div class="done">{done}</div>
{steps}
</main>
<aside id="lessons" aria-label="درس‌های این کتاب"><h2><a href="index.html">{esc(b["title"])}</a></h2>{progress(f'data-book="{slug}"') if b["core"] else ""}{self.lesson_groups(b, 3, x["id"])}</aside>
</div>""", "../", "learn", "lesson"))

        if has_notes:
            body = "".join(
                f'<section><h2><a href="{x["id"]}.html"><bdi dir="rtl" class="n">{esc(x["number"])}</bdi> '
                f'{bdi(x["title"])}</a></h2><div class="doc">{"".join(x["notes"])}</div></section>'
                for x in lessons if x["notes"])
            self.save(f"{slug}/notes.html", page(f'تله‌ها و قانون‌ها | {b["title"]}', f"""<main class="wide narrow notes" id="main">
<nav class="crumb" aria-label="مسیر صفحه">{up}<a href="index.html">{bdi(b["title"])}</a></nav>
<h1 class="pt">تله‌ها و قانون‌ها</h1>
{body}
</main>""", "../", "review", "notes"))

    def write_review(self):
        with_ex = [b for b in self.work_order() if any(x["ex"] for x in b["lessons"])]
        options = "".join(f'<option value="{b["slug"]}">{esc(b["title"])}</option>' for b in with_ex)
        notes = "".join(f'<li><a href="{b["slug"]}/notes.html">{esc(b["title"])}</a></li>'
                        for b in self.work_order() if b["has_notes"])
        self.save("review.html", page("مرور", f"""<main class="wide narrow" id="main">
<h1 class="pt">مرور</h1>
<section id="today-box" aria-labelledby="h-today"><h2 id="h-today">مرور امروز</h2>
<p id="rv-today" class="lead"></p>
<p><button type="button" class="btn main" id="rv-start" hidden>شروع مرور</button></p>
<div id="rv-card" aria-live="polite" tabindex="-1"></div></section>
<section aria-labelledby="h-ex"><h2 id="h-ex">تمرین تصادفی</h2>
<p class="filters"><label>کتاب <select id="rv-book" autocomplete="off"><option value="">همه</option>{options}</select></label>
<button type="button" class="btn" id="rv-next">یه تمرین بده</button><span id="rv-count" class="meta"></span></p>
<div id="rv-any" aria-live="polite" tabindex="-1"></div></section>
<section aria-labelledby="h-notes"><h2 id="h-notes">تله‌ها و قانون‌های هر کتاب</h2><ul class="chips">{notes}</ul></section>
<section aria-labelledby="h-cheat"><h2 id="h-cheat">برگه‌های تقلب</h2><ul class="chips">{self.cheat_links()}</ul></section>
</main>""", active="review", kind="review"))

    def cheat_links(self):
        return "".join(f'<li><a href="cheat/{c["slug"]}.html" dir="ltr">{esc(c["title"].replace(" CheatSheet", ""))}</a></li>'
                       for c in self.cheats)

    def lesson_ref(self, key):
        slug, lid = key.split("/")
        x = self.by_slug[slug]["by_id"][lid]
        return f'<a href="{key}.html">{bdi(self.title_of(slug))}: {bdi(x["title"])}</a>'

    def quick(self, group):
        """Symptoms or tasks of plan.json that have a lesson in this build."""
        out = []
        for e in self.plan[group]:
            keys = [k for k in e["lessons"] if self.built(k)]
            if keys:
                out.append([e["text"], e.get("also", []), keys])
        return out

    def write_work(self):
        order = self.work_order()
        codebooks = "".join(
            f'<li><a href="{b["slug"]}/index.html{"#extra" if b["core"] else ""}">'
            f'{bdi(b["title"] if not b["core"] else self.title_of(b["slug"]))}</a></li>'
            for b in sorted(order, key=lambda b: bool(b["core"]))
            if any(x["kind"] == "extra" for x in b["lessons"]))

        def answers(group):
            return "".join(f'<li><strong>{said(text)}</strong>{"".join(self.lesson_ref(k) for k in keys)}</li>'
                           for text, _, keys in self.quick(group))

        refs = []
        for name, pattern in REFERENCES:
            li = "".join(f'<li>{self.lesson_ref(x["key"])}</li>'
                         for b in order for x in b["lessons"] if re.search(pattern, x["title"]))
            if li:
                refs.append(f'<details><summary>{name}</summary><ul class="links-list">{li}</ul></details>')

        topics, lists = collections.OrderedDict(), collections.OrderedDict()
        for b in order:
            cb = b["slug"].endswith(CODEBOOK)
            topic = b["slug"][:-len(CODEBOOK)] if cb else b["slug"]
            topics.setdefault(topic, self.title_of(topic if topic in self.by_slug else b["slug"]))
            lists.setdefault(topic, []).extend(
                f'<li><a href="{x["key"]}.html"><span class="q">{x["problem"]}</span>'
                f'<span class="meta">{bdi(x["number"] + ".")} {bdi(x["title"])}</span></a></li>'
                for x in b["lessons"] if x["problem"])
        options = "".join(f'<option value="{t}">{esc(n)}</option>' for t, n in topics.items())
        problems = "".join(
            f'<details><summary>{bdi(topics[t])} <span class="meta">{fa(len(li))} مسئله</span></summary>'
            f'<ul class="probs">{"".join(li)}</ul></details>' for t, li in lists.items() if li)
        self.save("work.html", page("سر کار", f"""<main class="wide" id="main">
<h1 class="pt">سر کار</h1>
<input type="search" id="wk-q" class="bigq" placeholder="چی شده؟ یا اسم تابع، یا تکه‌ای از کد" aria-label="جستجو" autocomplete="off" spellcheck="false" dir="auto">
<div id="wk-found" hidden>
<p class="filters"><label>موضوع <select id="wk-topic" autocomplete="off"><option value="">همه</option>{options}</select></label>
<label><input type="checkbox" id="wk-cb" autocomplete="off"> فقط کتاب‌های کد</label>
<label><input type="checkbox" id="wk-code" autocomplete="off"> فقط درس‌های کددار</label></p>
<div id="wk-results" class="results"></div>
</div>
<div id="wk-lists">
<div class="desk">
<section aria-labelledby="h-code"><h2 id="h-code">کتاب‌های کد</h2><ul class="chips">{codebooks}</ul></section>
<section aria-labelledby="h-cheat"><h2 id="h-cheat">برگه‌های تقلب</h2><ul class="chips">{self.cheat_links()}</ul></section>
<section aria-labelledby="h-star"><h2 id="h-star">ستاره‌دارها</h2><ul class="links-list" id="wk-stars"></ul></section>
<section aria-labelledby="h-recent"><h2 id="h-recent">آخرین درس‌هایی که باز کردی</h2><ul class="links-list" id="wk-recent"></ul></section>
</div>
<div class="desk answers">
<section aria-labelledby="h-sym"><h2 id="h-sym">چی شده؟</h2><ul>{answers("symptoms")}</ul></section>
<section aria-labelledby="h-task"><h2 id="h-task">چی می‌خوای بسازی؟</h2><ul>{answers("tasks")}</ul></section>
</div>
<section class="folds" aria-labelledby="h-all"><h2 id="h-all">همه‌ی مسئله‌ها، موضوع به موضوع</h2>{problems}</section>
<section class="folds" aria-labelledby="h-refs"><h2 id="h-refs">مرجع‌ها</h2>{"".join(refs)}</section>
</div>
</main>""", active="work", kind="work"))

    def write_cheat(self, c):
        original = re.sub(r"@font-face\s*\{[^}]*\}", "", c["css"])
        screen = cheat_css(c["css"], self.theme)
        head = (f'<style media="screen">{screen}</style>\n'
                f'<style media="print">{original}</style>\n')
        self.save(f"cheat/{c['slug']}.html", page(c["title"], f"""<p class="crumbs wide screen"><a href="../review.html">مرور</a><button type="button" class="btn" id="print">چاپ</button></p>
<main class="cheat" id="main">{c["html"]}</main>""", "../", "review", "cheat", head))

    def write_404(self):
        self.save("404.html", page("صفحه پیدا نشد", """<main class="wide narrow" id="main">
<h1 class="pt">این صفحه پیدا نشد</h1>
<p class="lead">شاید آدرس اشتباهه یا این درس جابه‌جا شده.</p>
<p class="btns"><a class="btn main" href="index.html">برو به خانه</a><button type="button" class="btn" data-search>جستجو</button></p>
</main>""", kind="404", first=f"<script>{BASE_JS}</script>\n"))

    def write_data(self):
        def js(name, value):
            text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
            return f"{name}={text};\n".replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
        place = {b["slug"]: i for i, b in enumerate(self.work_order())}     # equal results: path order
        self.index.sort(key=lambda d: (d[0] != "l", place.get(d[1], 0)))
        books = {b["slug"]: {
            "t": b["title"], "cb": int(b["slug"].endswith(CODEBOOK)),
            "l": [[x["id"], x["number"], x["title"], int(x["code"]), [e[0] for e in x["ex"]],
                   KINDS.index(x["kind"])] for x in b["lessons"]],
            "core": [x["id"] for x in b["core"]]} for b in self.books}
        site = {"books": books, "cheats": {c["slug"]: c["title"] for c in self.cheats},
                "stages": [[s for s in st if s in self.by_slug] for st in self.stages],
                "course": {"main": len(self.course["stages"]),
                           "groups": [[g["title"], parts] for g, parts in self.course_groups()]}}
        self.save("data/site.js", js("window.SITE", site))
        self.save("data/search.js", js("window.SITE_INDEX", self.index)
                  + js("window.SITE_QUICK", self.quick("symptoms") + self.quick("tasks"))
                  + js("window.SITE_SAME", self.plan["synonyms"]))
        for b in self.books:
            ex = {f'{x["id"]}#{i}': [e[1].replace(' href="../', ' href="'), e[2].replace(' href="../', ' href="'), e[3]] for x in b["lessons"] for i, e in enumerate(x["ex"], 1)}
            if ex:
                self.save(f'data/ex-{b["slug"]}.js',
                          "window.SITE_EX=window.SITE_EX||{};\n" + js(f'SITE_EX["{b["slug"]}"]', ex))


# ---------------------------------------------------------------- checks

VOID = {"area", "br", "col", "hr", "img", "input", "link", "meta", "source", "wbr"}


class Reader(HTMLParser):
    """A second parser, independent of BeautifulSoup, used only for the checks.

    Reads the element that `start` accepts and skips what the site added
    (data-ui elements, data-w boxes, generated ids).
    """

    def __init__(self, start):
        super().__init__(convert_charrefs=True)
        self.start, self.stack, self.parts = start, [], []
        self.cur = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = (a.get("class") or "").split()
        if self.cur is None:
            key = self.start(tag, a, cls)
            if key is None:
                return
            self.cur = {"key": key, "text": [], "tags": collections.Counter(), "lines": [],
                        "consoles": [], "n": collections.Counter()}
            self.parts.append(self.cur)
            self.stack = []
        skip = "data-ui" in a or bool(self.stack and self.stack[-1][1])
        if not skip and "data-w" not in a:
            # .keep and .ed only cut listings for the PDF; build.py joins them again
            if not (tag == "div" and cls and cls[0] in ("keep", "ed")):
                if re.fullmatch(r"b\d+", a.get("id") or ""):
                    del a["id"]
                self.cur["tags"][tag, tuple(sorted((k, v or "") for k, v in a.items()))] += 1
            for name in ("ex", "solution", "ide", "trap", "rule"):
                self.cur["n"][name] += name in cls
            self.cur["n"]["problem"] += tag == "p" and "problem" in cls
            if "x" in cls and tag == "span":
                self.cur["lines"].append("")
        if tag not in VOID:
            self.stack.append((tag, skip, "x" in cls and tag == "span"))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if self.cur is None or tag in VOID:
            return
        if not self.stack or self.stack[-1][0] != tag:
            raise ValueError(f"unbalanced </{tag}> at line {self.getpos()}")
        self.stack.pop()
        if not self.stack:
            self.cur = None

    def handle_data(self, data):
        if self.cur is None or self.stack[-1][1]:
            return
        self.cur["text"].append(data)
        if any(s[2] for s in self.stack):
            self.cur["lines"][-1] += data


def read_parts(path, start):
    r = Reader(start)
    r.feed(path.read_text(encoding="utf-8"))
    r.close()
    return {p["key"]: p for p in r.parts}


class Links(HTMLParser):
    def __init__(self, path):
        super().__init__()
        self.ids, self.links, self.dup, self.noindex = set(), [], [], False
        self.feed(path.read_text(encoding="utf-8"))

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "id" in a:
            if a["id"] in self.ids:
                self.dup.append(a["id"])
            self.ids.add(a["id"])
        self.links += [a[k] for k in ("href", "src") if k in a]
        self.noindex |= a.get("name") == "robots" and a.get("content") == "noindex"


def check(site, out):
    errors, total = [], collections.Counter()

    def same(what, got, want):
        if got != want:
            errors.append(f"{what}: got {got!r}, expected {want!r}"[:600])

    def lesson(tag, a, cls):
        return a.get("id") if tag == "section" and "sec" in cls else None

    # 1. every lesson is identical to its source, and the counts match the manifest
    for b in site.books:
        source = read_parts(CONTENT / b["file"], lesson)
        found = collections.Counter()
        built_notes, hidden = collections.Counter(), collections.Counter()
        for meta in b["sections"]:
            name = f"{b['slug']}/{meta['id']}"
            if name in site.hidden:
                found += source[meta["id"]]["n"]
                hidden += source[meta["id"]]["n"]
                total["hidden"] += 1
                if (out / f"{name}.html").exists():
                    errors.append(f"{name}: a hidden lesson is published")
                continue
            got = read_parts(out / b["slug"] / f"{meta['id']}.html", lesson).get(meta["id"])
            want = source.get(meta["id"])
            if not got or not want:
                errors.append(f"{name}: lesson is missing")
                continue
            if not "".join(want["text"]).strip():
                errors.append(f"{name}: the source lesson has no text")
            for key in ("text", "lines"):
                g, w = got[key], want[key]
                if key == "text":
                    g, w = "".join(g), "".join(w)
                if g != w:
                    at = next((i for i, (x, y) in enumerate(zip(g, w)) if x != y), min(len(g), len(w)))
                    errors.append(f"{name}: {key} differs at {at}: {g[at:at + 60]!r} / {w[at:at + 60]!r}")
            if got["tags"] != want["tags"]:
                errors.append(f"{name}: tags differ: +{got['tags'] - want['tags']} -{want['tags'] - got['tags']}"[:600])
            found += got["n"]
            total["lessons"] += 1
            total[site.kind[name]] += 1
            total["without problem"] += not got["n"]["problem"]
        same(f"{b['slug']} exercises", found["ex"], b["exercises"])
        same(f"{b['slug']} solutions", found["solution"], b["solutions"])
        same(f"{b['slug']} code panels", found["ide"], b["code_panels"])
        found -= hidden                             # what is really on the site
        total.update(exercises=found["ex"], solutions=found["solution"], panels=found["ide"])
        if b["has_notes"]:
            r = read_parts(out / b["slug"] / "notes.html", lambda t, a, c: "all" if t == "main" else None)["all"]
            built_notes = r["n"]
        same(f"{b['slug']} traps on notes page", built_notes["trap"], found["trap"])
        same(f"{b['slug']} rules on notes page", built_notes["rule"], found["rule"])
        same(f"{b['slug']} exercises in review", sum(len(x["ex"]) for x in b["lessons"]), found["ex"])

    # 2. cheat sheets
    for c in site.cheats:
        s = read_parts(CONTENT / c["file"], lambda t, a, k: "all" if t == "body" else None)["all"]
        g = read_parts(out / "cheat" / f"{c['slug']}.html",
                       lambda t, a, k: "all" if t == "main" else None)["all"]
        same(f"cheat {c['slug']} text", "".join(g["text"]).strip(), "".join(s["text"]).strip())
        same(f"cheat {c['slug']} tags", sum(g["tags"].values()), sum(s["tags"].values()))
        total["cheat sheets"] += 1

    # 3. totals of the whole site
    if site.full:
        same("manifest totals.sections", total["lessons"] + total["hidden"], site.manifest["totals"]["sections"])
        for kind in KINDS:
            gone = sum(site.kind[k] == kind for k in site.hidden)
            same(f"plan expected.{kind}", total[kind] + gone, site.plan["expected"][kind])
        for key, name in (("exercises", "exercises"), ("solutions", "solutions"),
                          ("code_panels", "panels"), ("cheatsheets", "cheat sheets")):
            same(f"manifest totals.{key}", total[name], site.manifest["totals"][key])
        same("manifest totals.books", len(site.books), site.manifest["totals"]["books"])

    # 4. links, ids, noindex; the exercises of the review page are linked from the root
    exercise_links = {m[1] for p in (out / "data").glob("ex-*.js")
                      for m in re.finditer(r'href=\\"([^"\\]+)', p.read_text(encoding="utf-8"))}
    for link in sorted(exercise_links):
        if not (out / link).is_file():
            errors.append(f"review exercise: broken link {link}")
    total["links in the text"], total["lists of headings"] = site.names.count, site.toc
    pages = {p.resolve(): Links(p) for p in out.rglob("*.html")}
    for path, info in pages.items():
        name = path.relative_to(out.resolve())
        if not info.noindex:
            errors.append(f"{name}: no noindex")
        if info.dup:
            errors.append(f"{name}: duplicate ids {info.dup[:5]}")
        for link in info.links:
            total["links"] += 1
            if link.startswith("data:"):
                continue
            if re.match(r"[a-z]+:|/", link):
                errors.append(f"{name}: link is not relative: {link[:80]}")
                continue
            file, _, anchor = link.partition("#")
            file = file.removesuffix("?from=zero")
            target = (path.parent / unquote(file)).resolve() if file else path
            if not target.is_file():
                errors.append(f"{name}: broken link {link}")
            elif anchor and anchor not in pages[target].ids:
                errors.append(f"{name}: broken anchor {link}")

    # 5. every search result can open its place
    for kind, slug, lid, blocks in site.index:
        target = out / (f"{slug}/{lid}.html" if kind == "l" else f"cheat/{slug}.html")
        ids = pages[target.resolve()].ids
        total["search lines"] += len(blocks)
        missing = {a.split(".")[0] for _, a, _ in blocks if a} - ids
        if missing:
            errors.append(f"search: {target.name}: missing anchors {sorted(missing)[:5]}")
    total["pages"] = len(pages)

    # 6. the second path shows every lesson of course.json once, in its order
    shown = re.findall(r'href="([\w/-]+)\.html\?from=zero"', (out / "zero.html").read_text(encoding="utf-8"))
    same("lessons of zero.html", shown, [k for _, parts in site.course_groups() for _, ks in parts for k in ks])
    total["lessons from zero"] = len(shown)
    return errors, total


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description="Build ./docs from ./content")
    ap.add_argument("--only", help="comma separated slugs, for a preview")
    args = ap.parse_args()
    site = Site(set(args.only.split(",")) if args.only else None)

    with tempfile.TemporaryDirectory(dir=ROOT, prefix=".build-") as tmp:
        out = Path(tmp) / "docs"
        out.mkdir()
        site.write(out)
        errors, total = check(site, out)
        if errors:
            print(f"FAILED: {len(errors)} differences. ./docs was not changed.", file=sys.stderr)
            for e in errors[:40]:
                print("  - " + e, file=sys.stderr)
            sys.exit(1)
        if DOCS.exists():
            shutil.rmtree(DOCS)
        shutil.move(str(out), DOCS)
    print("OK: " + ", ".join(f"{v} {k}" for k, v in total.items()))
    if site.not_in_course:
        print(f"Note: {len(site.not_in_course)} core lessons are not in content/course.json: "
              + ", ".join(site.not_in_course[:8]) + (" ..." if len(site.not_in_course) > 8 else ""))


if __name__ == "__main__":
    main()
