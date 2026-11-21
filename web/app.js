// Vyru page. Plain JavaScript, no outside libraries; everything stays on this PC.
"use strict";

const state = { screen: "home", plan: null, templateHint: null, templates: [], status: null, jobs: [],
  project: localStorage.getItem("vyru.project") || null };
const $ = (id) => document.getElementById(id);

// The browser's own append/replaceChildren write "null" for a missing optional part; skip those instead.
for (const name of ["append", "replaceChildren"]) {
  const native = Element.prototype[name];
  Element.prototype[name] = function (...kids) { return native.apply(this, kids.flat().filter((k) => k !== null && k !== undefined && k !== false)); };
}

function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) if (kid !== null && kid !== undefined && kid !== false)
    el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  return el;
}

async function api(path, body) {
  const opts = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json", "X-Vyru": "1" }, body: JSON.stringify(body) };
  const r = await fetch("/api/" + path, opts);
  const data = await r.json().catch(() => ({}));
  if (!r.ok) { toast(data.error || "Something went wrong."); throw new Error(data.error || r.status); }
  return data;
}

let toastTimer;
function toast(text) {
  const t = $("toast"); t.textContent = text; t.classList.remove("hidden");
  clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.add("hidden"), 6000);
}

const TITLES = { home: "Home", project: "Project", library: "Library", templates: "Templates", timeline: "Timeline",
  design3d: "3D design", queue: "Queue", system: "System", help: "Help" };

function show(screen) {
  state.screen = screen;
  document.querySelectorAll(".ri").forEach((b) => {
    const on = b.dataset.screen === screen;
    b.classList.toggle("on", on); on ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current");
  });
  $("screen-title").textContent = TITLES[screen];
  // each visit draws into its own box: a slow screen that finishes after you moved on fills a box that is no
  // longer on the page, instead of adding its cards to the screen you are on now
  const c = h("div", { class: "screen" });
  $("content").replaceChildren(c);
  (SCREENS[screen] || SCREENS.later)(c);
}

// ------------------------------------------------------------------ Home and Gemma's plan
function homeScreen(c) {
  const input = h("input", { "aria-label": "Describe what you want to make", id: "cmd",
    placeholder: state.templateHint ? `Describe your ${state.templateHint.name.toLowerCase()}…` : "Type what you want to make, in your own words" });
  const go = async () => {
    const text = input.value.trim(); if (!text) return input.focus();
    const res = await api("guide/plan", { text, template: state.templateHint && state.templateHint.id });
    if (res.pick_template) { state.plan = null; renderPick(res.pick_template); return; }
    state.plan = res; state.templateHint = null; renderPlan();
  };
  input.addEventListener("keydown", (e) => { if (e.key === "Enter") go(); });
  c.append(h("section", { class: "card" },
    h("h2", { class: "big" }, "What do you want to make?"),
    h("label", { class: "cmdbox" }, input, h("button", { class: "btn primary", onclick: go }, "Plan it")),
    h("div", { class: "row" }, state.templates.slice(0, 6).map((t) =>
      h("button", { class: "chip", onclick: () => { state.templateHint = t; show("home"); } }, t.name))),
    h("p", { class: "muted small" }, "Gemma turns your words into a plan and asks about anything you didn't say. Nothing uses the GPU until you press Start."),
    h("div", { id: "plan" })));
  const waiting = state.jobs.filter((j) => ["waiting", "failed", "paused"].includes(j.state));
  const waitBox = h("section", { class: "card" }, h("h3", {}, "Waiting for you"),
    waiting.length ? h("ul", { class: "list" }, waiting.map(jobRow)) : h("p", { class: "muted", id: "nothing-waiting" }, "Nothing is waiting."));
  c.append(waitBox);
  api("characters/waiting").then((chars) => {
    if (!chars.length) return;
    $("nothing-waiting")?.remove();
    waitBox.append(h("ul", { class: "list" }, chars.map((ch) => h("li", {}, h("span", { class: "led warn" }),
      h("div", { class: "grow" }, h("div", {}, ch.name), h("div", { class: "muted small" }, `${ch.options} sheet options: pick the one you like`)),
      h("button", { class: "btn primary", onclick: () => openItem(ch.id) }, "Pick a sheet")))));
  }).catch(() => {});
  const tray = h("section", { class: "card" }, h("h3", {}, "Review tray"), h("p", { class: "muted" }, "Loading…"));
  c.append(tray);
  reviewTray(tray);
  if (state.plan) renderPlan();
  input.focus();
}

// Pictures that still failed their checks after the automatic redraws wait here with the reasons.
async function reviewTray(box) {
  const items = await api("review");
  const head = h("h3", {}, "Review tray");
  if (!items.length) { box.replaceChildren(head, h("p", { class: "muted" }, "Nothing to review. Pictures that still fail their checks after the automatic redraws wait here.")); return; }
  const act = (id, verb) => async () => {
    const res = await api(`review/${id}/${verb}`, {});
    toast(verb === "redo" ? "Drawing it again — see Queue." : "Accepted.");
    if (res.job) refreshJobs();
    reviewTray(box);
  };
  box.replaceChildren(head, h("ul", { class: "list" }, items.map((i) => h("li", {},
    thumb(i.id, "Picture waiting for review"),
    h("div", { class: "grow" }, h("div", {}, i.why.length ? i.why.join(" · ") : "Waiting for your look"),
      h("div", { class: "muted small" }, `${i.tries} ${i.tries === 1 ? "try" : "tries"}`)),
    h("button", { class: "btn primary", onclick: act(i.id, "accept") }, "Accept"),
    i.can_redo ? h("button", { class: "btn", onclick: act(i.id, "redo") }, "Redo") : null))));
}

function renderPick(ids) {
  const box = $("plan"); box.replaceChildren(h("div", { class: "card accent" }, h("div", { class: "tag" }, "Which of these did you mean?"),
    h("div", { class: "row" }, ids.map((id) => { const t = state.templates.find((x) => x.id === id) || { id, name: id };
      return h("button", { class: "chip", onclick: () => { state.templateHint = t; $("cmd").focus(); toast(`Now tell Gemma about your ${t.name.toLowerCase()}.`); } }, t.name); }))));
}

function renderPlan() {
  const p = state.plan, box = $("plan"); if (!box) return;
  const tpl = state.templates.find((t) => t.id === p.template);
  const said = Object.entries(p.values).filter(([, v]) => v.confirmed);
  const card = h("div", { class: "card accent" },
    h("div", { class: "row between" }, h("div", {}, h("div", { class: "tag" }, "Gemma's plan"), h("h3", {}, p.template_name)),
      h("span", { class: "chip" }, p.questions.length ? `${p.questions.length} question${p.questions.length > 1 ? "s" : ""} left` : "Ready")),
    said.length ? h("div", { class: "row small" }, h("span", { class: "muted" }, "Settled:"),
      said.map(([k, v]) => h("span", { class: "chip" }, h("span", { class: "ok" }, "✓"), `${needLabel(tpl, k)}: ${shortValue(v.value)}`,
        v.source === "you_choose" ? h("span", { class: "muted" }, " (Gemma chose)") : v.source === "default" ? h("span", { class: "muted" }, " (default)") : null))) : null,
    p.questions.map((q) => questionRow(p, q)),
    h("div", { class: "row" },
      h("button", { class: "btn primary", disabled: !p.ready, onclick: () => approve(false) }, p.weight === "heavy" ? "Start now" : "Start"),
      p.weight === "heavy" ? h("button", { class: "btn", disabled: !p.ready, onclick: () => approve(true) }, "Queue for tonight") : null,
      h("button", { class: "btn ghost", onclick: () => { state.plan = null; box.replaceChildren(); $("cmd").focus(); } }, "Change my words")));
  box.replaceChildren(card);
}

function needLabel(tpl, key) { const n = tpl && tpl.needs.find((x) => x.key === key); return n ? n.label : key; }
function shortValue(v) { const s = String(v); return s.length > 40 ? s.slice(0, 40) + "…" : s; }

function questionRow(p, q) {
  const send = async (body) => { state.plan = await api("guide/answer", { plan: p.id, key: q.key, ...body }); renderPlan(); };
  const row = h("div", { class: "q" }, h("div", { class: "row between" }, h("strong", {}, q.text),
    q.reason === "guess" ? h("span", { class: "chip guess" }, "Gemma's guess: " + shortValue(q.guess))
      : q.reason !== "needs_unit" && q.guess != null && q.guess !== "" ? h("span", { class: "chip guess" }, "Gemma suggests: " + shortValue(q.guess) + " — press You choose to use it") : null));
  const opts = h("div", { class: "row" });
  if (q.reason === "needs_unit") {
    ["mm", "cm", "m", "in"].forEach((u) => opts.append(h("button", { class: "chip", onclick: () => send({ value: `${q.guess} ${u}` }) }, `${q.guess} ${u}`)));
    row.append(opts);
    return row;
  }
  if (q.choices.length) {
    q.choices.forEach((ch) => opts.append(h("button", { class: "chip" + (q.guess === ch.value ? " guess" : ""), onclick: () => send({ value: ch.value }) }, ch.label)));
  } else if (["text", "number", "size", "range"].includes(q.kind)) {
    const inp = h("input", { "aria-label": q.text, value: q.guess && q.reason !== "missing" ? q.guess : "", placeholder: q.kind === "size" ? "for example 80 cm" : "" });
    inp.addEventListener("keydown", (e) => { if (e.key === "Enter" && inp.value.trim()) send({ value: inp.value.trim() }); });
    opts.append(inp, h("button", { class: "btn", onclick: () => inp.value.trim() && send({ value: inp.value.trim() }) }, "OK"));
  } else if (q.kind === "file") {
    const pick = h("input", { type: "file", accept: ".docx,.txt,.md,.pdf", "aria-label": q.text });
    pick.addEventListener("change", async () => { if (!pick.files[0]) return;
      const up = await upload(pick.files[0]); send({ value: up.path }); });
    opts.append(pick);
  } else if (["image", "item"].includes(q.kind)) {
    const need = (state.templates.find((t) => t.id === p.template)?.needs || []).find((n) => n.key === q.key) || {};
    opts.append(pickerRow({ ...q, item_kind: need.item_kind }, send));
  }
  if (q.reason === "guess") opts.append(h("button", { class: "btn ghost", onclick: async () => { state.plan = await api("guide/confirm", { plan: p.id, key: q.key }); renderPlan(); } }, "Keep Gemma's guess"));
  opts.append(h("button", { class: "btn ghost", onclick: () => send({ you_choose: true }) }, "You choose"));
  row.append(opts);
  return row;
}

async function approve(overnight) {
  const res = await api("guide/approve", { plan: state.plan.id, start_now: !overnight, overnight, project: state.project });
  state.plan = null; toast(overnight ? "Queued for the overnight window." : "Started — follow it in the Queue.");
  await refreshJobs(); show("queue");
  return res;
}

async function upload(file) {
  if (file.size > 14 * 1024 * 1024) { toast("That file is too big to import (14 MB at most)."); throw new Error("too big"); }
  const data = await new Promise((ok, fail) => { const r = new FileReader();
    r.onload = () => ok(String(r.result).split(",")[1]); r.onerror = fail; r.readAsDataURL(file); });
  return api("uploads", { name: file.name, data, project: state.project });
}

// ------------------------------------------------------------------ Project: the story, its lengths, characters and chapters
const PRESETS = { chapter_words: { short: "1500–2500", normal: "2500–3500", long: "4000–6000" },
  panels: { short: "25–40", normal: "40–60", long: "60–80" } };

async function projectScreen(c) {
  const [projects, libChars] = await Promise.all([api("projects"), api("library?kind=character").catch(() => [])]);
  state.libChars = libChars.filter((x) => x.data && x.data.state === "ready");
  if (state.project && !projects.some((p) => p.id === state.project)) state.project = null;
  const pick = h("select", { "aria-label": "Project" }, h("option", { value: "" }, projects.length ? "Choose a project…" : "No projects yet"),
    projects.map((p) => h("option", { value: p.id, selected: p.id === state.project }, p.name)));
  pick.addEventListener("change", () => { state.project = pick.value || null; localStorage.setItem("vyru.project", state.project || ""); show("project"); });
  const name = h("input", { "aria-label": "New project name", placeholder: "New project name" });
  const make = async () => { if (!name.value.trim()) return name.focus();
    const r = await api("projects", { name: name.value.trim() }); state.project = r.id; localStorage.setItem("vyru.project", r.id); show("project"); };
  c.append(h("section", { class: "card" }, h("div", { class: "row between" }, h("h3", {}, "Project"), pick),
    h("div", { class: "row" }, h("label", { class: "cmdbox" }, name), h("button", { class: "btn", onclick: make }, "Make a project"))));
  if (!state.project) return;
  const d = await api(`projects/${state.project}/story`);
  const s = d.story;
  const P = `projects/${state.project}`;

  // the story
  const premise = h("textarea", { rows: 4, "aria-label": "Premise", placeholder: "What is the story about? A few sentences." }); premise.value = s.premise || "";
  const rules = h("textarea", { rows: 3, "aria-label": "Writing rules", placeholder: "Your writing rules (point of view, tense, tone, words to avoid…)" }); rules.value = s.writing_rules || "";
  const lang = h("input", { "aria-label": "Language", value: s.language || "English" });
  const saveStory = async () => { await api(`${P}/story`, { changes: { premise: premise.value, writing_rules: rules.value, language: lang.value } }); toast("Story saved."); };
  c.append(h("section", { class: "card" }, h("h3", {}, "The story"),
    h("label", { class: "field" }, h("strong", {}, "Premise"), premise),
    h("label", { class: "field" }, h("strong", {}, "Writing rules"), rules),
    h("div", { class: "row" }, h("label", { class: "field" }, h("strong", {}, "Language"), lang),
      h("span", { class: "muted small grow" }, s.guide.world ? "Story guide written · " : "Gemma writes the story guide (world, power system, tone, rules) before the first chapter · ",
        [plural(d.memory.summaries, "chapter summary", "chapter summaries"), plural(d.memory.arcs, "arc", "arcs"),
          plural(d.memory.open_threads, "open thread", "open threads")].join(" · ")),
      h("button", { class: "btn primary", onclick: saveStory }, "Save"))));

  // lengths, kept until changed
  const lengthRow = (key, label) => {
    const custom = h("input", { "aria-label": label + " (your own range)", placeholder: "for example 2500-3500", value: s.lengths[key].join("-") });
    const set = async (v) => { await api(`${P}/story`, { changes: { lengths: { [key]: v } } }); toast(`${label}: kept until you change it.`); show("project"); };
    custom.addEventListener("keydown", (e) => { if (e.key === "Enter") set(custom.value); });
    return h("div", { class: "row" }, h("strong", { class: "lab" }, label),
      Object.entries(PRESETS[key]).map(([k, v]) => h("button", { class: "chip" + (v.replace("–", "-") === s.lengths[key].join("-") ? " on" : ""), onclick: () => set(k) }, `${k[0].toUpperCase() + k.slice(1)} ${v}`)),
      custom, h("button", { class: "btn ghost", onclick: () => set(custom.value) }, "Use"));
  };
  c.append(h("section", { class: "card" }, h("h3", {}, "Lengths"),
    lengthRow("chapter_words", "Words per chapter"), lengthRow("panels", "Panels per chapter"),
    h("p", { class: "muted small" }, "Long chapters are written scene by scene. Chapters with many panels are heavy jobs: Start them yourself or queue them for the night.")));

  // write, help, import
  const count = h("input", { type: "number", min: 1, max: 100, value: 1, "aria-label": "How many chapters", class: "num" });
  const note = h("input", { "aria-label": "Direction for these chapters (optional)", placeholder: "Anything these chapters should do (optional)" });
  const write = (overnight) => async () => { await api(`${P}/write`, { count: Number(count.value) || 1, note: note.value, start_now: !overnight, overnight });
    toast(overnight ? "Queued for the overnight window." : "Writing — follow it in the Queue."); refreshJobs(); };
  const scene = h("input", { "aria-label": "Describe a scene", placeholder: "Describe a scene you'd like help with" });
  const askScene = async () => { if (!scene.value.trim()) return scene.focus(); await api(`${P}/scene`, { scene: scene.value }); toast("Drafting the scene — it appears under Drafts."); refreshJobs(); };
  const novel = h("input", { type: "file", accept: ".docx,.txt,.md,.pdf", "aria-label": "Novel file to import" });
  const doImport = async (overnight) => { if (!novel.files[0]) return toast("Pick the novel file first.");
    const up = await upload(novel.files[0]); await api(`${P}/import`, { path: up.path, start_now: !overnight, overnight });
    toast("Importing — Gemma builds the story memory, then the characters wait for you here."); refreshJobs(); };
  c.append(h("section", { class: "card" }, h("h3", {}, "Write"),
    h("div", { class: "row" }, h("span", {}, "Next"), count, h("span", {}, "chapters"), h("label", { class: "cmdbox" }, note),
      h("button", { class: "btn primary", onclick: write(false) }, "Write now"), h("button", { class: "btn", onclick: write(true) }, "Queue for tonight")),
    h("div", { class: "row" }, h("label", { class: "cmdbox" }, scene), h("button", { class: "btn", onclick: askScene }, "Help with this scene")),
    h("div", { class: "row" }, h("strong", {}, "Import your own novel"), novel,
      h("button", { class: "btn", onclick: () => doImport(false) }, "Import now"), h("button", { class: "btn ghost", onclick: () => doImport(true) }, "Tonight")),
    d.drafts.length ? h("div", { class: "row small" }, h("span", { class: "muted" }, "Drafts:"), d.drafts.slice(0, 8).map((n) =>
      h("button", { class: "chip", onclick: async () => reader(c, n, (await api(`${P}/drafts/${encodeURIComponent(n)}`)).text) }, n.replace("draft-", "").replace(".md", "")))) : null));

  // characters
  const waiting = d.cast.filter((x) => x.confirmed === false);
  const castOp = async (body) => { await api(`${P}/cast`, body); show("project"); };
  const addName = h("input", { "aria-label": "New character's name", placeholder: "Name" });
  const addNote = h("input", { "aria-label": "Notes about the character", placeholder: "Notes (who they are, how they look)", class: "wide" });
  c.append(h("section", { class: "card" }, h("div", { class: "row between" }, h("h3", {}, `Characters (${d.cast.length})`),
      waiting.length ? h("button", { class: "btn primary", onclick: () => castOp({ op: "confirm_all" }) }, waiting.length === 1 ? "Keep the one found" : `Keep all ${waiting.length} found`) : null),
    waiting.length ? h("p", { class: "warn small" }, "Gemma found these characters in your novel. Keep them, remove the ones that aren't characters, or mark two names as the same person.") : null,
    h("ul", { class: "list" }, d.cast.map((ch) => {
      const drawn = h("select", { "aria-label": `Drawn from a library character` }, h("option", { value: "" }, "Drawn from words only"),
        (state.libChars || []).map((lc) => h("option", { value: lc.id, selected: lc.id === ch.library_id }, `Drawn from ${lc.name}'s sheet`)));
      drawn.addEventListener("change", () => castOp({ op: "link", id: ch.id, library_id: drawn.value }));
      const same = h("select", { "aria-label": `Same person as` }, h("option", { value: "" }, "Same person as…"),
        d.cast.filter((o) => o.id !== ch.id).map((o) => h("option", { value: o.id }, o.name)));
      same.addEventListener("change", () => same.value && castOp({ op: "merge", keep: same.value, other: ch.id }));
      return h("li", {}, h("span", { class: "led " + (ch.confirmed === false ? "warn" : "good") }),
        h("div", { class: "grow" }, h("div", {}, ch.name, ch.aliases ? h("span", { class: "muted" }, ` (${ch.aliases})`) : null),
          h("div", { class: "muted small" }, [ch.role, ch.first_chapter ? `from chapter ${ch.first_chapter}` : "", ch.appearance ? "look written" : "no look yet"].filter(Boolean).join(" · "))),
        ch.confirmed === false ? h("button", { class: "btn", onclick: () => castOp({ op: "update", id: ch.id, fields: {} }) }, "Keep") : null,
        drawn, same, h("button", { class: "btn ghost", onclick: () => castOp({ op: "remove", id: ch.id }) }, "Remove"));
    })),
    h("div", { class: "row" }, addName, addNote, h("button", { class: "btn", onclick: () => addName.value.trim() && castOp({ op: "add", name: addName.value.trim(), description: addNote.value }) }, "Add"))));

  // archive or delete the project (delete only after a dry run)
  const danger = h("section", { class: "card" }, h("h3", {}, "Archive or delete"),
    h("p", { class: "muted small" }, "Archive packs the project into one zip and hides it. Delete removes its story, pictures, videos, drafts and exports after showing exactly what would go."),
    h("div", { class: "row" },
      h("button", { class: "btn", onclick: async () => { const r = await api(`projects/${state.project}/archive`, {}); toast("Archived to " + r.path); state.project = null; show("project"); } }, "Archive"),
      h("button", { class: "btn ghost", onclick: async () => {
        const plan = await api(`projects/${state.project}/delete-plan`);
        const keep = plan.only_here.map((i) => { const cb = h("input", { type: "checkbox", value: i.id }); return h("label", { class: "row small" }, cb, `Also delete ${i.name} (only used here)`); });
        danger.querySelector(".plan")?.remove();
        danger.append(h("div", { class: "card accent plan" }, h("p", {}, `This would delete ${plan.files} files (${gb(plan.folder_bytes)}). Shared library items stay.`), ...keep,
          h("button", { class: "btn", onclick: async () => {
            const items = keep.map((l) => l.querySelector("input")).filter((x) => x.checked).map((x) => x.value);
            await api(`projects/${state.project}/delete`, { confirm: "delete", items }); toast("Project deleted."); state.project = null; show("project"); } }, "Yes, delete it")));
      } }, "Delete…")));
  c.append(danger);

  // chapters
  const style = h("select", { "aria-label": "Webtoon style" }, ["manhwa", "anime", "realistic", "cartoon", "painted"].map((v) => h("option", { value: v, selected: v === (s.style || "manhwa") }, v)));
  const chapterRow = (ch) => {
    const bits = [ch.source === "imported" ? "imported" : "written", `${ch.words} words`, ch.memory ? "memory ✓" : "memory pending"];
    if (ch.panels) bits.push(`${ch.drawn}/${ch.panels} panels`);
    if (ch.flagged) bits.push(`${ch.flagged} flagged`);
    if (ch.exported) bits.push("slices made");
    return h("li", {}, h("span", { class: "led " + (ch.exported ? "good" : ch.written && ch.memory ? "" : "warn") }),
      h("div", { class: "grow" }, h("div", {}, `Chapter ${ch.number}${ch.title ? ": " + ch.title : ""}`), h("div", { class: "muted small" }, bits.join(" · "))),
      h("button", { class: "btn ghost", onclick: async () => reader(c, `Chapter ${ch.number}`, (await api(`${P}/chapters/${ch.number}`)).text) }, "Read"),
      h("button", { class: "btn", disabled: !(ch.written && ch.memory), onclick: async () => {
        await api(`${P}/chapters/${ch.number}/webtoon`, { style: style.value, start_now: true }); toast("Making the webtoon chapter — follow it in the Queue."); refreshJobs(); } }, "Make webtoon"),
      h("button", { class: "btn ghost", title: "Go back to how the story stood after this chapter", onclick: async () => {
        if (!confirm(`Remove every chapter after ${ch.number} and go back to the story memory as it was then?`)) return;
        await api(`${P}/rewind`, { after: ch.number }); show("project"); } }, "Rewind to here"));
  };
  c.append(h("section", { class: "card" }, h("div", { class: "row between" }, h("h3", {}, `Chapters (${d.chapters.length})`), h("label", { class: "row small" }, "Webtoon style", style)),
    d.chapters.length ? h("ul", { class: "list" }, d.chapters.map(chapterRow)) : h("p", { class: "muted" }, "No chapters yet: write some, or import your novel.")));
}

function plural(n, one, many) { return `${n} ${n === 1 ? one : many}`; }

function reader(c, title, text) {
  const box = h("section", { class: "card accent" }, h("div", { class: "row between" }, h("h3", {}, title),
    h("button", { class: "btn ghost", onclick: () => box.remove() }, "Close")), h("div", { class: "prose" }, text));
  c.prepend(box); box.scrollIntoView({ behavior: "smooth" });
}

// ------------------------------------------------------------------ Queue
function jobRow(j) {
  const busy = j.state === "running" && !(j.progress > 0);  // working, no step finished yet: a moving bar, not an empty one
  const bar = h("div", { class: busy ? "bar busy" : "bar", title: busy ? "Working…" : null }, h("span"));
  if (!busy) bar.firstChild.style.width = Math.round((j.progress || 0) * 100) + "%";
  const act = (verb) => async () => { await api(`jobs/${j.id}/${verb}`, {}); refreshJobs(); };
  const buttons = [];
  if (["waiting", "paused", "stopped", "failed"].includes(j.state)) buttons.push(h("button", { class: "btn primary", onclick: act("start") }, j.state === "failed" ? "Retry" : "Start"));
  if (["running", "queued"].includes(j.state)) buttons.push(h("button", { class: "btn", onclick: act("pause") }, "Pause"));
  if (["running", "queued", "waiting", "paused"].includes(j.state)) buttons.push(h("button", { class: "btn ghost", onclick: act("stop") }, "Stop"));
  const led = { running: "good", failed: "bad", waiting: "warn", paused: "warn" }[j.state] || "";
  return h("li", {}, h("span", { class: "led " + led }), h("div", { class: "grow" }, h("div", {}, j.title),
    h("div", { class: "muted small" }, `${busy ? "working" : j.state} · ${j.weight}`), j.error_plain ? h("div", { class: "bad small" }, j.error_plain) : null),
    bar, ...buttons);
}

function queueScreen(c) {
  const paused = state.status && state.status.paused.length;
  c.append(h("section", { class: "card" }, h("div", { class: "row between" }, h("h3", {}, "Jobs"),
    paused ? h("button", { class: "btn primary", onclick: async () => { await api("resume-all", {}); refreshStatus(); } }, "Resume") : null),
    paused ? h("p", { class: "warn" }, "Paused: " + state.status.paused.map(reasonText).join(", ")) : null,
    state.jobs.length ? h("ul", { class: "list" }, state.jobs.map(jobRow)) : h("p", { class: "muted" }, "No jobs yet. Tell Gemma what you want on Home.")));
  api("summary").then((s) => c.append(h("section", { class: "card" }, h("h3", {}, "Overnight summary"),
    h("p", {}, `${s.finished} finished · ${s.failed.length} failed · ${s.waiting_for_you.length} waiting for you · ${s.heat_pauses} heat pauses`),
    s.dust_warning ? h("p", { class: "warn" }, "The card keeps reaching its temperature limit — that usually means dust or poor airflow.") : null)));
}

function reasonText(r) { return { user: "by you", game: "a game is running", heat: "the card is hot", game_closed: "the game closed — press Resume" }[r] || r; }

// ------------------------------------------------------------------ Templates, Library, Help
function templatesScreen(c) {
  const ORDER = ["Comics", "Characters", "Images", "Edits", "Video", "Audio", "Writing", "3D design", "Export"];
  const groups = {};
  ORDER.forEach((g) => (groups[g] = []));
  state.templates.forEach((t) => (groups[t.group] = groups[t.group] || []).push(t));
  Object.entries(groups).filter(([, list]) => list.length).forEach(([g, list]) => c.append(h("section", { class: "card" }, h("h3", {}, g),
    h("div", { class: "grid" }, list.map((t) => h("button", { class: "tcard", onclick: () => { state.templateHint = t; show("home"); } },
      h("strong", {}, t.name), h("span", { class: "muted small" }, t.description)))))));
}

// ------------------------------------------------------------------ one library item (character page included)
const ROLE_NAMES = { image: "Picture", option: "Sheet options", sheet: "Reference sheet", reference: "Expressions",
  sample: "Style frames", file: "Files", video: "Video", audio: "Sound" };

function fileThumb(id, role, n, label) {
  const src = `/api/library/${id}/file/${role}/${n}`;
  return h("button", { class: "thumbbtn", title: "See it full size", "aria-label": `See full size: ${label}`, onclick: () => viewer(src, label) },
    h("img", { class: "thumb", src, alt: "", loading: "lazy" }));
}

async function openItem(id) {
  state.itemId = id;
  show("library");
}

async function itemPage(c, id) {
  const it = await api(`library/${id}`);
  const act = async (verb, body = {}) => {
    const res = await api(`library/${id}/${verb}`, { ...body, project: state.project });
    if (res.job) { toast("Started — follow it in the Queue."); refreshJobs(); }
    else if (res.path) toast("Saved: " + res.path);
    else toast("Done.");
    itemPage(c, res.id && res.id !== id ? res.id : id);
  };
  const card = (it.data || {}).card || {};
  const head = h("section", { class: "card" },
    h("div", { class: "row between" }, h("div", {}, h("div", { class: "tag" }, it.kind.replace("_", " ") + ` · v${it.version}`), h("h3", {}, it.name)),
      h("div", { class: "row" },
        h("button", { class: "btn ghost", onclick: () => { state.itemId = null; show("library"); } }, "Back to the library"),
        h("button", { class: "btn", onclick: () => act(it.locked ? "unlock" : "lock") }, it.locked ? "Unlock" : "Lock"),
        h("button", { class: "btn", onclick: () => act("export") }, "Export package"))),
    it.locked ? h("p", { class: "muted small" }, "Locked: changes make a new version, so nothing changes by accident.") : null);
  const parts = [head];
  if (it.kind === "character") {
    parts.push(h("section", { class: "card" }, h("h3", {}, "Card"),
      h("p", {}, card.look || ""), card.outfit ? h("p", { class: "muted" }, "Usually wears " + card.outfit) : null,
      (card.fixed_traits || []).length ? h("p", {}, h("strong", {}, "Never changes: "), card.fixed_traits.join(", ")) : null));
    if (it.data.state === "choose_sheet") {
      parts.push(h("section", { class: "card accent" }, h("h3", {}, "Pick the sheet you like"),
        h("p", { class: "muted small" }, "Vyru keeps the one you pick as the reference sheet and draws an expression sheet from it."),
        h("div", { class: "row" }, Array.from({ length: it.file_counts.option || 0 }, (_, n) => h("div", { class: "pick" },
          fileThumb(id, "option", n, `Sheet option ${n + 1}`),
          h("button", { class: "btn primary", onclick: () => act("pick", { option: n + 1 }) }, `Use option ${n + 1}`))))));
    }
    const voices = h("select", { "aria-label": "Voice" }, h("option", { value: "" }, "No voice yet"));
    api("library?kind=voice").then((vs) => vs.forEach((v) => voices.append(h("option", { value: v.id, selected: v.id === it.data.voice }, v.name))));
    voices.addEventListener("change", () => voices.value && api(`library/${id}/voice`, { voice: voices.value }).then(() => toast("Voice linked.")));
    const sample = h("input", { type: "file", accept: "audio/*", class: "hidden", "aria-label": "Voice sample" });
    sample.addEventListener("change", async () => { if (!sample.files[0]) return; const up = await upload(sample.files[0]);
      await api("library/voice", { sample: up.path, name: `${card.name || it.name}'s voice`, character: id }); toast("Saving the voice — it is linked when ready."); });
    parts.push(h("section", { class: "card" }, h("h3", {}, "Voice"),
      h("p", { class: "muted small" }, "Voice lines for this character are spoken in this voice. A new voice needs 10–30 seconds of clear speech."),
      h("div", { class: "row" }, voices, h("button", { class: "btn", onclick: () => sample.click() }, "New voice from a sample…"), sample)));
    parts.push(h("section", { class: "card" }, h("h3", {}, "Make a LoRA"),
      h("p", { class: "muted small" }, "For a character you use a lot. Vyru packs a training set for HBL (you carry it over); after training, bring the LoRA back and check the test grid."),
      h("div", { class: "row" },
        h("button", { class: "btn", disabled: it.data.state !== "ready", onclick: () => act("lora_package") }, "Make the training package"),
        (it.data.loras || {}).moss ? h("button", { class: "btn", onclick: () => act("test_grid") }, "Draw the test grid") : null,
        (it.data.loras || {}).moss ? tryAgainForm(act) : null),
      it.data.lora_package ? h("p", { class: "small" }, "Package: " + it.data.lora_package) : null,
      (it.data.lora_tries || []).map((t) => h("p", { class: "small muted" }, `Changed ${t.change}: ${t.why}`))));
  }
  if (it.kind === "style_kit" && (it.data.palette || []).length) {
    parts.push(h("section", { class: "card" }, h("h3", {}, "Colours"), h("div", { class: "row" },
      it.data.palette.map((col) => { const sw = h("span", { class: "swatch", title: col }); sw.style.background = col; return sw; }))));
  }
  for (const [role, count] of Object.entries(it.file_counts || {})) {
    if (role === "option" && it.data.state === "choose_sheet") continue;
    if (role === "image" && ["character", "style_kit"].includes(it.kind)) continue;   // the same file as the sheet / first frame
    if (role === "image" && (it.file_counts || {}).video) continue;                    // a video's poster
    if (!count || !ROLE_NAMES[role]) continue;
    if (role === "video" || role === "audio") {
      parts.push(h("section", { class: "card" }, h("h3", {}, ROLE_NAMES[role]),
        Array.from({ length: count }, (_, n) => h(role, { controls: true, preload: "metadata", class: role === "video" ? "player" : "",
          src: `/api/library/${id}/file/${role}/${n}`, "aria-label": `${ROLE_NAMES[role]} ${n + 1}` }))));
      continue;
    }
    const imgs = !["file"].includes(role);
    parts.push(h("section", { class: "card" }, h("h3", {}, ROLE_NAMES[role] || role),
      imgs ? h("div", { class: "row" }, Array.from({ length: count }, (_, n) => fileThumb(id, role, n, `${ROLE_NAMES[role]} ${n + 1}`))) : h("p", {}, `${count} file(s)`)));
  }
  const toTimeline = async () => {
    if (!state.timeline) state.timeline = (await api("timelines", { name: `Timeline for ${it.name}`.slice(0, 80), shape: "landscape", project: state.project })).id;
    await api(`timelines/${state.timeline}/add`, { item: id }); toast("Added to the timeline."); show("timeline");
  };
  if (it.kind === "result" && (it.file_counts || {}).video) {
    const motion = h("input", { class: "grow", "aria-label": "What happens next", placeholder: "What happens next, e.g. the kite lifts away" });
    parts.push(h("section", { class: "card" }, h("h3", {}, "Carry on, smooth or use it"),
      h("div", { class: "row" }, motion, h("button", { class: "btn primary", onclick: () => act("carry_on", { motion: motion.value.trim() }) }, "Carry on")),
      h("div", { class: "row" }, h("button", { class: "btn", onclick: () => act("smooth") }, "Smooth it"),
        h("button", { class: "btn", onclick: toTimeline }, "Add to the timeline"))));
  } else if (it.kind === "result" && (it.file_counts || {}).audio) {
    parts.push(h("section", { class: "card" }, h("div", { class: "row" }, h("button", { class: "btn", onclick: toTimeline }, "Add to the timeline"))));
  }
  if (it.kind === "result" && (it.file_counts || {}).image && !(it.file_counts || {}).video) {
    const motion = h("input", { class: "grow", "aria-label": "How it moves", placeholder: "How it moves, e.g. the lanterns sway" });
    parts.push(h("section", { class: "card" }, h("h3", {}, "Animate"),
      h("div", { class: "row" }, motion, h("button", { class: "btn", onclick: () => act("animate", { motion: motion.value.trim() }) }, "Animate (heavy)"),
        h("button", { class: "btn ghost", onclick: toTimeline }, "Add to the timeline"))));
  }
  if (it.kind === "result" && (it.file_counts || {}).image && !(it.file_counts || {}).video) {
    const styleSel = h("select", { "aria-label": "Restyle as" }, ["manhwa", "anime", "realistic", "cartoon", "painted"].map((v) => h("option", { value: v }, v)));
    const dirSel = h("select", { "aria-label": "Extend which way" }, [["wider", "Wider"], ["taller", "Taller"], ["left", "Left"], ["right", "Right"], ["top", "Top"], ["bottom", "Bottom"]].map(([v, l]) => h("option", { value: v }, l)));
    const outfit = h("input", { "aria-label": "New outfit", placeholder: "New outfit, e.g. a green raincoat" });
    parts.push(h("section", { class: "card" }, h("h3", {}, "Edit"),
      h("div", { class: "row" }, h("button", { class: "btn primary", onclick: () => markSpot(id, it.name, (box, change) => act("fix", { box, change })) }, "Fix a spot…")),
      h("div", { class: "row" }, dirSel, h("button", { class: "btn", onclick: () => act("extend", { direction: dirSel.value, amount: "0.5" }) }, "Extend")),
      h("div", { class: "row" }, styleSel, h("button", { class: "btn", onclick: () => act("restyle", { style: styleSel.value }) }, "Restyle")),
      h("div", { class: "row" }, outfit, h("button", { class: "btn", onclick: () => outfit.value.trim() && act("outfit", { outfit: outfit.value.trim() }) }, "Swap outfit"))));
  }
  if (it.kind === "result" && it.recipe && it.recipe.asked) {
    parts.push(h("section", { class: "card" }, h("h3", {}, "Recipe"),
      h("p", { class: "small" }, `Seed ${it.recipe.seed ?? "–"} · ${it.recipe.workflow || ""} · ${it.recipe.width || ""}×${it.recipe.height || ""}`),
      h("div", { class: "row" }, h("button", { class: "btn", onclick: () => act("again") }, "Make again"),
        (it.file_counts || {}).video ? null : h("button", { class: "btn", onclick: () => act("variations", { count: 3 }) }, "Make 3 variations"))));
  }
  c.replaceChildren(...parts);
}

// draw a box on the picture, say what it should become
function markSpot(id, label, done) {
  const src = `/api/library/${id}/file/image/0`;
  let start = null, box = null;
  const img = h("img", { src, alt: label, draggable: "false" });
  const rect = h("div", { class: "spotbox hidden" });
  const stage = h("div", { class: "spotstage" }, img, rect);
  const change = h("input", { "aria-label": "What the marked area should become", placeholder: "What should the marked area become?", class: "wide" });
  const close = () => { wrap.remove(); document.removeEventListener("keydown", esc); };
  const esc = (e) => { if (e.key === "Escape") close(); };
  const go = h("button", { class: "btn primary", onclick: () => {
    if (!box) { toast("Drag over the picture to mark the spot first."); return; }
    if (!change.value.trim()) { change.focus(); return; }
    done(box, change.value.trim()); close();
  } }, "Redraw this spot");
  const pos = (e) => { const r = img.getBoundingClientRect(); return [Math.min(Math.max((e.clientX - r.left) / r.width, 0), 1), Math.min(Math.max((e.clientY - r.top) / r.height, 0), 1)]; };
  const paint = () => { const r = img.getBoundingClientRect(), s = stage.getBoundingClientRect();
    rect.classList.remove("hidden");
    rect.style.left = (r.left - s.left + box[0] * r.width) + "px"; rect.style.top = (r.top - s.top + box[1] * r.height) + "px";
    rect.style.width = ((box[2] - box[0]) * r.width) + "px"; rect.style.height = ((box[3] - box[1]) * r.height) + "px"; };
  stage.addEventListener("pointerdown", (e) => { start = pos(e); box = null; stage.setPointerCapture(e.pointerId); });
  stage.addEventListener("pointermove", (e) => { if (!start) return; const p = pos(e);
    box = [Math.min(start[0], p[0]), Math.min(start[1], p[1]), Math.max(start[0], p[0]), Math.max(start[1], p[1])]; paint(); });
  stage.addEventListener("pointerup", () => { start = null; if (box && (box[2] - box[0] < 0.01 || box[3] - box[1] < 0.01)) { box = null; rect.classList.add("hidden"); } });
  const wrap = h("div", { class: "viewer", role: "dialog", "aria-label": "Mark the spot to fix" }, stage,
    h("div", { class: "row" }, change, go, h("button", { class: "btn", onclick: close }, "Cancel")),
    h("p", { class: "muted small" }, "Drag over the picture to mark the area. Only that area is redrawn; the rest stays exactly as it is."));
  document.addEventListener("keydown", esc);
  document.body.append(wrap);
}

function tryAgainForm(act) {
  const box = h("details", { class: "grow" }, h("summary", {}, "The test grid isn't right: Try again"));
  const ask = (label, key) => { const cb = h("input", { type: "checkbox", "data-k": key }); return h("label", { class: "row small" }, cb, label); };
  box.append(ask("It doesn't look like the character", "unlike"), ask("It ignores the rest of the prompt or looks over-done", "burnt"),
    ask("A never-changing trait comes and goes", "traits"),
    h("button", { class: "btn", onclick: () => {
      const v = (k) => box.querySelector(`[data-k=${k}]`).checked;
      act("try_again", { assessment: { likeness: v("unlike") ? 0.3 : 0.8, follows_prompt: v("burnt") ? 0.3 : 0.8,
        looks_burnt: v("burnt"), fixed_traits_ok: !v("traits") } });
    } }, "Try again"));
  return box;
}

// picking a picture or a library item for a plan question
function pickerRow(q, send) {
  const row = h("div", { class: "row" });
  if (q.kind === "image") {
    const file = h("input", { type: "file", accept: "image/*", "aria-label": q.text });
    file.addEventListener("change", async () => { if (!file.files[0]) return; const up = await upload(file.files[0]); send({ value: up.path }); });
    row.append(file);
  }
  const kind = q.kind === "image" ? "result" : (q.item_kind || "");
  api(`library?kind=${kind}`).then((items) => {
    row.append(...items.slice(0, 12).map((i) => h("button", { class: "chip", onclick: () => send({ value: i.id }) },
      (i.files.image || []).length ? h("img", { class: "mini", src: `/api/library/${i.id}/image`, alt: "" }) : null, i.name)));
    if (!items.length && q.kind === "item") row.append(h("span", { class: "muted small" }, `No ${kind.replace("_", " ") || "item"} in the library yet.`));
  });
  return row;
}

// a small picture that opens full size on click (Esc or a click closes it)
function thumb(id, label) {
  const src = `/api/library/${id}/image`;
  return h("button", { class: "thumbbtn", title: "See it full size", "aria-label": `See full size: ${label}`, onclick: () => viewer(src, label) },
    h("img", { class: "thumb", src, alt: "", loading: "lazy" }));
}

function viewer(src, label) {
  const close = () => { box.remove(); document.removeEventListener("keydown", esc); };
  const esc = (e) => { if (e.key === "Escape") close(); };
  const box = h("div", { class: "viewer", role: "dialog", "aria-label": label, onclick: (e) => { if (e.target === box) close(); } },
    h("img", { src, alt: label }),
    h("div", { class: "row" }, h("span", { class: "muted small grow" }, label),
      h("a", { class: "btn ghost", href: src, target: "_blank", rel: "noopener" }, "Open in a new tab"),
      h("button", { class: "btn", onclick: close }, "Close")));
  document.addEventListener("keydown", esc);
  document.body.append(box);
  box.querySelector("button").focus();
}

function libraryScreen(c) {
  if (state.itemId) { itemPage(c, state.itemId); return; }
  const q = h("input", { "aria-label": "Search the library", placeholder: "Search characters, styles, materials, results…" });
  const kind = h("select", { "aria-label": "Kind" }, ["", "character", "style_kit", "material", "place", "voice", "pose", "result"].map((k) => h("option", { value: k }, k ? k.replace("_", " ") : "Everything")));
  const list = h("ul", { class: "list" });
  const run = async () => {
    const items = await api(`library?q=${encodeURIComponent(q.value)}&kind=${kind.value}`);
    const reject = (id) => async () => { await api(`library/${id}/reject`, {}); toast("Back in the review tray on Home."); run(); };
    list.replaceChildren(...(items.length ? items.map((i) => h("li", {},
      (i.files.image || []).length ? thumb(i.id, i.name) : h("span", { class: "thumb ph" }, i.kind[0].toUpperCase()),
      h("div", { class: "grow" }, h("button", { class: "linkbtn", onclick: () => openItem(i.id) }, i.name), h("div", { class: "muted small" }, `${i.kind.replace("_", " ")} · v${i.version}${i.locked ? " · locked" : ""}${i.tags.includes("review") ? " · in the review tray" : ""}`)),
      i.kind === "result" && !i.tags.includes("review") ? h("button", { class: "btn ghost", onclick: reject(i.id), title: "Not right after all: back to the review tray" }, "Reject") : null)) : [h("li", { class: "muted" }, "Nothing here yet.")]));
  };
  q.addEventListener("input", run); kind.addEventListener("change", run);
  const frames = h("input", { type: "file", accept: "image/*", multiple: true, class: "hidden", "aria-label": "Frames for a style kit" });
  const kitName = h("input", { "aria-label": "Style kit name", placeholder: "Style kit name" });
  frames.addEventListener("change", async () => {
    if (!frames.files.length) return;
    const paths = [];
    for (const f of frames.files) paths.push((await upload(f)).path);
    const name = kitName.value.trim() || "My style";
    await api("library/style_kit", { frames: paths, name });
    toast("Saving the style kit — it appears here in a moment."); setTimeout(run, 1500);
  });
  const newChar = () => { state.templateHint = state.templates.find((t) => t.id === "character_sheet"); show("home"); };
  c.append(h("section", { class: "card" },
    h("div", { class: "row" }, h("label", { class: "cmdbox" }, q), kind),
    h("div", { class: "row" }, h("button", { class: "btn", onclick: newChar }, "New character"),
      kitName, h("button", { class: "btn", onclick: () => frames.click() }, "New style kit from your frames"), frames),
    list));
  run();
}

function helpScreen(c) {
  const q = h("input", { "aria-label": "Ask about Vyru", placeholder: "Ask about any screen, block, template or setting" });
  const out = h("div", { class: "card" });
  q.addEventListener("keydown", async (e) => { if (e.key !== "Enter") return;
    const res = await api("help?q=" + encodeURIComponent(q.value));
    out.replaceChildren(...(res.sections.length ? res.sections.map((s) => h("pre", { class: "log" }, s)) : [h("p", { class: "muted" }, "Nothing found in the docs.")])); });
  c.append(h("section", { class: "card" }, h("div", { class: "row between" }, h("h3", {}, "Help"),
      h("button", { class: "btn", onclick: () => tour(0) }, "Show me around")), h("label", { class: "cmdbox" }, q)), out);
}

// ------------------------------------------------------------------ System: services, self-check, settings
const EDITABLE = ["temp_pause_c", "temp_resume_c", "temp_sustain_s", "game_resume", "overnight_start", "overnight_end",
  "question_level", "max_redraws", "check_device", "low_space_gb", "update_check", "internet_allowed", "guide_model", "comfy_output_dir", "blender_exe"];

async function systemScreen(c) {
  const services = h("section", { class: "card" }, h("h3", {}, "Connections"), h("p", { class: "muted" }, "Checking…"));
  const check = h("section", { class: "card" }, h("div", { class: "row between" }, h("h3", {}, "Self-check"),
    h("button", { class: "btn", onclick: async () => { await api("selfcheck", {}); toast("Self-check started — the log appears here when it's done."); setTimeout(loadLog, 4000); } }, "Run self-check")),
    h("pre", { class: "log", id: "selfcheck-log" }, "No self-check yet."));
  const installed = h("section", { class: "card" }, h("div", { class: "row between" }, h("h3", {}, "What's already installed"),
    h("button", { class: "btn", onclick: async (e) => { e.target.disabled = true; const r = await api("inventory").finally(() => (e.target.disabled = false));
      installed.querySelector("pre").textContent = r.text; } }, "Check")),
    h("p", { class: "muted small" }, "Looks at the Pythons, packages, ffmpeg and driver already on this PC. It only reads; nothing is installed or changed."),
    h("pre", { class: "log" }, "Not checked yet."));
  const settings = h("section", { class: "card" }, h("h3", {}, "Settings"));
  const sketch = h("section", { class: "card" }, h("h3", {}, "SketchUp add-on"), h("p", { class: "muted small" }, "Looking for SketchUp…"));
  const models = h("section", { class: "card", id: "models-card" }, h("h3", {}, "Models and updates"), h("p", { class: "muted small" }, "Loading…"));
  const cleanup = h("section", { class: "card", id: "cleanup-card" }, h("h3", {}, "Cleanup and storage"), h("p", { class: "muted small" }, "Loading…"));
  c.append(services, models, cleanup, sketch, installed, check, settings);
  if (typeof modelsCard === "function") modelsCard(models);
  if (typeof cleanupCard === "function") cleanupCard(cleanup);
  api("sketchup").then((su) => {
    const row = (v) => h("li", {}, h("span", { class: "led " + (v.installed ? "good" : "") }), h("div", { class: "grow" }, `SketchUp ${v.year}`,
      h("div", { class: "muted small" }, v.installed ? "Add-on installed" : "Add-on not installed")),
      h("button", { class: "btn" + (v.installed ? " ghost" : ""), onclick: async () => { const r = await api(`sketchup/${v.installed ? "remove" : "install"}`, { year: v.year });
        toast(r.note || "Done."); show("system"); } }, v.installed ? "Remove" : "Install the add-on"));
    sketch.replaceChildren(h("h3", {}, "SketchUp add-on"),
      h("p", { class: "muted small" }, "The small Vyru add-on lets Vyru build and edit designs in SketchUp. It only listens on this PC. Installing it copies two files into that SketchUp's Plugins folder; restart SketchUp afterwards."),
      su.connected ? h("p", { class: "good small" }, `Connected to SketchUp ${su.hello.sketchup}.`) : null,
      su.versions.length ? h("ul", { class: "list" }, su.versions.map(row)) : h("p", { class: "muted" }, "No SketchUp found on this PC. Designs are built in Blender."));
  }).catch(() => sketch.replaceChildren(h("h3", {}, "SketchUp add-on"), h("p", { class: "muted" }, "Couldn't look for SketchUp.")));
  api("services").then((s) => services.replaceChildren(h("h3", {}, "Connections"), h("ul", { class: "list" },
    Object.entries(s).map(([k, up]) => h("li", {}, h("span", { class: "led " + (up ? "good" : "bad") }), h("span", { class: "grow" }, k === "comfyui" ? "ComfyUI (Comfy Desktop)" : "Ollama (Gemma)"), h("span", { class: up ? "ok" : "bad" }, up ? "answering" : "not answering"))))));
  const loadLog = async () => { const r = await api("selfcheck/latest"); if (r.log && $("selfcheck-log")) $("selfcheck-log").textContent = r.log; };
  loadLog();
  const { values, meta } = await api("settings");
  const form = h("div", { class: "fields" });
  meta.filter((m) => EDITABLE.includes(m.key)).forEach((m) => {
    const v = values[m.key];
    let input;
    if (m.choices.length) input = h("select", { name: m.key }, m.choices.map((ch) => h("option", { value: ch, selected: ch === v }, ch)));
    else if (typeof v === "boolean") input = h("select", { name: m.key }, h("option", { value: "true", selected: v }, "on"), h("option", { value: "false", selected: !v }, "off"));
    else input = h("input", { name: m.key, value: v, type: typeof v === "number" ? "number" : "text" });
    form.append(h("label", { class: "field" }, h("strong", {}, m.label), input, h("span", { class: "muted small" }, m.help)));
  });
  const save = async () => {
    const changes = {};
    form.querySelectorAll("[name]").forEach((el) => { const v = values[el.name];
      changes[el.name] = typeof v === "number" ? Number(el.value) : typeof v === "boolean" ? el.value === "true" : el.value; });
    await api("settings", { changes }); toast("Settings saved.");
  };
  settings.append(form, h("div", { class: "row" }, h("button", { class: "btn primary", onclick: save }, "Save settings")));
}

function laterScreen(c) {
  c.append(h("section", { class: "card" }, h("h3", {}, TITLES[state.screen]),
    h("p", { class: "muted" }, "This screen is built and signed off in its own part of the build, following the approved mockup.")));
}

// ------------------------------------------------------------------ Timeline
const TRACK_NAMES = { video: "Video and pictures", voice: "Voices", music: "Music", effects: "Sound effects", subtitles: "Subtitles", titles: "Titles" };

async function timelineScreen(c) {
  const all = await api("timelines");
  if (!state.timeline || !all.some((t) => t.id === state.timeline)) state.timeline = all.length ? all[0].id : null;
  const pick = h("select", { "aria-label": "Timeline" }, h("option", { value: "" }, all.length ? "Choose a timeline…" : "No timelines yet"),
    all.map((t) => h("option", { value: t.id, selected: t.id === state.timeline }, `${t.name} (${t.duration.toFixed(1)} s)`)));
  pick.addEventListener("change", () => { state.timeline = pick.value || null; show("timeline"); });
  const name = h("input", { "aria-label": "New timeline name", placeholder: "New timeline name" });
  const shape = h("select", { "aria-label": "Shape" }, [["landscape", "Landscape 16:9"], ["vertical", "Vertical 9:16"], ["square", "Square"]].map(([v, l]) => h("option", { value: v }, l)));
  const make = async () => { const t = await api("timelines", { name: name.value.trim() || "New timeline", shape: shape.value, project: state.project }); state.timeline = t.id; show("timeline"); };
  c.append(h("section", { class: "card" }, h("div", { class: "row" }, pick, name, shape, h("button", { class: "btn", onclick: make }, "New timeline"))));
  if (!state.timeline) { c.append(h("p", { class: "muted" }, "Make a timeline, then add clips, pictures, voices and music from the Library.")); return; }
  const box = h("div");
  c.append(box);
  renderTimeline(box, await api(`timelines/${state.timeline}`));
}

function renderTimeline(box, t) {
  const pps = state.pps || Math.max(20, Math.min(120, 1000 / Math.max(t.duration, 5)));   // pixels per second
  const sel = state.clip;
  const op = async (verb, body = {}) => {
    try { const res = await api(`timelines/${t.id}/${verb}`, body);
      if (res.job) { toast(verb === "render" ? "Rendering — follow it in the Queue." : verb === "preview" ? "Making the preview…" : "Started."); watchJob(res.job, () => show("timeline")); return; }
      renderTimeline(box, res);
    } catch (e) { toast(e.message || String(e)); }
  };
  const playhead = h("input", { type: "range", min: 0, max: Math.max(1, t.duration), step: 0.1, value: state.playhead || 0, "aria-label": "Playhead", class: "wide" });
  const at = h("span", { class: "muted small" }, `${(+playhead.value).toFixed(1)} s`);
  const preview = t.preview_at ? h("video", { controls: true, class: "tlpreview", src: `/api/timelines/${t.id}/preview?v=${t.preview_at}`, preload: "metadata" })
    : h("p", { class: "muted small" }, "No preview yet. Press Preview to make a quick one.");
  const preset = h("select", { "aria-label": "Render size" }, [["landscape", "Landscape 1920×1080"], ["vertical", "Vertical 1080×1920"], ["square", "Square 1080×1080"]].map(([v, l]) => h("option", { value: v, selected: v === t.shape }, l)));
  const fit = h("select", { "aria-label": "Clips of another shape" }, [["bars", "Whole picture, black bars"], ["fill", "Fill the frame (crop edges)"]].map(([v, l]) => h("option", { value: v, selected: v === (t.fit || "bars") }, l)));
  fit.addEventListener("change", () => op("fit", { fit: fit.value }));
  const tracks = h("div", { class: "tracks" });
  const width = Math.max(600, (t.duration + 10) * pps);
  for (const tr of t.tracks) {
    const lane = h("div", { class: "lane", "data-track": tr.id });
    lane.style.width = width + "px";
    for (const cl of tr.clips) {
      const el = h("div", { class: "clip " + tr.kind + (sel === cl.id ? " on" : ""), title: cl.name, tabindex: 0 },
        h("span", { class: "grip l" }), h("span", { class: "cname" }, cl.name), h("span", { class: "grip r" }));
      el.style.left = (cl.start * pps) + "px"; el.style.width = Math.max(8, (cl.out - cl.in) * pps) + "px";
      let drag = null;
      el.addEventListener("pointerdown", (e) => { drag = { x: e.clientX, mode: e.target.classList.contains("l") ? "l" : e.target.classList.contains("r") ? "r" : "m", left: cl.start * pps, w: (cl.out - cl.in) * pps };
        el.setPointerCapture(e.pointerId); state.clip = cl.id; });
      el.addEventListener("pointermove", (e) => { if (!drag) return; const dx = e.clientX - drag.x;
        if (drag.mode === "m") el.style.left = Math.max(0, drag.left + dx) + "px";
        else if (drag.mode === "r") el.style.width = Math.max(8, drag.w + dx) + "px";
        else { el.style.left = Math.max(0, drag.left + dx) + "px"; el.style.width = Math.max(8, drag.w - dx) + "px"; } });
      el.addEventListener("pointerup", (e) => { if (!drag) return; const dx = (e.clientX - drag.x) / pps; const mode = drag.mode; drag = null;
        if (Math.abs(dx) < 0.05) { renderTimeline(box, t); return; }
        if (mode === "m") op("move", { clip: cl.id, start: Math.max(0, cl.start + dx).toFixed(2) });
        else if (mode === "r") op("trim", { clip: cl.id, out: (cl.out + dx).toFixed(2) });
        else op("trim", { clip: cl.id, in: Math.max(0, cl.in + dx).toFixed(2) }); });
      lane.append(el);
    }
    tracks.append(h("div", { class: "trackrow" }, h("div", { class: "tlabel small" }, TRACK_NAMES[tr.kind] || tr.kind), h("div", { class: "lanewrap" }, lane)));
  }
  const line = h("div", { class: "playline" });
  const moveLine = () => { line.style.left = (+playhead.value * pps) + "px"; at.textContent = `${(+playhead.value).toFixed(1)} s`; state.playhead = +playhead.value; };
  playhead.addEventListener("input", moveLine);
  tracks.append(line); moveLine();
  // the selected clip
  let inspector = h("p", { class: "muted small" }, "Click a clip to change it. Drag a clip to move it; drag its edges to trim.");
  const found = t.tracks.flatMap((tr) => tr.clips.map((cl) => ({ tr, cl }))).find((x) => x.cl.id === sel);
  if (found) {
    const { tr, cl } = found;
    const num = (label, key, v, step = 0.1) => { const i = h("input", { type: "number", step, value: v, class: "num", "aria-label": label });
      i.addEventListener("change", () => op("set", { clip: cl.id, fields: { [key]: i.value } })); return h("label", { class: "row small" }, label, i); };
    inspector = h("div", { class: "row" }, h("strong", {}, cl.name),
      cl.kind === "text" ? (() => { const tx = h("input", { value: cl.text, "aria-label": "Text", class: "wide" });
        tx.addEventListener("change", () => op("set", { clip: cl.id, fields: { text: tx.value } })); return tx; })() : null,
      cl.kind !== "text" ? num("Fade in (s)", "fade_in", cl.fade_in || 0) : null, cl.kind !== "text" ? num("Fade out (s)", "fade_out", cl.fade_out || 0) : null,
      cl.kind === "audio" || cl.kind === "video" ? num("Volume (dB)", "volume_db", cl.volume_db || 0, 1) : null,
      h("button", { class: "btn", onclick: () => op("split", { clip: cl.id, at: playhead.value }) }, "Split at the playhead"),
      tr.kind === "voice" ? h("button", { class: "btn", onclick: () => op("transcribe", { clip: cl.id }) }, "Subtitles from this voice") : null,
      h("button", { class: "btn ghost", onclick: () => { state.clip = null; op("remove", { clip: cl.id }); } }, "Remove"));
  }
  // adding
  const libPick = h("select", { "aria-label": "Add from the library" }, h("option", { value: "" }, "Add from the library…"));
  api("library?kind=result").then((items) => items.filter((i) => i.files.video || i.files.image || i.files.audio).slice(0, 60)
    .forEach((i) => libPick.append(h("option", { value: i.id }, (i.files.video ? "▶ " : i.files.audio ? "♪ " : "▣ ") + i.name))));
  libPick.addEventListener("change", () => libPick.value && op("add", { item: libPick.value, start: null }));
  const music = h("input", { type: "file", accept: "audio/*,video/*,image/*", class: "hidden", "aria-label": "Add your own file" });
  music.addEventListener("change", async () => { if (!music.files[0]) return; const up = await upload(music.files[0]);
    const isAudio = music.files[0].type.startsWith("audio"); op("add", { path: up.path, track: isAudio ? "music" : "video" }); });
  const title = h("input", { "aria-label": "Title text", placeholder: "Title text" });
  const script = h("textarea", { "aria-label": "Script for subtitles", placeholder: "Paste the script to make subtitles from it", rows: 2, class: "wide" });
  box.replaceChildren(
    h("section", { class: "card" }, h("div", { class: "row between" }, h("h3", {}, t.name), h("span", { class: "muted small" }, `${t.duration.toFixed(1)} s · ${t.shape}`)),
      preview,
      h("div", { class: "row" },
        h("button", { class: "btn", disabled: !t.can_undo, onclick: () => op("undo") }, "Undo"),
        h("button", { class: "btn", onclick: () => op("preview") }, "Preview"),
        preset, fit, h("button", { class: "btn primary", onclick: () => op("render", { preset: preset.value }) }, "Render"),
        h("button", { class: "btn ghost", onclick: () => { state.pps = Math.min(200, pps * 1.5); renderTimeline(box, t); } }, "Zoom in"),
        h("button", { class: "btn ghost", onclick: () => { state.pps = Math.max(8, pps / 1.5); renderTimeline(box, t); } }, "Zoom out"))),
    h("section", { class: "card" }, h("div", { class: "row" }, playhead, at), h("div", { class: "tlscroll" }, tracks), inspector),
    h("section", { class: "card" }, h("h3", {}, "Add"),
      h("div", { class: "row" }, libPick, h("button", { class: "btn", onclick: () => music.click() }, "Add your own music or clip…"), music),
      h("div", { class: "row" }, title, h("button", { class: "btn", onclick: () => title.value.trim() && op("text", { track: "titles", text: title.value.trim(), start: playhead.value, end: (+playhead.value + 3).toFixed(1), position: "middle" }) }, "Add a title at the playhead")),
      h("div", { class: "row" }, script, h("button", { class: "btn", onclick: () => script.value.trim() && op("subtitles", { text: script.value, start: playhead.value }) }, "Subtitles from the script"))));
}

function watchJob(jid, done) {
  const tick = async () => { const j = await api(`jobs/${jid}`);
    if (["done", "failed", "stopped"].includes(j.state)) { if (j.state !== "done") toast(j.error_plain || "It stopped."); done(j); return; }
    setTimeout(tick, 1500); };
  setTimeout(tick, 1200);
}

// ------------------------------------------------------------------ models, cleanup, the tour
function gb(bytes) { return bytes >= 1e9 ? (bytes / 1e9).toFixed(1) + " GB" : Math.round(bytes / 1e6) + " MB"; }

async function modelsCard(box) {
  const m = await api("models");
  const approve = async (s) => {
    const res = await api("models/download", { id: s.id, approved: true });
    toast(`Downloading ${s.name} — follow it in the Queue.`); watchJob(res.job, () => show("system"));
  };
  box.replaceChildren(h("h3", {}, "Models and updates"),
    h("p", { class: "muted small" }, "Vyru checks each job's models before it starts. Nothing is downloaded without your approval; " +
      (m.internet_allowed ? "approved downloads may use the internet." : "internet use is off in Settings, so nothing can be downloaded.")),
    h("ul", { class: "list" }, m.installed.map((x) => h("li", {}, h("span", { class: "led " + (x.missing.length ? "warn" : "good") }),
      h("div", { class: "grow" }, x.name, h("div", { class: "muted small" }, `${x.used_by}` + (x.missing.length ? ` · missing: ${x.missing.join(", ")}` : ""))))) ),
    h("h4", {}, "Suggested, waiting for your approval"),
    h("ul", { class: "list" }, m.suggested.map((s) => h("li", {}, h("span", { class: "led " + (s.installed ? "good" : "") }),
      h("div", { class: "grow" }, s.name, h("div", { class: "muted small" }, `${s.purpose} ${s.size} · ${s.files.join(", ")} · ${s.source} · ${s.licence} · ${s.fits_12gb ? "fits 12 GB" : "too big for 12 GB"}`)),
      s.installed ? h("span", { class: "muted small" }, "Installed") : h("button", { class: "btn", disabled: !m.internet_allowed, onclick: () => approve(s) }, `Approve and download (${s.size})`)))));
}

async function cleanupCard(box) {
  const c = await api("cleanup");
  const run = async (dry) => { const r = await api("cleanup/working", { dry_run: dry });
    toast(dry ? `Would remove ${r.files} files (${gb(r.bytes)}).` : `Removed ${r.files} files (${gb(r.bytes)}).`); if (!dry) show("system"); };
  box.replaceChildren(h("h3", {}, "Cleanup and storage"),
    h("p", { class: c.advisor.low_space ? "warn" : "muted small" }, `${c.advisor.disk_free_gb} GB free on this drive · Vyru's own files: ${c.advisor.vyru_gb} GB` + (c.advisor.low_space ? " — space is running low." : "")),
    h("div", { class: "row" }, h("span", { class: "grow small" }, `Working files older than a week: ${c.working.files} (${gb(c.working.bytes)})`),
      h("button", { class: "btn ghost", onclick: () => run(true) }, "Dry run"), h("button", { class: "btn", disabled: !c.working.files, onclick: () => run(false) }, "Clean up")),
    c.advisor.tips.length ? h("div", {}, h("h4", {}, "Suggestions (Vyru never deletes these itself)"),
      h("ul", { class: "list" }, c.advisor.tips.map((t) => h("li", {}, h("div", { class: "grow" }, `${t.what} · ${gb(t.bytes)}`, h("div", { class: "muted small" }, t.why)))))) :
      h("p", { class: "muted small" }, "No suggestions: nothing big or duplicated found."));
}

const TOUR = [
  ["home", "Home", "Type what you want in your own words. Gemma picks a template, asks about anything you didn't say, and nothing starts until you press Start."],
  ["project", "Project", "A story's premise, characters and chapters. Write chapters, import your own novel, and turn chapters into webtoons."],
  ["library", "Library", "Everything you make, plus characters (with reference sheets), style kits, voices and materials. Click anything to open it; pictures can be fixed, extended and restyled there."],
  ["templates", "Templates", "Every kind of job Vyru can do, grouped. Pick one to start it with Gemma."],
  ["timeline", "Timeline", "Put clips, pictures, voices, music and subtitles together; preview, then render for any platform."],
  ["design3d", "3D design", "Design anything in 3D from words, a sketch or a photo. Sizes are confirmed first; change one part at a time. The material maker is here too."],
  ["queue", "Queue", "Every job and its progress. Heavy jobs can wait for the night; games and a hot card pause everything."],
  ["system", "System", "Connections, models (with downloads you approve), cleanup, the SketchUp add-on and settings."],
];

function tour(step = 0) {
  $("tourbox")?.remove();
  if (step >= TOUR.length) { try { localStorage.setItem("vyru.tour", "seen"); } catch (e) { /* private mode */ } return; }
  const [screen, title, text] = TOUR[step];
  show(screen);
  const box = h("div", { id: "tourbox", class: "tourbox", role: "dialog", "aria-label": "Tour" },
    h("div", { class: "tag" }, `Tour ${step + 1} of ${TOUR.length}`), h("h3", {}, title), h("p", {}, text),
    h("div", { class: "row" }, step ? h("button", { class: "btn ghost", onclick: () => tour(step - 1) }, "Back") : null,
      h("button", { class: "btn primary", onclick: () => tour(step + 1) }, step === TOUR.length - 1 ? "Done" : "Next"),
      h("button", { class: "btn ghost", onclick: () => tour(TOUR.length) }, "Skip the tour")));
  document.body.append(box);
  document.querySelector(`.ri[data-screen=${screen}]`)?.classList.add("tourspot");
  setTimeout(() => document.querySelectorAll(".tourspot").forEach((b) => b.dataset.screen !== screen && b.classList.remove("tourspot")), 0);
}

// ------------------------------------------------------------------ 3D design and the material maker
async function design3dScreen(c) {
  const input = h("input", { "aria-label": "What do you want to design?", id: "cmd", placeholder: "What do you want to design? Any object: a side table, a cup, a sign, a room…" });
  const go = async () => {
    const text = input.value.trim(); if (!text) return input.focus();
    const res = await api("guide/plan", { text, template: state.templateHint && state.templateHint.id });
    if (res.pick_template) { state.plan = null; renderPick(res.pick_template); return; }
    state.plan = res; state.templateHint = null; renderPlan();
  };
  input.addEventListener("keydown", (e) => { if (e.key === "Enter") go(); });
  c.append(h("section", { class: "card" }, h("h3", {}, "New design"),
    h("label", { class: "cmdbox" }, input, h("button", { class: "btn primary", onclick: go }, "Plan it")),
    h("p", { class: "muted small" }, "Gemma asks about anything unclear — real sizes first, since a wrong size is costly — and nothing is built until you press Start. A sketch, photo or floor plan can be added as the start."),
    h("div", { id: "plan" })));
  const [designs, su] = await Promise.all([api("designs"), api("sketchup").catch(() => ({}))]);
  if (state.plan && $("plan")) renderPlan();
  const pickDesign = (id) => { state.design = id; show("design3d"); };
  c.append(h("section", { class: "card" }, h("div", { class: "row between" }, h("h3", {}, `Designs (${designs.length})`),
      h("span", { class: "muted small" }, su.connected ? `SketchUp ${su.hello.sketchup} is connected` : "Built in Blender (SketchUp isn't connected; see System)")),
    designs.length ? h("div", { class: "row" }, designs.map((d) => h("button", { class: "dcard" + (d.id === state.design ? " on" : ""), onclick: () => pickDesign(d.id) },
      (d.files.image || []).length ? h("img", { src: `/api/library/${d.id}/image`, alt: "" }) : null, h("span", {}, d.name)))) : h("p", { class: "muted" }, "No designs yet.")));
  const d = designs.find((x) => x.id === state.design) || null;
  if (d) {
    const act = async (verb, body = {}) => { const res = await api(`designs/${d.id}/${verb}`, { ...body, project: state.project });
      toast("Started — follow it in the Queue."); watchJob(res.job, () => show("design3d")); };
    const change = h("input", { "aria-label": "Change a part", placeholder: "Change one part, e.g. make the handle 5 mm thicker", class: "wide" });
    change.addEventListener("keydown", (e) => { if (e.key === "Enter" && change.value.trim()) act("edit", { change: change.value.trim() }); });
    const style = h("select", { "aria-label": "Draw it as" }, ["painted", "manhwa", "anime", "cartoon", "realistic"].map((v) => h("option", { value: v }, v)));
    const spec = d.data.spec || { parts: [] };
    const views = d.files.view || [], before = d.files.before || [];
    c.append(h("section", { class: "card" }, h("div", { class: "row between" }, h("h3", {}, d.name), h("span", { class: "muted small" }, d.data.built_in || "")),
      h("div", { class: "row" }, views.map((_, n) => fileThumb(d.id, "view", n, `${d.name}, view ${n + 1}`)),
        before.length ? h("div", { class: "pick" }, fileThumb(d.id, "before", 0, "Before the last change"), h("span", { class: "muted small" }, "Before")) : null),
      d.data.last_change ? h("p", { class: "small" }, "Last change: " + d.data.last_change) : null,
      h("div", { class: "row" }, change, h("button", { class: "btn primary", onclick: () => change.value.trim() && act("edit", { change: change.value.trim() }) }, "Change it"),
        h("button", { class: "btn", disabled: !(d.data.history || []).length, onclick: () => act("undo") }, "Undo")),
      h("div", { class: "row" }, h("button", { class: "btn", onclick: () => act("render") }, "Realistic renders"),
        h("button", { class: "btn", onclick: () => act("turntable", { seconds: 6 }) }, "Turntable video"),
        style, h("button", { class: "btn", onclick: () => act("styled", { style: style.value }) }, "Draw it in this style")),
      h("table", { class: "parts" }, h("tr", {}, h("th", {}, "Part"), h("th", {}, "Shape"), h("th", {}, "Size (mm)"), h("th", {}, "Material")),
        spec.parts.map((p) => h("tr", {}, h("td", {}, p.name), h("td", {}, p.shape), h("td", {}, p.size_mm.map((v) => Math.round(v * 10) / 10).join(" × ")), h("td", {}, p.material))))));
  }
  // material maker
  const photo = h("input", { type: "file", accept: "image/*", "aria-label": "Photo of the surface" });
  const size = h("input", { "aria-label": "Real size the photo shows", placeholder: "Real size, e.g. 60 cm" });
  const finish = h("select", { "aria-label": "Finish" }, ["matte", "satin", "honed", "polished"].map((v) => h("option", { value: v }, v)));
  const mname = h("input", { "aria-label": "Material name", placeholder: "Name" });
  const make = async () => {
    if (!photo.files[0]) return toast("Add a photo of the surface first.");
    if (!/^\s*[\d.,]+\s*(mm|cm|m|in|ft)\s*$/.test(size.value)) return toast("Give the real size with its unit, for example 60 cm.");
    const up = await upload(photo.files[0]);
    const res = await api("materials", { photo: up.path, size: size.value.trim(), finish: finish.value, name: mname.value.trim() || "New material" });
    toast("Making the material — it appears below when ready."); watchJob(res.job, () => show("design3d"));
  };
  const mats = await api("library?kind=material");
  c.append(h("section", { class: "card" }, h("h3", {}, "Material maker"),
    h("p", { class: "muted small" }, "A photo of any surface becomes a seamless material: straightened, lighting evened out, with its real size and finish."),
    h("div", { class: "row" }, photo, size, finish, mname, h("button", { class: "btn primary", onclick: make }, "Make the material")),
    mats.length ? h("div", { class: "row" }, mats.map((m) => h("div", { class: "pick" }, (m.files.image || []).length ? thumb(m.id, m.name) : null,
      h("span", { class: "small" }, `${m.name} · ${m.data.finish || ""} · ${Math.round((m.data.size_mm || 0) / 10)} cm`)))) : null));
}

const SCREENS = { home: homeScreen, project: projectScreen, queue: queueScreen, templates: templatesScreen, library: libraryScreen,
  timeline: timelineScreen, design3d: design3dScreen, help: helpScreen, system: systemScreen, later: laterScreen };

// ------------------------------------------------------------------ top bar and live updates
function applyLook(theme, mode) {
  document.documentElement.classList.toggle("light", theme === "light");
  $("mode-simple").classList.toggle("on", mode !== "advanced"); $("mode-simple").setAttribute("aria-pressed", mode !== "advanced");
  $("mode-advanced").classList.toggle("on", mode === "advanced"); $("mode-advanced").setAttribute("aria-pressed", mode === "advanced");
}

function updateGpu(g) {
  if (!g) return;
  const temp = g.temp_c == null ? "" : ` · ${Math.round(g.temp_c)} °C`;
  const holder = { gemma: "Gemma", comfyui: "ComfyUI", blender: "Blender", audio: "Audio", checks: "Checks" }[g.holder] || "GPU free";
  $("gpu-text").textContent = holder + temp;
  const hot = g.temp_c != null && state.status && g.temp_c >= state.status.thermal.pause_c;
  $("gpu-led").className = "led " + (hot ? "bad" : g.holder ? "warn" : "good");
}

async function refreshStatus() {
  state.status = await api("status");
  const g = state.status.gpu;
  $("pc-line").textContent = g.total_mb ? `${g.name.replace("NVIDIA GeForce ", "")} · ${Math.round(g.total_mb / 1024)} GB card` : "No NVIDIA card reading";
  applyLook(state.status.theme, state.status.mode); updateGpu(g);
}

async function refreshJobs() {
  state.jobs = await api("jobs");
  if (state.screen === "queue") show("queue");
}

function listen() {
  const es = new EventSource("/api/events");
  let jobTimer, lost = false;
  // when Vyru is closed the page says so (the browser keeps trying to reconnect by itself) and catches up on return
  es.onerror = () => {
    if (lost) return;
    lost = true;
    document.body.append(h("div", { id: "offline", class: "offline", role: "status" },
      "Vyru isn't answering. It may have been closed: start it again with Vyru.bat. This page reconnects by itself."));
  };
  es.onopen = () => {
    if (!lost) return;
    lost = false;
    $("offline")?.remove();
    refreshStatus().catch(() => {}); refreshJobs().catch(() => {});
    toast("Vyru is back.");
  };
  es.onmessage = (m) => {
    const ev = JSON.parse(m.data);
    if (ev.type === "gpu") updateGpu(ev.data);
    else if (ev.type === "settings") refreshStatus();
    else if (ev.type.startsWith("job:")) { clearTimeout(jobTimer); jobTimer = setTimeout(refreshJobs, 250); }
    else if (ev.type === "paused" || ev.type === "resumed") refreshStatus();
  };
}

document.addEventListener("DOMContentLoaded", async () => {
  document.querySelectorAll(".ri").forEach((b) => b.addEventListener("click", () => { state.itemId = null; show(b.dataset.screen); }));
  $("theme").addEventListener("click", () => api("action", { action: "set_theme", params: { value: document.documentElement.classList.contains("light") ? "dark" : "light" } }));
  $("mode-simple").addEventListener("click", () => api("action", { action: "set_mode", params: { value: "simple" } }));
  $("mode-advanced").addEventListener("click", () => api("action", { action: "set_mode", params: { value: "advanced" } }));
  $("pause-all").addEventListener("click", async () => { await api("pause-all", {}); refreshStatus(); toast("Everything is paused and the card is free."); });
  state.templates = await api("templates").catch(() => []);
  await Promise.all([refreshStatus().catch(() => {}), refreshJobs().catch(() => {})]);
  show("home");
  listen();
  let seen = null;
  try { seen = localStorage.getItem("vyru.tour"); } catch (e) { /* private mode */ }
  if (!seen) tour(0);   // the first time Vyru opens: a short tour
});
