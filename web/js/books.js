// Books (the UI build of 26 Nov 2026, from the drawn screens 06 and 07): a new book in three steps (the story and its
// characters, how you want to write, start), and a book in three columns: its chapters, the chapter you're reading or
// Gemma is writing (live), and the chapter's plan. Webtoon is a panel editor. Nothing from before is gone.
"use strict";

SCREENS.books = async (c, arg) => {
  if (!arg && state.lastBook) return show("book", state.lastBook);   // Books in the menu: back to the book you were in
  const books = await api("books");
  if ((arg && arg.new) || !books.length) return newBook(c, !books.length);
  setCrumbs(["Books"]);
  c.append(h("div", { class: "pagehead" }, h("h2", {}, "Books"), h("button", { class: "btn primary", onclick: () => show("books", { new: true }) }, "+ New book")),
    h("div", { class: "pgrid" }, books.map((b) => projectCard(b, (p) => show("book", p.id)))));
};

// ------------------------------------------------------------------ a new book: three steps
const WAYS = [["gemma", "✎", "Gemma plans it, I check", "Gemma writes a short plan from what it's about; you check it, then she writes."],
  ["webtoon", "▦", "Webtoon only", "Gemma writes a script (scenes and lines) instead of prose, straight to panels."],
  ["mine", "⌨", "I write it myself", "Type or paste your chapters; Gemma keeps the notes."],
  ["import", "⇪", "Bring in a book I have", "One Word, text or PDF file. You check the chapter list before anything is read."]];
async function newBook(c, first) {
  const nb = state.newBook || (state.newBook = { step: 1, title: "", about: "", chars: [], way: "gemma" });
  setCrumbs([["Books", () => show("books")], "New book"]);
  const chars = (await shared("characters")).filter((x) => x.state === "ready" || x.picture);
  const go = (step) => { nb.step = step; show("books", { new: true }); };
  const stepper = h("div", { class: "steps3" }, [[1, "The story and characters"], [2, "How you want to write"], [3, "Start"]].flatMap(([n, label], k) => [
    k ? h("span", { class: "arrow", "aria-hidden": "true" }) : null,
    h("span", { class: "step3" + (nb.step === n ? " on" : nb.step > n ? " done" : "") }, h("span", { class: "n" }, nb.step > n ? "✓" : String(n)), label)]));
  const body = h("section", { class: "card" });
  c.append(h("div", { class: "row between" }, h("h2", {}, first ? "Your first book" : "A new book"), !first ? h("button", { class: "btn ghost", onclick: () => { state.newBook = null; show("books"); } }, "Cancel") : null), stepper, body);
  if (nb.step === 1) {
    const title = h("input", { "aria-label": "Title", placeholder: "Title, for example Harbour Lights", value: nb.title, class: "wide" });
    const about = h("textarea", { rows: 4, "aria-label": "What it's about", placeholder: "What it's about, in a few sentences: who, where, what goes wrong" });
    about.value = nb.about;
    const keep = () => { nb.title = title.value.trim(); nb.about = about.value.trim(); };
    const picked = new Set(nb.chars);
    const grid = h("div", { class: "charcards" }, chars.map((x) => { const b = h("button", { class: "charcard" + (picked.has(x.id) ? " on" : ""), "aria-pressed": String(picked.has(x.id)),
      onclick: () => { picked.has(x.id) ? picked.delete(x.id) : picked.add(x.id); nb.chars = [...picked]; b.classList.toggle("on"); b.setAttribute("aria-pressed", String(picked.has(x.id))); } },
      h("img", { src: `/api/library/${x.id}/image`, alt: "", onerror: (e) => e.target.remove() }), h("span", { class: "shade" }), h("span", { class: "name" }, x.name), h("span", { class: "tick" }, "✓")); return b; }),
      h("button", { class: "charcard new", onclick: () => { keep(); state.home = { ...(state.home || {}), type: "Character", chosen: {} }; show("home"); toast("Make the character here; it's ready for your book after."); } },
        h("span", { class: "plus" }, "+"), "New character"));
    body.append(h("label", { class: "field" }, h("strong", {}, "Title"), title), h("label", { class: "field" }, h("strong", {}, "What it's about"), about),
      h("h3", {}, "Add your characters"), h("p", { class: "muted small" }, "Optional. Gemma also finds the ones your story names."), grid,
      h("div", { class: "row between" }, h("span"), h("button", { class: "btn primary", onclick: () => { keep(); if (!nb.title) { title.focus(); toast("Give the book a title."); return; } go(2); } }, "Next")));
    title.focus();
  } else if (nb.step === 2) {
    body.append(h("h3", {}, "How do you want to write?"),
      h("div", { class: "waycards" }, WAYS.slice(0, 3).map(([k, ic, t, l]) => h("button", { class: "waycard" + (nb.way === k ? " on" : ""), onclick: () => { nb.way = k; go(2); } },
        h("span", { class: "big", "aria-hidden": "true" }, ic), h("strong", {}, t), h("span", { class: "muted small" }, l)))),
      h("button", { class: "linkbtn small" + (nb.way === "import" ? " on" : ""), onclick: () => { nb.way = "import"; go(3); } }, "Or bring in a book you already have (Word, text or PDF)"),
      h("div", { class: "row between" }, h("button", { class: "btn ghost", onclick: () => go(1) }, "Back"), h("button", { class: "btn primary", onclick: () => go(3) }, "Next")));
  } else {
    const way = WAYS.find((w) => w[0] === nb.way) || WAYS[0];
    const t = await estimates();
    const chosen = chars.filter((x) => nb.chars.includes(x.id));
    const start = async (file) => {
      if ((nb.way === "gemma" || nb.way === "webtoon") && !nb.about) { toast("Say what it's about first, so Gemma can plan it."); return go(1); }
      const r = await api("books", { title: nb.title, about: nb.about, how: nb.way, characters: nb.chars });
      state.newBook = null; await refreshProjects();
      if (file) { const up = (await uploadFiles([file], { project: r.id, purpose: "import" }))[0]; if (up) await api(`books/${r.id}/import/split`, { path: up.path }); }
      if (r.job) { toast("Gemma is planning your book. You can keep working."); await refreshJobs(); }
      show("book", { id: r.id, tab: nb.way === "webtoon" ? "chapters" : "chapters", start: nb.way === "mine" ? "mine" : undefined });
    };
    body.append(h("h3", {}, nb.title),
      nb.about ? h("p", {}, nb.about) : h("p", { class: "muted" }, "No description yet."),
      chosen.length ? h("div", { class: "facestrip" }, h("span", { class: "lab" }, "With"), chosen.map((x) => h("span", { class: "facebtn" },
        h("span", { class: "av" }, h("img", { src: `/api/library/${x.id}/image`, alt: "" })), h("span", { class: "nm" }, x.name)))) : null,
      h("p", { class: "muted small" }, `${way[2]}. ${way[3]}`),
      nb.way === "import"
        ? h("div", { class: "row between" }, h("button", { class: "btn ghost", onclick: () => go(2) }, "Back"), filePicker("Choose the book file…", ".docx,.txt,.md,.pdf", (files) => start(files[0])))
        : h("div", { class: "row between" }, h("button", { class: "btn ghost", onclick: () => go(2) }, "Back"),
          h("div", { class: "makego" }, h("button", { class: "btn primary", onclick: () => start() }, "Start the book"),
            h("span", { class: "muted small" }, nb.way === "mine" ? "Opens your first chapter" : `Gemma's plan: ${minutes(t.plan || 90)}`))));
    if (nb.way === "import") body.querySelector(".filepick .btn")?.classList.add("primary");
  }
}

// ------------------------------------------------------------------ one book: tabs, then three columns
const BOOK_TABS = [["chapters", "Chapters"], ["cast", "Characters"], ["notes", "Story notes"], ["webtoon", "Webtoon"], ["rules", "Writing rules"], ["things", "Pictures and clips"]];

SCREENS.book = async (c, arg) => {
  const pid = (arg && arg.id) || arg || state.lastBook;
  if (!pid || typeof pid !== "string") return show("books");
  let b;
  try { b = await api(`books/${pid}`); } catch (e) { state.lastBook = null; return show("books"); }
  state.lastBook = pid;   // Books in the menu brings you back here (a click-through of 26 Nov 2026: it went to the list)
  const tab = (arg && arg.tab) || state.bookTab || "chapters";
  state.bookTab = tab;
  const B = `books/${pid}`;
  const go = (t, extra = {}) => show("book", { id: pid, tab: t, ...extra });
  const n = arg && arg.chapter;
  setCrumbs([["Books", () => { state.lastBook = null; show("books"); }], [b.project.name, () => go("chapters")], n ? `Chapter ${n}` : (BOOK_TABS.find((x) => x[0] === tab) || [0, ""])[1]]);
  const more = h("details", { class: "menu" }, h("summary", { class: "btn ghost", "aria-label": `More for ${b.project.name}` }, "⋯"), h("div", { class: "menubody card" },
    h("button", { class: "btn ghost", onclick: async () => { const r = await api(`${B}/export`, { format: "word" }); toast("Saved as a Word file.", { action: { label: "Show in folder", run: () => openFolder(r.path) } }); } }, "Save as Word"),
    h("button", { class: "btn ghost", onclick: async () => { const r = await api(`${B}/export`, { format: "pdf" }); toast("Saved as a PDF.", { action: { label: "Show in folder", run: () => openFolder(r.path) } }); } }, "Save as PDF"),
    h("button", { class: "btn ghost", onclick: () => { setProject(pid); toast(`New things from Home land in ${b.project.name} now.`); } }, "Save new things here"),
    h("button", { class: "btn ghost", disabled: true, title: "Coming later" }, "Make a video (later)"),
    h("button", { class: "btn ghost", onclick: () => show("project", pid) }, "Everything in this book's folder"),
    h("button", { class: "btn danger-ghost", onclick: () => deleteBook(b) }, "Delete the book…")));
  c.append(h("div", { class: "row between" }, h("div", { class: "tabsline", role: "tablist" }, BOOK_TABS.map(([k, l]) => h("button", { class: k === tab ? "on" : "", role: "tab", "aria-selected": String(k === tab), onclick: () => go(k) }, l))), more));
  const body = h("div", { class: "screen" });
  c.append(body);
  const fn = { chapters: bookChapters, notes: bookNotes, cast: bookCast, webtoon: bookWebtoon, rules: bookRules, things: bookThings }[tab] || bookChapters;
  onJobsChanged = () => {};
  fn(body, b, pid, B, go, arg || {});
};

// Delete the book: right here, like a project (a click-through of 26 Nov 2026: it only opened the folder page)
async function deleteBook(b) {
  const typed = h("input", { "aria-label": "Type the book's name", placeholder: b.project.name });
  let close;
  close = dialog(h("div", { class: "card dangerbox" }, h("h3", {}, `Delete ${b.project.name}?`),
    h("p", {}, `Its ${plural(b.chapters.length, "chapter", "chapters")}, notes and everything made for it go to Recently deleted for 3 days, then they're gone. Shared characters stay.`),
    h("label", { class: "field" }, h("strong", {}, "Type the book's name to delete it"), typed),
    h("div", { class: "row" }, h("button", { class: "btn danger", onclick: async () => {
      try { await api(`projects/${b.project.id}/delete`, { name: typed.value }); } catch (e) { return typed.focus(); }
      close(); if (state.project === b.project.id) setProject(null); state.lastBook = null; await refreshProjects();
      toast(`${b.project.name} is in Recently deleted for 3 days.`, { undo: true, action: { label: "Undo", run: async () => { await api(`projects/${b.project.id}/restore`, {}); await refreshProjects(); show("book", b.project.id); } } });
      show("books"); } }, "Delete it"), h("button", { class: "btn ghost", onclick: () => close() }, "Cancel"))), typed);
}

// ------------------------------------------------------------------ chapters: contents, the page, the chapter's plan
async function bookChapters(body, b, pid, B, go, arg) {
  if (b.import_pending) return importCheck(body, pid, B, go);
  if (arg.start === "mine") return writeMine(body, B, go);
  if (arg.start === "import") {
    body.append(h("section", { class: "card" }, h("h3", {}, "Bring in a book"), h("p", { class: "muted small" }, "One file: Word (.docx), text or PDF. Nothing is read by Gemma until you've checked the chapter list."),
      filePicker("Choose the file…", ".docx,.txt,.md,.pdf", async (files) => { const up = (await uploadFiles(files, { project: pid, purpose: "import" }))[0];
        if (!up) return; await api(`${B}/import/split`, { path: up.path }); go("chapters"); })));
    return;
  }
  const beats = (b.outline || {}).beats || {};
  if (!b.plan.made && !b.chapters.length) await refreshJobs();   // a plan just started shows as being written
  const written = new Map(b.chapters.map((ch) => [ch.number, ch]));
  const planned = Object.keys(beats).map(Number).filter((k) => !written.has(k)).sort((x, y) => x - y);
  const planning = state.jobs.find((j) => j.project_id === pid && ["running", "queued"].includes(j.state) && /plan for the book/i.test(j.title));
  const nums = [...b.chapters.map((ch) => ch.number), ...planned].sort((x, y) => x - y);
  const open = arg.chapter || (b.chapters.filter((ch) => ch.written).slice(-1)[0] || {}).number || nums[0] || null;
  // the contents, with the open chapter lit (it lit chapter 1 while chapter 3 was open in the drawn screen)
  const contents = h("aside", { class: "contents" }, h("h3", {}, "Contents"),
    nums.length ? nums.map((k) => { const ch = written.get(k);
      const state0 = ch ? (ch.written ? "Written" : "Being written") : "Planned";
      const row = h("button", { class: "chaprow" + (k === open ? " on" : ""), "aria-current": k === open ? "true" : null, onclick: () => go("chapters", { chapter: k }) },
        h("span", {}, h("span", { class: "t1" }, `Chapter ${k}`), h("span", { class: "t2" }, ch && ch.title && !/^Chapter \d+$/.test(ch.title) ? ch.title : shortValue(beats[k] || "", 40) || "—")),
        h("span", { class: "badge" + (ch && ch.written ? " ok" : "") }, state0));
      if (ch && !ch.written && ch.scenes_total) { const bar = h("div", { class: "bar" }, h("span")); bar.firstChild.style.width = Math.round(100 * (ch.scenes_done || 0) / ch.scenes_total) + "%"; row.append(bar); }
      return row; })
      : h("p", { class: "muted small" }, planning ? "Gemma is writing the plan…" : "No chapters yet."),
    b.chapters.length > 1 ? details("Go back to an earlier chapter", h("p", { class: "muted small" }, "Removes every chapter after the one you pick and puts the story notes back as they were then. The removed chapters wait in Recently deleted for 3 days."),
      rewindRow(b, B, go)) : null);
  const page = h("section", { class: "pagecol" });
  const side = h("aside", { class: "planside" });
  body.append(h("div", { class: "bookgrid" }, contents, page, side));
  // the live line: what Gemma is writing now, with Stop
  const live = h("div");
  const drawLive = async () => {
    const fresh = await api(B, undefined, { quiet: true }).catch(() => null);
    const w = fresh && fresh.writing;
    if (!w) { live.replaceChildren(); return; }
    live.replaceChildren(h("div", { class: "writingline", role: "status" }, h("span", { class: "dot" }),
      h("span", { class: "grow" }, `Gemma is writing${w.note ? " · " + w.note.replace(/^Chapter \d+ · /, "") : ""}`),
      h("span", { class: "live-timer clockonly", "data-started": (state.jobs.find((j) => j.id === w.job) || {}).started || Date.now() / 1000 }, ""),
      h("button", { class: "btn quiet small", onclick: async () => { await api(`jobs/${w.job}/stop`, {}); toast("Stopped. What's written so far is kept."); refreshJobs(); } }, "Stop")));
  };
  onJobsChanged = () => { if (state.screen === "book" && state.lastBook === pid) { drawLive(); } };
  if (!b.plan.made && !b.chapters.length) {
    if (planning) page.append(h("h2", {}, "Gemma is writing a short plan"), h("p", { class: "muted" }, "World, tone, point of view, the first ten chapters and the characters your story names. It shows here when it's ready."),
      h("span", { class: "muted small live-timer", "data-started": planning.started || Date.now() / 1000 }));
    else page.append(h("h2", {}, "How do you want to start?"), h("div", { class: "waycards" },
      [["Gemma plans it", "A short plan from what it's about; you check it.", async () => { if (!b.premise) { toast("Say what it's about first, in Story notes."); return go("notes"); }
        const r = await api(`${B}/plan`, {}); started(r, "Gemma is planning"); watchJob(r.job, () => go("chapters"), { here: true }); go("chapters"); }],
       ["I write it myself", "Type or paste your chapters; Gemma keeps the notes.", () => go("chapters", { start: "mine" })],
       ["Bring in a book I have", "One Word, text or PDF file.", () => go("chapters", { start: "import" })]].map(([t, l, f]) => h("button", { class: "waycard", onclick: f }, h("strong", {}, t), h("span", { class: "muted small" }, l)))));
    if (planning) watchJob(planning.id, () => go("chapters"), { here: true });
    side.append(h("h3", {}, "The book"), b.premise ? h("p", { class: "small" }, b.premise) : h("p", { class: "muted small" }, "No description yet. Add one in Story notes."));
    return;
  }
  // the chapter's plan, beside the page
  const ch = open && written.has(open) ? await api(`${B}/chapters/${open}`).catch(() => null) : null;
  const castByName = Object.fromEntries((b.cast || []).map((x) => [x.name.toLowerCase(), x]));
  const faces = (names) => h("span", { class: "row" }, (names || []).slice(0, 3).map((nm) => { const x = castByName[String(nm).toLowerCase()];
    return x && x.library_id ? h("img", { class: "mini", src: `/api/library/${x.library_id}/image`, alt: nm, title: nm }) : null; }));
  side.append(h("h3", {}, open ? `Chapter ${open} plan` : "The plan"),
    b.plan.pov ? h("div", { class: "planfield" }, h("span", { class: "k" }, "Told by: "), b.plan.pov) : null,
    open && (ch ? ch.beat : beats[open]) ? h("div", { class: "planfield" }, h("span", { class: "k" }, "What happens: "), ch ? ch.beat : beats[open]) : null,
    ch && ch.plan.length ? [h("div", { class: "planfield" }, h("span", { class: "k" }, "Place: "), [...new Set(ch.plan.map((x) => x.location).filter(Boolean))].join(", ") || "—"),
      ch.plan.map((sc, k) => h("div", { class: "scenerow" }, h("span", { class: k < ch.scenes_done ? "ok" : "muted" }, k < ch.scenes_done ? "✓" : "○"),
        h("span", { class: "grow" }, `Scene ${k + 1}: ${shortValue(sc.beat, 60)}`), faces(sc.characters)))] : null);
  // what Gemma writes is what the plan holds (26 Nov 2026: the box went past the plan's 10 and Gemma planned on her own)
  const left = b.planned_left || 0, check = b.to_check || [];
  const note = h("input", { class: "wide", "aria-label": "What should happen (optional)", placeholder: "What should happen? (optional)" });
  const t = await estimates();
  const writing = state.jobs.find((j) => j.project_id === pid && ["running", "queued"].includes(j.state) && /^Write /.test(j.title));
  const planningNext = state.jobs.find((j) => j.project_id === pid && ["running", "queued"].includes(j.state) && /^Plan chapters /.test(j.title));
  if (planningNext) {
    side.append(h("p", { class: "muted small" }, `Gemma is planning ${planningNext.title.replace(/^Plan /, "")}. They show here for you to look at before any is written.`));
    watchJob(planningNext.id, () => go("chapters", { chapter: open }), { here: true });
  } else if (check.length) {
    const lines = check.map((k) => [k, h("textarea", { class: "wide", rows: 2, "aria-label": `Chapter ${k}` }, beats[k] || "")]);
    side.append(h("section", { class: "card accent" }, h("h4", {}, `Gemma's plan for chapters ${check[0]}–${check[check.length - 1]}`),
      h("p", { class: "muted small" }, "Change any line you like. Nothing is written until you keep them."),
      lines.map(([k, area]) => h("label", { class: "planline" }, h("span", { class: "k" }, `Chapter ${k}`), area)),
      h("div", { class: "row" }, h("button", { class: "btn primary", onclick: async () => {
        await api(`${B}/plan-next/keep`, { beats: Object.fromEntries(lines.map(([k, a]) => [k, a.value])) }); toast("Kept. Gemma writes from these."); go("chapters", { chapter: open }); } }, "Keep these chapters"),
        h("button", { class: "btn ghost", onclick: async () => { started(await api(`${B}/plan-next/again`, { count: check.length, note: note.value }), "Planning again"); go("chapters", { chapter: open }); } }, "Plan them again"))));
  } else if (!left && !writing) {
    side.append(h("p", { class: "muted small" }, b.chapters.length ? "Every planned chapter is written." : "No chapters are planned yet."), note,
      h("button", { class: "btn primary", onclick: async () => { started(await api(`${B}/plan-next`, { count: 10, note: note.value }), "Gemma is planning"); go("chapters", { chapter: open }); } }, "Plan the next 10 chapters"),
      h("span", { class: "muted small" }, "You see them before any is written."),
      h("div", { class: "row small" }, h("button", { class: "linkbtn", onclick: () => go("chapters", { start: "mine" }) }, "Write one myself"), "·",
        h("button", { class: "linkbtn", onclick: () => go("chapters", { start: "import" }) }, "Bring in more chapters")));
  } else {
    const count = h("input", { type: "number", min: 1, max: Math.max(1, left), value: 1, class: "num", "aria-label": "How many chapters" });
    const many = () => Math.max(1, Math.min(left, +count.value || 1));
    const write = async (ov) => { started(await api(`${B}/write`, { count: many(), note: note.value, overnight: ov }), "Writing"); go("chapters", { chapter: open }); };
    const time = h("span", { class: "muted small" }, minutes((t.chapter || 300) * many()));
    count.addEventListener("input", () => { if (+count.value > left) count.value = left; time.textContent = minutes((t.chapter || 300) * many()); });
    side.append(note, h("div", { class: "row small" }, "Chapters to write:", count, h("span", { class: "muted" }, `of ${left} planned`)),
      writing ? h("button", { class: "btn ghost", onclick: async () => { await api(`${B}/stop-after`, {}); toast("Gemma stops after the chapter she's writing now."); } }, "Stop after this chapter")
        : h("button", { class: "btn primary", onclick: () => write(false) }, b.mode === "script" ? "Write the script with Gemma" : "Write it with Gemma"),
      time, (t.chapter || 300) * many() > 300 && !writing ? h("button", { class: "linkbtn small", onclick: () => write(true) }, `Or overnight, from ${tonightAt()}`) : null,
      h("div", { class: "row small" }, h("button", { class: "linkbtn", onclick: () => go("chapters", { start: "mine" }) }, "Write one myself"), "·",
        h("button", { class: "linkbtn", onclick: () => go("chapters", { start: "import" }) }, "Bring in more chapters")));
  }
  // the page: the open chapter, scene by scene, with "Change this scene"; the plan when nothing is written yet
  if (ch && ch.written) chapterPage(page, B, open, ch, go, nums);
  else if (ch) page.append(h("h2", {}, `Chapter ${open}${ch.title && !/^Chapter \d+$/.test(ch.title) ? " — " + ch.title : ""}`),
    ch.scenes.filter(Boolean).map((sc) => h("div", { class: "prose" }, sc)), h("p", { class: "muted" }, "Gemma is writing this chapter; it fills in scene by scene."));
  else { page.append(h("h2", {}, open ? `Chapter ${open}` : "The plan"), b.plan.made ? planCard(b, B, go) : null); }
  page.append(live);
  drawLive();
  const search = h("input", { "aria-label": "Search the book", placeholder: "Search the whole book" });
  const found = h("ul", { class: "plainlist small" });
  search.addEventListener("keydown", async (e) => { if (e.key !== "Enter") return;
    const r = await api(`projects/${pid}/search?q=${encodeURIComponent(search.value)}`);
    found.replaceChildren(...(r.hits.length ? r.hits.map((x) => h("li", {}, h("button", { class: "linkbtn", onclick: () => go("chapters", { chapter: x.chapter }) }, `Chapter ${x.chapter}`), " ", x.snippet)) : [h("li", { class: "muted" }, "Nothing found.")])); });
  if (b.chapters.length > 1) contents.insertBefore(h("div", {}, h("label", { class: "cmdbox" }, search), found), contents.children[1]);
}

// one written chapter on the page: its scenes, "Change this scene" under each, Previous / Next
function chapterPage(page, B, n, ch, go, nums) {
  const at = nums.indexOf(n);
  page.append(h("div", { class: "row between" }, h("h2", {}, `Chapter ${n}${ch.title && !/^Chapter \d+$/.test(ch.title) ? " — " + ch.title : ""}`),
      h("div", { class: "row" }, at > 0 ? h("button", { class: "btn ghost small", onclick: () => go("chapters", { chapter: nums[at - 1] }) }, "‹ Previous") : null,
        at >= 0 && at < nums.length - 1 ? h("button", { class: "btn ghost small", onclick: () => go("chapters", { chapter: nums[at + 1] }) }, "Next ›") : null)),
    ch.changed_after_notes ? h("p", { class: "warn small" }, "The story notes don't know about the latest change yet. ",
      h("button", { class: "linkbtn", onclick: async () => { started(await api(`${B}/chapters/${n}/notes`, {}), "Updating the notes"); } }, "Update the notes")) : null);
  ch.scenes.forEach((scene, k) => {
    const prose = h("div", { class: "prose", tabindex: "0" }, scene);
    const say = h("input", { class: "grow", "aria-label": `Change scene ${k + 1}`, placeholder: "Change this scene: say how" });
    const send = async () => { if (!say.value.trim()) return say.focus();
      const sel = String(window.getSelection() || "").trim();
      const passage = sel && scene.includes(sel) ? sel : "";
      const r = await api(`${B}/chapters/${n}/change`, { scene: k, passage, change: say.value.trim() });
      toast(passage ? "Changing the words you selected…" : "Changing the scene…"); watchJob(r.job, () => go("chapters", { chapter: n }), { here: true }); };
    say.addEventListener("keydown", (e) => { if (e.key === "Enter") send(); });
    page.append(prose, h("div", { class: "row scenechange" }, say, h("button", { class: "btn small", onclick: send }, "Change it")));
    if (k < ch.scenes.length - 1) page.append(h("p", { class: "muted center" }, "* * *"));
  });
  page.append(h("p", { class: "muted small" }, "Tip: select some words first to change only those."),
    h("div", { class: "row" }, ch.can_undo ? h("button", { class: "btn ghost", onclick: async () => { await api(`${B}/chapters/${n}/undo`, {}); go("chapters", { chapter: n }); } }, "Undo the last change") : null,
      h("button", { class: "btn ghost", onclick: () => editChapter(page.parentElement.parentElement, B, n, ch.text, go) }, "Edit the text myself")));
}

// what was made for the book from Home or uploaded into it: pictures, clips, sounds (a click-through of 26 Nov 2026:
// Home in a book put things in the book, whose page showed none of them)
async function bookThings(body, b, pid, B, go) {
  const items = (await api(`projects/${pid}/items?limit=600`)).filter((i) => !i.tags.some((t) => /^chapter-\d+$/.test(t)));
  body.append(h("div", { class: "row between" }, h("p", { class: "muted small" }, "Pictures, clips and sounds made for this book or added to it. The webtoon's panels are under Webtoon."),
      filePicker("Add files", "image/*,video/*,audio/*", async (files) => { const got = await uploadFiles(files, { project: pid }); if (got.length) { toast(`Added ${plural(got.length, "file", "files")}.`); go("things"); } }, true)),
    items.length ? h("div", { class: "lgrid" }, items.map((i) => tile(i, { after: () => go("things") }))) : h("section", { class: "card" }, h("p", { class: "muted" }, "Nothing yet. Pick this book in Saving to, then make pictures or videos on Home.")));
}

function planCard(b, B, go) {
  const g = b.guide || {};
  const ans = (b.plan || {}).answers || {};
  const boxes = b.questions.map((q) => { const inp = h("input", { class: "grow", "aria-label": q.text, value: ans[q.key] && ans[q.key] !== "not sure yet" ? ans[q.key] : "", placeholder: ans[q.key] === "not sure yet" ? "not sure yet" : "" });
    return [q, inp]; });
  const save = async (notSure) => { const body = {}; boxes.forEach(([q, inp]) => { body[q.key] = notSure === q.key ? "not sure yet" : (inp.value.trim() || ans[q.key] || "not sure yet"); });
    await api(`${B}/answers`, body); toast("Saved: Gemma writes with it."); go("chapters"); };
  const beats = Object.entries((b.outline || {}).beats || {}).slice(0, 10);
  return h("section", { class: "card accent" }, h("div", { class: "tag" }, "The plan"),
    g.world ? h("p", {}, g.world) : null, g.tone ? h("p", { class: "muted small" }, `Tone: ${g.tone}`) : null,
    h("p", { class: "muted small" }, [b.plan.pov ? `Point of view: ${b.plan.pov}` : "", b.plan.tense ? `Tense: ${b.plan.tense}` : ""].filter(Boolean).join(" · ")),
    beats.length ? details("The first chapters, one line each", h("ol", { class: "small" }, beats.map(([n, t]) => h("li", {}, `${n}. ${t}`)))) : null,
    h("h4", {}, "Three light questions (any can be \"not sure yet\")"),
    boxes.map(([q, inp]) => h("div", { class: "row" }, h("span", { class: "lab" }, q.text), inp, h("button", { class: "chip", onclick: () => save(q.key) }, "Not sure yet"))),
    h("div", { class: "row" }, h("button", { class: "btn", onclick: () => save(null) }, "Save the answers"),
      h("button", { class: "btn ghost", onclick: () => go("notes") }, "Change the plan in Story notes")));
}

function rewindRow(b, B, go) {
  const pick = h("select", { "aria-label": "Go back to after chapter" }, b.chapters.slice(0, -1).map((ch) => h("option", { value: ch.number }, `After chapter ${ch.number}`)));
  const name = h("input", { "aria-label": "Type the book's name", placeholder: `Type the book's name: ${b.project.name}` });
  return h("div", { class: "row" }, pick, name, h("button", { class: "btn danger-ghost", onclick: async () => {
    try { await api(`${B}/rewind`, { after: +pick.value, name: name.value }); } catch (e) { return name.focus(); }
    toast("Gone back. The removed chapters are in Recently deleted for 3 days.", { action: { label: "Recently deleted", run: () => show("bin") } }); go("chapters"); } }, "Go back"));
}

function editChapter(body, B, n, text, go) {
  const area = h("textarea", { rows: 28, "aria-label": `Chapter ${n} text`, class: "editor" }); area.value = text;
  body.replaceChildren(h("section", { class: "card" }, h("h3", {}, `Chapter ${n}`), area,
    h("div", { class: "row" }, h("button", { class: "btn primary", onclick: async () => { await api(`${B}/chapters/${n}/save`, { text: area.value }); toast("Saved."); go("chapters", { chapter: n }); } }, "Save"),
      h("button", { class: "btn ghost", onclick: () => go("chapters", { chapter: n }) }, "Cancel"))));
  area.focus();
}

function writeMine(body, B, go) {
  const title = h("input", { "aria-label": "Chapter title", placeholder: "Chapter title (optional)" });
  const area = h("textarea", { rows: 24, "aria-label": "Chapter text", class: "editor", placeholder: "Type or paste the chapter" });
  body.replaceChildren(h("section", { class: "card" }, h("h3", {}, "A chapter of your own"), title, area,
    h("div", { class: "row" }, h("button", { class: "btn primary", onclick: async () => { if (!area.value.trim()) return area.focus();
      const r = await api(`${B}/mine`, { title: title.value, text: area.value }); toast(`Saved as chapter ${r.chapter}. Gemma keeps the notes when you press Update the notes.`); go("chapters", { chapter: r.chapter }); } }, "Save the chapter"),
      h("button", { class: "btn ghost", onclick: () => go("chapters") }, "Cancel"))));
}

// an import: the chapter list to fix first (first lines shown, Undo), then reading in chunks
async function importCheck(body, pid, B, go) {
  const draw = (rows) => {
    const op = async (o) => draw((await api(`${B}/import/fix`, o)).chapters);
    const kept = rows.filter((r) => r.keep).length;
    body.replaceChildren(h("section", { class: "card accent" }, h("h3", {}, `Check the chapters (${rows.length})`),
      h("p", { class: "muted small" }, "Vyru split the book at its chapter headings. Fix anything that looks wrong; nothing is read by Gemma until you press Keep."),
      h("div", { class: "row" }, h("button", { class: "btn ghost", onclick: () => op({ op: "undo" }) }, "Undo")),
      h("ul", { class: "list importlist" }, rows.map((r) => h("li", { class: r.keep ? "" : "dropped" },
        h("span", { class: "status " + (r.looks_wrong ? "warn" : "good") }, r.looks_wrong ? "Looks wrong?" : `${r.words.toLocaleString()} words`),
        h("div", { class: "grow" }, h("input", { value: r.title, "aria-label": `Title of chapter ${r.index + 1}`, placeholder: `Chapter ${r.index + 1}`,
          onchange: (e) => op({ op: "rename", index: r.index, title: e.target.value }) }), h("div", { class: "muted small" }, `Starts: ${r.first}`)),
        h("div", { class: "acts" }, r.index ? h("button", { class: "btn ghost small", onclick: () => op({ op: "merge", index: r.index }) }, "Join to the one before") : null,
          h("button", { class: "btn ghost small", onclick: () => op({ op: "split", index: r.index }) }, "Split in two"),
          h("button", { class: "btn ghost small", onclick: () => op({ op: r.keep ? "drop" : "keep", index: r.index }) }, r.keep ? "Not a chapter" : "It is a chapter"))))),
      h("div", { class: "row" }, ...startButtons(`Keep ${kept} chapters and read them`, kept * 45, async (ov) => {
        const r = await api(`${B}/import/keep`, { chunk: 100, overnight: ov });
        toast(`${r.chapters} chapters kept. ${r.chunks > 1 ? `Gemma reads them in ${r.chunks} parts of 100; the first chapters are ready early.` : "Gemma is reading them."}`);
        refreshJobs(); go("chapters"); }))));
  };
  draw((await api(`${B}/import`)).chapters);
}

// ------------------------------------------------------------------ Story notes: The plan and So far, with a chapter slider
async function bookNotes(body, b, pid, B, go, arg) {
  const n = await api(`${B}/notes?upto=${arg.upto || 0}`);
  const p = n.plan;
  const field = (k, label, rows = 2) => { const t = h("textarea", { rows, "aria-label": label, "data-k": k }); t.value = p[k] || ""; return h("label", { class: "field" }, h("strong", {}, label), t); };
  const hooks = h("input", { type: "checkbox", checked: p.hooks !== false || null, "aria-label": "End chapters on a hook" });
  const plan = h("section", { class: "card" }, h("h3", {}, "The plan"), field("premise", "What it's about", 3), field("world", "The world", 4), field("tone", "Tone"),
    field("rules", "The world's rules", 3), h("div", { class: "fields" }, field("pov", "Point of view", 1), field("tense", "Tense", 1)),
    h("label", { class: "row small" }, hooks, "End chapters on a hook"),
    h("div", { class: "row" }, h("button", { class: "btn primary", onclick: async () => { const out = { hooks: hooks.checked };
      plan.querySelectorAll("[data-k]").forEach((t) => { out[t.dataset.k] = t.value; }); await api(`${B}/notes`, { plan: out }); toast("Saved. Gemma follows it from the next chapter."); } }, "Save the plan")));
  const s = n.so_far;
  const slider = n.chapters.length ? h("input", { type: "range", min: 1, max: Math.max(...n.chapters), value: n.upto > 1e8 ? Math.max(...n.chapters) : n.upto, "aria-label": "As it stood after chapter" }) : null;
  const at = h("strong", {}, n.chapters.length ? `after chapter ${slider.value}` : "so far");
  if (slider) { slider.addEventListener("input", () => { at.textContent = `after chapter ${slider.value}`; }); slider.addEventListener("change", () => go("notes", { upto: +slider.value })); }
  const sofar = h("section", { class: "card" }, h("div", { class: "row between" }, h("h3", {}, "So far ", at), slider),
    h("h4", {}, "The characters now"),
    s.characters.length ? h("ul", { class: "list" }, s.characters.map((ch) => h("li", {}, h("div", { class: "grow" }, h("strong", {}, ch.name),
      ch.state ? h("div", { class: "small" }, ch.state) : null,
      ch.look_now ? h("div", { class: "small warn" }, `Looks now: ${ch.look_now} (until the story ends it)`) : null,
      ch.marks.length ? h("div", { class: "small muted" }, `Always: ${ch.marks.join("; ")}`) : null),
      ch.look_now ? h("button", { class: "btn ghost small", onclick: async () => { await api(`${B}/end-look`, { character: ch.id }); toast(`${ch.name} looks as usual again.`); go("notes", arg); } }, "End this now") : null)))
      : h("p", { class: "muted small" }, "Nobody yet."),
    s.timeline.length ? [h("h4", {}, "Time and weather"), h("ul", { class: "plainlist small" }, s.timeline.slice(-12).map((t) => h("li", {}, `End of chapter ${t.chapter}: ${[t.time, t.weather].filter(Boolean).join(" · ")}`)))] : null,
    s.knows.length ? [h("h4", {}, "Who knows what"), h("ul", { class: "plainlist small" }, s.knows.slice(-30).map((k) => h("li", {}, `${k.who} (since chapter ${k.since}): ${k.what}`)))] : null,
    s.places.length ? [h("h4", {}, "Places"), h("p", { class: "small" }, s.places.join(" · "))] : null,
    s.threads.length ? [h("h4", {}, "Still open"), h("ul", { class: "plainlist small" }, s.threads.map((t) => h("li", {}, `${t.text} (since chapter ${t.opened})`)))] : null);
  body.append(plan, sofar);
}

// ------------------------------------------------------------------ characters: a box per part, with Suggest
async function bookCast(body, b, pid, B, go, arg) {
  if (arg.character !== undefined) return characterEditor(body, b, pid, B, go, arg.character);
  const waiting = b.cast.filter((x) => x.confirmed === false);
  body.append(h("section", { class: "card" }, h("div", { class: "row between" }, h("h3", {}, `Characters (${b.cast.length})`),
      h("button", { class: "btn primary", onclick: () => go("cast", { character: "" }) }, "New character")),
    waiting.length ? h("div", { class: "row" }, h("p", { class: "warn small grow" }, "Gemma found these in your book. Keep them, remove the ones that aren't characters, or mark two names as the same person."),
      h("button", { class: "btn", onclick: async () => { await api(`projects/${pid}/cast`, { op: "confirm_all" }); go("cast"); } }, "Keep all")) : null,
    b.cast.length ? h("ul", { class: "list" }, b.cast.map((ch) => h("li", {}, h("span", { class: "status " + (ch.confirmed === false ? "warn" : "good") }, ch.confirmed === false ? "Found" : "Kept"),
      h("button", { class: "linkbtn grow", onclick: () => go("cast", { character: ch.id }) }, ch.name),
      h("span", { class: "muted small" }, [ch.role, ch.look_now ? "looks different now" : "", ch.library_id ? "drawn from a sheet" : ""].filter(Boolean).join(" · ")),
      ch.confirmed === false ? h("button", { class: "btn ghost small", onclick: async () => { await api(`projects/${pid}/cast`, { op: "remove", id: ch.id }); go("cast"); } }, "Not a character") : null)))
      : h("p", { class: "muted" }, "No characters yet. Gemma adds the ones she finds while writing or reading.")));
}

async function characterEditor(body, b, pid, B, go, cid) {
  const ch = b.cast.find((x) => x.id === cid) || { name: "", parts: {} };
  const parts = { ...(ch.parts || {}) };
  const name = h("input", { "aria-label": "Name", placeholder: "Name", value: ch.name || "" });
  const boxes = {};
  const avoid = {};
  const box = (pt) => { const inp = h("input", { class: "grow", "aria-label": pt.label, value: parts[pt.key] || "" }); boxes[pt.key] = inp;
    return h("div", { class: "row part" }, h("span", { class: "lab" }, pt.label), inp,
      h("button", { class: "btn ghost small", onclick: () => suggest([pt.key], inp.value ? [inp.value] : []) }, inp.value ? "Suggest another" : "Suggest")); };
  const have = () => { const o = {}; for (const [k, inp] of Object.entries(boxes)) if (inp.value.trim()) o[k] = inp.value.trim(); return o; };
  const status = h("span", { class: "muted small", role: "status" });
  const suggest = async (list, avoidNow = []) => {
    status.textContent = "Gemma is thinking…";
    for (const k of list) avoid[k] = [...(avoid[k] || []), ...avoidNow];
    const h0 = have(); for (const k of list) delete h0[k];
    const r = await api(`${B}/cast/suggest`, { name: name.value, have: h0, parts: list, avoid: list.flatMap((k) => avoid[k] || []) }).catch(() => ({ parts: {} }));
    for (const [k, v] of Object.entries(r.parts || {})) if (boxes[k]) boxes[k].value = v;
    status.textContent = Object.keys(r.parts || {}).length ? "Suggested — checked against the rest and the story's world." : "No suggestion this time.";
  };
  const always = h("input", { class: "grow", "aria-label": "Always the same", value: (ch.fixed_traits || []).join(", "), placeholder: "For example a scar on the chin" });
  const changes = h("input", { class: "grow", "aria-label": "Changes with the scene", value: (ch.changes || []).join(", "), placeholder: "For example hair, clothes, injuries" });
  const save = async () => { if (!name.value.trim()) return name.focus();
    await api(`${B}/cast/save`, { id: ch.id, name: name.value.trim(), parts: have(), fixed_traits: always.value, changes: changes.value }); toast("Saved."); go("cast"); };
  body.append(h("section", { class: "card" }, h("div", { class: "row between" }, h("button", { class: "btn ghost", onclick: () => go("cast") }, "← Characters"),
      h("button", { class: "btn", onclick: () => suggest(b.parts.map((x) => x.key).filter((k) => !boxes[k].value.trim())) }, "Suggest the rest")),
    h("label", { class: "field" }, h("strong", {}, "Name"), name),
    h("h4", {}, "Look"), b.parts.map(box),
    h("div", { class: "row part" }, h("span", { class: "lab" }, "Always the same"), always),
    h("div", { class: "row part" }, h("span", { class: "lab" }, "Changes with the scene"), changes),
    details("Personality and voice", b.deep_parts.map(box)),
    h("p", { class: "muted small" }, "Adults who look young or petite are fine. Suggestions fit what you've set and the story's world, and are checked before you see them."),
    h("div", { class: "row" }, h("button", { class: "btn primary", onclick: save }, "Save"), status),
    ch.id ? h("div", { class: "row small" }, h("span", { class: "muted" }, "Drawn from:"), libraryCharacterPick(pid, ch)) : null));
}

function libraryCharacterPick(pid, ch) {
  const sel = h("select", { "aria-label": `How ${ch.name} is drawn` }, h("option", { value: "" }, "Words only (no sheet yet)"));
  api("shared").then((sh) => (sh.find((s) => s.key === "characters")?.items || []).filter((x) => x.state === "ready")
    .forEach((x) => sel.append(h("option", { value: x.id, selected: x.id === ch.library_id }, `${x.name}'s sheet`))));
  sel.addEventListener("change", async () => { await api(`projects/${pid}/cast`, { op: "link", id: ch.id, library_id: sel.value }); toast("Saved."); });
  return [sel, ch.library_id ? h("button", { class: "btn ghost small", onclick: () => openItem(ch.library_id) }, "Open the sheet (and Teach Vyru this face)") : null];
}

// ------------------------------------------------------------------ the webtoon editor (drawn screen 11, without its frame and glow)
// Pages (chapters) on the left; the chapter's panels in the middle with the one you're on lit; Scene / Fix /
// Expression / Pose / Things on the right, the selected panel's versions to pick from, and Generate.
const EXPRESSIONS = [["😐", "Calm"], ["🙂", "Smiling"], ["😄", "Laughing"], ["😠", "Angry"], ["😢", "Sad"], ["😭", "Crying"], ["😮", "Surprised"], ["😱", "Shocked"],
  ["😏", "Smirking"], ["😟", "Worried"], ["😤", "Determined"], ["😪", "Tired"]];
const POSES = ["Standing", "Walking", "Running", "Sitting", "Arms crossed", "Looking back", "Fighting stance", "Kneeling"];
const WT_TABS = [["scene", "🖼", "Scene"], ["fix", "🔧", "Fix"], ["expr", "☺", "Expression"], ["pose", "🧍", "Pose"], ["things", "📦", "Things"]];

// the look the webtoon is drawn in, with the look test to try others: its sheets side by side, "Use this look" under each
function lookBar(b, pid, B, go) {
  const tests = b.look_test || [];
  const testing = state.jobs.find((j) => j.project_id === pid && ["running", "queued"].includes(j.state) && j.title === "Look test");
  const name = b.look_name || "Anima layout + Nova repaint";
  const arg0 = () => (state.arg && state.arg.chapter ? { chapter: state.arg.chapter } : {});
  const sheets = h("div", { class: "looksheets" }, tests.map((t) => h("figure", { class: "looksheet" },
    h("img", { src: `/api/books/${pid}/look-test/${t.k}`, alt: `${t.name}: six sample moments`, loading: "lazy", onclick: (e) => window.open(e.target.src, "_blank") }),
    h("figcaption", {}, h("span", {}, t.name), b.look_locked && t.name === name ? h("span", { class: "badge ok" }, "In use")
      : h("button", { class: "btn small primary", onclick: async () => { await api(`${B}/look/use`, { k: t.k }); toast(`The book is drawn in ${t.name} now.`); go("webtoon", arg0()); } }, "Use this look")))));
  return h("section", { class: "lookbar" },
    h("span", {}, h("span", { class: "muted" }, "Look: "), h("strong", {}, name), b.look_locked ? h("span", { class: "muted small" }, " · picked from the look test") : h("span", { class: "muted small" }, " · the usual one")),
    b.look_locked ? h("button", { class: "linkbtn small", onclick: async () => { await api(`${B}/look/usual`, {}); go("webtoon", arg0()); } }, "Back to the usual look") : null,
    testing ? h("span", { class: "muted small" }, "Drawing the look test…")
      : h("button", { class: "linkbtn small", title: "Draws six sample moments with your characters in each look (not your chapter), about 15 minutes",
          onclick: async () => { started(await api(`projects/${pid}/look-test`, {}), "Drawing the look test"); } }, tests.length ? "Draw the look test again" : "Try other looks (look test)"),
    tests.length ? details(`See the look test (${tests.length} looks: six sample moments each, not your chapter)`, sheets) : null);
}

function sheetsCard(need, pid, B, go, n) {
  const row = (c) => h("div", { class: "row sheetrow" }, h("strong", { class: "grow" }, c.name),
    c.state === "choose" ? [h("span", { class: "muted small" }, "Four sheets are ready to pick from"), h("button", { class: "btn small primary", onclick: () => openItem(c.library_id) }, "Pick one")]
    : c.state === "drawing" ? h("span", { class: "muted small" }, "Drawing the sheet options…")
    : [h("button", { class: "btn small primary", onclick: async () => { started(await api(`${B}/cast/sheet`, { id: c.id }), `Drawing ${c.name}'s sheet options`); go("webtoon", { chapter: n }); } }, "Make the sheet"),
       h("button", { class: "btn small ghost", onclick: () => go("cast", { character: c.id }) }, "Use one from the Library")]);
  return h("section", { class: "card accent" }, h("h4", {}, "First, a sheet for each main character"),
    h("p", { class: "muted small" }, "Every panel is checked against these sheets, so the faces stay the same through the whole webtoon."),
    need.map(row),
    h("button", { class: "linkbtn small", onclick: () => { state.sheetsSkipped = pid; go("webtoon", { chapter: n }); } }, "Go on with words only"));
}

async function bookWebtoon(body, b, pid, B, go, arg) {
  const writtenCh = b.chapters.filter((ch) => ch.written);
  if (!writtenCh.length) {   // no look test before any chapter (a click-through of 26 Nov 2026)
    body.append(h("section", { class: "card" }, h("h3", {}, "Write a chapter first"),
      h("p", { class: "muted" }, b.mode === "script" ? "Gemma writes the first chapter as a script; then its panels are planned and drawn here." : "Once a chapter is written, its panels are planned and drawn here."),
      h("div", { class: "row" }, h("button", { class: "btn primary", onclick: () => go("chapters") }, "Go to the chapters"))));
    return;
  }
  // the usual look straight away; a look test is there to try other looks (26 Nov 2026: the page waited on a look
  // test it could never finish, so no panels were ever made)
  body.append(lookBar(b, pid, B, go));
  if (arg.plan) return panelPlan(body, b, pid, B, go, arg.chapter, arg.panel);
  if (arg.lettering) return panelReview(body, pid, B, go, arg.chapter, arg.panel || 0, await api(`${B}/plan/${arg.chapter}`));
  const n = arg.chapter || writtenCh[0].number;
  const k = arg.panel || 0;
  const plan = await api(`${B}/plan/${n}`);
  const w = plan.panels.length ? await api(`projects/${pid}/chapters/${n}/webtoon`).catch(() => ({ review: [], planned: 0 })) : { review: [], planned: 0 };
  const chosenPic = (i) => { const r = w.review.find((x) => x.index === i); const v = r && r.versions[r.chosen]; return v && v.item ? v.item : null; };
  const pages = h("aside", { class: "wtpages" }, h("h3", {}, "Chapters"), writtenCh.map((ch) => {
    const first = ch.number === n ? chosenPic(0) : null;
    return h("button", { class: "wtpagebtn" + (ch.number === n ? " on" : ""), onclick: () => go("webtoon", { chapter: ch.number }) },
      first ? h("img", { src: `/api/library/${first}/image`, alt: "" }) : null, h("span", { class: "small" }, `Chapter ${ch.number}`),
      h("span", { class: "muted small" }, ch.exported ? "Webtoon ready" : ch.panels ? `${ch.drawn} of ${ch.panels} drawn` : "Not started")); }));
  const stage = h("section", { class: "wtstage" });
  const tools = h("aside", { class: "wttools" });
  body.append(h("div", { class: "wtgrid" }, pages, stage, tools));
  if (!plan.panels.length) {
    // a sheet for each main character first, so every panel draws the same faces (his choice, 26 Nov 2026)
    const need = ((await api(`${B}/sheets?chapter=${n}`).catch(() => ({ characters: [] }))).characters || []).filter((c) => c.state !== "ready");
    const goOn = !need.length || state.sheetsSkipped === pid;
    stage.append(h("h3", {}, `Chapter ${n}`), h("p", { class: "muted" }, "Its panels aren't planned yet."));
    if (!goOn) stage.append(sheetsCard(need, pid, B, go, n));
    stage.append(h("div", { class: "row" }, h("strong", {}, "Plan and draw the panels:"), ...startButtons("Plan and draw the panels", 60 + 50 * 40, async (ov) => { started(await api(`projects/${pid}/chapters/${n}/webtoon`, { overnight: ov }), "Planning and drawing the panels"); }, true, !goOn),
        h("button", { class: "btn ghost", onclick: async () => { const r = await api(`${B}/chapters/${n}/storyboard`, {}); toast("Gemma is planning the panels…"); watchJob(r.job, () => go("webtoon", { chapter: n }), { here: true }); } }, "Only plan them first")));
    tools.append(h("p", { class: "muted small" }, "Plan the chapter's panels first; then pick a panel to change it here."));
    return;
  }
  const drawn = plan.panels.filter((p) => p.drawn).length;
  stage.append(h("div", { class: "row between" }, h("strong", {}, `Chapter ${n} · ${plan.panels.length} panels · ${drawn} drawn`),
    h("div", { class: "row" }, drawn < plan.panels.length ? h("button", { class: "btn small", onclick: async () => started(await api(`projects/${pid}/chapters/${n}/webtoon`, {}), "Drawing the panels") }, drawn ? "Draw the rest" : "Draw the panels") : null,
      drawn ? h("button", { class: "btn small ghost", onclick: async () => started(await api(`projects/${pid}/chapters/${n}/letter`, {}), "Lettering the chapter") }, "Letter the chapter") : null,
      h("button", { class: "btn small ghost", onclick: () => go("webtoon", { chapter: n, plan: true }) }, "The panel plan"))),
    h("div", { class: "wtstrip" }, plan.panels.map((p) => { const pic = chosenPic(p.index);
      return h("button", { class: "wtpanel" + (p.index === k ? " on" : ""), "aria-label": `Panel ${p.index + 1}`, "aria-current": p.index === k ? "true" : null, onclick: () => go("webtoon", { chapter: n, panel: p.index }) },
        pic ? h("img", { src: `/api/library/${pic}/image`, alt: "", loading: "lazy" }) : h("span", { class: "todo" }, `${p.index + 1}. ${shortValue(p.action, 90)}`)); })));
  setTimeout(() => stage.querySelector(".wtpanel.on")?.scrollIntoView({ block: "center" }), 50);
  // the selected panel: its tools
  const pp = plan.panels[k] || {};
  const rev = w.review.find((r) => r.index === k) || { versions: [], chosen: 0 };
  let tabK = state.wtTab || "scene";
  const words = { scene: "", fix: "", expr: "", pose: "", things: "" };
  const box = h("div", { class: "detailsbody" });
  const tabs = h("div", { class: "wttabs", role: "tablist" });
  const drawTabs = () => {
    tabs.replaceChildren(...WT_TABS.map(([key, ic, label]) => h("button", { class: "wttab" + (key === tabK ? " on" : ""), role: "tab", "aria-selected": String(key === tabK), onclick: () => { tabK = key; state.wtTab = key; drawTabs(); } },
      h("span", { class: "ic", "aria-hidden": "true" }, ic), label)));
    const who = (pp.looks || []).map((l) => l.name).concat([]).filter(Boolean);
    if (tabK === "scene") { const t = h("textarea", { rows: 4, "aria-label": "What the panel shows", placeholder: "Change what the panel shows, for example a wider shot, rain starts" }); t.value = words.scene;
      t.addEventListener("input", () => { words.scene = t.value; }); box.replaceChildren(h("p", { class: "small muted" }, pp.action || ""), t); }
    else if (tabK === "fix") box.replaceChildren(h("p", { class: "small muted" }, "Mark a spot on the panel and say what it should become; the rest stays."),
      h("button", { class: "btn", disabled: !rev.versions.length || null, onclick: () => { const it = chosenPic(k); if (it) markSpot(it, `Panel ${k + 1}`, async (spot, change) => { started(await api(`library/${it}/fix`, { box: spot, change }), "Fixing the spot"); }); } }, "Mark the spot…"));
    else if (tabK === "expr") box.replaceChildren(who.length > 1 ? h("p", { class: "small muted" }, `For ${who.join(" or ")} (say who below if it's not the first).`) : null,
      h("div", { class: "exprgrid" }, EXPRESSIONS.map(([g, nm]) => h("button", { class: "exprbtn" + (words.expr === nm ? " on" : ""), onclick: () => { words.expr = words.expr === nm ? "" : nm; drawTabs(); } },
        h("span", { class: "face", "aria-hidden": "true" }, g), nm))));
    else if (tabK === "pose") { const own = h("input", { class: "wide", "aria-label": "The pose in your words", placeholder: "Or say the pose, for example leaning on the rail", value: words.pose });
      own.addEventListener("input", () => { words.pose = own.value; });
      box.replaceChildren(h("div", { class: "row" }, POSES.map((ps) => h("button", { class: "chip" + (words.pose === ps ? " on" : ""), onclick: () => { words.pose = words.pose === ps ? "" : ps; drawTabs(); } }, ps))), own,
        filePicker("🖼 Pose from a picture", "image/*", async (files) => { const up = (await uploadFiles(files, { project: pid, purpose: "pose" }))[0]; if (!up || !up.item) return;
          toast("Gemma is reading the pose…"); try { const r = await api(`library/${up.item}/pose_words`, {}); words.pose = r.pose; drawTabs(); toast("Pose read. Press Generate to draw it."); } catch (e) { /* the message is shown */ } })); }
    else { const t = h("textarea", { rows: 3, "aria-label": "Things in the panel", placeholder: "Add, remove or change a thing, for example a lantern in her hand, no umbrella" }); t.value = words.things;
      t.addEventListener("input", () => { words.things = t.value; }); box.replaceChildren(t); }
  };
  drawTabs();
  const change = () => [words.scene, words.expr ? `expression: ${words.expr.toLowerCase()}` : "", words.pose ? `pose: ${words.pose}` : "", words.things].filter(Boolean).join("; ");
  const t = await estimates();
  tools.append(h("div", { class: "row between" }, h("h3", {}, `Panel ${k + 1}`), h("span", { class: "muted small" }, cap(pp.shot || ""))),
    (pp.dialogue || []).length ? h("p", { class: "small muted" }, pp.dialogue.map((d) => `${d.speaker ? d.speaker + ": " : ""}${d.text}`).join(" / ")) : null,
    tabs, box,
    rev.versions.length ? [h("h4", {}, rev.versions.length > 1 ? "Versions — pick one" : "This panel"), h("div", { class: "versions2" }, rev.versions.map((v, i) => h("button", { class: i === rev.chosen ? "on" : "", "aria-label": `Version ${i + 1}`,
      onclick: async () => { await api(`projects/${pid}/chapters/${n}/pick`, { panel: k, version: i }); go("webtoon", { chapter: n, panel: k }); } },
      v.item ? h("img", { src: `/api/library/${v.item}/image`, alt: "" }) : null, h("span", { class: "lab2" }, `${i + 1}${i === rev.chosen ? " ✓" : ""}`))))] : null,
    h("button", { class: "btn primary", onclick: async () => { if (tabK === "fix") return toast("Mark the spot first."); started(await api(`projects/${pid}/chapters/${n}/redraw`, { panel: k, change: change() }), rev.versions.length ? "Drawing another version" : "Drawing the panel"); } }, "Generate"),
    h("span", { class: "muted small center" }, `${minutes(t.panels || 50)} · a new version; this one stays`),
    rev.versions.length ? h("button", { class: "linkbtn small", onclick: () => go("webtoon", { chapter: n, panel: k, lettering: true }) }, "Move the speech bubbles…") : null);
  body.addEventListener("keydown", (e) => { if (e.target.matches("input, textarea")) return;
    if (e.key === "ArrowDown") { e.preventDefault(); go("webtoon", { chapter: n, panel: Math.min(k + 1, plan.panels.length - 1) }); }
    if (e.key === "ArrowUp") { e.preventDefault(); go("webtoon", { chapter: n, panel: Math.max(0, k - 1) }); } });
}

async function panelPlan(body, b, pid, B, go, n, focusPanel) {
  const plan = await api(`${B}/plan/${n}`);
  if (!plan.panels.length) {
    const r = await api(`${B}/chapters/${n}/storyboard`, {});
    body.append(h("section", { class: "card" }, h("p", { role: "status" }, "Gemma is planning the panels…")));
    watchJob(r.job, () => go("webtoon", { chapter: n }), { here: true });
    return;
  }
  const drawn = plan.panels.filter((p) => p.drawn).length;
  if (focusPanel !== undefined) return panelReview(body, pid, B, go, n, focusPanel, plan);
  body.append(h("section", { class: "card" }, h("div", { class: "row between" }, h("button", { class: "btn ghost", onclick: () => go("webtoon") }, "← Chapters"), h("h3", {}, `Chapter ${n}: ${plan.panels.length} panels`)),
    h("div", { class: "row" }, ...startButtons(drawn ? "Draw the rest" : "Draw the panels", plan.panels.length * 50, async (ov) => {
      started(await api(`projects/${pid}/chapters/${n}/webtoon`, { overnight: ov }), "Drawing the panels"); }),
      drawn ? h("button", { class: "btn", onclick: () => go("webtoon", { chapter: n, panel: 0 }) }, "Look at them one by one") : null,
      drawn ? h("button", { class: "btn ghost", onclick: async () => started(await api(`projects/${pid}/chapters/${n}/letter`, {}), "Lettering the chapter") }, "Letter the chapter") : null,
      h("button", { class: "btn ghost", onclick: async () => { const r = await api(`${B}/chapters/${n}/storyboard`, { redo: true }); watchJob(r.job, () => go("webtoon", { chapter: n }), { here: true }); toast("Planning again…"); } }, "Plan again")),
    h("ol", { class: "panelplan" }, plan.panels.map((p) => h("li", { class: p.space_after === "long" ? "pause" : "" },
      h("div", { class: "row between" }, h("strong", {}, `${p.index + 1}. ${cap(p.shot)}`), h("span", { class: "small muted" }, [p.hook ? "hook" : "", p.cliffhanger ? "cliffhanger" : "", p.drawn ? "drawn" : ""].filter(Boolean).join(" · "))),
      h("div", { class: "small" }, p.action),
      p.looks.length ? h("div", { class: "small warn" }, p.looks.map((l) => `${l.name}: ${l.now}`).join(" · ")) : null,
      p.dialogue.length ? h("div", { class: "small muted" }, p.dialogue.map((d) => `${d.speaker ? d.speaker + ": " : ""}${d.text}`).join(" / ")) : null,
      p.drawn ? h("button", { class: "linkbtn small", onclick: () => go("webtoon", { chapter: n, panel: p.index }) }, "Look at it") : null)))));
}

// one panel at a time, with its two neighbours; versions to pick from; bubbles you can drag
async function panelReview(body, pid, B, go, n, k, plan) {
  const w = await api(`projects/${pid}/chapters/${n}/webtoon`);
  const rev = w.review.find((r) => r.index === k) || { versions: [] };
  const nb = (i) => { const r = w.review.find((x) => x.index === i); const v = r && r.versions[r.chosen];
    return v && v.item ? h("button", { class: "nbr", onclick: () => go("webtoon", { chapter: n, panel: i }), "aria-label": `Panel ${i + 1}` }, h("img", { src: `/api/library/${v.item}/image`, alt: "" })) : h("span", { class: "nbr" }); };
  const reason = h("input", { class: "grow", "aria-label": "What should change", placeholder: "What should change? (optional)" });
  const stage = h("div", { class: "bubblestage" });
  const drawStage = async () => {
    const bub = await api(`${B}/panels/${n}/${k}/bubbles`).catch(() => null);
    const img = h("img", { src: `/api/${B}/panels/${n}/${k}/preview?t=${Date.now()}`, alt: `Panel ${k + 1} with its lettering`, draggable: "false" });
    stage.replaceChildren(img);
    if (!bub) return;
    img.addEventListener("load", () => {
      const scale = img.clientWidth / bub.width;
      for (const bb of bub.bubbles) {
        const el = h("div", { class: "bubblebox", tabindex: "0", title: "Drag to move this bubble (arrow keys too)", "aria-label": `Bubble: ${bb.text}` });
        Object.assign(el.style, { left: bb.x * scale + "px", top: bb.y * scale + "px", width: bb.w * scale + "px", height: bb.h * scale + "px" });
        let start = null;
        const save = async (dx, dy) => { await api(`${B}/panels/${n}/bubble`, { panel: k, bubble: bb.index, dx: Math.round(dx), dy: Math.round(dy) }); drawStage(); };
        const prev = ((plan.panels[k] || {}).bubble_moves || {})[bb.index] || [0, 0];
        el.addEventListener("pointerdown", (e) => { start = [e.clientX, e.clientY]; el.setPointerCapture(e.pointerId); });
        el.addEventListener("pointermove", (e) => { if (!start) return; el.style.transform = `translate(${e.clientX - start[0]}px, ${e.clientY - start[1]}px)`; });
        el.addEventListener("pointerup", (e) => { if (!start) return; const dx = (e.clientX - start[0]) / scale, dy = (e.clientY - start[1]) / scale; start = null; if (Math.abs(dx) + Math.abs(dy) > 2) save(prev[0] + dx, prev[1] + dy); });
        el.addEventListener("keydown", (e) => { const d = { ArrowLeft: [-10, 0], ArrowRight: [10, 0], ArrowUp: [0, -10], ArrowDown: [0, 10] }[e.key]; if (!d) return; e.preventDefault(); save(prev[0] + d[0], prev[1] + d[1]); });
        stage.append(el);
      }
    });
  };
  body.replaceChildren(h("section", { class: "card" }, h("div", { class: "row between" }, h("button", { class: "btn ghost", onclick: () => go("webtoon", { chapter: n }) }, "← The panel plan"),
      h("span", { class: "muted" }, `Panel ${k + 1} of ${w.planned}`)),
    h("div", { class: "threeup" }, nb(k - 1), stage, nb(k + 1)),
    (plan.panels[k] || {}).action ? h("p", { class: "small muted" }, plan.panels[k].action) : null,
    rev.versions.length > 1 ? h("div", { class: "row" }, h("span", { class: "muted small" }, "Versions:"), rev.versions.map((v, i) => h("button", { class: "chip" + (i === rev.chosen ? " on" : ""),
      onclick: async () => { await api(`projects/${pid}/chapters/${n}/pick`, { panel: k, version: i }); go("webtoon", { chapter: n, panel: k }); } },
      v.item ? h("img", { class: "mini", src: `/api/library/${v.item}/image`, alt: "" }) : null, `${i + 1}${i === rev.chosen ? " ✓" : ""}`))) : null,
    h("div", { class: "row" }, reason, h("button", { class: "btn", onclick: async () => { started(await api(`projects/${pid}/chapters/${n}/redraw`, { panel: k, change: reason.value.trim() }), "Drawing another version"); } }, "Draw another version"),
      h("button", { class: "btn primary", onclick: () => go("webtoon", { chapter: n, panel: Math.min(k + 1, w.planned - 1) }) }, "Next ›")),
    h("p", { class: "muted small" }, "Drag a speech bubble to move it; it stays above the picture, never on it. A redraw is kept as another version; this one stays.")));
  drawStage();
  body.addEventListener("keydown", (e) => { if (e.target.matches("input")) return; if (e.key === "ArrowRight") go("webtoon", { chapter: n, panel: Math.min(k + 1, w.planned - 1) }); if (e.key === "ArrowLeft") go("webtoon", { chapter: n, panel: Math.max(0, k - 1) }); });
}

// ------------------------------------------------------------------ Writing rules: every built-in rule with an example and a switch
async function bookRules(body, b, pid, B, go) {
  const r = b.rules;
  const own = h("textarea", { rows: 5, "aria-label": "Your own rules", placeholder: "Your own rules, one per line (point of view, words to avoid, tone…)" }); own.value = r.own || "";
  const boxes = r.built_in.map((x) => { const cb = h("input", { type: "checkbox", checked: x.on || null, "data-id": x.id, "aria-label": x.label });
    return h("li", {}, h("label", { class: "row" }, cb, h("div", { class: "grow" }, h("strong", {}, x.label), h("div", { class: "muted small" }, x.example)))); });
  const lengths = (key, label, presets) => { const cur = (b.lengths[key] || []).join("–");
    return h("div", { class: "row" }, h("span", { class: "lab" }, label), presets.map(([k, v]) => h("button", { class: "chip" + (v === cur ? " on" : ""), onclick: async () => { await api(`${B}/story`, { changes: { lengths: { [key]: k } } }); go("rules"); } }, `${cap(k)} ${v}`))); };
  body.append(h("section", { class: "card" }, h("h3", {}, "Writing rules"), h("p", { class: "muted small" }, "These are all the rules Gemma writes by. Switch any off; add your own."),
      h("ul", { class: "list" }, boxes), h("label", { class: "field" }, h("strong", {}, "Your own rules"), own),
      h("div", { class: "row" }, h("button", { class: "btn primary", onclick: async () => {
        const off = [...body.querySelectorAll("[data-id]")].filter((cb) => !cb.checked).map((cb) => cb.dataset.id);
        await api(`${B}/rules`, { off, own: own.value }); toast("Saved. Gemma writes by these from the next chapter."); } }, "Save"))),
    h("section", { class: "card" }, h("h3", {}, "Lengths"),
      lengths("chapter_words", "Words per chapter", [["short", "1500–2500"], ["normal", "2500–3500"], ["long", "4000–6000"]]),
      lengths("panels", "Panels per chapter", [["short", "25–40"], ["normal", "40–60"], ["long", "60–80"]])));
}
