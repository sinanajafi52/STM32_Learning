/* Everything the site does in the browser. No server: data comes from data/*.js. */
(function () {
  "use strict";
  var html = document.documentElement, ROOT = html.dataset.root, PAGE = html.dataset.page;
  var SITE = window.SITE;
  if (html.dataset.reload) return;                       /* this copy is being replaced, see build.py */
  function $(id) { return document.getElementById(id); }
  function all(sel, el) { return Array.prototype.slice.call((el || document).querySelectorAll(sel)); }
  function fa(n) { return String(n).replace(/\d/g, function (d) { return "۰۱۲۳۴۵۶۷۸۹"[d]; }); }
  /* a name inside a Persian line; Latin names must not change the order */
  function bdi(text) { var el = make("bdi", "", text); el.dir = "rtl"; return el; }
  function make(tag, cls, text) {
    var el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text != null) el.textContent = text;
    return el;
  }

  /* ---------- storage, all under "stm32.*"
     learned, stars, recent: {"uart/sA1": time}
     due: {"uart/sA1#1": [day it is due, times known in a row, time of the answer]}
     day: {d: today, n: exercises done in today's review}
     again: {"uart/sA1#1": time}, from an older version of the site; read, not written */
  function read(key) {
    try {
      var v = JSON.parse(localStorage.getItem("stm32." + key));
      return v && typeof v === "object" && !Array.isArray(v) ? v : {};
    } catch (e) { return {}; }
  }
  function write(key, data, quiet) {
    try { localStorage.setItem("stm32." + key, JSON.stringify(data)); return true; }
    catch (e) { if (!quiet) alert("مرورگر اجازه‌ی ذخیره نمی‌ده؛ علامت‌ها نمی‌مونن."); return false; }
  }
  function change(key, id, on) {
    var data = read(key);
    if (on) data[id] = Date.now(); else delete data[id];
    return write(key, data);
  }
  function newest(key) {
    var data = read(key);
    return Object.keys(data).filter(known).sort(function (a, b) { return data[b] - data[a]; });
  }
  function known(k) { var p = k.split("/"); return !!lessonOf(p[0], p[1]); }
  function lessonOf(slug, id) {
    return SITE.books[slug] && SITE.books[slug].l.find(function (x) { return x[0] === id; });
  }

  /* data files are added as <script>, because fetch() does not work on file:// */
  var loading = {};
  function load(file) {
    return loading[file] || (loading[file] = new Promise(function (ok, bad) {
      var s = make("script");
      s.src = ROOT + "data/" + file;
      s.onload = ok;
      s.onerror = function () { delete loading[file]; bad(new Error(file)); };
      document.head.appendChild(s);
    }));
  }

  /* ---------- theme */
  function themeLabel() { $("theme").textContent = html.dataset.theme === "dark" ? "روشن" : "تاریک"; }
  $("theme").onclick = function () {
    html.dataset.theme = html.dataset.theme === "dark" ? "light" : "dark";
    try { localStorage.setItem("stm32.theme", html.dataset.theme); } catch (e) { /* not saved */ }
    themeLabel();
  };
  themeLabel();

  /* ---------- progress */
  /* progress counts the core lessons only */
  function keys(slug) { return SITE.books[slug].core.map(function (id) { return slug + "/" + id; }); }
  function flat(lists) { return [].concat.apply([], lists); }
  function showProgress() {
    var done = read("learned");
    all(".prog").forEach(function (p) {
      var list = p.dataset.course ? courseKeys(p.dataset.course) : p.dataset.book ? keys(p.dataset.book)
        : flat(SITE.stages[p.dataset.stage - 1].map(keys));
      p.hidden = !list.length;
      var n = list.filter(function (k) { return done[k]; }).length;
      p.querySelector(".track span").style.width = (list.length ? 100 * n / list.length : 0) + "%";
      p.querySelector(".num").textContent = fa(n) + " از " + fa(list.length);
    });
    all("li[data-lesson]").forEach(function (li) {
      var ok = !!done[li.dataset.lesson];
      li.classList.toggle("ok", ok);
      if (ok) li.title = "یاد گرفتم"; else li.removeAttribute("title");
    });
  }

  /* ---------- the second path, "از صفر": zero.html, and lessons opened with ?from=zero */
  var COURSE = SITE.course, FROM = "?from=zero";
  function groupKeys(i) { return flat(COURSE.groups[i][1].map(function (p) { return p[1]; })); }
  function courseKeys(which) {                             /* "all": the stages without the branches */
    if (which !== "all") return groupKeys(which - 1);
    return flat(COURSE.groups.slice(0, COURSE.main).map(function (g, i) { return groupKeys(i); }));
  }
  function zero() {
    var done = read("learned"), path = courseKeys("all"), a = $("continue"), label = $("next-label");
    var k = path.find(function (x) { return !done[x]; });
    label.textContent = "";
    if (!k) { label.textContent = "همه‌ی مرحله‌ها رو یاد گرفتی. حالا یه شاخه انتخاب کن."; a.textContent = "شاخه‌ها"; a.href = "#branches"; return; }
    var p = k.split("/");
    label.append(make("small", "", SITE.books[p[0]].t), bdi(lessonOf(p[0], p[1])[2]));
    a.textContent = path.some(function (x) { return done[x]; }) ? "ادامه بده" : "شروع";
    a.href = k + ".html" + FROM;
    if (!zero.opened) {
      zero.opened = true;
      all('li[data-lesson="' + k + '"]').forEach(function (li) { li.closest("details").open = true; });
    }
  }
  /* the page of a lesson is made for its book; here it gets its place on the second path */
  function onCourse() {
    var key = $("learned").dataset.lesson, g = -1;
    COURSE.groups.forEach(function (x, i) { if (groupKeys(i).indexOf(key) >= 0) g = i; });
    if (new URLSearchParams(location.search).get("from") !== "zero" || g < 0) return;
    var group = COURSE.groups[g], main = g < COURSE.main, home = ROOT + "zero.html", here = home + "#s" + (g + 1);
    var inside = groupKeys(g), path = main ? courseKeys("all") : inside, i = path.indexOf(key);
    function link(cls, href, text) { var a = make("a", cls, text); a.href = href; return a; }
    function to(k) { return ROOT + k + ".html" + FROM; }
    all(".top nav a").forEach(function (a) {
      if (/zero\.html$/.test(a.getAttribute("href"))) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
    });
    var crumb = document.querySelector(".crumb"), part = group[1].find(function (p) { return p[1].indexOf(key) >= 0; });
    crumb.textContent = "";
    crumb.append(link("", home, "از صفر"), link("", here, (main ? "مرحله‌ی " + fa(g + 1) + ": " : "شاخه: ") + group[0]));
    if (part[0]) crumb.append(link("", here, part[0]));
    document.querySelector(".pos span").textContent = "درس " + fa(inside.indexOf(key) + 1) + " از " + fa(inside.length);
    document.querySelector(".tolist").textContent = main ? "درس‌های این مرحله" : "درس‌های این شاخه";
    var b = $("learned"), next = path[i + 1];
    b.dataset.next = next ? to(next) : home;
    b.textContent = next ? "یاد گرفتم، بعدی" : main ? "یاد گرفتم، پایان مسیر" : "یاد گرفتم، پایان شاخه";
    var steps = document.querySelector(".steps");
    steps.textContent = "";
    steps.setAttribute("aria-label", "درس قبلی و بعدی");
    [["prev", "درس قبلی", path[i - 1]], ["next", "درس بعدی", next]].forEach(function (s) {
      var p = s[2] && s[2].split("/"), a = link(s[0], p ? to(s[2]) : home);
      a.append(make("small", "", s[1]), p ? bdi(lessonOf(p[0], p[1])[2]) : "همه‌ی مرحله‌ها");
      steps.append(a);
    });
    var side = $("lessons"), h = make("h2"), prog = make("span", "prog"), track = make("span", "track"), n = 0;
    side.textContent = "";
    side.setAttribute("aria-label", main ? "درس‌های این مرحله" : "درس‌های این شاخه");
    h.append(link("", here, group[0]));
    prog.dataset.course = g + 1;
    track.append(make("span"));
    prog.append(track, make("span", "num"));
    side.append(h, prog);
    group[1].forEach(function (p) {
      var box = make("section", "part"), ol = make("ol", "lessons");
      if (p[0]) box.append(make("h3", "", p[0]));
      p[1].forEach(function (k) {
        var s = k.split("/"), li = make("li"), a = link("", to(k));
        li.dataset.lesson = k;
        if (k === key) a.setAttribute("aria-current", "page");
        a.append(make("span", "n", fa(++n)), make("span", "t", lessonOf(s[0], s[1])[2]));
        a.insertAdjacentHTML("beforeend", '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3 8.5l3.2 3.2L13 5"/></svg>');
        li.append(a);
        ol.append(li);
      });
      box.append(ol);
      side.append(box);
    });
  }

  /* next lesson: the first one not learned after the latest one marked, else the first of all */
  function nextLesson(path, done) {
    var last = -1, time = 0;
    path.forEach(function (k, i) { if (done[k] > time) { time = done[k]; last = i; } });
    var open = function (k) { return !done[k]; };
    return path.slice(last + 1).find(open) || path.find(open);
  }

  /* ---------- review: known exercises come back after 3, 7, 21, then 60 days */
  var STEPS = [3, 7, 21, 60], PER_DAY = 5;
  function today() { return dayOf(Date.now()); }
  function dayOf(time) {
    var d = new Date(time);
    return Math.round(Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()) / 864e5);
  }
  function exercises(slug) {                               /* of the learned lessons */
    var learned = read("learned"), out = [];
    Object.keys(learned).sort(function (a, b) { return learned[a] - learned[b]; }).forEach(function (k) {
      var p = k.split("/"), les = lessonOf(p[0], p[1]);
      if (les && (!slug || slug === p[0])) les[4].forEach(function (t, i) { out.push(k + "#" + (i + 1)); });
    });
    return out;
  }
  /* the day an exercise is due; a new one: the day after its lesson was learned */
  function dueDays() {
    var due = read("due"), again = read("again"), learned = read("learned");
    return exercises().map(function (k, i) {
      var old = due[k] ? due[k][0] : again[k] ? 0 : null;
      return { k: k, i: i, fresh: old === null, day: old === null ? dayOf(learned[k.split("#")[0]]) + 1 : old };
    });
  }
  function dueNow() {                                      /* late ones first, then new ones */
    var now = today();
    return dueDays().filter(function (x) { return x.day <= now; })
      .sort(function (a, b) { return a.fresh - b.fresh || (a.fresh ? 0 : a.day - b.day) || a.i - b.i; })
      .map(function (x) { return x.k; });
  }
  function doneToday() { var d = read("day"); return d.d === today() ? d.n || 0 : 0; }
  function todayList() { return dueNow().slice(0, Math.max(0, PER_DAY - doneToday())); }
  function answer(key, knew, counts) {
    var due = read("due"), old = due[key], now = today();
    if (knew && old && old[0] > now) return;               /* asked again before its day: no change */
    var times = knew ? (old ? old[1] : 0) : 0;
    due[key] = [now + (knew ? STEPS[Math.min(times, STEPS.length - 1)] : 1), knew ? times + 1 : 0, Date.now()];
    if (counts) write("day", { d: now, n: doneToday() + 1 }, true);
    write("due", due);
    if (read("again")[key]) change("again", key, false);
  }
  function whenNext() {
    var now = today(), days = dueDays().map(function (x) { return x.day - now; });
    var n = days.length ? Math.min.apply(null, days) : 0;
    return n < 1 ? (days.length ? " بقیه از فردا." : "") : n === 1 ? " تمرین بعدی فرداست." : " تمرین بعدی " + fa(n) + " روز دیگه‌ست.";
  }
  function todayText() {
    var n = todayList().length;
    if (n) return fa(n) + " تمرین برای امروز داری.";
    if (doneToday()) return "مرور امروز تموم شد." + whenNext();
    if (exercises().length) return "امروز چیزی برای مرور نداری." + whenNext();
    return Object.keys(read("learned")).length ? "درس‌هایی که یاد گرفتی تمرینی برای مرور ندارن."
      : "وقتی درسی رو یاد گرفتی، تمرین‌هاش از فرداش اینجا میان.";
  }

  /* ---------- buttons inside the content */
  function toggleSolution(btn, open) {
    var sol = btn.nextElementSibling;
    if (open == null) open = !sol.classList.contains("open");
    sol.classList.toggle("open", open);
    btn.setAttribute("aria-expanded", open);
    btn.textContent = open ? "پنهان کردن راه‌حل" : "نمایش راه‌حل";
  }
  function codeOf(ide) {
    return all(".ed .x", ide).map(function (x) {
      return x.textContent.trim() ? x.textContent : "";   /* empty lines hold one space */
    }).join("\n") + "\n";
  }
  function copyText(text) {
    function old() {
      var t = make("textarea");
      t.value = text; t.style.position = "fixed"; t.style.opacity = "0";
      document.body.appendChild(t); t.select();
      var ok = document.execCommand("copy");
      t.remove();
      return ok ? Promise.resolve() : Promise.reject();
    }
    return navigator.clipboard ? navigator.clipboard.writeText(text).catch(old) : old();
  }
  document.addEventListener("click", function (e) {
    var btn = e.target.closest && e.target.closest("button");
    if (!btn) return;
    if (btn.classList.contains("solbtn")) toggleSolution(btn);
    if (btn.classList.contains("copy")) {
      var say = function (t) {
        btn.textContent = t;
        setTimeout(function () { btn.textContent = "کپی"; }, 1500);
      };
      copyText(codeOf(btn.closest(".ide"))).then(function () { say("کپی شد"); }, function () { say("نشد"); });
    }
  });

  /* ---------- open a page at a search result: #b12 or #b12.7 (line 7 of panel b12) */
  function reveal() {
    if (PAGE === "work") return;
    var parts = decodeURIComponent(location.hash.slice(1)).split("."), el = parts[0] && $(parts[0]);
    var fold = el && el.closest("details");
    if (fold && !fold.open) { fold.open = true; el.scrollIntoView(); }
    if (!el || !el.closest(".doc,.cheat") || el.matches(".sec")) return;
    var sol = el.closest(".solution"), more = el.closest(".more"), heading = /^H[23]$/.test(el.tagName);
    if (more) sol = more.previousElementSibling;
    if (sol) toggleSolution(sol.previousElementSibling, true);
    if (parts[1]) el = all(".ln", el)[parts[1] - 1] || el;
    all(".hit-line,.hit-box").forEach(function (x) { x.classList.remove("hit-line", "hit-box"); });
    if (!heading) el.classList.add(el.matches("svg,pre,.ide") ? "hit-box" : "hit-line");
    var box = el.getBoundingClientRect();
    window.scrollTo(0, window.scrollY + box.top - (heading ? 80 : window.innerHeight * .3));
  }
  window.addEventListener("hashchange", reveal);

  /* ---------- search */
  var CHARS = { "ي": "ی", "ى": "ی", "ك": "ک", "ۀ": "ه", "ة": "ه" };
  function normChar(c) {
    var n = c.charCodeAt(0);
    if (n < 128) return c.toLowerCase();
    if (n >= 0x6F0 && n <= 0x6F9) return String(n - 0x6F0);
    if (n >= 0x660 && n <= 0x669) return String(n - 0x660);
    if ((n >= 0x200B && n <= 0x200F) || (n >= 0x64B && n <= 0x652) || n === 0x640 || n === 0xAD) return "";
    return CHARS[c] || c.toLowerCase();
  }
  function norm(s) {
    var out = "";
    for (var i = 0; i < s.length; i++) out += normChar(s[i]);
    return out;
  }
  /* small words say nothing about the problem */
  var SMALL = {};
  ("می نمی شه رو چرا میشه شد شده و از به که با یه این اون در تو توی برای هم را یا تا من است هست چی چه چطور چطوری " +
    "کرد کرده کردن کن میکنه میده میخوام the a an of in to is").split(" ").forEach(function (w) { SMALL[w] = true; });
  function tokens(q) {
    var list = norm(q).replace(/(^|\s)(ن?می)\s+(?=[\u0600-\u06ff])/g, "$1$2").split(/\s+/)
      .map(function (t) { return t.replace(/^[؟?!،؛:"«»]+|[؟?!،؛:"«»]+$/g, ""); }).filter(Boolean);
    var main = list.filter(function (t) { return !SMALL[t]; });
    return main.length ? main : list;
  }

  /* How well a word matches at one place in a text, 0 to 1. "هنگ" is not in "هماهنگ". */
  var ENDS = {};
  "ها های هاش هام هایی هاست ه ی یه ای ش ت م ن رو مون تون شون ست".split(" ").forEach(function (w) { ENDS[w] = true; });
  function script(c) { return !c ? "" : /[0-9a-z]/.test(c) ? "en" : /[\u0620-\u065f\u066e-\u06ef]/.test(c) ? "fa" : ""; }
  function placeQuality(text, i, tok) {
    var a = script(tok[0]), z = script(tok[tok.length - 1]), end = i + tok.length, q = 1, j;
    if (a && script(text[i - 1]) === a) {
      for (j = i; script(text[j - 1]) === a; j--);
      if (a === "en") { if (tok.length < 3) return 0; q = .2; }
      else if (/^ن?می$/.test(text.slice(j, i))) q = .3;   /* می‌لرزه for لرزه, but also می‌گیره for گیر */
      else return 0;
    }
    if (z && script(text[end]) === z) {
      for (j = end; script(text[j]) === z; j++);
      var rest = text.slice(end, j);
      q *= z === "fa" ? (ENDS[rest] ? .95 : .4) : /^\d+$/.test(rest) && !/\d$/.test(tok) ? .9 : .5;
    }
    return q;
  }
  function quality(text, tok) {
    var best = 0;
    for (var i = text.indexOf(tok); i >= 0 && best < 1; i = text.indexOf(tok, i + 1)) best = Math.max(best, placeQuality(text, i, tok));
    return best;
  }
  /* each word of the question with its synonyms: [[word, 1], [synonym, .75], ...] */
  function wordsOf(q) {
    return tokens(q).map(function (t) {
      var out = [[t, 1]];
      same.forEach(function (list) {
        if (!list.some(function (w) { return t === w || (t.indexOf(w) === 0 && ENDS[t.slice(w.length)]); })) return;
        list.forEach(function (w) { if (w !== t) out.push([w, .75]); });
      });
      return out;
    });
  }
  function match(text, group) {
    var best = 0;
    for (var i = 0; i < group.length; i++) {
      if (best < group[i][1]) best = Math.max(best, group[i][1] * quality(text, group[i][0]));
    }
    return best;
  }
  function sum(list) { return list.reduce(function (a, b) { return a + b; }, 0); }
  /* a word that is in few places says more */
  function rarity(rows, n) {
    return function (g, i) {
      return Math.log(1 + n / (1 + rows.filter(function (r) { return r[i] >= .4; }).length));
    };
  }

  var docs = null, byKey = {}, quick = [], same = [];
  function buildIndex() {
    if (docs) return;
    same = window.SITE_SAME.map(function (list) { return list.map(norm); });
    quick = window.SITE_QUICK.map(function (e) {
      return { text: e[0], keys: e[2], main: norm(e[0]), also: e[1].map(norm) };
    });
    docs = window.SITE_INDEX.map(function (d) {
      var isLesson = d[0] === "l", les = isLesson && lessonOf(d[1], d[2]);
      var title = isLesson ? les[2] : SITE.cheats[d[1]], first = null;
      var doc = {
        book: isLesson ? SITE.books[d[1]].t : "برگه‌ی تقلب", title: title, number: isLesson ? les[1] : "",
        slug: d[1], cb: isLesson && SITE.books[d[1]].cb, code: !isLesson || les[3], core: isLesson && les[5] === 0,
        topic: d[1].replace(/-codebook$/, ""),
        url: isLesson ? d[1] + "/" + d[2] + ".html" : "cheat/" + d[1] + ".html",
        bookNorm: norm(isLesson ? SITE.books[d[1]].t + " " + les[1] : ""),
        blocks: [["t", "", title]].concat(d[3]).map(function (b) {
          var panel = b[0] === "c" && b[1].indexOf(".") > 0 && b[1].split(".")[0];
          if (panel && !first) first = panel;
          return { kind: b[0], at: b[1], raw: b[2], text: norm(b[2]), first: !!panel && panel === first };
        })
      };
      if (isLesson) byKey[d[1] + "/" + d[2]] = doc;
      return doc;
    });
    Object.keys(SITE.books).forEach(function (slug) {
      var b = SITE.books[slug];
      docs.push({
        book: "کتاب", title: b.t, number: "", slug: slug, cb: b.cb, code: true, url: slug + "/index.html",
        topic: slug.replace(/-codebook$/, ""), bookNorm: "", blocks: [{ kind: "t", at: "", raw: b.t, text: norm(b.t) }]
      });
    });
  }

  /* symptoms and tasks of plan.json, best match first */
  function findQuick(words, phrase, pass) {
    var rows = quick.map(function (e) {
      return words.map(function (g) {
        return Math.max(match(e.main, g), .85 * Math.max.apply(null, [0].concat(e.also.map(function (a) { return match(a, g); }))));
      });
    });
    var idf = words.map(rarity(rows, quick.length)), total = sum(idf), out = [];
    quick.forEach(function (e, n) {
      var score = sum(rows[n].map(function (q, i) { return q * idf[i]; })) / total;
      var keys = e.keys.filter(function (k) { return !pass || pass(byKey[k]); });
      if (score < .5 || !keys.length) return;
      if ([e.main].concat(e.also).some(function (a) { return a.indexOf(phrase) >= 0; })) score += .2;
      out.push({ e: e, keys: keys, s: score, n: n });
    });
    return out.sort(function (a, b) { return b.s - a.s || a.n - b.n; }).slice(0, 4);
  }

  /* title, then problem, then text, then code */
  var TIER = { t: 10, p: 6, r: 3.2, x: 3, c: 2 };
  function find(words, phrase, pass) {
    var list = docs.filter(function (d) { return !pass || pass(d); });
    var hits = list.map(function (d, order) {
      var best = words.map(function () { return 0; }), value = best.slice(), first = best.slice(), lines = [];
      d.blocks.forEach(function (b) {
        var any = false, q = words.map(function (g, i) {
          var m = match(b.text, g);
          if (m) any = true;
          if (m > best[i]) best[i] = m;
          if (m * TIER[b.kind] > value[i]) value[i] = m * TIER[b.kind];
          if (b.first && m > first[i]) first[i] = m;
          return m;
        });
        if (any) lines.push({ b: b, q: q });
      });
      words.forEach(function (g, i) {
        if (best[i]) return;
        best[i] = match(d.bookNorm, g);
        value[i] = best[i] * 2;
      });
      return { d: d, order: order, best: best, value: value, first: first, lines: lines };
    });
    var idf = words.map(rarity(hits.map(function (h) { return h.best; }), list.length)), total = sum(idf);
    var code = words.map(function (g) { return /[a-z]/.test(g[0][0]); });
    hits.forEach(function (h) {
      function weigh(q) { return sum(q.map(function (x, i) { return x * idf[i]; })) / total; }
      h.cover = weigh(h.best.map(function (q) { return q > 0 ? 1 : 0; }));
      h.s = weigh(h.value);
      h.lines.forEach(function (l) {
        l.s = weigh(l.q) * TIER[l.b.kind] + (words.length > 1 && l.b.text.indexOf(phrase) >= 0 ? 5 : 0);
      });
      h.lines.sort(function (a, b) { return b.s - a.s; });
      if (words.length > 1 && h.lines[0]) h.s += h.lines[0].s;             /* the words stand together */
      /* a main lesson that is about this function comes before lessons that mention it */
      if (h.d.core) h.s += 5 * weigh(h.first.map(function (q, i) { return code[i] && q >= .4 ? q : 0; }));
    });
    hits = hits.filter(function (h) { return h.lines.length && h.cover >= .5; });
    var full = hits.filter(function (h) { return h.cover > .999; });
    if (full.length >= 3) hits = full;
    return hits.sort(function (a, b) {
      return (b.cover > .999) - (a.cover > .999) || b.s * b.cover - a.s * a.cover || a.order - b.order;
    });
  }

  /* the original line, with the matches marked and long lines shortened */
  function marked(raw, toks, ltr) {
    var text = "", pos = [], on = [], i, el = make("bdi"), from = 0;
    el.dir = ltr ? "ltr" : "rtl";
    for (i = 0; i < raw.length; i++) {
      var c = normChar(raw[i]);
      for (var k = 0; k < c.length; k++) { text += c[k]; pos.push(i); }
    }
    var first = raw.length;
    toks.forEach(function (t) {
      for (var j = text.indexOf(t); j >= 0; j = text.indexOf(t, j + t.length)) {
        if (!placeQuality(text, j, t)) continue;
        first = Math.min(first, pos[j]);
        for (var m = pos[j]; m <= pos[j + t.length - 1]; m++) on[m] = true;
      }
    });
    var end = raw.length;
    if (raw.length > 200) {
      if (first > 80 && first < raw.length) from = raw.lastIndexOf(" ", first - 50) + 1;
      end = Math.min(raw.length, from + 200);
    }
    if (from) el.append("… ");
    for (i = from; i < end;) {
      var j2 = i;
      while (j2 < end && !!on[j2] === !!on[i]) j2++;
      el.append(on[i] ? make("mark", "", raw.slice(i, j2)) : raw.slice(i, j2));
      i = j2;
    }
    if (end < raw.length) el.append(" …");
    return el;
  }

  function lessonLink(k) {
    var p = k.split("/"), les = lessonOf(p[0], p[1]), a = make("a");
    a.href = ROOT + k + ".html";
    a.append(bdi(SITE.books[p[0]].t.split(":")[0]), ": ", bdi(les[2]));
    return a;
  }
  function showResults(box, q, pass, max) {
    box.textContent = "";
    var words = wordsOf(q), phrase = norm(q.trim());
    if (!words.length) return;
    var toks = flat(words).map(function (w) { return w[0]; });
    var fast = findQuick(words, phrase, pass), list = find(words, phrase, pass), limit = max || 30;
    if (fast.length) {
      var group = make("section", "fast");
      group.append(make("h3", "", "جواب سریع"));
      fast.forEach(function (f) {
        var item = make("div", "ans"), name = make("strong");
        name.append(marked(f.e.text, toks));
        item.append(name);
        f.keys.forEach(function (k) { item.append(lessonLink(k)); });
        group.append(item);
      });
      box.append(group);
    }
    if (!list.length) { box.append(make("p", "meta", fast.length ? "نتیجه‌ی دیگه‌ای نیست." : "چیزی پیدا نشد. یه کلمه‌ی کوتاه‌تر رو امتحان کن.")); return; }
    var head3 = make("h3", "", "درس‌ها و برگه‌ها ");
    head3.append(make("span", "meta", fa(list.length) + " نتیجه"));
    box.append(head3);
    list.slice(0, limit).forEach(function (r) {
      var item = make("div", "res"), head = make("a");
      head.href = ROOT + r.d.url;
      if (r.d.number) head.append(bdi(r.d.number + "."), " ");
      head.append(marked(r.d.title, toks), make("small", "", r.d.book));
      item.append(head);
      var seen = {}, shown = 0;
      r.lines.forEach(function (l) {
        var b = l.b;
        if (b.kind === "t" || shown === 2 || seen[b.raw]) return;
        seen[b.raw] = true; shown++;
        var a = make("a", "line" + (b.kind === "c" ? " code" : ""));
        a.href = ROOT + r.d.url + (b.at ? "#" + b.at : "");
        a.append(marked(b.raw, toks, b.kind === "c"));
        item.append(a);
      });
      box.append(item);
    });
    if (list.length > limit) {
      var more = make("button", "btn", "نمایش همه");
      more.type = "button";
      more.onclick = function () { showResults(box, q, pass, Infinity); };
      box.append(more);
    }
  }
  function search(box, q, pass) {
    if (!q.trim()) { box.textContent = ""; return; }
    if (!docs) box.textContent = "در حال آماده کردن جستجو…";
    load("search.js").then(function () {
      buildIndex();
      showResults(box, q, pass);
    }, function () { box.textContent = "فایل جستجو باز نشد."; });
  }
  /* arrows move through the results */
  function arrows(input, box) {
    function move(e) {
      if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
      var list = [input].concat(all("a,button", box)), i = list.indexOf(document.activeElement);
      if (i < 0) return;
      e.preventDefault();
      list[Math.max(0, Math.min(list.length - 1, i + (e.key === "ArrowDown" ? 1 : -1)))].focus();
    }
    input.addEventListener("keydown", move);
    box.addEventListener("keydown", move);
  }

  var dlg = null;
  function openSearch() {
    if (PAGE === "work") { $("wk-q").focus(); $("wk-q").select(); window.scrollTo(0, 0); return; }
    if (!dlg) {
      dlg = make("dialog", "dlg");
      dlg.setAttribute("aria-label", "جستجو");
      var form = make("form"), input = make("input"), close = make("button", "btn", "بستن"), box = make("div", "results");
      input.type = "search"; input.dir = "auto"; input.autocomplete = "off"; input.spellcheck = false;
      input.placeholder = "جستجو در همه‌ی درس‌ها و کدها";
      input.setAttribute("aria-label", "جستجو");
      close.type = "button";
      close.onclick = function () { dlg.close(); };
      form.append(input, close);
      dlg.append(form, box);
      document.body.append(dlg);
      var timer;
      input.oninput = function () {
        clearTimeout(timer);
        timer = setTimeout(function () { search(box, input.value); }, 80);
      };
      form.onsubmit = function (e) {
        e.preventDefault();
        clearTimeout(timer);
        search(box, input.value);
        load("search.js").then(function () { var a = box.querySelector("a"); if (a) a.click(); });
      };
      dlg.addEventListener("click", function (e) {
        if (e.target === dlg) dlg.close();
        var a = e.target.closest("a");
        if (a && a.pathname === location.pathname) { dlg.close(); if (a.hash === location.hash) reveal(); }
      });
      arrows(input, box);
      load("search.js").catch(function () {});
    }
    if (!dlg.open) dlg.showModal();
    dlg.querySelector("input").focus();
    dlg.querySelector("input").select();
  }
  $("find").onclick = openSearch;
  all("[data-search]").forEach(function (b) { b.onclick = openSearch; });
  document.addEventListener("keydown", function (e) {
    if (e.ctrlKey || e.metaKey || e.altKey || e.shiftKey || (e.key !== "/" && e.code !== "Slash")) return;
    if (e.target.closest && e.target.closest("input,textarea,select")) return;
    e.preventDefault();
    openSearch();
  });

  /* ---------- pages */
  function goOn(path) {                                    /* the main button of home and of a book */
    var a = $("continue"), done = read("learned"), k = nextLesson(path, done);
    if (!k) return null;
    a.textContent = path.some(function (x) { return done[x]; }) ? "ادامه بده" : "شروع";
    a.href = ROOT + k + ".html";
    return k;
  }
  function home() {
    var k = goOn(flat(flat(SITE.stages).map(keys))), label = $("next-label"), a = $("continue"), box = $("today");
    label.textContent = "";
    if (!k) { label.textContent = "همه‌ی درس‌های مسیر رو یاد گرفتی."; a.textContent = "مرور کن"; a.href = "review.html"; }
    else {
      var p = k.split("/"), les = lessonOf(p[0], p[1]);
      label.append(make("small", "", SITE.books[p[0]].t), bdi(les[1] + "."), " ", bdi(les[2]));
    }
    box.textContent = todayText() + " ";
    if (todayList().length) { var go = make("a", "", "شروع مرور"); go.href = "review.html#start"; box.append(go); }
  }

  /* progress as a file */
  var MOVED = ["learned", "stars", "recent", "due", "day", "again"];
  function exportFile() {
    var data = {}, a = make("a"), d = new Date();
    MOVED.forEach(function (k) { data[k] = read(k); });
    a.href = URL.createObjectURL(new Blob([JSON.stringify({ app: "stm32", version: 1, data: data }, null, 1)], { type: "application/json" }));
    a.download = "stm32-progress-" + [d.getFullYear(), d.getMonth() + 1, d.getDate()].map(function (n) { return ("0" + n).slice(-2 - 2 * (n > 99)); }).join("-") + ".json";
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(function () { URL.revokeObjectURL(a.href); }, 10000);
    $("move-msg").textContent = "فایل پیشرفت ذخیره شد.";
  }
  /* joins the file with what is here: nothing is lost, and the newer answer wins */
  function importText(text) {
    var file = JSON.parse(text), num = function (n) { return typeof n === "number" && isFinite(n); };
    if (!file || file.app !== "stm32" || !file.data) throw new Error("not our file");
    var ready = MOVED.map(function (key) {
      var here = read(key), there = file.data[key];
      if (!there || typeof there !== "object") return [key, here];
      if (key === "day") {
        if (num(there.d) && num(there.n) && (!(here.d >= there.d) || (here.d === there.d && here.n < there.n))) here = { d: there.d, n: there.n };
        return [key, here];
      }
      Object.keys(there).forEach(function (id) {
        var v = there[id], old = here[id];
        if (!/^[\w-]+\/\w+(#\d+)?$/.test(id)) return;
        if (key === "due") { if (Array.isArray(v) && v.length === 3 && v.every(num) && (!old || v[2] > old[2])) here[id] = v; }
        else if (num(v) && !(old >= v)) here[id] = v;
      });
      return [key, here];
    });
    return ready.every(function (x) { return write(x[0], x[1]); });
  }
  function moving() {
    var input = $("import-file"), msg = $("move-msg");
    $("export").onclick = exportFile;
    $("import").onclick = function () { input.click(); };
    input.onchange = function () {
      var f = input.files[0], r = new FileReader();
      if (!f) return;
      r.onload = function () {
        try {
          if (importText(r.result)) msg.textContent = "پیشرفت اضافه شد: " + fa(Object.keys(read("learned")).length) + " درس یاد گرفته.";
        } catch (e) { msg.textContent = "این فایلِ پیشرفتِ این سایت نیست. چیزی عوض نشد."; }
        input.value = "";
        start();
      };
      r.onerror = function () { msg.textContent = "فایل باز نشد."; };
      r.readAsText(f);
    };
  }

  function lessonPage() {
    var b = $("learned"), off = $("unlearn"), star = $("star"), id = b.dataset.lesson, next = b.dataset.next, label = b.textContent;
    function show() {
      var on = !!read("learned")[id], starred = !!read("stars")[id];
      b.textContent = !on ? label : next ? "درس بعدی" : "یاد گرفتی";
      b.disabled = on && !next;
      off.hidden = !on;
      star.setAttribute("aria-pressed", starred);
      star.querySelector("span").textContent = starred ? "ستاره‌دار" : "ستاره";
      showProgress();
    }
    b.onclick = function () {
      if (!read("learned")[id] && !change("learned", id, true)) return;
      if (next) location.href = next; else { show(); off.focus(); }
    };
    off.onclick = function () { change("learned", id, false); show(); b.focus(); };
    star.onclick = function () { change("stars", id, !read("stars")[id]); show(); };
    b.refresh = show;
    show();
    var recent = read("recent");
    recent[id] = Date.now();
    Object.keys(recent).sort(function (x, y) { return recent[y] - recent[x]; }).slice(20).forEach(function (k) { delete recent[k]; });
    write("recent", recent, true);
    /* bring the current lesson into view in the side list */
    var side = $("lessons"), cur = side.querySelector("[aria-current]");
    if (cur) side.scrollTop = cur.offsetTop - side.clientHeight / 2;
  }

  /* one exercise with its hidden solution and the two answers */
  function exerciseCard(box, key, answered) {
    var m = key.match(/^(.+)\/(.+)#(\d+)$/), les = lessonOf(m[1], m[2]);
    box.dataset.key = key;
    load("ex-" + m[1] + ".js").then(function () {
      if (box.dataset.key !== key) return;
      var data = window.SITE_EX[m[1]][m[2] + "#" + m[3]], a = make("a"), from = make("p", "from"), doc = make("div", "doc");
      box.textContent = "";
      a.append(bdi(SITE.books[m[1]].t), "، ", bdi(les[1] + "."), " ", bdi(les[2]));
      a.href = m[1] + "/" + m[2] + ".html";
      from.append(a);
      doc.innerHTML = data[0];                             /* our own generated files */
      doc.append(make("p", "hint ask", data[1] ? "اول خودت حلش کن، بعد راه‌حل رو باز کن." : "خودت حلش کن. این تمرین توی کتاب راه‌حل جدا نداره."));
      if (data[1]) {
        if (data[2]) doc.append(make("p", "hint", "این راه‌حل برای چند تمرین پشت سر همه."));
        var btn = make("button", "solbtn", "نمایش راه‌حل");
        btn.type = "button";
        btn.setAttribute("aria-expanded", "false");
        doc.append(btn);
        doc.insertAdjacentHTML("beforeend", data[1]);
      }
      var row = make("div", "answer"), yes = make("button", "btn", "بلد بودم"), no = make("button", "btn", "دوباره ببینم");
      yes.type = no.type = "button";
      yes.onclick = function () { answered(true); };
      no.onclick = function () { answered(false); };
      row.append(yes, no);
      box.append(from, doc, row);
    }, function () { box.textContent = "فایل تمرین‌ها باز نشد."; });
  }

  function review() {
    var card = $("rv-card"), any = $("rv-any"), select = $("rv-book"), go = $("rv-start"), seen = {}, last = null, running = false;
    function clear(box) { box.textContent = ""; delete box.dataset.key; }
    function head() {
      var n = todayList().length;
      $("rv-today").textContent = running && n ? "تمرین " + fa(doneToday() + 1) + " از " + fa(doneToday() + n) : todayText();
      go.hidden = !n || running;
      var all = exercises(select.value).length;
      $("rv-count").textContent = all ? fa(all) + " تمرین از درس‌هایی که یاد گرفتی" : "";
    }
    function nextToday() {
      var key = todayList()[0];
      running = !!key;
      head();
      if (!key) { clear(card); return; }
      exerciseCard(card, key, function (knew) {
        answer(key, knew, true);
        nextToday();
        $("today-box").scrollIntoView();
        card.focus({ preventScroll: true });
      });
    }
    function random() {
      var list = exercises(select.value);
      clear(any);
      if (!list.length) {
        any.append(make("p", "hint", Object.keys(read("learned")).length
          ? "درس‌هایی که یاد گرفتی اینجا تمرینی ندارن." : "هنوز هیچ درسی رو «یاد گرفتم» نزدی."));
        return;
      }
      var fresh = list.filter(function (k) { return !seen[k]; });
      if (!fresh.length) {                                /* all seen: start again, but not with the last one */
        seen = {};
        fresh = list.filter(function (k) { return k !== last || list.length === 1; });
      }
      var key = last = fresh[Math.floor(Math.random() * fresh.length)];
      seen[key] = true;
      $("rv-next").textContent = "یکی دیگه";
      exerciseCard(any, key, function (knew) {
        answer(key, knew, false);
        if (card.dataset.key === key) nextToday(); else head();
        random();
        $("h-ex").scrollIntoView();
        any.focus({ preventScroll: true });
      });
    }
    go.onclick = nextToday;
    $("rv-next").onclick = random;
    select.onchange = function () { head(); if (any.dataset.key || any.children.length) random(); };
    review.refresh = head;
    if (location.hash === "#start") nextToday(); else head();
  }

  function work() {
    function shelf(id, key, max, empty) {
      var box = $(id), list = newest(key).slice(0, max);
      box.textContent = "";
      list.forEach(function (k) { var li = make("li"); li.append(lessonLink(k)); box.append(li); });
      if (!list.length) box.append(make("li", "meta", empty));
    }
    work.refresh = function () {
      shelf("wk-stars", "stars", 100, "روی «ستاره» بالای هر درس بزن تا اینجا بیاد.");
      shelf("wk-recent", "recent", 6, "هنوز درسی باز نکردی.");
    };
    var q = $("wk-q"), topic = $("wk-topic"), cb = $("wk-cb"), code = $("wk-code"), box = $("wk-results"), timer;
    function pass(d) {
      return (!topic.value || d.topic === topic.value) && (!cb.checked || d.cb) && (!code.checked || d.code);
    }
    function update() {
      var on = !!q.value.trim();
      $("wk-found").hidden = !on;
      $("wk-lists").hidden = on;
      if (on) search(box, q.value, pass);
    }
    function changed() {                                  /* the address keeps the search for Back and bookmarks */
      var p = new URLSearchParams();
      if (q.value.trim()) p.set("q", q.value);
      if (topic.value) p.set("topic", topic.value);
      if (cb.checked) p.set("codebooks", 1);
      if (code.checked) p.set("code", 1);
      history.replaceState(null, "", "#" + p);
      update();
    }
    var old = new URLSearchParams(location.hash.slice(1));
    q.value = old.get("q") || "";
    topic.value = old.get("topic") || "";
    if (topic.selectedIndex < 0) topic.value = "";
    cb.checked = old.has("codebooks");
    code.checked = old.has("code");
    q.oninput = function () { clearTimeout(timer); timer = setTimeout(changed, 80); };
    topic.onchange = cb.onchange = code.onchange = changed;
    arrows(q, box);
    update();
    if (matchMedia("(hover: hover)").matches) q.focus({ preventScroll: true });
    load("search.js").catch(function () {});
  }

  function start() {
    showProgress();
    if (PAGE === "home") home();
    if (PAGE === "zero") zero();
    if (PAGE === "book" && $("continue") && !goOn(keys($("continue").dataset.book))) {
      $("continue").textContent = "تموم شد، برو به مسیر";
      $("continue").href = "../learn.html";
    }
    if ($("learned") && $("learned").refresh) $("learned").refresh();
    if (review.refresh) review.refresh();
    if (work.refresh) work.refresh();
  }
  if (PAGE === "home") moving();
  if (PAGE === "lesson") { onCourse(); lessonPage(); }
  if (PAGE === "review") review();
  if (PAGE === "work") work();
  if ($("print")) $("print").onclick = function () { window.print(); };
  start();
  /* another tab changed something, or the browser's Back showed an old copy of the page */
  window.addEventListener("storage", start);
  window.addEventListener("pageshow", function (e) { if (e.persisted) start(); });
  if (document.fonts && document.fonts.ready && location.hash) document.fonts.ready.then(reveal);
  reveal();
})();
