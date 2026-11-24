// Books (Books review, 23 Nov 2026): writing in its own place. A title and what it's about, three starts, a short
// plan with three light questions, chapters with "Change this scene", one Story notes page, characters part by part,
// a webtoon only when asked, Writing rules with switches, Word and PDF export.
"use strict";

SCREENS.books = async (c) => {
  const books = await api("books");
  const title = h("input", { "aria-label": "Title", placeholder: "Title" });
  const about = h("textarea", { rows: 3, "aria-label": "What it's about", placeholder: "What it's about, in a few sentences" });
  const make = async () => { if (!title.value.trim()) return title.focus();
    const r = await api("books", { title: title.value.trim(), about: about.value.trim() }); await refreshProjects(); setProject(r.id); show("book", r.id); };
  c.append(h("section", { class: "card" }, h("h3", {}, "A new book"), title, about,
    h("div", { class: "row" }, h("button", { class: "btn primary", onclick: make }, "Start the book"),
      h("span", { class: "muted small" }, "Next you choose: write with Gemma, write it yourself, or bring in a book you have."))));
  if (books.length) c.append(h("div", { class: "pgrid" }, books.map((b) => projectCard(b, (p) => { setProject(p.id); show("book", p.id); }))));
};

const BOOK_TABS = [["chapters", "Chapters"], ["notes", "Story notes"], ["cast", "Characters"], ["webtoon", "Webtoon"], ["rules", "Writing rules"]];

SCREENS.book = async (c, arg) => {
  const pid = (arg && arg.id) || arg || state.project;
  if (!pid || typeof pid !== "string") return show("books");
  railOn("books");
  let b;
  try { b = await api(`books/${pid}`); } catch (e) { return show("books"); }
  setProject(pid);
  const tab = (arg && arg.tab) || state.bookTab || "chapters";
  state.bookTab = tab;
  const B = `books/${pid}`;
  const go = (t, extra = {}) => show("book", { id: pid, tab: t, ...extra });
  const more = h("details", { class: "menu" }, h("summary", { class: "btn ghost" }, "More ▾"), h("div", { class: "menubody card" },
    h("button", { class: "btn ghost", onclick: async () => { const r = await api(`${B}/export`, { format: "word" }); toast("Saved as a Word file.", { action: { label: "Show in folder", run: () => openFolder(r.path) } }); } }, "Save as Word"),
    h("button", { class: "btn ghost", onclick: async () => { const r = await api(`${B}/export`, { format: "pdf" }); toast("Saved as a PDF.", { action: { label: "Show in folder", run: () => openFolder(r.path) } }); } }, "Save as PDF"),
    h("button", { class: "btn ghost", disabled: true, title: "Coming later" }, "Make a video (later)"),
    h("button", { class: "btn ghost", onclick: () => show("project", pid) }, "Everything in this book's folder"),
    h("button", { class: "btn danger-ghost", onclick: () => { setProject(pid); show("project", pid); } }, "Delete the book…")));
  c.append(h("section", { class: "card" }, h("div", { class: "row between" }, h("button", { class: "btn ghost", onclick: () => show("books") }, "← All books"), more),
    h("h2", {}, b.project.name), b.premise ? h("p", { class: "muted" }, shortValue(b.premise, 280)) : null,
    h("div", { class: "row tabs", role: "tablist" }, BOOK_TABS.map(([k, l]) => h("button", { class: "chip" + (k === tab ? " on" : ""), role: "tab", "aria-selected": String(k === tab), onclick: () => go(k) }, l)))));
  const body = h("div", { class: "screen" });
  c.append(body);
  const fn = { chapters: bookChapters, notes: bookNotes, cast: bookCast, webtoon: bookWebtoon, rules: bookRules }[tab] || bookChapters;
  fn(body, b, pid, B, go, arg || {});
  onJobsChanged = () => {};
};

// ------------------------------------------------------------------ chapters: three starts, the plan, writing, reading
async function bookChapters(body, b, pid, B, go, arg) {
  if (b.import_pending) return importCheck(body, pid, B, go);
  if (!b.chapters.length && !b.plan.made && !arg.start) {
    const starts = [["Write with Gemma", "Gemma writes a short plan first; you check it and answer three light questions.", () => go("chapters", { start: "gemma" })],
      ["Write it myself", "Type or paste your chapters; Gemma keeps the notes.", () => go("chapters", { start: "mine" })],
      ["Bring in a book you have", "One Word, text or PDF file. You check the chapter list before anything is read.", () => go("chapters", { start: "import" })]];
    body.append(h("div", { class: "grid three" }, starts.map(([t, l, f]) => h("button", { class: "tcard bigstart", onclick: f }, h("strong", {}, t), h("span", { class: "muted small" }, l)))));
    return;
  }
  if (arg.start === "mine") return writeMine(body, B, go);
  if (arg.start === "import") {
    body.append(h("section", { class: "card" }, h("h3", {}, "Bring in a book"), h("p", { class: "muted small" }, "One file: Word (.docx), text or PDF. Nothing is read by Gemma until you've checked the chapter list."),
      filePicker("Choose the file…", ".docx,.txt,.md,.pdf", async (files) => { const up = (await uploadFiles(files, { project: pid, purpose: "import" }))[0];
        if (!up) return; await api(`${B}/import/split`, { path: up.path }); go("chapters"); })));
    return;
  }
  // the plan and its three questions
  if (!b.plan.made && !b.chapters.length) {
    const r = await api(`${B}/plan`, {});
    body.append(h("section", { class: "card" }, h("p", { role: "status" }, "Gemma is writing a short plan…"), h("span", { class: "muted small live-timer", "data-started": Date.now() / 1000 })));
    watchJob(r.job, () => go("chapters"), { here: true });
    return;
  }
  if (b.plan.made) body.append(planCard(b, B, go));
  // write the next N chapters
  const count = h("input", { type: "number", min: 1, max: 100, value: 1, class: "num", "aria-label": "How many chapters" });
  const note = h("input", { class: "grow", "aria-label": "What should happen (optional)", placeholder: "What should happen? (optional)" });
  const writing = state.jobs.find((j) => j.project_id === pid && j.state === "running" && /^Write /.test(j.title));
  const write = async (ov) => { started(await api(`${B}/write`, { count: +count.value || 1, note: note.value, overnight: ov }), "Writing"); go("chapters"); };
  const perChapter = 300;   // a rough guess until this PC has written a few
  body.append(h("section", { class: "card" }, h("div", { class: "row" }, h("span", {}, "Write the next"), count, h("span", {}, "chapters"), note),
    h("div", { class: "row" }, ...startButtons("Write", perChapter * (+count.value || 1), write),
      writing ? h("button", { class: "btn ghost", onclick: async () => { await api(`${B}/stop-after`, {}); toast("Gemma stops after the chapter she's writing now."); } }, "Stop after this chapter") : null,
      h("button", { class: "btn ghost", onclick: () => go("chapters", { start: "mine" }) }, "Write one myself"),
      h("button", { class: "btn ghost", onclick: () => go("chapters", { start: "import" }) }, "Bring in more chapters"))));
  count.addEventListener("input", () => { const t = body.querySelector(".split + .muted, .btn.primary + .muted"); if (t) t.textContent = minutes(perChapter * (+count.value || 1)); });
  // the chapters
  if (arg.chapter) return chapterReader(body, B, arg.chapter, go);
  const search = h("input", { "aria-label": "Search the book", placeholder: "Search the whole book" });
  const found = h("ul", { class: "plainlist small" });
  search.addEventListener("keydown", async (e) => { if (e.key !== "Enter") return;
    const r = await api(`projects/${pid}/search?q=${encodeURIComponent(search.value)}`);
    found.replaceChildren(...(r.hits.length ? r.hits.map((x) => h("li", {}, h("button", { class: "linkbtn", onclick: () => go("chapters", { chapter: x.chapter }) }, `Chapter ${x.chapter}`), " ", x.snippet)) : [h("li", { class: "muted" }, "Nothing found.")])); });
  body.append(h("section", { class: "card" }, h("div", { class: "row between" }, h("h3", {}, `Chapters (${b.chapters.length})`), b.chapters.length > 1 ? h("label", { class: "cmdbox" }, search) : null), found,
    b.chapters.length ? h("ul", { class: "list" }, b.chapters.map((ch) => h("li", {},
      h("span", { class: "status " + (ch.written && ch.memory ? "good" : "warn") }, ch.written ? (ch.memory ? "Written" : "Notes waiting") : "Being written"),
      h("button", { class: "linkbtn grow", onclick: () => go("chapters", { chapter: ch.number }) }, `Chapter ${ch.number}${ch.title && !/^Chapter \d+$/.test(ch.title) ? ": " + ch.title : ""}`),
      h("span", { class: "muted small" }, [`${(ch.words || 0).toLocaleString()} words`, ch.panels ? `${ch.drawn} of ${ch.panels} panels` : "",
        ch.changed_after_notes ? "changed since the notes" : "", (ch.knows_flags || []).length ? "someone knows too much" : ""].filter(Boolean).join(" · ")))))
      : h("p", { class: "muted" }, "No chapters yet.")),
    b.chapters.length > 1 ? details("Go back to an earlier chapter", h("p", { class: "muted small" }, "Removes every chapter after the one you pick and puts the story notes back as they were then. The removed chapters wait in Recently deleted for 3 days."),
      rewindRow(b, B, go)) : null);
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

async function chapterReader(body, B, n, go) {
  const ch = await api(`${B}/chapters/${n}`);
  const sec = h("section", { class: "card reader" }, h("div", { class: "row between" }, h("button", { class: "btn ghost", onclick: () => go("chapters") }, "← Chapters"),
    h("div", { class: "row" }, n > 1 ? h("button", { class: "btn ghost", onclick: () => go("chapters", { chapter: n - 1 }) }, "‹ Previous") : null,
      h("button", { class: "btn ghost", onclick: () => go("chapters", { chapter: n + 1 }) }, "Next ›"))),
    h("h3", {}, `Chapter ${n}${ch.title && !/^Chapter \d+$/.test(ch.title) ? ": " + ch.title : ""}`),
    ch.changed_after_notes ? h("p", { class: "warn small" }, "The story notes don't know about the latest change yet. ",
      h("button", { class: "linkbtn", onclick: async () => { started(await api(`${B}/chapters/${n}/notes`, {}), "Updating the notes"); } }, "Update the notes")) : null);
  // each scene, with "Change this scene" under it; selecting words offers to change just those
  ch.scenes.forEach((scene, k) => {
    const prose = h("div", { class: "prose", tabindex: "0" }, scene);
    const say = h("input", { class: "grow", "aria-label": `Change scene ${k + 1}`, placeholder: "Change this scene: say how" });
    const send = async () => { if (!say.value.trim()) return say.focus();
      const sel = String(window.getSelection() || "").trim();
      const passage = sel && scene.includes(sel) ? sel : "";
      const r = await api(`${B}/chapters/${n}/change`, { scene: k, passage, change: say.value.trim() });
      toast(passage ? "Changing the words you selected…" : "Changing the scene…"); watchJob(r.job, () => go("chapters", { chapter: n }), { here: true }); };
    say.addEventListener("keydown", (e) => { if (e.key === "Enter") send(); });
    sec.append(prose, h("div", { class: "row scenechange" }, say, h("button", { class: "btn", onclick: send }, "Change it")));
    if (k < ch.scenes.length - 1) sec.append(h("p", { class: "muted center" }, "* * *"));
  });
  sec.append(h("p", { class: "muted small" }, "Tip: select some words first to change only those."),
    h("div", { class: "row" }, ch.can_undo ? h("button", { class: "btn ghost", onclick: async () => { await api(`${B}/chapters/${n}/undo`, {}); go("chapters", { chapter: n }); } }, "Undo the last change") : null,
      h("button", { class: "btn ghost", onclick: () => editChapter(body, B, n, ch.text, go) }, "Edit the text myself")));
  body.replaceChildren(sec);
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

// ------------------------------------------------------------------ the webtoon: the look picked once, a skimmable plan, one panel at a time
async function bookWebtoon(body, b, pid, B, go, arg) {
  if (!b.look_locked) {
    body.append(h("section", { class: "card" }, h("h3", {}, "First, pick the look"),
      h("p", { class: "muted small" }, "Vyru draws the same six moments in a few looks; you pick the one you like by eye, and the book keeps it."),
      h("div", { class: "row" }, ...startButtons("Draw the look test", 900, async (ov) => { started(await api(`projects/${pid}/look-test`, { overnight: ov }), "Drawing the look test"); }, true)),
      details("Pick from a look test you've already drawn", h("p", { class: "muted small" }, "Open the look test's pictures in this book's folder and choose one there."),
        h("button", { class: "btn ghost", onclick: () => show("project", pid) }, "Open the folder"))));
    return;
  }
  if (arg.chapter) return panelPlan(body, b, pid, B, go, arg.chapter, arg.panel);
  body.append(h("section", { class: "card" }, h("h3", {}, "Chapters"), h("ul", { class: "list" }, b.chapters.filter((ch) => ch.written).map((ch) => h("li", {},
    h("span", { class: "status " + (ch.exported ? "good" : ch.panels ? "warn" : "") }, ch.exported ? "Webtoon ready" : ch.panels ? `${ch.drawn} of ${ch.panels} drawn` : "Not started"),
    h("span", { class: "grow" }, `Chapter ${ch.number}`),
    h("button", { class: "btn", onclick: () => go("webtoon", { chapter: ch.number }) }, ch.panels ? "Open" : "Plan the panels"))))));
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
