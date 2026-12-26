#!/usr/bin/env python3
"""Build the learning website: reads ./content, writes ./docs.

    python3 build.py                            all books and cheat sheets
    python3 build.py --only uart,uart-codebook  a preview with only these slugs

The text of the books is never changed. The site is built in a temporary folder,
checked against content/manifest.json and the source files, and only replaces
./docs when every check passes. See README.md.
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

# The learning path. A book that is in no stage goes to an extra last stage,
# unless its manifest entry has "stage": N. Codebooks stay outside the path.
STAGES = [
    ["c-basics", "pointers-struct", "embedded-patterns", "state-and-editing"],
    ["git", "exti", "uart", "debugging"],
    ["adc", "timer", "pwm", "stepper"],
    ["i2c", "spi", "libraries", "can"],
    ["advanced-design", "freertos", "watchdog-reset", "low-power"],
    ["python"],
]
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

INLINE = {"span", "b", "i", "strong", "code", "em", "small", "a", "br"}
FA = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


def fa(n):
    return str(n).translate(FA)


def esc(s):
    return html.escape(s, quote=True)


def bdi(s):
    """A name inside a Persian line: Latin names must not change the order."""
    return f'<bdi dir="rtl">{esc(s)}</bdi>'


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


def page(title, body, root="", active="", kind="", head="", scripts=()):
    def link(href, text, key):
        cur = ' aria-current="page"' if key == active else ""
        return f'<a href="{root}{href}"{cur}>{text}</a>'
    extra = "".join(f'<script src="{root}{s}"></script>' for s in scripts)
    return f"""<!DOCTYPE html>
<html lang="fa" dir="rtl" data-root="{root}" data-page="{kind}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>{esc(title)}</title>
<link rel="icon" href="data:,">
<script>{HEAD_JS}</script>
<link rel="stylesheet" href="{root}assets/site.css">
{head}</head>
<body>
<header class="top"><div class="bar-in">
<a class="home" href="{root}index.html" dir="ltr">STM32</a>
<nav aria-label="بخش‌ها">{link("learn.html", "یادگیری", "learn")}{link("review.html", "مرور", "review")}{link("work.html", "سر کار", "work")}</nav>
<button type="button" class="find" id="find">جستجو <kbd>/</kbd></button>
<button type="button" class="theme" id="theme" aria-label="حالت روشن یا تاریک">تاریک</button>
</div></header>
{body}
<script src="{root}data/site.js"></script>{extra}
<script src="{root}assets/app.js"></script>
</body>
</html>
"""


def progress(attr):
    return f'<span class="prog" {attr}><span class="track"><span></span></span><span class="num"></span></span>'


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
        self.index, self.css = [], []
        self.stages = self.make_stages()

    def make_stages(self):
        stages = [list(s) for s in STAGES]
        placed = {s for stage in stages for s in stage}
        extra = []
        for b in self.all_books:
            if b["slug"] in placed or b["slug"].endswith(CODEBOOK):
                continue
            n = b.get("stage")
            if n and 1 <= n <= len(stages):
                stages[n - 1].append(b["slug"])
            else:
                extra.append(b["slug"])
        return stages + ([extra] if extra else [])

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
            sec = by_id[meta["id"]]
            self.collect_svg(sec)
            prepare(sec, soup, MORE_ANSWERS.get(f"{book['slug']}/{meta['id']}", 0))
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
            book["lessons"].append({
                "id": meta["id"], "number": meta["number"], "title": meta["title"], "el": sec,
                "problem": problem, "code": bool(sec.select_one(".ide .ed")),
                "ex": exercises_of(sec),
                "notes": [clone_html(n) for n in sec.select(".trap, .rule")],
            })
            self.index.append(["l", book["slug"], meta["id"], blocks])

    def read_cheat(self, cheat):
        soup = soup_of((CONTENT / cheat["file"]).read_text(encoding="utf-8"))
        cheat["css"] = "\n".join(s.get_text() for s in soup.find_all("style"))
        self.collect_svg(soup)
        body = soup.body
        blocks = []
        for h1 in body.select("h1"):          # the h1 holds text that is not a site title
            blocks.append(["x", "", squash(h1.get_text())])
        blocks += index_blocks(body)
        cheat["html"] = body.decode_contents()
        self.index.append(["c", cheat["slug"], "", blocks])

    # -- helpers for pages

    def path(self):
        """Lessons of the learning path, in order, as (book, lesson)."""
        return [(self.by_slug[s], les) for stage in self.stages for s in stage
                if s in self.by_slug for les in self.by_slug[s]["lessons"]]

    def codebooks(self):
        return [b for b in self.books if b["slug"].endswith(CODEBOOK)]

    def work_order(self):
        """Path order, with each codebook right after its topic."""
        order = [s for stage in self.stages for s in stage if s in self.by_slug]
        for b in self.codebooks():
            topic = b["slug"][:-len(CODEBOOK)]
            order.insert(order.index(topic) + 1 if topic in order else len(order), b["slug"])
        return [self.by_slug[s] for s in order]

    def book_row(self, b):
        n = len(b["lessons"])
        return (f'<li><a href="{b["slug"]}/index.html">{esc(b["title"])}</a>'
                f'<span class="meta">{fa(n)} درس</span>{progress(f"""data-book="{b["slug"]}" """)}</li>')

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
        (out / ".nojekyll").touch()
        self.write_home()
        self.write_learn()
        for b in self.books:
            self.write_book(b)
        self.write_review()
        self.write_work()
        for c in self.cheats:
            self.write_cheat(c)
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
            f'<li><a href="learn.html#stage{i}">مرحله‌ی {fa(i)}</a>'
            f'<span class="meta">{"، ".join(bdi(self.title_of(s)) for s in st)}</span>'
            f'{progress(f"""data-stage="{i}" """)}</li>' for i, st in enumerate(self.stages, 1))
        self.save("index.html", page("یادگیری STM32", f"""<main class="wide">
<h1 class="pt">یادگیری STM32</h1>
<section class="go"><p id="next-label">از اولین درس شروع کن</p><a class="btn main" id="continue" href="learn.html">ادامه بده</a></section>
<ul class="modes">
<li><a href="learn.html"><strong>یادگیری</strong><span>قدم به قدم، با تمرین و راه‌حل</span></a></li>
<li><a href="review.html"><strong>مرور</strong><span>تمرین تصادفی، تله‌ها، قانون‌ها و برگه‌های تقلب</span></a></li>
<li><a href="work.html"><strong>سر کار</strong><span>مسئله رو پیدا کن، کد رو کپی کن</span></a></li>
</ul>
<h2>پیشرفت</h2>
<ul class="rows">{rows}</ul>
</main>""", active="home", kind="home"))

    def title_of(self, slug):
        return next((b["title"].split(":")[0] for b in self.all_books if b["slug"] == slug), slug)

    def write_learn(self):
        parts = []
        for i, stage in enumerate(self.stages, 1):
            rows = []
            for slug in stage:
                if slug in self.by_slug:
                    rows.append(self.book_row(self.by_slug[slug]))
                elif any(b["slug"] == slug for b in self.all_books):
                    rows.append(f'<li class="soon"><span>{esc(self.title_of(slug))}</span>'
                                '<span class="meta">هنوز ساخته نشده</span></li>')
            parts.append(f'<section id="stage{i}"><h2>مرحله‌ی {fa(i)} {progress(f"""data-stage="{i}" """)}</h2>'
                         f'<ul class="rows">{"".join(rows)}</ul></section>')
        if self.codebooks():
            parts.append('<section id="codebooks"><h2>کتاب‌های کد</h2><p class="hint">بیرون از مسیر. '
                         'وقتی لازم شد برو سراغشون.</p><ul class="rows">'
                         + "".join(self.book_row(b) for b in self.codebooks()) + "</ul></section>")
        self.save("learn.html", page("یادگیری", f"""<main class="wide">
<h1 class="pt">یادگیری</h1>
<p class="hint">هیچ درسی قفل نیست؛ از هر جا خواستی شروع کن.</p>
{"".join(parts)}
</main>""", active="learn", kind="learn"))

    def write_book(self, b):
        slug, lessons = b["slug"], b["lessons"]
        path = self.path() if not slug.endswith(CODEBOOK) else [(b, x) for x in lessons]
        where = {(x["slug"], y["id"]): i for i, (x, y) in enumerate(path)}

        def items(prefix="", current=None):
            return "".join(
                f'<li data-lesson="{slug}/{x["id"]}"><a href="{prefix}{x["id"]}.html"'
                f'{" aria-current=page" if x["id"] == current else ""}>'
                f'<span class="n">{esc(x["number"])}</span><span>{esc(x["title"])}</span>{SVG_MARK}</a></li>'
                for x in lessons)

        has_notes = any(x["notes"] for x in lessons)
        links = '<a href="notes.html">تله‌ها و قانون‌ها</a>' if has_notes else ""
        links += "".join(f'<a href="../cheat/{c["slug"]}.html">{esc(c["title"])}</a>'
                         for c in self.cheats if c["slug"] == slug)
        self.save(f"{slug}/index.html", page(b["title"], f"""<main class="wide">
<h1 class="pt">{esc(b["title"])}</h1>
<p>{progress(f'data-book="{slug}"')}</p>
<p class="links">{links}</p>
<ol class="lessons">{items()}</ol>
</main>""", "../", "learn", "book"))

        for x in lessons:
            i = where[slug, x["id"]]
            def step(j, rel, label):
                if not 0 <= j < len(path):
                    return f'<a class="{rel}" href="index.html"><small>{label}</small>فهرست کتاب</a>'
                bk, le = path[j]
                name = bdi(le["title"]) if bk is b else f'{bdi(self.title_of(bk["slug"]))}: {bdi(le["title"])}'
                return (f'<a class="{rel}" rel="{rel}" href="../{bk["slug"]}/{le["id"]}.html">'
                        f'<small>{label}</small>{name}</a>')
            self.save(f"{slug}/{x['id']}.html", page(f'{x["title"]} | {b["title"]}', f"""<div class="cols2">
<main>
<p class="crumb"><a href="index.html">{esc(b["title"])}</a><a class="tolist" href="#lessons">درس‌های این کتاب</a></p>
<article class="doc">{x["el"]}</article>
<div class="done"><button type="button" class="btn" id="learned" data-lesson="{slug}/{x["id"]}" aria-pressed="false">یاد گرفتم</button></div>
<nav class="steps" aria-label="درس قبلی و بعدی">{step(i - 1, "prev", "قبلی")}{step(i + 1, "next", "بعدی")}</nav>
</main>
<aside id="lessons"><h2><a href="index.html">{esc(b["title"])}</a></h2>{progress(f'data-book="{slug}"')}<ol class="lessons">{items(current=x["id"])}</ol></aside>
</div>""", "../", "learn", "lesson"))

        if has_notes:
            body = "".join(
                f'<section><h2><a href="{x["id"]}.html"><bdi dir="rtl" class="n">{esc(x["number"])}</bdi> '
                f'{bdi(x["title"])}</a></h2><div class="doc">{"".join(x["notes"])}</div></section>'
                for x in lessons if x["notes"])
            self.save(f"{slug}/notes.html", page(f'تله‌ها و قانون‌ها | {b["title"]}', f"""<main class="wide notes">
<p class="crumb"><a href="index.html">{esc(b["title"])}</a></p>
<h1 class="pt">تله‌ها و قانون‌ها</h1>
{body}
</main>""", "../", "review", "notes"))
        b["has_notes"] = has_notes

    def write_review(self):
        with_ex = [b for b in self.work_order() if any(x["ex"] for x in b["lessons"])]
        options = "".join(f'<option value="{b["slug"]}">{esc(b["title"])}</option>' for b in with_ex)
        notes = "".join(f'<li><a href="{b["slug"]}/notes.html">{esc(b["title"])}</a></li>'
                        for b in self.work_order() if b["has_notes"])
        self.save("review.html", page("مرور", f"""<main class="wide">
<h1 class="pt">مرور</h1>
<section aria-labelledby="h-ex"><h2 id="h-ex">تمرین تصادفی</h2>
<p class="filters"><label>کتاب <select id="rv-book" autocomplete="off"><option value="">همه</option>{options}</select></label>
<button type="button" class="btn main" id="rv-next">یه تمرین بده</button><span id="rv-count" class="meta"></span></p>
<div id="rv-card" aria-live="polite"></div></section>
<section aria-labelledby="h-again"><h2 id="h-again">دوباره ببینم</h2><ul class="rows" id="again"></ul></section>
<section aria-labelledby="h-notes"><h2 id="h-notes">تله‌ها و قانون‌های هر کتاب</h2><ul class="chips">{notes}</ul></section>
<section aria-labelledby="h-cheat"><h2 id="h-cheat">برگه‌های تقلب</h2><ul class="chips">{self.cheat_links()}</ul></section>
</main>""", active="review", kind="review"))

    def cheat_links(self):
        return "".join(f'<li><a href="cheat/{c["slug"]}.html" dir="ltr">{esc(c["title"])}</a></li>'
                       for c in self.cheats)

    def write_work(self):
        order = self.work_order()
        quick = [("کتاب‌های کد", "".join(
            f'<li><a href="{b["slug"]}/index.html" dir="ltr">{esc(b["title"])}</a></li>'
            for b in self.codebooks())), ("برگه‌های تقلب", self.cheat_links())]
        for name, pattern in REFERENCES:
            quick.append((name, "".join(
                f'<li><a href="{b["slug"]}/{x["id"]}.html">{bdi(self.title_of(b["slug"]))}: {bdi(x["title"])}</a></li>'
                for b in order for x in b["lessons"] if re.search(pattern, x["title"]))))
        quick = "".join(f"<div><h3>{n}</h3><ul class=chips>{li}</ul></div>" for n, li in quick if li)

        topics = collections.OrderedDict()
        lists = []
        for b in order:
            cb = b["slug"].endswith(CODEBOOK)
            topic = b["slug"][:-len(CODEBOOK)] if cb else b["slug"]
            topics.setdefault(topic, self.title_of(topic if topic in self.by_slug else b["slug"]))
            rows = "".join(
                f'<li data-code="{int(x["code"])}"><a href="{b["slug"]}/{x["id"]}.html">'
                f'<span class="q">{x["problem"]}</span><span class="meta">{bdi(x["number"] + ".")} {bdi(x["title"])}</span></a></li>'
                for x in b["lessons"] if x["problem"])
            lists.append(f'<section class="topic" data-topic="{topic}" data-cb="{int(cb)}">'
                         f'<h3><a href="{b["slug"]}/index.html">{esc(b["title"])}</a></h3><ul class="probs">{rows}</ul></section>')
        options = "".join(f'<option value="{t}">{esc(n)}</option>' for t, n in topics.items())
        self.save("work.html", page("سر کار", f"""<main class="wide">
<h1 class="pt">سر کار</h1>
<input type="search" id="wk-q" class="bigq" placeholder="مسئله، اسم تابع، یا تکه‌ای از کد" aria-label="جستجو" autocomplete="off" spellcheck="false" dir="auto">
<p class="filters"><label>موضوع <select id="wk-topic" autocomplete="off"><option value="">همه</option>{options}</select></label>
<label><input type="checkbox" id="wk-cb" autocomplete="off"> فقط کتاب‌های کد</label>
<label><input type="checkbox" id="wk-code" autocomplete="off"> فقط درس‌های کددار</label></p>
<div id="wk-results" class="results" hidden></div>
<div id="wk-lists">
<section class="quick" aria-label="دم دست">{quick}</section>
<h2>چه مسئله‌ای داری؟</h2>
{"".join(lists)}
<p id="wk-none" class="hint" hidden>با این فیلترها درسی نیست.</p>
</div>
</main>""", active="work", kind="work"))

    def write_cheat(self, c):
        original = re.sub(r"@font-face\s*\{[^}]*\}", "", c["css"])
        screen = cheat_css(c["css"], self.theme)
        head = (f'<style media="screen">{screen}</style>\n'
                f'<style media="print">{original}</style>\n')
        self.save(f"cheat/{c['slug']}.html", page(c["title"], f"""<p class="crumb wide screen"><a href="../review.html">مرور</a><button type="button" class="btn" id="print">چاپ</button></p>
<main class="cheat">{c["html"]}</main>""", "../", "review", "cheat", head))

    def write_data(self):
        def js(name, value):
            text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
            return f"{name}={text};\n".replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
        books = {b["slug"]: {
            "t": b["title"], "cb": int(b["slug"].endswith(CODEBOOK)),
            "l": [[x["id"], x["number"], x["title"], int(x["code"]), [e[0] for e in x["ex"]]]
                  for x in b["lessons"]]} for b in self.books}
        site = {"books": books, "cheats": {c["slug"]: c["title"] for c in self.cheats},
                "stages": [[s for s in st if s in self.by_slug] for st in self.stages]}
        self.save("data/site.js", js("window.SITE", site))
        self.save("data/search.js", js("window.SITE_INDEX", self.index))
        for b in self.books:
            ex = {f'{x["id"]}#{i}': e[1:] for x in b["lessons"] for i, e in enumerate(x["ex"], 1)}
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
        built_notes = collections.Counter()
        for meta in b["sections"]:
            name = f"{b['slug']}/{meta['id']}"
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
            total["without problem"] += not got["n"]["problem"]
        same(f"{b['slug']} exercises", found["ex"], b["exercises"])
        same(f"{b['slug']} solutions", found["solution"], b["solutions"])
        same(f"{b['slug']} code panels", found["ide"], b["code_panels"])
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
        for key, name in (("sections", "lessons"), ("exercises", "exercises"), ("solutions", "solutions"),
                          ("code_panels", "panels"), ("cheatsheets", "cheat sheets")):
            same(f"manifest totals.{key}", total[name], site.manifest["totals"][key])
        same("manifest totals.books", len(site.books), site.manifest["totals"]["books"])

    # 4. links, ids, noindex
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


if __name__ == "__main__":
    main()
