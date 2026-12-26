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

  /* ---------- storage: {"uart/sA1": time} and {"uart/sA1#1": time} */
  function read(key) {
    try { return JSON.parse(localStorage.getItem("stm32." + key)) || {}; } catch (e) { return {}; }
  }
  function change(key, id, on) {
    var data = read(key);
    if (on) data[id] = Date.now(); else delete data[id];
    try { localStorage.setItem("stm32." + key, JSON.stringify(data)); }
    catch (e) { alert("مرورگر اجازه‌ی ذخیره نمی‌ده؛ علامت‌ها نمی‌مونن."); }
  }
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
  function keys(slug) { return SITE.books[slug].l.map(function (x) { return slug + "/" + x[0]; }); }
  function showProgress() {
    var done = read("learned");
    all(".prog").forEach(function (p) {
      var list = p.dataset.book ? keys(p.dataset.book)
        : [].concat.apply([], SITE.stages[p.dataset.stage - 1].map(keys));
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

  /* next lesson: the first one not learned after the latest one marked, else the first of all */
  function nextLesson() {
    var done = read("learned"), last = -1, time = 0;
    var path = [].concat.apply([], [].concat.apply([], SITE.stages).map(keys));
    path.forEach(function (k, i) { if (done[k] > time) { time = done[k]; last = i; } });
    var open = function (k) { return !done[k]; };
    return path.slice(last + 1).find(open) || path.find(open);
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
    if (!el || !el.closest(".doc,.cheat") || el.matches(".sec")) return;
    var sol = el.closest(".solution"), more = el.closest(".more");
    if (more) sol = more.previousElementSibling;
    if (sol) toggleSolution(sol.previousElementSibling, true);
    if (parts[1]) el = all(".ln", el)[parts[1] - 1] || el;
    all(".hit-line,.hit-box").forEach(function (x) { x.classList.remove("hit-line", "hit-box"); });
    el.classList.add(el.matches("svg,pre,.ide") ? "hit-box" : "hit-line");
    var box = el.getBoundingClientRect();
    window.scrollTo(0, window.scrollY + box.top - window.innerHeight * .3);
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
  function tokens(q) { return norm(q).split(/\s+/).filter(Boolean); }

  var docs = null;
  function buildIndex() {
    if (docs) return;
    docs = window.SITE_INDEX.map(function (d) {
      var isLesson = d[0] === "l", les = isLesson && lessonOf(d[1], d[2]);
      var title = isLesson ? les[2] : SITE.cheats[d[1]];
      var blocks = [["t", "", title]].concat(d[3]);
      return {
        book: isLesson ? SITE.books[d[1]].t : "برگه‌ی تقلب", title: title, number: isLesson ? les[1] : "",
        slug: d[1], cb: isLesson && SITE.books[d[1]].cb, code: !isLesson || les[3],
        topic: d[1].replace(/-codebook$/, ""),
        url: isLesson ? d[1] + "/" + d[2] + ".html" : "cheat/" + d[1] + ".html",
        bookNorm: norm(isLesson ? SITE.books[d[1]].t + " " + les[1] : ""),
        blocks: blocks.map(function (b) { return { kind: b[0], at: b[1], raw: b[2], text: norm(b[2]) }; })
      };
    });
    Object.keys(SITE.books).forEach(function (slug) {
      var b = SITE.books[slug];
      docs.push({
        book: "کتاب", title: b.t, number: "", slug: slug, cb: b.cb, code: true, url: slug + "/index.html",
        topic: slug.replace(/-codebook$/, ""), bookNorm: "", blocks: [{ kind: "t", at: "", raw: b.t, text: norm(b.t) }]
      });
    });
  }
  /* title, then problem, then text, then code */
  var TIER = { t: 4, p: 3, x: 2, r: 2, c: 1 };
  function wordStart(text, tok) {
    for (var i = text.indexOf(tok); i >= 0; i = text.indexOf(tok, i + 1)) {
      if (i === 0 || !/[0-9a-z\u0600-\u06ff]/.test(text[i - 1])) return true;
    }
    return false;
  }
  function find(q, pass) {
    var toks = tokens(q), phrase = toks.join(" "), out = [];
    if (!toks.length) return out;
    docs.forEach(function (d, order) {
      if (pass && !pass(d)) return;
      var full = [], best = toks.map(function () { return null; });
      d.blocks.forEach(function (b) {
        var hits = 0;
        toks.forEach(function (t, i) {
          if (b.text.indexOf(t) < 0) return;
          hits++;
          if (!best[i] || TIER[b.kind] > TIER[best[i].kind]) best[i] = b;
        });
        if (hits === toks.length) {
          var s = TIER[b.kind] * 1000 + (toks.length > 1 && b.text.indexOf(phrase) >= 0 ? 300 : 0)
            + (toks.every(function (t) { return wordStart(b.text, t); }) ? 200 : 0);
          full.push({ b: b, s: s });
        }
      });
      if (full.length) {
        full.sort(function (x, y) { return y.s - x.s; });
        out.push({ d: d, order: order, s: full[0].s + Math.min(full.length, 50), lines: full.map(function (f) { return f.b; }) });
        return;
      }
      /* the words are spread over the lesson; the book's name may give some of them */
      var found = best.filter(Boolean);
      if (!found.length || !toks.every(function (t, i) { return best[i] || d.bookNorm.indexOf(t) >= 0; })) return;
      var low = Math.min.apply(null, found.map(function (b) { return TIER[b.kind]; }));
      out.push({ d: d, order: order, s: low * 1000 - 500 + 10 * found.length,
        lines: found.filter(function (b, i) { return found.indexOf(b) === i; }) });
    });
    return out.sort(function (a, b) { return b.s - a.s || a.order - b.order; });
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

  function showResults(box, q, pass, max) {
    box.textContent = "";
    var toks = tokens(q);
    if (!toks.length) return;
    var list = find(q, pass), limit = max || 40;
    box.append(make("p", "meta", list.length ? fa(list.length) + " نتیجه" : "چیزی پیدا نشد."));
    list.slice(0, limit).forEach(function (r) {
      var item = make("div", "res"), head = make("a");
      head.href = ROOT + r.d.url;
      if (r.d.number) head.append(bdi(r.d.number + "."), " ");
      head.append(marked(r.d.title, toks), make("small", "", r.d.book));
      item.append(head);
      var lines = r.lines.filter(function (b) { return b.kind !== "t"; }), seen = {}, shown = 0;
      lines.forEach(function (b) {
        if (shown === 3 || seen[b.raw]) return;
        seen[b.raw] = true; shown++;
        var a = make("a", "line" + (b.kind === "c" ? " code" : ""));
        a.href = ROOT + r.d.url + (b.at ? "#" + b.at : "");
        a.append(marked(b.raw, toks, b.kind === "c"));
        item.append(a);
      });
      if (lines[0] && lines[0].at) head.href += "#" + lines[0].at;
      if (r.lines[0].kind === "t") head.href = ROOT + r.d.url;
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
  document.addEventListener("keydown", function (e) {
    if (e.ctrlKey || e.metaKey || e.altKey || e.shiftKey || (e.key !== "/" && e.code !== "Slash")) return;
    if (e.target.closest && e.target.closest("input,textarea,select")) return;
    e.preventDefault();
    openSearch();
  });

  /* ---------- pages */
  function home() {
    var k = nextLesson(), a = $("continue"), label = $("next-label");
    if (!k) { label.textContent = "همه‌ی درس‌ها رو یاد گرفتی."; a.textContent = "مرور کن"; a.href = "review.html"; return; }
    var p = k.split("/"), les = lessonOf(p[0], p[1]);
    label.textContent = "";
    label.append(bdi(les[1] + "."), " ", bdi(les[2]));
    label.prepend(make("small", "", SITE.books[p[0]].t));
    a.href = k + ".html";
  }

  function lessonPage() {
    var b = $("learned"), id = b.dataset.lesson;
    function show() {
      var on = !!read("learned")[id];
      b.setAttribute("aria-pressed", on);
      b.textContent = on ? "یاد گرفتم ✓" : "یاد گرفتم";
      b.title = on ? "برای برداشتن علامت دوباره بزن" : "";
      showProgress();
    }
    b.onclick = function () { change("learned", id, !read("learned")[id]); show(); };
    b.refresh = show;
    show();
    /* bring the current lesson into view in the side list */
    var side = $("lessons"), cur = side.querySelector("[aria-current]");
    if (cur) side.scrollTop = cur.offsetTop - side.clientHeight / 2;
  }

  function review() {
    var card = $("rv-card"), select = $("rv-book"), seen = {}, current = null;
    function pool() {
      var out = [];
      Object.keys(read("learned")).forEach(function (k) {
        var p = k.split("/"), les = lessonOf(p[0], p[1]);
        if (!les || (select.value && select.value !== p[0])) return;
        les[4].forEach(function (t, i) { out.push(k + "#" + (i + 1)); });
      });
      return out;
    }
    function count() {
      var n = pool().length;
      $("rv-count").textContent = n ? fa(n) + " تمرین از درس‌هایی که یاد گرفتی" : "";
      return n;
    }
    function titleOf(key) {
      var m = key.match(/^(.+)\/(.+)#(\d+)$/), les = m && lessonOf(m[1], m[2]);
      return les && les[4][m[3] - 1] && { slug: m[1], id: m[2], n: m[3], les: les, title: les[4][m[3] - 1] };
    }
    function show(key) {
      var x = titleOf(key);
      current = key;
      load("ex-" + x.slug + ".js").then(function () {
        if (current !== key) return;
        var data = window.SITE_EX[x.slug][x.id + "#" + x.n];
        card.textContent = "";
        var from = make("p", "crumb"), a = make("a");
        a.append(bdi(SITE.books[x.slug].t), "، ", bdi(x.les[1] + "."), " ", bdi(x.les[2]));
        a.href = x.slug + "/" + x.id + ".html";
        from.append(a);
        var doc = make("div", "doc");
        doc.innerHTML = data[0];                         /* our own generated files */
        if (data[1]) {
          if (data[2]) doc.append(make("p", "hint", "این راه‌حل برای چند تمرین پشت سر همه."));
          var btn = make("button", "solbtn", "نمایش راه‌حل");
          btn.type = "button";
          btn.setAttribute("aria-expanded", "false");
          doc.append(btn);
          doc.insertAdjacentHTML("beforeend", data[1]);
        } else doc.append(make("p", "hint", "این تمرین توی کتاب راه‌حل جدا نداره."));
        var row = make("div", "answer"), yes = make("button", "btn", "بلد بودم"), no = make("button", "btn", "دوباره ببینم");
        yes.type = no.type = "button";
        yes.onclick = function () { change("again", key, false); next(); };
        no.onclick = function () { change("again", key, true); next(); };
        row.append(yes, no);
        card.append(from, doc, row);
      }, function () { card.textContent = "فایل تمرین‌ها باز نشد."; });
    }
    function next() {
      again();
      var list = pool();
      current = null;
      if (!list.length) {
        card.textContent = "";
        var p = make("p", "hint", Object.keys(read("learned")).length
          ? "درس‌هایی که یاد گرفتی اینجا تمرینی ندارن. " : "هنوز هیچ درسی رو «یاد گرفتم» نزدی. "), a = make("a", "", "برو به یادگیری");
        a.href = "learn.html";
        p.append(a);
        card.append(p);
        return;
      }
      var fresh = list.filter(function (k) { return !seen[k]; });
      if (!fresh.length) {                                /* all seen: start again, but not with the last one */
        var last = seen.last;
        seen = {};
        fresh = list.filter(function (k) { return k !== last || list.length === 1; });
      }
      var key = fresh[Math.floor(Math.random() * fresh.length)];
      seen[key] = true;
      seen.last = key;
      $("rv-next").textContent = "یکی دیگه";
      show(key);
    }
    function again() {
      var box = $("again"), data = read("again");
      box.textContent = "";
      Object.keys(data).sort(function (a, b) { return data[b] - data[a]; }).forEach(function (key) {
        var x = titleOf(key);
        if (!x) return;
        var li = make("li"), a = make("a", "", x.title), go = make("button", "btn", "تمرین کن"), off = make("button", "btn", "بردار");
        a.href = x.slug + "/" + x.id + ".html";
        go.type = off.type = "button";
        go.onclick = function () { show(key); $("h-ex").scrollIntoView(); };
        off.onclick = function () { change("again", key, false); again(); };
        var where = make("span", "meta");
        where.append(bdi(SITE.books[x.slug].t), "، ", bdi(x.les[2]));
        li.append(a, where, go, off);
        box.append(li);
      });
      if (!box.children.length) box.append(make("li", "meta", "چیزی اینجا نیست."));
    }
    $("rv-next").onclick = next;
    select.onchange = function () { count(); if (current || card.children.length) next(); };
    count();
    again();
    review.refresh = function () { count(); again(); };
  }

  function work() {
    var q = $("wk-q"), topic = $("wk-topic"), cb = $("wk-cb"), code = $("wk-code"), box = $("wk-results"), timer;
    function pass(d) {
      return (!topic.value || d.topic === topic.value) && (!cb.checked || d.cb) && (!code.checked || d.code);
    }
    function update() {
      var on = !!q.value.trim(), any = false;
      box.hidden = !on;
      $("wk-lists").hidden = on;
      if (on) return search(box, q.value, pass);
      all(".topic").forEach(function (s) {
        var ok = (!topic.value || s.dataset.topic === topic.value) && (!cb.checked || s.dataset.cb === "1"), n = 0;
        all("li", s).forEach(function (li) {
          li.hidden = !ok || (code.checked && li.dataset.code !== "1");
          if (!li.hidden) n++;
        });
        s.hidden = !n;
        any = any || n > 0;
      });
      $("wk-none").hidden = any;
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
    if ($("learned") && $("learned").refresh) $("learned").refresh();
    if (review.refresh) review.refresh();
  }
  if (PAGE === "lesson") lessonPage();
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
