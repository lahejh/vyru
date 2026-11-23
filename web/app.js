// Vyru page. Plain JavaScript, no outside libraries; everything stays on this PC.
"use strict";

const state = { screen: "home", plans: {}, templateHint: null, templates: [], status: null, jobs: [], projects: [],
  project: localStorage.getItem("vyru.project") || null, libType: "", libSort: "new" };
const $ = (id) => document.getElementById(id);

// The browser's own append/replaceChildren write "null" for a missing optional part; skip those instead.
for (const name of ["append", "replaceChildren", "prepend"]) {
  const native = Element.prototype[name];
  Element.prototype[name] = function (...kids) { return native.apply(this, kids.flat(Infinity).filter((k) => k !== null && k !== undefined && k !== false)); };
}

function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat(Infinity)) if (kid !== null && kid !== undefined && kid !== false)
    el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  return el;
}

async function api(path, body) {
  const opts = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json", "X-Vyru": "1" }, body: JSON.stringify(body) };
  const r = await fetch("/api/" + path, opts);
  const data = await r.json().catch(() => ({}));
  if (!r.ok) { toast(data.error || "Something went wrong.", { error: true }); throw new Error(data.error || r.status); }
  return data;
}

// ------------------------------------------------------------------ words, shared across every screen
const LABELS = { manhwa: "Manhwa", anime: "Anime", realistic: "Realistic", cartoon: "Cartoon", painted: "Painted",
  matte: "Matte", satin: "Satin", honed: "Honed", polished: "Polished", landscape: "Landscape", vertical: "Vertical", square: "Square",
  auto: "Automatic", ask: "Ask me first", off: "Off", on: "On", fewer: "Fewer", normal: "Normal", more: "More", cpu: "Processor",
  gpu: "Graphics card", daily: "Daily", weekly: "Weekly", never: "Never", monthly: "Monthly" };
const cap = (s) => LABELS[s] || (s ? String(s)[0].toUpperCase() + String(s).slice(1) : "");
const STYLES = ["manhwa", "anime", "realistic", "cartoon", "painted"];
const adv = () => !!(state.status && state.status.mode === "advanced");
const tonightAt = () => (state.status && state.status.overnight ? state.status.overnight[0] : "01:00");

function typeName(i) {
  const f = i.files || {}, c = i.file_counts || {};
  const has = (r) => (f[r] && f[r].length) || c[r];
  if (i.kind === "result") return has("video") ? "Video" : has("audio") ? "Sound" : "Picture";
  return { character: "Character", style_kit: "Style kit", material: "Material", place: "3D design", voice: "Voice", pose: "Pose" }[i.kind] || cap(i.kind);
}
const TYPE_ICON = { Picture: "▣", Video: "▶", Sound: "♪", Character: "☺", "Style kit": "◐", Material: "▤", "3D design": "⬡", Voice: "♫", Pose: "✦" };
const dateText = (t) => t ? new Date(t * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short" }) : "";
const timeText = (t) => t ? new Date(t * 1000).toLocaleString(undefined, { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "";
function minutes(s) { if (s < 60) return "under a minute"; const m = Math.round(s / 60); return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${m % 60} min`; }
// the running job's clock, ticking every second, with a rough time left once it has made some progress
function clock(s) { s = Math.max(0, Math.round(s)); const hh = Math.floor(s / 3600), mm = Math.floor(s / 60) % 60, ss = s % 60;
  return (hh ? `${hh}:${String(mm).padStart(2, "0")}` : `${mm}`) + `:${String(ss).padStart(2, "0")}`; }
function liveTime(started, progress) { const t = Date.now() / 1000 - started; const p = Number(progress) || 0;
  return `running ${clock(t)}` + (p > 0.05 && p < 1 && t > 20 ? ` · about ${minutes(t * (1 - p) / p)} left` : ""); }
setInterval(() => document.querySelectorAll(".live-timer").forEach((el) => {
  const lead = el.textContent.startsWith(" · ") ? " · " : "";
  el.textContent = lead + (el.classList.contains("clockonly") ? clock(Date.now() / 1000 - Number(el.dataset.started))
    : liveTime(Number(el.dataset.started), el.dataset.progress)); }), 1000);
function plural(n, one, many) { return `${n} ${n === 1 ? one : many}`; }
function shortValue(v, n = 80) { const s = String(v); return s.length > n ? s.slice(0, n) + "…" : s; }
function gb(bytes) { return bytes >= 1e9 ? (bytes / 1e9).toFixed(1) + " GB" : Math.round(bytes / 1e6) + " MB"; }

// ------------------------------------------------------------------ messages: they carry their next step; errors stay
let toastTimer;
function toast(text, opts = {}) {
  const t = $("toast");
  clearTimeout(toastTimer);
  t.className = "toast" + (opts.error ? " err" : "");
  t.setAttribute("role", opts.error ? "alert" : "status");
  t.replaceChildren(h("span", { class: "grow" }, text),
    opts.action ? h("button", { class: "btn", onclick: () => { t.classList.add("hidden"); opts.action.run(); } }, opts.action.label) : null,
    h("button", { class: "btn ghost", "aria-label": "Close the message", onclick: () => t.classList.add("hidden") }, "Close"));
  if (!opts.error) toastTimer = setTimeout(() => t.classList.add("hidden"), opts.action ? 12000 : 6000);
}
function started(res, what = "Started") {
  if (res && res.tonight) toast(`Waiting for tonight: it starts at ${tonightAt()}.`, { action: { label: "Open the Queue", run: () => show("queue") } });
  else toast(`${what} — it's on the way.`, { action: { label: "Open the Queue", run: () => show("queue") } });
  refreshJobs();
}
function openFolder(path) { api("open-folder", { path }).then((r) => { if (r.ok === false) toast("The folder is: " + r.folder); }).catch(() => {}); }

// a heavy action: start it now, or let it wait for the overnight window
function heavyButtons(label, run, primary = false, disabled = false) {
  return [h("span", { class: "split", role: "group", "aria-label": label },
    h("button", { class: "btn" + (primary ? " primary" : ""), disabled, onclick: () => run(false) }, label),
    h("button", { class: "btn", disabled, title: `Waits for the overnight window (${tonightAt()})`, "aria-label": `${label} tonight, at ${tonightAt()}`, onclick: () => run(true) }, `Tonight ${tonightAt()}`))];
}

// a file picker that looks like the rest of the page
function filePicker(label, accept, onPick, multiple = false) {
  const input = h("input", { type: "file", accept, class: "hidden", multiple: multiple || null, "aria-label": label });
  const name = h("span", { class: "muted small" }, "No file chosen");
  input.addEventListener("change", () => { const n = input.files.length; name.textContent = n ? (n === 1 ? input.files[0].name : `${n} files`) : "No file chosen"; if (n && onPick) onPick(input.files); });
  const wrap = h("span", { class: "row filepick" }, h("button", { class: "btn", type: "button", onclick: () => input.click() }, label), name, input);
  wrap.input = input;
  return wrap;
}

// dialogs keep the keyboard inside until they close, then give it back
function dialog(el, first) {
  const before = document.activeElement;
  el.setAttribute("role", "dialog"); el.setAttribute("aria-modal", "true");
  const close = () => { el.remove(); document.removeEventListener("keydown", key, true); if (before && before.focus) before.focus(); };
  const key = (e) => {
    if (e.key === "Escape") { e.preventDefault(); close(); return; }
    if (e.key !== "Tab") return;
    const f = [...el.querySelectorAll("button, input, select, textarea, a[href], [tabindex='0']")].filter((x) => !x.disabled && x.offsetParent !== null);
    if (!f.length) return;
    if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus(); }
    else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
  };
  document.addEventListener("keydown", key, true);
  document.body.append(el);
  (first || el.querySelector("button, input"))?.focus();
  return close;
}

// ------------------------------------------------------------------ screens
const TITLES = { home: "Make", project: "Projects", library: "Library", templates: "Templates", timeline: "Timeline",
  design3d: "3D design", queue: "Queue", system: "System", help: "Help" };
const MORE_SCREENS = ["queue", "templates", "system", "help"];   // under More in the rail (nothing removed)

function show(screen) {
  state.screen = screen;
  document.querySelectorAll(".ri[data-screen]").forEach((b) => {
    const on = b.dataset.screen === screen;
    b.classList.toggle("on", on); on ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current");
  });
  document.querySelector(".ri[data-more]")?.classList.toggle("on", MORE_SCREENS.includes(screen));
  const more = $("rail-more"); if (more) more.open = false;
  $("screen-title").textContent = TITLES[screen];
  $("announce").textContent = TITLES[screen];
  document.querySelector(".projpick")?.classList.toggle("hidden", screen === "project");   // the Project screen has its own
  // each visit draws into its own box: a slow screen that finishes after you moved on fills a box that is no
  // longer on the page, instead of adding its cards to the screen you are on now
  const c = h("div", { class: "screen" });
  $("content").replaceChildren(c);
  (SCREENS[screen] || SCREENS.later)(c);
}

// ------------------------------------------------------------------ Home
const HOME_CHIPS = [["scene_from_description", "A picture"], ["character_sheet", "A character"], ["fix_a_spot", "Fix a picture"],
  ["animate_a_still", "Animate a picture"], ["video_from_description", "A video"], ["narration", "A voice-over"],
  ["webtoon_chapter", "A webtoon chapter"]];

function commandCard(where, title, placeholder, hint) {
  const input = h("input", { "aria-label": title, id: "cmd",
    placeholder: state.templateHint && where === "home" ? `Describe your ${state.templateHint.name.toLowerCase()}…` : placeholder });
  const home = where === "home";
  // Make: the options sit beside the bar (they only add words Gemma reads; nothing is guessed silently)
  const opt = state.makeOpts || (state.makeOpts = { look: "", shape: "", character: "" });
  const sel = (label, key, choices) => { const el = h("select", { "aria-label": label, class: "optsel" }, choices.map(([v, l]) => h("option", { value: v, selected: opt[key] === v }, l)));
    el.addEventListener("change", () => { opt[key] = el.value; }); return el; };
  const kind = h("select", { "aria-label": "What to make", class: "optsel" }, h("option", { value: "" }, "Anything"),
    HOME_CHIPS.map(([id, label]) => h("option", { value: id, selected: state.templateHint && state.templateHint.id === id }, label)));
  kind.addEventListener("change", () => { state.templateHint = state.templates.find((t) => t.id === kind.value) || null; show("home"); });
  const chars = sel("Characters", "character", [["", "Characters"]]);
  if (home) api("library?kind=character").then((cs) => cs.filter((x) => (x.data || {}).state === "ready").forEach((x) => chars.append(h("option", { value: x.name, selected: opt.character === x.name }, x.name)))).catch(() => {});
  const words = () => {
    const extra = [opt.character ? `with ${opt.character}` : "", opt.look ? `in ${opt.look} style` : "", opt.shape ? `${opt.shape} picture` : ""].filter(Boolean);
    return input.value.trim() + (extra.length ? ` (${extra.join(", ")})` : "");
  };
  const go = async () => {
    const text = input.value.trim(); if (!text) return input.focus();
    const res = await api("guide/plan", { text: home ? words() : text, template: state.templateHint && state.templateHint.id });
    if (res.pick_template) { state.plans[where] = null; renderPick(where, res.pick_template); return; }
    state.plans[where] = res; state.templateHint = null; renderPlan(where);
  };
  input.addEventListener("keydown", (e) => { if (e.key === "Enter") go(); });
  if (state.prefill && home) { input.value = state.prefill; state.prefill = null; }
  const plus = home ? startFromMenu() : null;
  return h("section", { class: "card" },
    home ? h("h2", { class: "big" }, title) : h("h3", {}, title),
    h("label", { class: "cmdbox", id: `cmdbox-${where}` }, plus, input, h("button", { class: "btn primary", onclick: go }, home ? "Make it" : "Plan it")),
    home ? h("div", { class: "row optrow" }, kind,
      sel("Style", "look", [["", "Style"], ["manhwa", "Manhwa"], ["anime", "Anime"], ["realistic", "Realistic"], ["cartoon", "Cartoon"], ["painted", "Painted"]]),
      sel("Shape", "shape", [["", "Shape"], ["square", "Square"], ["tall", "Tall"], ["wide", "Wide"]]), chars,
      state.reference ? h("span", { class: "chip on" }, h("img", { class: "mini", src: `/api/library/${state.reference.id}/image`, alt: "" }), `Style like: ${shortValue(state.reference.name, 30)}`,
        h("button", { class: "linkbtn", "aria-label": "Stop using it as the style", onclick: () => { state.reference = null; show("home"); } }, " ×")) : null,
      h("button", { class: "chip", onclick: () => show("templates") }, "More…")) : null,
    state.templateHint && !home ? h("div", { class: "row small" }, h("span", { class: "chip on" }, "Template: " + state.templateHint.name),
      h("button", { class: "btn ghost", onclick: () => { state.templateHint = null; show(state.screen); } }, "Any template")) : null,
    h("p", { class: "muted small" }, hint),
    h("div", { id: `plan-${where}` }));
}

// the + in the prompt bar: start from a template, each with an example picture made on this PC
function startFromMenu() {
  const body = h("div", { class: "startbody card" });
  const menu = h("details", { class: "startfrom" }, h("summary", { class: "btn", "aria-label": "Start from a template" }, "+"), body);
  menu.addEventListener("toggle", () => {
    if (!menu.open) return;
    const pick = (t) => h("button", { class: "tcard small", onclick: () => { menu.open = false; state.templateHint = t; t.group === "3D design" ? show("design3d") : show("home"); } },
      h("img", { class: "tpic-ex", src: `/api/templates/${t.id}/example`, alt: "", loading: "lazy", onerror: (e) => e.target.remove() }), h("strong", {}, t.name));
    const firsts = HOME_CHIPS.map(([id]) => state.templates.find((x) => x.id === id)).filter(Boolean);
    body.replaceChildren(h("div", { class: "row between" }, h("strong", {}, "Start from…"), h("button", { class: "btn ghost", onclick: () => { menu.open = false; show("templates"); } }, `All ${state.templates.length}`)),
      h("div", { class: "grid" }, firsts.map(pick)));
  });
  return menu;
}

function homeScreen(c) {
  c.append(commandCard("home", "What do you want to make?", "Type what you want to make, in your own words",
    "Gemma turns your words into a plan and asks about anything you didn't say. Nothing uses the graphics card until you press Start."));
  c.append(h("div", { id: "home-lists", class: "screen" }));
  homeLists();
  if (state.plans.home) renderPlan("home");
  $("cmd").focus();
}

// Home's own lists: what is working, what waits for you, what was just made (kept up to date as jobs change)
async function homeLists() {
  const box = $("home-lists"); if (!box) return;
  const [chars, review] = await Promise.all([api("characters/waiting").catch(() => []), api("review").catch(() => [])]);
  if (!$("home-lists")) return;
  const working = state.jobs.filter((j) => ["running", "queued"].includes(j.state));
  const waiting = state.jobs.filter((j) => ["waiting", "paused", "failed"].includes(j.state));
  const dayAgo = Date.now() / 1000 - 86400;
  const made = state.jobs.filter((j) => j.state === "done" && j.updated > dayAgo && (j.items || []).length).slice(0, 5);
  const cards = [];
  if (working.length) cards.push(h("section", { class: "card" }, h("h3", {}, "Working on"), h("ul", { class: "list jobs" }, working.map(jobRow))));
  const rows = [...waiting.map(jobRow),
    ...chars.map((ch) => h("li", {}, h("span", { class: "status warn" }, "Pick a sheet"),
      h("div", { class: "grow" }, h("div", {}, ch.name), h("div", { class: "muted small" }, `${ch.options} sheet options: pick the one you like`)), h("span", { class: "barspace" }),
      h("div", { class: "acts" }, h("button", { class: "btn", onclick: () => openItem(ch.id) }, "Pick a sheet")))),
    ...review.map((i) => h("li", {}, h("span", { class: "status warn" }, "To look at"),
      h("div", { class: "grow row" }, thumb(i.id, "Picture that failed its checks"), h("div", { class: "grow" }, h("div", {}, i.name),
        h("div", { class: "warn small" }, i.why.length ? i.why.join(" · ") : "Waiting for your look"),
        h("div", { class: "muted small" }, `Drawn ${plural(i.tries, "time", "times")}`))), h("span", { class: "barspace" }),
      h("div", { class: "acts" }, h("button", { class: "btn", onclick: () => { state.autoFix = i.id; openItem(i.id); } }, "Fix a spot"),
        i.can_redo ? h("button", { class: "btn", onclick: async () => { started(await api(`review/${i.id}/redo`, {}), "Drawing it again"); homeLists(); } }, "Draw again") : null,
        h("button", { class: "btn ghost", onclick: async () => { await api(`review/${i.id}/accept`, {}); toast("Kept."); homeLists(); } }, "Keep it anyway"))))];
  cards.push(h("section", { class: "card" }, h("h3", {}, "Waiting for you"),
    rows.length ? h("ul", { class: "list jobs" }, rows) : h("p", { class: "muted" }, "Nothing is waiting. Pictures that fail their checks after the automatic redraws, and jobs that need a yes, appear here.")));
  const recent = await api("library?kind=result").catch(() => []);
  const feed = recent.sort((a, b) => b.updated - a.updated).slice(0, 12);
  if (feed.length || made.length) cards.push(h("section", { class: "card" }, h("div", { class: "row between" }, h("h3", {}, "Just made"),
      h("button", { class: "btn ghost", onclick: () => show("library") }, "All in the Library")),
    h("div", { class: "lgrid feed" }, feed.map(feedTile))));
  if (!$("home-lists")) return;
  box.replaceChildren(...cards);
}

// a result with its actions on it (shown on hover or focus): the common ones first, the rest on its own page
function feedTile(i) {
  const pic = (i.files.image || []).length && !(i.files.video || []).length;
  const act = (verb, body = {}) => async (e) => { e.stopPropagation(); const r = await api(`library/${i.id}/${verb}`, { ...body, project: state.project }); if (r.job) started(r); };
  const tile = itemTile(i, [typeName(i), dateText(i.updated)].join(" · "), true);
  tile.classList.add("hasacts");
  const bar = h("div", { class: "tileacts", role: "group", "aria-label": `Actions for ${i.name}` },
    h("button", { class: "btn small", onclick: act("again") }, "Again"),
    pic ? h("button", { class: "btn small", onclick: (e) => { e.stopPropagation(); state.autoFix = i.id; openItem(i.id); } }, "Fix a spot") : null,
    pic ? h("button", { class: "btn small", onclick: act("extend", { direction: "wider", amount: "0.5" }) }, "Extend") : null,
    pic ? h("button", { class: "btn small", onclick: act("animate", { motion: "" }) }, "Animate") : null,
    pic ? h("button", { class: "btn small", onclick: (e) => { e.stopPropagation(); state.reference = { id: i.id, name: i.name }; show("home"); toast("Your next picture is drawn in the style of this one."); } }, "Use as reference") : null,
    h("button", { class: "btn small ghost", onclick: (e) => { e.stopPropagation(); openItem(i.id); } }, "More"));
  return h("div", { class: "feedwrap" }, tile, bar);
}

function renderPick(where, ids) {
  const box = $(`plan-${where}`); if (!box) return;
  box.replaceChildren(h("div", { class: "card accent" }, h("div", { class: "tag" }, "Which of these did you mean?"),
    h("div", { class: "row" }, ids.map((id) => { const t = state.templates.find((x) => x.id === id) || { id, name: id };
      return h("button", { class: "chip", onclick: () => { state.templateHint = t; $("cmd").focus(); toast(`Now tell Gemma about your ${t.name.toLowerCase()}.`); } }, t.name); }))));
}

const OUTPUT = { Images: "Makes pictures", Edits: "Changes a picture", Video: "Makes a video", Audio: "Makes sound", Comics: "Makes comic pages",
  Writing: "Writes text", Characters: "Makes a character", "3D design": "Builds a 3D design", Export: "Makes a file to share" };
const DURATION = { light: "takes seconds to a minute", standard: "usually takes a minute or two", heavy: "a long job (many minutes); the graphics card is busy" };

function renderPlan(where) {
  const p = state.plans[where], box = $(`plan-${where}`); if (!box || !p) return;
  const tpl = state.templates.find((t) => t.id === p.template);
  const said = Object.entries(p.values).filter(([, v]) => v.confirmed);
  const proj = state.projects.find((x) => x.id === state.project);
  const doStart = async (overnight) => {
    const res = await api("guide/approve", { plan: p.id, start_now: !overnight, overnight, project: state.project,
      reference: where === "home" && state.reference ? state.reference.id : null });
    state.plans[where] = null; box.replaceChildren(); started({ ...res, tonight: overnight });
  };
  const n = p.questions.length;
  const card = h("div", { class: "card accent" },
    h("div", { class: "row between" }, h("div", {}, h("div", { class: "tag" }, "Gemma's plan"), h("h3", {}, p.template_name)),
      h("span", { class: "chip" }, n ? `${plural(n, "question", "questions")} left` : "Ready to start")),
    said.length ? h("div", { class: "row small" }, h("span", { class: "muted" }, "Settled (click one to change it):"),
      said.map(([k, v]) => h("button", { class: "chip settled", title: `Change: ${String(v.value)}`,
        onclick: async () => { state.plans[where] = await api("guide/reopen", { plan: p.id, key: k }); renderPlan(where); } },
        h("span", { class: "ok", "aria-hidden": "true" }, "✓"), `${needLabel(tpl, k)}: ${shortValue(v.value)}`,
        v.source === "you_choose" ? h("span", { class: "muted" }, " (Gemma chose)") : v.source === "default" ? h("span", { class: "muted" }, " (usual)") : null))) : null,
    p.questions.map((q) => questionRow(where, p, q)),
    h("p", { class: "muted small" }, [tpl ? OUTPUT[tpl.group] || "Makes something" : "", tpl ? DURATION[tpl.weight] : "",
      `saved to the Library${proj ? ` (project: ${proj.name})` : ""}`].filter(Boolean).join(" · ") + "."),
    h("div", { class: "row" },
      p.weight === "heavy" ? heavyButtons("Start now", (ov) => doStart(ov), true, !p.ready)
        : h("button", { class: "btn primary", disabled: !p.ready, onclick: () => doStart(false) }, "Start"),
      !p.ready ? h("span", { class: "muted small" }, `Answer ${n === 1 ? "the question" : `the ${n} questions`} above to start.`) : null,
      h("button", { class: "btn ghost", onclick: () => { state.plans[where] = null; box.replaceChildren(); $("cmd").focus(); } }, "Change my words")));
  box.replaceChildren(card);
  if (p.ready) card.querySelector(".btn.primary")?.focus();   // Enter, then Enter again starts it
}

function needLabel(tpl, key) { const n = tpl && tpl.needs.find((x) => x.key === key); return n ? n.label : key; }

function questionRow(where, p, q) {
  const send = async (body) => { state.plans[where] = await api("guide/answer", { plan: p.id, key: q.key, ...body }); renderPlan(where); };
  const suggestion = q.reason !== "needs_unit" && q.guess != null && q.guess !== "" ? q.guess : null;
  const row = h("div", { class: "q" }, h("div", { class: "row between" }, h("strong", {}, q.text),
    q.reason === "guess" ? h("span", { class: "chip suggest" }, "Gemma's guess: " + shortValue(cap(q.guess), 40))
      : suggestion ? h("span", { class: "chip suggest" }, "Suggested: " + shortValue(cap(suggestion), 40)) : null));
  const opts = h("div", { class: "row" });
  if (q.reason === "needs_unit") {
    ["mm", "cm", "m", "in"].forEach((u) => opts.append(h("button", { class: "chip", onclick: () => send({ value: `${q.guess} ${u}` }) }, `${q.guess} ${u}`)));
    row.append(opts);
    return row;
  }
  if (q.choices.length) {
    q.choices.forEach((ch) => opts.append(h("button", { class: "chip" + (q.guess === ch.value ? " suggested" : ""), onclick: () => send({ value: ch.value }) }, ch.label)));
  } else if (["text", "number", "size", "range"].includes(q.kind)) {
    const inp = h("input", { "aria-label": q.text, value: q.guess && q.reason !== "missing" ? q.guess : "", placeholder: q.kind === "size" ? "for example 80 cm" : "" });
    inp.addEventListener("keydown", (e) => { if (e.key === "Enter" && inp.value.trim()) send({ value: inp.value.trim() }); });
    opts.append(inp, h("button", { class: "btn", onclick: () => inp.value.trim() && send({ value: inp.value.trim() }) }, "OK"));
  } else if (q.kind === "file") {
    opts.append(filePicker("Choose the file…", ".docx,.txt,.md,.pdf", async (files) => send({ value: (await upload(files[0])).path })));
  } else if (["image", "item"].includes(q.kind)) {
    const need = (state.templates.find((t) => t.id === p.template)?.needs || []).find((n) => n.key === q.key) || {};
    opts.append(pickerRow({ ...q, item_kind: need.item_kind }, send));
  }
  if (q.reason === "guess") opts.append(h("button", { class: "btn ghost", onclick: async () => { state.plans[where] = await api("guide/confirm", { plan: p.id, key: q.key }); renderPlan(where); } }, "Keep Gemma's guess"));
  if (!["image", "item", "file"].includes(q.kind))
    opts.append(h("button", { class: "btn ghost", onclick: () => send({ you_choose: true }) }, suggestion ? `Let Gemma pick (${shortValue(cap(suggestion), 24)})` : "Let Gemma pick"));
  row.append(opts);
  return row;
}

async function upload(file) {
  if (file.size > 14 * 1024 * 1024) { toast("That file is too big to import (14 MB at most).", { error: true }); throw new Error("too big"); }
  const data = await new Promise((ok, fail) => { const r = new FileReader();
    r.onload = () => ok(String(r.result).split(",")[1]); r.onerror = fail; r.readAsDataURL(file); });
  return api("uploads", { name: file.name, data, project: state.project });
}

// picking a picture or a library item for a plan question
function pickerRow(q, send) {
  const row = h("div", { class: "row" });
  if (q.kind === "image") row.append(filePicker("Choose a picture…", "image/*", async (files) => send({ value: (await upload(files[0])).path })));
  const kind = q.kind === "image" ? "result" : (q.item_kind || "");
  api(`library?kind=${kind}`).then((items) => {
    if (q.kind === "image") items = items.filter((i) => (i.files.image || []).length && !(i.files.video || []).length);
    row.append(...items.slice(0, 12).map((i) => h("button", { class: "chip", onclick: () => send({ value: i.id }) },
      h("img", { class: "mini", src: `/api/library/${i.id}/image`, alt: "", onerror: (e) => e.target.remove() }), i.name)));
    if (!items.length && q.kind === "item") row.append(h("span", { class: "muted small" }, `There's no ${(TYPE_LABEL[kind] || "item").toLowerCase()} in the library yet.`));
  });
  return row;
}
const TYPE_LABEL = { character: "Character", style_kit: "Style kit", material: "Material", place: "3D design", voice: "Voice", result: "Picture" };

// ------------------------------------------------------------------ Project: chapters first, then writing, characters, the story
const PRESETS = { chapter_words: { short: "1500–2500", normal: "2500–3500", long: "4000–6000" },
  panels: { short: "25–40", normal: "40–60", long: "60–80" } };

function setProject(id) { state.project = id || null; localStorage.setItem("vyru.project", state.project || ""); fillProjectPicker(); }

async function projectScreen(c) {
  const [projects, libChars] = await Promise.all([api("projects"), api("library?kind=character").catch(() => [])]);
  state.projects = projects; fillProjectPicker();
  state.libChars = libChars.filter((x) => x.data && x.data.state === "ready");
  if (state.project && !projects.some((p) => p.id === state.project)) setProject(null);
  const name = h("input", { "aria-label": "New project name", placeholder: "New project name" });
  const make = async () => { if (!name.value.trim()) return name.focus();
    const r = await api("projects", { name: name.value.trim() }); state.projects = await api("projects"); setProject(r.id); show("project"); };
  name.addEventListener("keydown", (e) => { if (e.key === "Enter") make(); });
  const newRow = h("div", { class: "row" + (projects.length ? " hidden" : "") }, name, h("button", { class: "btn", onclick: make }, "Make the project"));
  const pick = h("select", { "aria-label": "Project" }, h("option", { value: "" }, projects.length ? "Choose a project…" : "No projects yet"),
    projects.map((p) => h("option", { value: p.id, selected: p.id === state.project }, p.name)), h("option", { value: "__new" }, "New project…"));
  pick.addEventListener("change", () => { if (pick.value === "__new") { newRow.classList.remove("hidden"); name.focus(); return; } setProject(pick.value); show("project"); });
  c.append(h("section", { class: "card" }, h("div", { class: "row between" }, h("h3", {}, "Project"), pick), newRow,
    !state.project ? h("p", { class: "muted small" }, "A project holds one story: its premise, characters, chapters and webtoons. Jobs you start are saved to the project you pick here (it shows in the top bar too).") : null));
  if (!state.project) return;
  const d = await api(`projects/${state.project}/story`);
  const s = d.story;
  const P = `projects/${state.project}`;

  // chapters
  const style = h("select", { "aria-label": "Webtoon style" }, STYLES.map((v) => h("option", { value: v, selected: v === (s.style || "manhwa") }, cap(v))));
  const chapterList = h("ul", { class: "list" });
  const chapterRow = (ch) => {
    const bits = [ch.source === "imported" ? "imported" : "written by Gemma", `${ch.words.toLocaleString()} words`];
    if (ch.panels) bits.push(`${ch.drawn} of ${ch.panels} panels drawn`);
    if (ch.flagged) bits.push(`${ch.flagged} to look at`);
    const status = ch.exported ? ["good", "Webtoon ready"] : ch.written && ch.memory ? ["", "Written"] : ["warn", ch.written ? "Notes not saved" : "Not finished"];
    const li = h("li", {}, h("span", { class: "status " + status[0] }, status[1]),
      h("div", { class: "grow" }, h("div", {}, `Chapter ${ch.number}${ch.title ? ": " + ch.title : ""}`), h("div", { class: "muted small" }, bits.join(" · "))),
      h("div", { class: "acts" },
        h("button", { class: "btn ghost", onclick: async () => reader(c, `Chapter ${ch.number}`, (await api(`${P}/chapters/${ch.number}`)).text) }, "Read"),
        ch.panels ? h("button", { class: "btn", onclick: () => webtoonView(c, P, ch.number) }, "See the webtoon") : null,
        ...heavyButtons(ch.panels ? "Make it again" : "Make the webtoon", async (ov) => {
          if (!(ch.written && ch.memory)) return toast("Finish writing this chapter first.");
          const go = async () => started(await api(`${P}/chapters/${ch.number}/webtoon`, { style: style.value, start_now: !ov, overnight: ov }), "Making the webtoon");
          if (!ch.panels) return go();
          li.querySelector(".confirm")?.remove();
          li.append(confirmRow(`Draw all ${ch.panels} panels of chapter ${ch.number} again? The ones you have stay in the Library.`, "Draw them again", go)); }),
        h("button", { class: "btn ghost", title: "Go back to how the story stood after this chapter", onclick: () => {
          li.querySelector(".confirm")?.remove();
          li.append(confirmRow(`Remove every chapter after ${ch.number} and go back to the story notes as they were then? This can't be undone.`, "Rewind", async () => {
            await api(`${P}/rewind`, { after: ch.number }); show("project"); })); } }, "Rewind to here")));
    return li;
  };
  chapterList.replaceChildren(...d.chapters.map(chapterRow));
  // search the whole book, however long
  const found = h("ul", { class: "plainlist small" });
  const words = h("input", { "aria-label": "Search the book", placeholder: "Search the book (\"exact words\" in quotes)" });
  const search = async () => { const r = await api(`${P}/search?q=${encodeURIComponent(words.value)}`);
    found.replaceChildren(...(r.hits.length ? r.hits.map((x) => h("li", {}, h("button", { class: "btn ghost", onclick: async () => reader(c, `Chapter ${x.chapter}`, (await api(`${P}/chapters/${x.chapter}`)).text) }, `Ch. ${x.chapter}`), " ", x.snippet))
      : [h("li", { class: "muted" }, "Nothing found.")])); };
  words.addEventListener("keydown", (e) => { if (e.key === "Enter") search(); });
  c.append(h("section", { class: "card" }, h("div", { class: "row between" }, h("h3", {}, `Chapters (${d.chapters.length})`), h("label", { class: "row small" }, "Webtoon style", style)),
    d.chapters.length > 1 ? h("div", { class: "row" }, h("label", { class: "cmdbox grow" }, words), h("button", { class: "btn ghost", onclick: search }, "Search")) : null, found,
    d.chapters.length ? chapterList : h("p", { class: "muted" }, "No chapters yet: write some below, or import your novel.")));

  // write, help, import
  const count = h("input", { type: "number", min: 1, max: 100, value: 1, "aria-label": "How many chapters", class: "num" });
  const note = h("input", { "aria-label": "Direction for these chapters (optional)", placeholder: "Anything these chapters should do (optional)" });
  const write = async (overnight) => started(await api(`${P}/write`, { count: Number(count.value) || 1, note: note.value, start_now: !overnight, overnight }), "Writing");
  const scene = h("input", { "aria-label": "Describe a scene", placeholder: "Describe a scene you'd like help with" });
  const askScene = async () => { if (!scene.value.trim()) return scene.focus(); await api(`${P}/scene`, { scene: scene.value }); toast("Drafting the scene — it appears under Drafts."); refreshJobs(); };
  const novel = filePicker("Choose the novel…", ".docx,.txt,.md,.pdf");
  const doImport = async (overnight) => { if (!novel.input.files[0]) return toast("Choose the novel file first.");
    const up = await upload(novel.input.files[0]); started(await api(`${P}/import`, { path: up.path, start_now: !overnight, overnight }), "Importing"); };
  c.append(h("section", { class: "card" }, h("h3", {}, "Write"),
    h("div", { class: "row" }, h("span", {}, "Next"), count, h("span", {}, "chapters"), h("label", { class: "cmdbox" }, note), ...heavyButtons("Write now", write, true)),
    h("div", { class: "row" }, h("label", { class: "cmdbox" }, scene), h("button", { class: "btn", onclick: askScene }, "Help with this scene")),
    h("div", { class: "row" }, h("strong", {}, "Import your own novel"), novel, ...heavyButtons("Import now", doImport)),
    d.drafts.length ? h("div", { class: "row small" }, h("span", { class: "muted" }, "Drafts:"), d.drafts.slice(0, 8).map((n) =>
      h("button", { class: "chip", onclick: async () => reader(c, n, (await api(`${P}/drafts/${encodeURIComponent(n)}`)).text) }, n.replace("draft-", "").replace(".md", "")))) : null));

  // characters
  const waiting = d.cast.filter((x) => x.confirmed === false);
  const castOp = async (body) => { await api(`${P}/cast`, body); show("project"); };
  const addName = h("input", { "aria-label": "New character's name", placeholder: "Name" });
  const addNote = h("input", { "aria-label": "Notes about the character", placeholder: "Notes (who they are, how they look)", class: "wide" });
  c.append(h("section", { class: "card" }, h("div", { class: "row between" }, h("h3", {}, `Characters (${d.cast.length})`),
      waiting.length ? h("button", { class: "btn", onclick: () => castOp({ op: "confirm_all" }) }, waiting.length === 1 ? "Keep the one found" : `Keep all ${waiting.length} found`) : null),
    waiting.length ? h("p", { class: "warn small" }, "Gemma found these characters in your novel. Keep them, remove the ones that aren't characters, or mark two names as the same person.") : null,
    h("ul", { class: "list" }, d.cast.map((ch) => {
      const li = h("li", {});
      const drawn = h("select", { "aria-label": `How ${ch.name} is drawn` }, h("option", { value: "" }, "Drawn from words only"),
        (state.libChars || []).map((lc) => h("option", { value: lc.id, selected: lc.id === ch.library_id }, `Drawn from ${lc.name}'s sheet`)));
      drawn.addEventListener("change", () => castOp({ op: "link", id: ch.id, library_id: drawn.value }));
      const same = h("select", { "aria-label": `${ch.name} is the same person as` }, h("option", { value: "" }, "Same person as…"),
        d.cast.filter((o) => o.id !== ch.id).map((o) => h("option", { value: o.id }, o.name)));
      same.addEventListener("change", () => { li.querySelector(".confirm")?.remove(); if (!same.value) return;
        const other = d.cast.find((o) => o.id === same.value);
        li.append(confirmRow(`Join ${ch.name} into ${other.name}? Their names and notes are combined; this can't be undone.`, "Join them",
          () => castOp({ op: "merge", keep: same.value, other: ch.id }), () => { same.value = ""; })); });
      li.append(ch.confirmed === false ? h("span", { class: "status warn" }, "Found") : h("span", { class: "status good" }, "Kept"),
        h("div", { class: "grow" }, h("div", {}, ch.name, ch.aliases ? h("span", { class: "muted" }, ` (${ch.aliases})`) : null),
          h("div", { class: "muted small" }, [ch.role, ch.first_chapter ? `from chapter ${ch.first_chapter}` : "", ch.appearance ? "look written" : "no look yet"].filter(Boolean).join(" · "))),
        h("div", { class: "acts" }, ch.confirmed === false ? h("button", { class: "btn", onclick: () => castOp({ op: "update", id: ch.id, fields: {} }) }, "Keep") : null,
          drawn, same, h("button", { class: "btn ghost", onclick: () => { li.querySelector(".confirm")?.remove();
            li.append(confirmRow(`Remove ${ch.name} from this story's characters?`, "Remove", () => castOp({ op: "remove", id: ch.id }))); } }, "Remove")));
      return li;
    })),
    h("div", { class: "row" }, addName, addNote, h("button", { class: "btn", onclick: () => addName.value.trim() && castOp({ op: "add", name: addName.value.trim(), description: addNote.value }) }, "Add"))));

  // the story
  const premise = h("textarea", { rows: 4, "aria-label": "Premise", placeholder: "What is the story about? A few sentences." }); premise.value = s.premise || "";
  const rules = h("textarea", { rows: 3, "aria-label": "Writing rules", placeholder: "Your writing rules (point of view, tense, tone, words to avoid…)" }); rules.value = s.writing_rules || "";
  const lang = h("input", { "aria-label": "Language", value: s.language || "English" });
  const saveStory = async () => { await api(`${P}/story`, { changes: { premise: premise.value, writing_rules: rules.value, language: lang.value } }); toast("Story saved."); };
  c.append(h("section", { class: "card" }, h("h3", {}, "The story"),
    h("label", { class: "field" }, h("strong", {}, "Premise"), premise),
    h("label", { class: "field" }, h("strong", {}, "Writing rules"), rules),
    h("div", { class: "row" }, h("label", { class: "field" }, h("strong", {}, "Language"), lang),
      h("span", { class: "muted small grow" }, s.guide.world ? "Gemma has written the story guide (world, tone, rules)." : "Gemma writes a story guide (world, tone, rules) before the first chapter.",
        adv() ? " " + [plural(d.memory.summaries, "chapter summary", "chapter summaries"), plural(d.memory.arcs, "arc", "arcs"),
          plural(d.memory.open_threads, "open thread", "open threads")].join(" · ") : ""),
      h("button", { class: "btn primary", onclick: saveStory }, "Save"))));

  // lengths, kept until changed
  const lengthRow = (key, label) => {
    const custom = h("input", { "aria-label": label + " (your own range)", placeholder: "for example 2500-3500", value: s.lengths[key].join("-") });
    const set = async (v) => { await api(`${P}/story`, { changes: { lengths: { [key]: v } } }); toast(`${label}: kept until you change it.`); show("project"); };
    custom.addEventListener("keydown", (e) => { if (e.key === "Enter") set(custom.value); });
    return h("div", { class: "row" }, h("strong", { class: "lab" }, label),
      Object.entries(PRESETS[key]).map(([k, v]) => h("button", { class: "chip" + (v.replace("–", "-") === s.lengths[key].join("-") ? " on" : ""), "aria-pressed": v.replace("–", "-") === s.lengths[key].join("-") ? "true" : "false", onclick: () => set(k) }, `${cap(k)} ${v}`)),
      custom, h("button", { class: "btn ghost", onclick: () => set(custom.value) }, "Use"));
  };
  c.append(h("section", { class: "card" }, h("h3", {}, "Lengths"),
    lengthRow("chapter_words", "Words per chapter"), lengthRow("panels", "Panels per chapter"),
    h("p", { class: "muted small" }, `Long chapters are written scene by scene. Webtoons with many panels are long jobs: start them now or let them wait for tonight (${tonightAt()}).`)));

  // archive or delete the project (delete only after showing what would go)
  const danger = h("section", { class: "card" }, h("h3", {}, "Archive or delete this project"),
    h("p", { class: "muted small" }, "Archive packs the project into one zip and hides it. Delete removes its story, pictures, videos, drafts and exports — first it shows exactly what would go."),
    h("div", { class: "row" },
      h("button", { class: "btn", onclick: async () => { const r = await api(`projects/${state.project}/archive`, {});
        toast("Archived and hidden.", { action: { label: "Open the folder", run: () => openFolder(r.path) } }); setProject(null); show("project"); } }, "Archive"),
      h("button", { class: "btn danger-ghost", onclick: async () => {
        const plan = await api(`projects/${state.project}/delete-plan`);
        const keep = plan.only_here.map((i) => { const cb = h("input", { type: "checkbox", value: i.id }); return h("label", { class: "row small" }, cb, `Also delete ${i.name} (only this project uses it)`); });
        danger.querySelector(".plan")?.remove();
        danger.append(h("div", { class: "card plan dangerbox" }, h("p", {}, `This would delete ${plan.files} files (${gb(plan.folder_bytes)}). Library items other projects use stay.`), ...keep,
          h("div", { class: "row" }, h("button", { class: "btn danger", onclick: async () => {
            const items = keep.map((l) => l.querySelector("input")).filter((x) => x.checked).map((x) => x.value);
            await api(`projects/${state.project}/delete`, { confirm: "delete", items }); toast("Project deleted."); setProject(null); state.projects = await api("projects"); fillProjectPicker(); show("project"); } }, "Yes, delete it"),
            h("button", { class: "btn ghost", onclick: () => danger.querySelector(".plan")?.remove() }, "Cancel"))));
      } }, "Delete…")));
  c.append(danger);
}

function confirmRow(text, label, yes, no) {
  const row = h("div", { class: "confirm" }, h("span", { class: "grow" }, text),
    h("button", { class: "btn danger", onclick: () => { row.remove(); yes(); } }, label),
    h("button", { class: "btn ghost", onclick: () => { row.remove(); if (no) no(); } }, "Cancel"));
  setTimeout(() => row.querySelector("button")?.focus(), 0);
  return row;
}

function reader(c, title, text) {
  c.querySelector(".reader")?.remove();
  const box = h("section", { class: "card accent reader" }, h("div", { class: "row between" }, h("h3", {}, title),
    h("button", { class: "btn ghost", onclick: () => box.remove() }, "Close")), h("div", { class: "prose", tabindex: "0" }, text));
  c.prepend(box); box.scrollIntoView(); box.querySelector("button").focus();
}

async function webtoonView(c, P, n) {
  const w = await api(`${P}/chapters/${n}/webtoon`);
  c.querySelector(".reader")?.remove();
  const openFile = (path) => api("open-file", { path }).then((r) => { if (r.ok === false) toast("The file is: " + r.file); }).catch(() => {});
  const sheets = async () => { const r = await api(`${P}/chapters/${n}/sheets`); if (r.sheets.length) openFile(r.sheets[0]); else toast("Draw some panels first."); };
  const pick = async (k, v) => { await api(`${P}/chapters/${n}/pick`, { panel: k, version: v }); webtoonView(c, P, n); };
  const another = async (k) => started(await api(`${P}/chapters/${n}/redraw`, { panel: k, start_now: true }), "Drawing another version");
  const picked = w.review.filter((r) => r.versions.length).length;
  // each panel with its versions side by side: click one to keep it, or draw another
  const row = (r) => h("div", { class: "prow" + (r.versions.some((v) => !v.ok) ? " flag" : "") },
    h("div", { class: "pnum" }, h("strong", {}, `Panel ${r.index + 1}`), h("span", { class: "muted small" }, r.versions.length ? (r.picked ? "your pick" : "Vyru's pick") : "not drawn")),
    h("div", { class: "pvers" }, r.versions.map((v, k) => h("button", { class: "pver" + (k === r.chosen ? " on" : ""), "aria-pressed": String(k === r.chosen),
        "aria-label": `Panel ${r.index + 1}, version ${k + 1}${k === r.chosen ? " (kept)" : ""}${v.ok ? "" : ", to look at"}`, onclick: () => k === r.chosen ? openItem(v.item) : pick(r.index, k) },
      v.item ? h("img", { src: `/api/library/${v.item}/image`, alt: "", loading: "lazy" }) : null,
      h("span", { class: "small" }, `${k + 1}${k === r.chosen ? " ✓" : ""}${v.ok ? "" : " · look"}`)))),
    h("div", { class: "acts" }, h("button", { class: "btn ghost", onclick: () => another(r.index) }, r.versions.length ? "Draw another" : "Draw it")));
  const box = h("section", { class: "card accent reader" }, h("div", { class: "row between" }, h("h3", {}, `Chapter ${n}: pick the panels`),
      h("div", { class: "row" },
        h("button", { class: "btn primary", disabled: !picked, onclick: async () => started(await api(`${P}/chapters/${n}/letter`, { start_now: true }), "Lettering the chapter") }, "Letter the chapter"),
        h("button", { class: "btn", onclick: sheets }, "Contact sheets"),
        w.reader_page ? h("button", { class: "btn", onclick: () => openFile(w.reader_page) }, "Read it like a reader") : null,
        w.slices_folder ? h("button", { class: "btn ghost", onclick: () => openFolder(w.slices_folder) }, `Open the ${w.slices} slices`) : null,
        h("button", { class: "btn ghost", onclick: () => box.remove() }, "Close"))),
    h("p", { class: "muted small" }, `${w.panels.length} of ${w.planned} panels drawn. Click a version to keep it (click the kept one to open, fix or redo it). When you're happy, letter the chapter.`),
    h("div", { class: "previews" }, w.review.map(row)));
  c.prepend(box); box.scrollIntoView(); box.querySelector("button").focus();
}

// ------------------------------------------------------------------ Queue: grouped, updated in place
function jobRow(j) {
  const running = j.state === "running";
  const busy = running && !(j.progress > 0);
  const act = (verb) => async () => { await api(`jobs/${j.id}/${verb}`, {}); refreshJobs(); };
  const buttons = [];
  const tonight = j.state === "waiting" && j.overnight;
  if (j.state === "waiting" && !tonight) buttons.push(h("button", { class: "btn", onclick: act("start") }, "Start now"), h("button", { class: "btn ghost", onclick: act("tonight") }, `Tonight (${tonightAt()})`));
  if (tonight) buttons.push(h("button", { class: "btn", onclick: act("start") }, "Start now"));
  if (j.state === "paused") buttons.push(h("button", { class: "btn", onclick: act("start") }, "Carry on"));
  if (["failed", "stopped"].includes(j.state)) buttons.push(h("button", { class: "btn", onclick: act("start") }, "Try again"), h("button", { class: "btn ghost", onclick: act("dismiss") }, "Dismiss"));
  if (["running", "queued"].includes(j.state)) buttons.push(h("button", { class: "btn", onclick: act("pause") }, "Pause"));
  if (running && j.weight === "heavy") buttons.push(h("button", { class: "btn ghost", onclick: act("tonight"), title: "Stops at the next safe point and carries on tonight" }, "Move to tonight"));
  if (["running", "queued", "waiting", "paused"].includes(j.state)) buttons.push(h("button", { class: "btn ghost", onclick: act("stop") }, "Cancel"));
  if (j.state === "done" && (j.items || []).length) buttons.push(h("button", { class: "btn", onclick: () => openItem(j.items[j.items.length - 1]) }, j.items.length > 1 ? "Open the last result" : "Open the result"),
    h("button", { class: "btn ghost", onclick: () => { state.editOpen = true; openItem(j.items[j.items.length - 1]); } }, "Edit"),
    h("button", { class: "btn danger-ghost", onclick: (e) => e.target.closest("li").append(confirmRow(`Delete ${j.items.length > 1 ? `the ${j.items.length} results` : "the result"} of this job? You can undo it for a week.`, "Delete",
      () => deleteItems(j.items, refreshJobs))) }, j.items.length > 1 ? "Delete the results" : "Delete the result"));
  const status = { running: ["good", "Running"], queued: ["", "Up next"], waiting: ["warn", tonight ? "Tonight" : "Needs a yes"], paused: ["warn", "Paused"],
    failed: ["bad", "Failed"], stopped: ["", "Cancelled"], done: ["good", "Done"], dismissed: ["", "Dismissed"] }[j.state] || ["", j.state];
  const meta = [];
  const pausing = running && state.status && (state.status.paused || []).length;
  if (pausing) meta.push("stopping at the next safe point");
  if (running && j.note) meta.push(j.note);
  if (running) { if (j.steps_total > 1) meta.push(`step ${Math.min(j.current_step + 1, j.steps_total)} of ${j.steps_total}${j.step_name ? ": " + j.step_name : ""}`);
  }
  if (tonight) meta.push(`starts tonight at ${tonightAt()}`);
  if (j.state === "waiting" && !tonight) meta.push("long job: it starts when you say so");
  if (j.state === "done") meta.push(`finished ${timeText(j.updated)}`);
  if (j.weight === "heavy" && !tonight && j.state !== "waiting") meta.push("long job");
  return h("li", { "data-id": j.id, "data-sig": `${pausing ? "p" : ""}${j.note || ""}${j.state}|${Math.round((j.progress || 0) * 100)}|${j.step_name}|${(j.items || []).length}|${j.error_plain || ""}` },
    h("span", { class: "status " + status[0] }, status[1]),
    h("div", { class: "grow" }, h("div", {}, j.title), meta.length || (running && j.started) ? h("div", { class: "muted small" }, meta.join(" · "),
        running && j.started ? h("span", { class: "live-timer", "data-started": j.started, "data-progress": j.progress || 0 }, (meta.length ? " · " : "") + liveTime(j.started, j.progress)) : null) : null,
      j.error_plain ? h("div", { class: "bad small" }, j.error_plain) : null),
    running || j.state === "queued" ? (() => { const bar = h("div", { class: busy ? "bar busy" : "bar", role: "progressbar", "aria-label": "Progress",
      "aria-valuenow": busy ? null : Math.round((j.progress || 0) * 100), "aria-valuemin": 0, "aria-valuemax": 100 }, h("span"));
      if (!busy) bar.firstChild.style.width = Math.round((j.progress || 0) * 100) + "%"; return bar; })() : h("span", { class: "barspace" }),
    h("div", { class: "acts" }, ...buttons));
}

const QUEUE_GROUPS = [["Running", (j) => j.state === "running"], ["Up next", (j) => j.state === "queued"],
  ["Waiting for you", (j) => ["paused", "failed"].includes(j.state) || (j.state === "waiting" && !j.overnight)],
  ["Tonight", (j) => j.state === "waiting" && !!j.overnight],
  ["Finished today", (j) => ["done", "stopped"].includes(j.state) && j.updated > Date.now() / 1000 - 86400]];

function queueScreen(c) {
  const paused = state.status && state.status.paused.length;
  c.append(h("section", { class: "card" }, h("div", { class: "row between" }, h("h3", {}, "Jobs"),
    paused && (state.status.paused.includes("user") || state.status.paused.includes("game_closed")) ? h("button", { class: "btn primary", onclick: async () => { await api("resume-all", {}); refreshStatus(); show("queue"); } }, "Resume") : null),
    paused ? h("p", { class: "warn" }, pauseText(state.status.paused) + ".") : null,
    h("div", { id: "queue-groups", class: "screen" })));
  updateQueue();
  api("summary").then((s) => c.append(h("section", { class: "card" }, h("h3", {}, `Overnight summary · since ${timeText(s.since)}`),
    h("p", {}, `${s.finished} finished · ${s.failed.length} failed · ${s.waiting_for_you.length} waiting for you · ${plural(s.heat_pauses, "pause", "pauses")} because the graphics card was hot`),
    s.dust_warning ? h("p", { class: "warn" }, "The graphics card keeps reaching its temperature limit — that usually means dust or poor airflow.") : null))).catch(() => {});
}

// change only the rows that changed, so the keyboard and the scroll position stay where they are
function updateQueue() {
  const box = $("queue-groups"); if (!box) return;
  const shown = QUEUE_GROUPS.map(([name, test]) => [name, state.jobs.filter(test)]).filter(([, list]) => list.length);
  if (!shown.length) { box.replaceChildren(h("p", { class: "muted" }, "No jobs yet. Tell Gemma what you want on Home.")); return; }
  for (const el of [...box.children]) if (!shown.some(([n]) => n === el.dataset.group)) el.remove();
  shown.forEach(([name, list], gi) => {
    let sec = [...box.children].find((x) => x.dataset.group === name);
    if (!sec) { sec = h("div", { class: "qgroup", "data-group": name }, h("h4", {}, name), h("ul", { class: "list jobs" }));
      box.insertBefore(sec, box.children[gi] || null); }
    sec.querySelector("h4").textContent = `${name} (${list.length})`;
    const ul = sec.querySelector("ul");
    for (const li of [...ul.children]) if (!list.some((j) => j.id === li.dataset.id)) li.remove();
    list.forEach((j, i) => {
      const fresh = jobRow(j);
      const old = [...ul.children].find((x) => x.dataset.id === j.id);
      if (!old) ul.insertBefore(fresh, ul.children[i] || null);
      else if (old.dataset.sig !== fresh.dataset.sig) { const had = old.contains(document.activeElement); old.replaceWith(fresh); if (had) fresh.querySelector("button")?.focus(); }
    });
  });
}

function reasonText(r) { return { user: "by you", game: "a game is running", heat: "the graphics card is hot", game_closed: "the game closed — press Resume" }[r] || r; }

// ------------------------------------------------------------------ Templates
function templatesScreen(c) {
  const ORDER = ["Images", "Edits", "Characters", "Comics", "Writing", "Video", "Audio", "3D design", "Export"];
  const q = h("input", { "aria-label": "Search the templates", placeholder: "Search templates, for example video, comic, voice…" });
  const used = {};
  state.jobs.forEach((j) => { if (j.template_id) used[j.template_id] = (used[j.template_id] || 0) + 1; });
  const card = (t) => { const pic = h("img", { class: "tpic-ex", src: `/api/templates/${t.id}/example`, alt: "", loading: "lazy", onerror: () => pic.remove() });
    return h("button", { class: "tcard", onclick: () => { state.templateHint = t; t.group === "3D design" ? show("design3d") : show("home"); } }, pic,
    h("span", { class: "row between" }, h("strong", {}, t.name), t.weight === "heavy" ? h("span", { class: "chip" }, "Long job") : null),
    h("span", { class: "muted small" }, t.description)); };
  const body = h("div", { class: "screen" });
  const draw = () => {
    const words = q.value.toLowerCase().split(/\s+/).filter(Boolean);
    const match = (t) => words.every((w) => `${t.name} ${t.description} ${(t.keywords || []).join(" ")} ${t.group}`.toLowerCase().includes(w));
    const groups = {}; ORDER.forEach((g) => (groups[g] = []));
    state.templates.filter(match).forEach((t) => (groups[t.group] = groups[t.group] || []).push(t));
    const top = Object.entries(used).sort((a, b) => b[1] - a[1]).map(([id]) => state.templates.find((t) => t.id === id)).filter((t) => t && match(t)).slice(0, 4);
    body.replaceChildren(
      top.length && !words.length ? h("section", { class: "card" }, h("h3", {}, "Used before"), h("div", { class: "grid" }, top.map(card))) : null,
      ...Object.entries(groups).filter(([, list]) => list.length).map(([g, list]) => h("section", { class: "card" }, h("h3", {}, g), h("div", { class: "grid" }, list.map(card)))),
      Object.values(groups).every((l) => !l.length) ? h("p", { class: "muted" }, "No template matches. Try other words, or just describe what you want on Home.") : null);
  };
  q.addEventListener("input", draw);
  c.append(h("section", { class: "card" }, h("label", { class: "cmdbox" }, q), h("p", { class: "muted small" }, "Pick a template and tell Gemma about it in your own words.")), body);
  draw();
}

// ------------------------------------------------------------------ Library: a grid of what you made
const LIB_TYPES = [["", "Everything"], ["Picture", "Pictures"], ["Video", "Videos"], ["Sound", "Sounds"], ["Character", "Characters"],
  ["Style kit", "Style kits"], ["Material", "Materials"], ["3D design", "3D designs"], ["Voice", "Voices"]];

function itemTile(i, meta, compact = false, onPick = null) {
  const type = i.files ? typeName(i) : null;
  const pic = h("span", { class: "tpic" }, h("span", { class: "ticon", "aria-hidden": "true" }, TYPE_ICON[type] || "▣"));
  const img = h("img", { src: `/api/library/${i.id}/image`, alt: "", loading: "lazy", onerror: () => img.remove() });
  if (!i.files || [...Object.keys(i.files)].some((r) => ["image", "sheet", "view", "option", "sample", "albedo", "reference"].includes(r))) pic.prepend(img);
  return h("button", { class: "tile" + (compact ? " compact" : ""), onclick: onPick || (() => openItem(i.id)) }, pic,
    h("span", { class: "tname" }, i.name), meta ? h("span", { class: "muted small" }, meta) : null);
}

async function openItem(id) {
  state.itemId = id;
  show("library");
}

function libraryScreen(c) {
  if (state.itemId) { itemPage(c, state.itemId); return; }
  const q = h("input", { "aria-label": "Search the library", placeholder: "Search by name, for example Rhea, harbour, oak…" });
  const sort = h("select", { "aria-label": "Order" }, h("option", { value: "new", selected: state.libSort === "new" }, "Newest first"), h("option", { value: "name", selected: state.libSort === "name" }, "By name"));
  const chips = h("div", { class: "row", role: "group", "aria-label": "Show" });
  const grid = h("div", { class: "lgrid" });
  // choose several (or Select all) and delete them together; Undo brings them back
  let shown = [];
  const picked = new Set();
  const selBar = h("div", { class: "row selbar" });
  const drawSel = () => selBar.replaceChildren(...(state.libSelect ? [
    h("button", { class: "btn ghost", onclick: () => { const all = shown.length && shown.every((i) => picked.has(i.id));
      shown.forEach((i) => all ? picked.delete(i.id) : picked.add(i.id)); run(); } }, shown.length && shown.every((i) => picked.has(i.id)) ? "Select none" : "Select all"),
    h("button", { class: "btn danger", disabled: !picked.size, onclick: () => selBar.append(confirmRow(`Delete ${plural(picked.size, "item", "items")}? You can undo it for a week.`, "Delete",
      () => deleteItems([...picked], () => { picked.clear(); run(); }))) }, `Delete${picked.size ? ` (${picked.size})` : ""}`),
    h("button", { class: "btn ghost", onclick: () => { state.libSelect = false; picked.clear(); run(); } }, "Done")]
    : [h("button", { class: "btn ghost", onclick: () => { state.libSelect = true; run(); } }, "Select…")]));
  const run = async () => {
    let items = await api(`library?q=${encodeURIComponent(q.value)}`);
    if (state.libType) items = items.filter((i) => typeName(i) === state.libType);
    items.sort((a, b) => state.libSort === "name" ? a.name.localeCompare(b.name) : b.updated - a.updated);
    shown = items;
    for (const id of [...picked]) if (!items.some((i) => i.id === id)) picked.delete(id);
    const tile = (i) => { const meta = [typeName(i), dateText(i.updated), i.locked ? "locked" : "", i.tags.includes("review") ? "to look at" : ""].filter(Boolean).join(" · ");
      if (!state.libSelect) return itemTile(i, meta);
      const t = itemTile(i, meta, false, () => { picked.has(i.id) ? picked.delete(i.id) : picked.add(i.id); run(); });
      t.classList.toggle("picked", picked.has(i.id));
      t.setAttribute("aria-pressed", picked.has(i.id) ? "true" : "false");
      t.prepend(h("span", { class: "tick", "aria-hidden": "true" }, picked.has(i.id) ? "✓" : ""));
      return t; };
    grid.replaceChildren(...(items.length ? items.map(tile)
      : [h("p", { class: "muted" }, q.value ? "Nothing matches those words." : "Nothing here yet. What you make appears here.")]));
    drawSel();
  };
  const drawChips = () => chips.replaceChildren(...LIB_TYPES.map(([v, l]) => h("button", { class: "chip" + (state.libType === v ? " on" : ""), "aria-pressed": state.libType === v ? "true" : "false",
    onclick: () => { state.libType = v; drawChips(); run(); } }, l)));
  drawChips();
  q.addEventListener("input", run); sort.addEventListener("change", () => { state.libSort = sort.value; run(); });
  const kitName = h("input", { "aria-label": "Style kit name", placeholder: "Style kit name" });
  const frames = filePicker("Choose the frames…", "image/*", async (files) => {
    const paths = []; for (const f of files) paths.push((await upload(f)).path);
    await api("library/style_kit", { frames: paths, name: kitName.value.trim() || "My style" });
    toast("Saving the style kit — it appears here in a moment."); setTimeout(run, 1500);
  }, true);
  const newMenu = h("details", { class: "menu" }, h("summary", { class: "btn" }, "New…"),
    h("div", { class: "menubody card" },
      h("button", { class: "btn", onclick: () => { state.templateHint = state.templates.find((t) => t.id === "character_sheet"); show("home"); } }, "New character"),
      h("div", { class: "field" }, h("strong", {}, "New style kit from your own frames"), h("span", { class: "muted small" }, "Name it, then choose a few pictures in the style you want."),
        h("div", { class: "row" }, kitName, frames))));
  c.append(h("section", { class: "card" },
    h("div", { class: "row" }, h("label", { class: "cmdbox" }, q), sort, newMenu), h("div", { class: "row between" }, chips, selBar)), h("section", { class: "card" }, grid));
  run();
}

// delete library items (locked ones stay), with Undo for a week
async function deleteItems(ids, after) {
  const r = await api("library/delete", { ids });
  const n = r.deleted.length;
  toast((n ? `Deleted ${plural(n, "item", "items")}.` : "Nothing deleted.") + (r.locked ? ` ${plural(r.locked, "locked item stays", "locked items stay")} (unlock first).` : ""),
    n ? { action: { label: "Undo", run: async () => { await api("library/restore", { ids: r.deleted }); toast("Brought back."); if (after) after(); } } } : {});
  if (after) after();
}

// ------------------------------------------------------------------ one library item: the work first, big
const ROLE_NAMES = { image: "Picture", option: "Sheet options", sheet: "Reference sheet", reference: "Expressions", view: "Views", before: "Before the last change",
  file: "Files", video: "Video", audio: "Sound", albedo: "Colour" };

function bigPicture(id, role, n, label) {
  const src = `/api/library/${id}/file/${role}/${n}`;
  return h("button", { class: "bigpic", title: "See it full size", "aria-label": `See full size: ${label}`, onclick: () => viewer(src, label) }, h("img", { src, alt: label }));
}

async function itemPage(c, id) {
  const it = await api(`library/${id}`);
  const fc = it.file_counts || {};
  const type = typeName(it);
  const act = async (verb, body = {}) => {
    const res = await api(`library/${id}/${verb}`, { ...body, project: state.project });
    if (res.job) started(res);
    else if (res.path) toast("Saved.", { action: { label: "Open the folder", run: () => openFolder(res.path) } });
    else toast("Done.");
    if (!res.job) itemPage(c, res.id && res.id !== id ? res.id : id);
  };
  const card = (it.data || {}).card || {};
  // Edit: rename it, and for a picture or video go straight to its change tools
  const newName = h("input", { class: "grow", value: it.name, "aria-label": "Name" });
  const jump = (sel) => { const d = $("more-ways"); if (d) d.open = true; const el = document.querySelector(sel); if (el) { el.scrollIntoView({ behavior: "smooth", block: "center" }); el.focus?.(); } };
  const editPanel = h("div", { class: "card" + (state.editOpen ? "" : " hidden"), id: "edit-panel" },
    h("div", { class: "row" }, h("label", { class: "cmdbox grow" }, newName), h("button", { class: "btn", onclick: () => newName.value.trim() ? act("rename", { name: newName.value.trim() }) : newName.focus() }, "Save the name")),
    it.kind === "result" && fc.image && !fc.video ? h("div", { class: "row" }, h("span", { class: "muted small" }, "Change the picture:"),
      h("button", { class: "btn ghost", onclick: () => $("fix-spot")?.click() }, "Fix a spot"),
      h("button", { class: "btn ghost", onclick: () => jump("#change-card") }, "Extend, restyle or swap the outfit")) : null,
    it.kind === "result" && fc.video ? h("div", { class: "row" }, h("button", { class: "btn ghost", onclick: () => jump("#video-change-card") }, "Carry on or smooth it")) : null);
  const head = h("section", { class: "card" },
    h("div", { class: "row between" }, h("div", {}, h("div", { class: "tag" }, type + (it.versions > 1 ? ` · version ${it.version}` : "")), h("h3", {}, it.name)),
      h("div", { class: "row" },
        h("button", { class: "btn ghost", onclick: () => { state.itemId = null; show("library"); } }, "Back to the library"),
        h("button", { class: "btn", onclick: () => editPanel.classList.toggle("hidden") }, "Edit"),
        h("button", { class: "btn", onclick: () => act(it.locked ? "unlock" : "lock") }, it.locked ? "Unlock" : "Lock"),
        h("button", { class: "btn", onclick: () => act("export") }, "Export as a package"),
        h("button", { class: "btn danger", disabled: it.locked, title: it.locked ? "Unlock it first" : "", onclick: () => head.append(confirmRow(`Delete ${it.name}? You can undo it for a week.`, "Delete",
          () => deleteItems([id], () => { state.itemId = null; show("library"); }))) }, "Delete"))),
    editPanel,
    it.locked ? h("p", { class: "muted small" }, "Locked: changes make a new version, so nothing changes by accident.") : null,
    it.origin || (it.children || []).length ? h("div", { class: "row small" },
      it.origin ? [h("span", { class: "muted" }, "Made from:"), h("button", { class: "chip", onclick: () => openItem(it.origin.id) }, it.origin.name)] : null,
      (it.children || []).length ? [h("span", { class: "muted" }, it.kind === "character" ? "Pictures with this character:" : "Made from this:"), it.children.map((ch) => h("button", { class: "chip", onclick: () => openItem(ch.id) }, ch.name))] : null) : null);
  const parts = [head];
  const checks = (it.data || {}).checks || {};
  if (it.tags.includes("review")) {
    parts.push(h("section", { class: "card warnbox" }, h("h3", {}, "This picture didn't pass its checks"),
      h("p", {}, (checks.why || []).join(" · ") || "It waits for your look."), h("p", { class: "muted small" }, `Drawn ${plural(checks.tries || 1, "time", "times")}.`),
      h("div", { class: "row" }, h("button", { class: "btn", onclick: () => $("fix-spot")?.click() }, "Fix a spot"),
        h("button", { class: "btn", onclick: async () => { started(await api(`review/${id}/redo`, { project: state.project }), "Drawing it again"); } }, "Draw again"),
        h("button", { class: "btn ghost", onclick: async () => { await api(`review/${id}/accept`, {}); toast("Kept."); itemPage(c, id); } }, "Keep it anyway"))));
  }

  // the work itself, big
  if (it.kind === "character") {
    if (it.data.state === "choose_sheet") {
      parts.push(h("section", { class: "card accent" }, h("h3", {}, "Pick the sheet you like"),
        h("p", { class: "muted small" }, "Vyru keeps the one you pick as the reference sheet and draws an expression sheet from it. Click a sheet to see it full size."),
        h("div", { class: "optgrid" }, Array.from({ length: fc.option || 0 }, (_, n) => h("div", { class: "pick" },
          bigPicture(id, "option", n, `Sheet option ${n + 1}`),
          h("button", { class: "btn", onclick: () => act("pick", { option: n + 1 }) }, `Use option ${n + 1}`)))),
        h("div", { class: "row" }, h("button", { class: "btn ghost", onclick: () => act("more_options") }, "None of these — draw 4 more"))));
    }
    if (fc.sheet) parts.push(h("section", { class: "card" }, h("h3", {}, "Reference sheet"), h("div", { class: "bigrow" }, Array.from({ length: fc.sheet }, (_, n) => bigPicture(id, "sheet", n, `${it.name}'s reference sheet`)))));
    if (fc.reference) parts.push(h("section", { class: "card" }, h("h3", {}, "Expressions"), h("div", { class: "bigrow" }, Array.from({ length: fc.reference }, (_, n) => bigPicture(id, "reference", n, `${it.name}'s expressions`)))));
    const look = h("textarea", { rows: 3, "aria-label": "How they look" }); look.value = card.look || "";
    const outfit = h("input", { "aria-label": "What they usually wear", value: card.outfit || "" });
    const fixed = h("input", { "aria-label": "What never changes (comma between)", value: (card.fixed_traits || []).join(", ") });
    parts.push(h("section", { class: "card" }, h("h3", {}, "Description"),
      h("label", { class: "field" }, h("strong", {}, "How they look"), look),
      h("div", { class: "fields" }, h("label", { class: "field" }, h("strong", {}, "Usually wears"), outfit),
        h("label", { class: "field" }, h("strong", {}, "Never changes"), fixed, h("span", { class: "muted small" }, "For example a scar or a tattoo; comma between."))),
      h("div", { class: "row" }, h("button", { class: "btn", onclick: () => act("card", { look: look.value, outfit: outfit.value, fixed_traits: fixed.value }) }, "Save the description"),
        h("span", { class: "muted small" }, "New pictures use it at once; the sheet stays as it is."))));
    parts.push(h("section", { class: "card" }, h("h3", {}, "Use this character"), h("div", { class: "row" },
      h("button", { class: "btn primary", disabled: it.data.state !== "ready", onclick: () => { state.templateHint = state.templates.find((t) => t.id === "scene_from_description"); state.prefill = `${it.name} `; show("home"); } }, `New picture with ${it.name}`),
      h("button", { class: "btn", disabled: it.data.state !== "ready", onclick: () => { state.templateHint = state.templates.find((t) => t.id === "character_voice_lines"); state.prefill = `${it.name} says: `; show("home"); } }, "Voice lines"),
      it.data.state !== "ready" ? h("span", { class: "muted small" }, "Pick a sheet first.") : null)));
    const voices = h("select", { "aria-label": "Voice" }, h("option", { value: "" }, "No voice yet"));
    api("library?kind=voice").then((vs) => vs.forEach((v) => voices.append(h("option", { value: v.id, selected: v.id === it.data.voice }, v.name))));
    voices.addEventListener("change", () => voices.value && api(`library/${id}/voice`, { voice: voices.value }).then(() => toast("Voice linked.")));
    const sample = filePicker("New voice from a sample…", "audio/*", async (files) => { const up = await upload(files[0]);
      await api("library/voice", { sample: up.path, name: `${card.name || it.name}'s voice`, character: id }); toast("Saving the voice — it is linked when ready."); });
    parts.push(h("section", { class: "card" }, h("h3", {}, "Voice"),
      h("p", { class: "muted small" }, "Voice lines for this character are spoken in this voice. A new voice needs 10–30 seconds of clear speech."),
      h("div", { class: "row" }, voices, sample)));
    if (adv()) {
      const why = it.data.state !== "ready" ? "Pick a sheet first." : "";
      parts.push(h("section", { class: "card" }, h("h3", {}, "Train a LoRA (advanced)"),
        h("p", { class: "muted small" }, "For a character you use a lot: Vyru packs a training set for HBL (you carry it over); after training, bring the LoRA back and check the test grid."),
        h("div", { class: "row" },
          h("button", { class: "btn", disabled: !!why, onclick: () => act("lora_package") }, "Make the training package"), why ? h("span", { class: "muted small" }, why) : null,
          (it.data.loras || {}).moss ? h("button", { class: "btn", onclick: () => act("test_grid") }, "Draw the test grid") : null,
          (it.data.loras || {}).moss ? tryAgainForm(act) : null),
        it.data.lora_package ? h("p", { class: "small" }, "Package made.", " ", h("button", { class: "linkbtn", onclick: () => openFolder(it.data.lora_package) }, "Open the folder")) : null,
        (it.data.lora_tries || []).map((t) => h("p", { class: "small muted" }, `Changed ${t.change}: ${t.why}`))));
    }
  } else if (it.kind === "voice") {
    if (fc.sample) parts.push(h("section", { class: "card" }, h("h3", {}, "Sample"), h("audio", { controls: true, preload: "metadata", src: `/api/library/${id}/file/sample/0`, "aria-label": "Voice sample" })));
    const line = h("input", { class: "grow", "aria-label": "Test line", placeholder: "A line to hear, for example: The lanterns are lit." });
    const who = h("select", { "aria-label": "Character" }, h("option", { value: "" }, "Choose a character…"));
    api("library?kind=character").then((cs) => cs.filter((x) => x.data.state === "ready").forEach((x) => who.append(h("option", { value: x.id }, x.name))));
    parts.push(h("section", { class: "card" }, h("h3", {}, "Use this voice"),
      h("div", { class: "row" }, line, h("button", { class: "btn", onclick: () => act("test_line", { text: line.value }) }, "Speak a test line")),
      h("div", { class: "row" }, h("span", {}, "Give it to"), who, h("button", { class: "btn", onclick: async () => { if (!who.value) return who.focus();
        await api(`library/${who.value}/voice`, { voice: id }); toast("The character now speaks in this voice."); } }, "Use for this character"))));
  } else if (it.kind === "place") {
    parts.push(h("section", { class: "card" }, h("div", { class: "row between" }, h("h3", {}, "Views"),
        h("button", { class: "btn", onclick: () => { state.design = id; show("design3d"); } }, "Open in 3D design")),
      h("div", { class: "bigrow" }, Array.from({ length: fc.view || fc.image || 0 }, (_, n) => bigPicture(id, fc.view ? "view" : "image", n, `${it.name}, view ${n + 1}`)))));
  } else if (it.kind === "style_kit") {
    if (fc.sample) parts.push(h("section", { class: "card" }, h("h3", {}, "Style frames"), h("div", { class: "bigrow" }, Array.from({ length: fc.sample }, (_, n) => bigPicture(id, "sample", n, `Style frame ${n + 1}`)))));
    if ((it.data.palette || []).length) parts.push(h("section", { class: "card" }, h("h3", {}, "Colours"), h("div", { class: "row" },
      it.data.palette.map((col) => { const sw = h("span", { class: "swatch", title: col }); sw.style.background = col; return sw; }))));
  } else if (it.kind === "material") {
    parts.push(h("section", { class: "card" }, h("h3", {}, "Material"), h("div", { class: "bigrow" }, bigPicture(id, fc.albedo ? "albedo" : "image", 0, it.name)),
      h("p", { class: "muted small" }, `${cap(it.data.finish || "")} · the picture shows ${Math.round((it.data.size_mm || 0) / 10)} cm of the real surface`)));
  } else {
    if (fc.video) parts.push(h("section", { class: "card" }, Array.from({ length: fc.video }, (_, n) => h("video", { controls: true, preload: "metadata", class: "player", src: `/api/library/${id}/file/video/${n}`, "aria-label": `Video ${n + 1}` }))));
    else if (fc.audio) parts.push(h("section", { class: "card" }, Array.from({ length: fc.audio }, (_, n) => h("audio", { controls: true, preload: "metadata", src: `/api/library/${id}/file/audio/${n}`, "aria-label": `Sound ${n + 1}` }))));
    else if (fc.image) parts.push(h("section", { class: "card" }, h("div", { class: "bigrow" }, Array.from({ length: fc.image }, (_, n) => bigPicture(id, "image", n, it.name)))));
    for (const role of ["view", "before", "file"]) if (fc[role]) parts.push(h("section", { class: "card" }, h("h3", {}, ROLE_NAMES[role]),
      role === "file" ? h("p", {}, plural(fc[role], "file", "files")) : h("div", { class: "bigrow" }, Array.from({ length: fc[role] }, (_, n) => bigPicture(id, role, n, `${ROLE_NAMES[role]} ${n + 1}`)))));
  }

  const toTimeline = async () => {
    if (!state.timeline) state.timeline = (await api("timelines", { name: `Timeline for ${it.name}`.slice(0, 80), shape: "landscape", project: state.project })).id;
    await api(`timelines/${state.timeline}/add`, { item: id }); toast("Added to the timeline.", { action: { label: "Open the timeline", run: () => show("timeline") } });
  };
  if (it.kind === "result" && fc.video) {
    const motion = h("input", { class: "grow", "aria-label": "What happens next", placeholder: "What happens next, for example the kite lifts away" });
    parts.push(h("section", { class: "card", id: "video-change-card" }, h("h3", {}, "Carry on, smooth or use it"),
      h("div", { class: "row" }, motion, ...heavyButtons("Carry on", (ov) => act("carry_on", { motion: motion.value.trim(), overnight: ov }), true)),
      h("div", { class: "row" }, ...heavyButtons("Smooth it", (ov) => act("smooth", { overnight: ov })), h("button", { class: "btn", onclick: toTimeline }, "Add to the timeline"))));
  } else if (it.kind === "result" && fc.audio) {
    parts.push(h("section", { class: "card" }, h("div", { class: "row" }, h("button", { class: "btn", onclick: toTimeline }, "Add to the timeline"))));
  }
  if (it.kind === "result" && fc.image && !fc.video) {
    // main actions first; everything else (and every option) under More
    const openMore = () => { const d = $("more-ways"); if (d) { d.open = true; d.scrollIntoView({ behavior: "smooth", block: "start" }); } };
    const recipe = it.recipe || {};
    parts.splice(1, 0, h("section", { class: "card" },
      h("div", { class: "row mainacts" },
        h("button", { class: "btn primary", onclick: () => $("fix-spot")?.click() }, "Fix a spot"),
        h("button", { class: "btn", onclick: () => act("extend", { direction: "wider", amount: "0.5" }) }, "Extend"),
        h("button", { class: "btn", onclick: () => act("animate", { motion: "" }) }, "Animate"),
        h("button", { class: "btn", onclick: () => act("upscale") }, "Upscale"),
        h("button", { class: "btn", onclick: () => { state.reference = { id, name: it.name }; show("home"); toast("Your next picture is drawn in the style of this one."); } }, "Use as reference"),
        h("details", { class: "menu" }, h("summary", { class: "btn ghost" }, "More ▾"),
          h("div", { class: "menubody card" },
            h("button", { class: "btn ghost", onclick: openMore }, "Restyle"),
            h("button", { class: "btn ghost", onclick: openMore }, "Outfit swap"),
            h("button", { class: "btn ghost", onclick: () => act("cutout") }, "Remove background"),
            h("button", { class: "btn ghost", onclick: () => act("variations", { count: 3 }) }, "Variations"),
            h("button", { class: "btn ghost", onclick: toTimeline }, "Add to timeline"),
            h("button", { class: "btn ghost", onclick: () => act("export") }, "Export")))),
      recipe.model ? h("p", { class: "muted small" }, `Drawn by ${recipe.model}`, recipe.model_why ? ` — ${recipe.model_why}` : "") : null));
    const styleSel = h("select", { "aria-label": "Restyle as" }, STYLES.map((v) => h("option", { value: v }, cap(v))));
    const dirSel = h("select", { "aria-label": "Extend which way" }, [["wider", "Wider"], ["taller", "Taller"], ["left", "To the left"], ["right", "To the right"], ["top", "Upwards"], ["bottom", "Downwards"]].map(([v, l]) => h("option", { value: v }, l)));
    const outfit = h("input", { "aria-label": "New outfit", placeholder: "New outfit, for example a green raincoat" });
    parts.push(h("section", { class: "card", id: "change-card" }, h("h3", {}, "Change it"),
      h("div", { class: "row" }, h("button", { class: "btn", id: "fix-spot", onclick: () => markSpot(id, it.name, (box, change) => act("fix", { box, change })) }, "Fix a spot…"),
        h("span", { class: "muted small" }, "Mark an area and say what it should become; the rest stays as it is.")),
      h("div", { class: "row" }, dirSel, h("button", { class: "btn", onclick: () => act("extend", { direction: dirSel.value, amount: "0.5" }) }, "Extend the picture")),
      h("div", { class: "row" }, styleSel, h("button", { class: "btn", onclick: () => act("restyle", { style: styleSel.value }) }, "Restyle")),
      h("div", { class: "row" }, outfit, h("button", { class: "btn", onclick: () => outfit.value.trim() ? act("outfit", { outfit: outfit.value.trim() }) : outfit.focus() }, "Swap the outfit"))));
    const motion = h("input", { class: "grow", "aria-label": "How it moves", placeholder: "How it moves, for example the lanterns sway" });
    parts.push(h("section", { class: "card" }, h("h3", {}, "Animate"),
      h("div", { class: "row" }, motion, ...heavyButtons("Animate", (ov) => act("animate", { motion: motion.value.trim(), overnight: ov }))),
      h("div", { class: "row" }, h("button", { class: "btn ghost", onclick: toTimeline }, "Add to the timeline"))));
  }
  if (it.kind === "result" && it.recipe && it.recipe.asked) {
    parts.push(h("section", { class: "card" }, h("h3", {}, "More like this"),
      adv() ? h("p", { class: "muted small" }, [it.recipe.seed != null ? `Seed ${it.recipe.seed}` : "", it.recipe.workflow || "",
        it.recipe.width ? `${it.recipe.width}×${it.recipe.height}` : ""].filter(Boolean).join(" · ")) : null,
      h("div", { class: "row" }, h("button", { class: "btn", onclick: () => act("again") }, fc.video ? "Make it again" : "Draw it again"),
        fc.video ? null : h("button", { class: "btn", onclick: () => act("variations", { count: 3 }) }, "Make 3 variations"),
        fc.image && !fc.video && !it.tags.includes("review") ? h("button", { class: "btn ghost", title: "Not right after all: it waits on Home with the pictures to look at",
          onclick: async () => { await api(`library/${id}/reject`, {}); toast("It waits on Home with the pictures to look at."); itemPage(c, id); } }, "Not right after all") : null)));
  }
  if (it.kind === "result" && fc.image && !fc.video) {
    const detailed = parts.filter((x) => ["change-card"].includes(x.id) || ["Animate", "More like this"].includes(x.querySelector?.("h3")?.textContent));
    if (detailed.length) {
      const more = h("details", { class: "card moreways", id: "more-ways" }, h("summary", {}, h("strong", {}, "More ways to change it, animate it or make more like it")), ...detailed);
      const at = parts.indexOf(detailed[0]);
      for (const d of detailed) parts.splice(parts.indexOf(d), 1);
      parts.splice(at, 0, more);
    }
  }
  c.replaceChildren(...parts);
  if (state.editOpen) { state.editOpen = false; newName.focus(); }
  if (state.autoFix === id) { state.autoFix = null; $("fix-spot")?.click(); }
}

// draw a box on the picture (mouse, or the arrow keys), say what it should become
function markSpot(id, label, done) {
  const src = `/api/library/${id}/file/image/0`;
  let start = null, box = null;
  const img = h("img", { src, alt: label, draggable: "false" });
  const rect = h("div", { class: "spotbox hidden" });
  const stage = h("div", { class: "spotstage", tabindex: "0", "aria-label": "The picture: drag over it, or press the arrow keys to place a box (Shift with arrows changes its size)" }, img, rect);
  const change = h("input", { "aria-label": "What the marked area should become", placeholder: "What should the marked area become?", class: "wide" });
  let close;
  const go = h("button", { class: "btn primary", onclick: () => {
    if (!box) { toast("Mark the spot on the picture first."); stage.focus(); return; }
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
  stage.addEventListener("keydown", (e) => {
    const d = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key]; if (!d) return;
    e.preventDefault();
    if (!box) box = [0.35, 0.35, 0.65, 0.65];
    const step = 0.02;
    if (e.shiftKey) { box[2] = Math.min(1, Math.max(box[0] + 0.03, box[2] + d[0] * step)); box[3] = Math.min(1, Math.max(box[1] + 0.03, box[3] + d[1] * step)); }
    else { const w = box[2] - box[0], hgt = box[3] - box[1]; const x = Math.min(1 - w, Math.max(0, box[0] + d[0] * step)), y = Math.min(1 - hgt, Math.max(0, box[1] + d[1] * step)); box = [x, y, x + w, y + hgt]; }
    paint();
  });
  const wrap = h("div", { class: "viewer", "aria-label": "Mark the spot to fix" }, stage,
    h("div", { class: "row" }, change, go, h("button", { class: "btn", onclick: () => close() }, "Cancel")),
    h("p", { class: "muted small" }, "Drag over the picture, or use the arrow keys, to mark the area. Only that area is redrawn; the rest stays exactly as it is."));
  close = dialog(wrap, stage);
}

function tryAgainForm(act) {
  const box = h("details", { class: "grow" }, h("summary", {}, "The test grid isn't right: try again"));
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

// a small picture that opens full size on click (Esc or a click closes it)
function thumb(id, label) {
  const src = `/api/library/${id}/image`;
  return h("button", { class: "thumbbtn", title: "See it full size", "aria-label": `See full size: ${label}`, onclick: () => viewer(src, label) },
    h("img", { class: "thumb", src, alt: "", loading: "lazy" }));
}

function viewer(src, label) {
  let close;
  const box = h("div", { class: "viewer", "aria-label": label, onclick: (e) => { if (e.target === box) close(); } },
    h("img", { src, alt: label }),
    h("div", { class: "row" }, h("span", { class: "muted small grow" }, label),
      h("a", { class: "btn ghost", href: src, target: "_blank", rel: "noopener" }, "Open in a new tab"),
      h("button", { class: "btn", onclick: () => close() }, "Close")));
  close = dialog(box, null);
  box.querySelectorAll("button")[0]?.focus();
}

// ------------------------------------------------------------------ Help
const HELP_STARTERS = ["How do I make a character?", "What does Tonight do?", "Why did Vyru pause?", "How do I fix part of a picture?",
  "How do I make a video?", "Where are my files?"];

function helpScreen(c) {
  const q = h("input", { "aria-label": "Ask about Vyru", placeholder: "Ask about any screen, template or setting" });
  const out = h("div", { class: "screen" });
  const ask = async (text) => {
    if (!text.trim()) return q.focus();
    q.value = text;
    const res = await api("help?q=" + encodeURIComponent(text));
    out.replaceChildren(...(res.sections.length ? res.sections.map((s) => helpText(s)) : [h("section", { class: "card" }, h("p", { class: "muted" }, "Nothing found. Try other words, or ask Gemma on Home."))]));
  };
  q.addEventListener("keydown", (e) => { if (e.key === "Enter") ask(q.value); });
  c.append(h("section", { class: "card" }, h("div", { class: "row between" }, h("h3", {}, "Help"),
      h("button", { class: "btn", onclick: () => tour(0) }, "Show me around")),
    h("label", { class: "cmdbox" }, q, h("button", { class: "btn primary", onclick: () => ask(q.value) }, "Ask")),
    h("div", { class: "row" }, HELP_STARTERS.map((s) => h("button", { class: "chip", onclick: () => ask(s) }, s)))), out);
}

function helpText(s) {
  const out = [];
  let table = null;
  for (const raw of String(s).split("\n")) {
    const l = raw.trim();
    if (l.startsWith("|")) {
      if (/^\|[\s:|-]+\|$/.test(l)) continue;   // the line under a table's heading
      const cells = l.replace(/^\||\|$/g, "").split("|").map((x) => x.trim());
      if (!table) { table = h("table", { class: "help" }); out.push(table); }
      table.append(h("tr", {}, cells.map((x) => h("td", {}, x.replace(/`/g, "")))));
      continue;
    }
    table = null;
    if (!l) continue;
    out.push(/^#+\s/.test(l) ? h("h4", {}, l.replace(/^#+\s*/, "")) : h("p", {}, l.replace(/\*\*/g, "").replace(/`/g, "")));
  }
  return h("section", { class: "card" }, out);
}

// ------------------------------------------------------------------ System: what needs you first, your settings, then the machinery
const MY_SETTINGS = ["overnight_start", "overnight_end", "question_level", "max_redraws", "internet_allowed", "low_space_gb"];
const TECH_SETTINGS = ["temp_pause_c", "temp_resume_c", "temp_sustain_s", "check_device", "update_check", "guide_model", "comfy_output_dir", "blender_exe"];
const SERVICE_NAMES = { comfyui: "Pictures and video (Comfy Desktop)", ollama: "Guide (Gemma, through Ollama)" };

function settingsForm(meta, values, keys) {
  const form = h("div", { class: "fields" });
  meta.filter((m) => keys.includes(m.key)).sort((a, b) => keys.indexOf(a.key) - keys.indexOf(b.key)).forEach((m) => {
    const v = values[m.key];
    let input;
    if (m.choices.length) input = h("select", { name: m.key }, m.choices.map((ch) => h("option", { value: ch, selected: ch === v }, cap(ch))));
    else if (typeof v === "boolean") input = h("select", { name: m.key }, h("option", { value: "true", selected: v }, "On"), h("option", { value: "false", selected: !v }, "Off"));
    else if (/^\d\d:\d\d$/.test(String(v))) input = h("input", { name: m.key, value: v, inputmode: "numeric", pattern: "[0-2][0-9]:[0-5][0-9]", placeholder: "01:00", class: "num", "aria-label": `${m.label} (24-hour time, for example 01:00)` });
    else input = h("input", { name: m.key, value: v, type: typeof v === "number" ? "number" : "text" });
    form.append(h("label", { class: "field" }, h("strong", {}, m.label), input, h("span", { class: "muted small" }, m.help)));
  });
  const save = async () => {
    const changes = {};
    form.querySelectorAll("[name]").forEach((el) => { const v = values[el.name];
      changes[el.name] = typeof v === "number" ? Number(el.value) : typeof v === "boolean" ? el.value === "true" : el.value; });
    await api("settings", { changes }); toast("Settings saved."); refreshStatus();
  };
  return [form, h("div", { class: "row" }, h("button", { class: "btn primary", onclick: save }, "Save settings"))];
}

async function systemScreen(c) {
  const summary = h("section", { class: "card", id: "sys-summary" }, h("p", { class: "muted" }, "Checking…"));
  const mine = h("section", { class: "card" }, h("h3", {}, "Your settings"));
  const games = h("section", { class: "card", id: "games-card" }, h("h3", {}, "Games"), h("p", { class: "muted small" }, "Loading…"));
  const services = h("section", { class: "card" }, h("h3", {}, "Connections"), h("p", { class: "muted" }, "Checking…"));
  const cleanup = h("section", { class: "card", id: "cleanup-card" }, h("h3", {}, "Storage"), h("p", { class: "muted small" }, "Loading…"));
  const models = h("section", { class: "card", id: "models-card" }, h("h3", {}, "Models and updates"), h("p", { class: "muted small" }, "Loading…"));
  const sketch = h("section", { class: "card" }, h("h3", {}, "SketchUp add-on"), h("p", { class: "muted small" }, "Looking for SketchUp…"));
  c.append(summary, mine, games, services, cleanup, models, sketch);
  const problems = [];
  const done = [];
  const report = () => { if (done.length < 3) return;
    summary.replaceChildren(problems.length ? h("h3", {}, plural(problems.length, "thing needs you", "things need you")) : h("h3", { class: "ok" }, "Everything is OK"),
      problems.length ? h("ul", { class: "plainlist" }, problems.map((p) => h("li", {}, p))) : h("p", { class: "muted small" }, "Both helpers answer, the models are in place and there is room on the drive.")); };
  gamesCard(games);
  api("services").then((s) => {
    Object.entries(s).forEach(([k, up]) => { if (!up) problems.push(`${SERVICE_NAMES[k] || k} isn't answering. ${k === "comfyui" ? "Open Comfy Desktop." : "Start Ollama."}`); });
    services.replaceChildren(h("h3", {}, "Connections"), h("ul", { class: "list" },
      Object.entries(s).map(([k, up]) => h("li", {}, h("span", { class: "status " + (up ? "good" : "bad") }, up ? "Answering" : "Not answering"), h("span", { class: "grow" }, SERVICE_NAMES[k] || k)))));
    done.push(1); report();
  }).catch(() => { done.push(1); report(); });
  api("comfy/update").then((u) => { const r = u.report;
    if (r && Date.now() / 1000 - r.made < 7 * 86400) problems.push(r.ok ? `ComfyUI was updated (${r.summary}); Vyru's check passed. Report: ${r.file}` : `ComfyUI was updated and something Vyru needs changed. Give this report to Claude: ${r.file}`); }).catch(() => {});
  modelsCard(models).then((m) => { const miss = m.installed.filter((x) => x.missing.length);
    if (miss.length) problems.push(`${plural(miss.length, "set of models is", "sets of models are")} missing files (see Models and updates).`); done.push(1); report(); }).catch(() => { done.push(1); report(); });
  cleanupCard(cleanup).then((cl) => { if (cl.advisor.low_space) problems.push(`Space is running low: ${cl.advisor.disk_free_gb} GB free.`); done.push(1); report(); }).catch(() => { done.push(1); report(); });
  api("sketchup").then((su) => {
    const row = (v) => h("li", {}, h("span", { class: "status " + (v.installed ? (v.update ? "warn" : "good") : "") }, v.installed ? (v.update ? "Update ready" : "Installed") : "Not installed"), h("div", { class: "grow" }, `SketchUp ${v.year}`),
      v.update ? h("button", { class: "btn", onclick: async () => { const r = await api("sketchup/install", { year: v.year });
        toast(r.note || "Updated: restart SketchUp to use curved parts."); show("system"); } }, "Update the add-on") : null,
      h("button", { class: "btn" + (v.installed ? " ghost" : ""), onclick: async () => { const r = await api(`sketchup/${v.installed ? "remove" : "install"}`, { year: v.year });
        toast(r.note || "Done."); show("system"); } }, v.installed ? "Remove the add-on" : "Install the add-on"));
    sketch.replaceChildren(h("h3", {}, "SketchUp add-on"),
      h("p", { class: "muted small" }, "Lets Vyru build and edit designs in SketchUp too. It only listens on this PC. Installing copies two files into SketchUp's Plugins folder; restart SketchUp afterwards."),
      su.connected ? h("p", { class: "ok small" }, `Connected to SketchUp ${su.hello.sketchup}.`) : null,
      su.versions.length ? h("ul", { class: "list" }, su.versions.map(row)) : h("p", { class: "muted" }, "No SketchUp found on this PC. Designs are built in Blender."));
  }).catch(() => sketch.replaceChildren(h("h3", {}, "SketchUp add-on"), h("p", { class: "muted" }, "Couldn't look for SketchUp.")));
  const { values, meta } = await api("settings");
  mine.append(...settingsForm(meta, values, MY_SETTINGS));
  if (adv()) {
    const tech = h("section", { class: "card" }, h("h3", {}, "Technical settings"), ...settingsForm(meta, values, TECH_SETTINGS));
    const check = h("section", { class: "card" }, h("div", { class: "row between" }, h("h3", {}, "Self-check"),
      h("button", { class: "btn", onclick: async () => { await api("selfcheck", {}); toast("Self-check started — the log appears here when it's done."); setTimeout(loadLog, 4000); } }, "Run the self-check")),
      h("p", { class: "muted small" }, "Vyru's own tests, with stand-ins instead of the real programs (a few minutes)."),
      h("pre", { class: "log", id: "selfcheck-log" }, "No self-check yet."));
    const installed = h("section", { class: "card" }, h("div", { class: "row between" }, h("h3", {}, "What's already installed"),
      h("button", { class: "btn", onclick: async (e) => { e.target.disabled = true; const r = await api("inventory").finally(() => (e.target.disabled = false));
        installed.querySelector("pre").textContent = r.text; } }, "Look")),
      h("p", { class: "muted small" }, "Looks at the Pythons, packages, ffmpeg and driver on this PC. It only reads; nothing is installed or changed."),
      h("pre", { class: "log" }, "Not looked yet."));
    c.append(tech, installed, check);
    const loadLog = async () => { const r = await api("selfcheck/latest"); if (r.log && $("selfcheck-log")) $("selfcheck-log").textContent = r.log; };
    loadLog();
  } else {
    c.append(h("p", { class: "muted small" }, "Temperatures, folders, the self-check and other technical things are under Advanced (top bar)."));
  }
}

async function gamesCard(box) {
  const g = await api("games");
  const set = async (body) => { await api("games", body); toast("Saved."); gamesCard(box); refreshStatus(); };
  const pause = h("select", { "aria-label": "Pause for games" }, [["auto", "Automatic (recommended)"], ["off", "Off: only Pause everything"]].map(([v, l]) => h("option", { value: v, selected: v === g.pause }, l)));
  pause.addEventListener("change", () => set({ pause: pause.value }));
  const resume = h("select", { "aria-label": "After a game closes" }, [["auto", "Carry on by itself"], ["ask", "Ask me first"]].map(([v, l]) => h("option", { value: v, selected: v === g.resume }, l)));
  resume.addEventListener("change", () => set({ resume: resume.value }));
  const add = h("input", { "aria-label": "Program name", placeholder: "Program name, for example mygame.exe" });
  const mark = (name, counts) => h("button", { class: "btn ghost", onclick: () => set({ name, counts }) }, counts === true ? "Mark as a game" : counts === false ? "Mark as not a game" : "Use Vyru's own rules");
  const choices = [...g.my_games.map((n) => [n, true]), ...g.not_games.map((n) => [n, false])];
  box.replaceChildren(h("h3", {}, "Games"),
    h("p", { class: "muted small" }, "When a game starts, Vyru stops at the next safe point and frees the graphics card, so the game runs smoothly. Mark a program here if Vyru gets it wrong."),
    h("div", { class: "fields" }, h("label", { class: "field" }, h("strong", {}, "Pause for games"), pause,
      g.pause === "off" ? h("span", { class: "warn small" }, "Off: a game and a big job may fight over the card's memory and stutter.") : null),
      h("label", { class: "field" }, h("strong", {}, "After a game closes"), resume)),
    g.paused_for_game ? h("p", { class: "warn" }, "Paused now: a game is running.") : null,
    h("h4", {}, "On the graphics card now"),
    g.programs.length ? h("ul", { class: "list" }, g.programs.map((p) => h("li", {}, h("span", { class: "status " + (p.counts ? "warn" : "") }, p.counts ? "Counts as a game" : "Doesn't count"),
      h("div", { class: "grow" }, h("div", {}, p.name), h("div", { class: "muted small" }, p.why + (p.memory_mb ? ` · ${gb(p.memory_mb * 1e6)}` : ""))),
      mark(p.name, !p.counts)))) : h("p", { class: "muted small" }, "Nothing else is using the graphics card."),
    choices.length ? [h("h4", {}, "Your choices"), h("ul", { class: "list" }, choices.map(([n, counts]) => h("li", {}, h("span", { class: "status " + (counts ? "warn" : "") }, counts ? "Counts as a game" : "Doesn't count"),
      h("div", { class: "grow" }, n), mark(n, null))))] : null,
    h("div", { class: "row" }, add, h("button", { class: "btn", onclick: () => add.value.trim() ? set({ name: add.value.trim(), counts: true }) : add.focus() }, "Mark as a game"),
      h("button", { class: "btn ghost", onclick: () => add.value.trim() ? set({ name: add.value.trim(), counts: false }) : add.focus() }, "Mark as not a game")));
}

async function modelsCard(box) {
  const m = await api("models");
  const approve = async (s) => {
    const res = await api("models/download", { id: s.id, approved: true });
    toast(`Downloading ${s.name}.`, { action: { label: "Open the Queue", run: () => show("queue") } }); watchJob(res.job, () => show("system"));
  };
  const ready = m.installed.filter((x) => !x.missing.length).length;
  box.replaceChildren(h("h3", {}, "Models and updates"),
    h("p", { class: "muted small" }, `${ready} of ${m.installed.length} sets of models are complete. Vyru checks each job's models before it starts. Nothing is downloaded without your approval; ` +
      (m.internet_allowed ? "approved downloads may use the internet." : "internet use is off in Your settings, so nothing can be downloaded.")),
    h("ul", { class: "list" }, m.installed.map((x) => h("li", {}, h("span", { class: "status " + (x.missing.length ? "warn" : "good") }, x.missing.length ? "Missing files" : "Ready"),
      h("div", { class: "grow" }, x.name, h("div", { class: "muted small" }, x.used_by),
        x.missing.length ? h("div", { class: "warn small" }, adv() ? `Missing: ${x.missing.join(", ")}` : `${plural(x.missing.length, "file is", "files are")} missing — run Setup.bat again, or switch to Advanced to see which.`) : null)))),
    m.suggested.length ? [h("h4", {}, "Suggested, waiting for your approval"),
      h("ul", { class: "list" }, m.suggested.map((s) => h("li", {}, h("span", { class: "status " + (s.installed ? "good" : "") }, s.installed ? "Installed" : "Not installed"),
        h("div", { class: "grow" }, s.name, h("div", { class: "muted small" }, `${s.purpose} ${s.size}` + (adv() ? ` · ${s.files.join(", ")} · ${s.source} · ${s.licence}` : "") + (s.fits_12gb ? "" : " · too big for this card"))),
        s.installed ? null : h("button", { class: "btn", disabled: !m.internet_allowed, onclick: () => approve(s) }, `Approve and download (${s.size})`))))] : null);
  return m;
}

async function cleanupCard(box) {
  const c = await api("cleanup");
  const run = async (dry) => { const r = await api("cleanup/working", { dry_run: dry });
    toast(dry ? `It would remove ${plural(r.files, "file", "files")} (${gb(r.bytes)}).` : `Removed ${plural(r.files, "file", "files")} (${gb(r.bytes)}).`); if (!dry) show("system"); };
  box.replaceChildren(h("h3", {}, "Storage"),
    h("p", { class: c.advisor.low_space ? "warn" : "" }, `${c.advisor.disk_free_gb} GB free on this drive · Vyru's own files: ${c.advisor.vyru_gb} GB` + (c.advisor.low_space ? " — space is running low." : "")),
    h("div", { class: "row" }, h("span", { class: "grow small" }, `Temporary working files older than a week: ${c.working.files} (${gb(c.working.bytes)})`),
      h("button", { class: "btn ghost", onclick: () => run(true) }, "Show what would go"), h("button", { class: "btn", disabled: !c.working.files, onclick: () => run(false) }, "Remove them")),
    backupRow(c.backups),
    c.advisor.tips.length ? h("div", {}, h("h4", {}, "Suggestions (Vyru never deletes these itself)"),
      h("ul", { class: "list" }, c.advisor.tips.map((t) => h("li", {}, h("div", { class: "grow" }, `${t.what} · ${gb(t.bytes)}`, h("div", { class: "muted small" }, t.why)))))) : null);
  return c;
}

function backupRow(b) {
  if (!b) return null;
  const when = b.last && b.last.ok ? `last ${b.last.id.slice(6, 8)}/${b.last.id.slice(4, 6)} at ${b.last.id.slice(9, 11)}:${b.last.id.slice(11, 13)}` : "none yet";
  const pick = h("select", { "aria-label": "Backup to restore" }, b.list.map((x) => h("option", { value: x.id }, x.when.replace("T", " "))));
  return h("div", {}, h("h4", {}, "Backups"),
    h("div", { class: "row" }, h("span", { class: "grow small" }, `${b.setting === "off" ? "Off" : "Daily"} · ${when} · ${plural(b.list.length, "backup", "backups")} using ${gb(b.bytes)} of ${b.limit_gb} GB · ${b.folder}`),
      h("button", { class: "btn ghost", onclick: async () => { await api("backups/run", {}); toast("Backing up (it shows in the queue)."); } }, "Back up now")),
    b.list.length ? h("div", { class: "row" }, h("span", { class: "grow small muted" }, "Bring a backup back into a new folder (nothing is overwritten):"), pick,
      h("button", { class: "btn ghost", onclick: async () => { const r = await api("backups/restore", { id: pick.value }); toast(r.note); } }, "Restore")) : null);
}

function laterScreen(c) {
  c.append(h("section", { class: "card" }, h("h3", {}, TITLES[state.screen]), h("p", { class: "muted" }, "This screen isn't ready yet.")));
}

// ------------------------------------------------------------------ Timeline
const TRACK_NAMES = { video: "Video and pictures", voice: "Voices", music: "Music", effects: "Sound effects", subtitles: "Subtitles", titles: "Titles" };
const LABEL_W = 120;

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
  const box = h("div", { class: "screen" });
  c.append(box);
  renderTimeline(box, await api(`timelines/${state.timeline}`));
}

function renderTimeline(box, t) {
  const pps = state.pps || Math.max(20, Math.min(120, 1000 / Math.max(t.duration, 5)));   // pixels per second
  const sel = state.clip;
  const op = async (verb, body = {}) => {
    try { const res = await api(`timelines/${t.id}/${verb}`, body);
      if (res.job) { if (verb === "preview") toast("Making the preview — it plays here when ready."); else started(res, verb === "render" ? "Making the final video" : "Started");
        watchJob(res.job, () => { if (state.screen === "timeline") show("timeline"); }); return; }
      renderTimeline(box, res);
    } catch (e) { /* the message is already shown */ }
  };
  const width = Math.max(600, (t.duration + 10) * pps);
  const playhead = h("input", { type: "range", min: 0, max: Math.max(1, t.duration + 10), step: 0.1, value: state.playhead || 0, "aria-label": "Playhead (seconds)", class: "playrange" });
  playhead.style.width = width + "px";
  const at = h("span", { class: "muted small" });
  const ruler = h("div", { class: "ruler", "aria-hidden": "true" });
  ruler.style.width = width + "px";
  const every = pps >= 60 ? 1 : pps >= 25 ? 2 : pps >= 12 ? 5 : 10;
  for (let s = 0; s <= t.duration + 10; s += every) { const tick = h("span", { class: "tick" }, `${s}s`); tick.style.left = (s * pps) + "px"; ruler.append(tick); }
  const tracks = h("div", { class: "tracks" });
  const line = h("div", { class: "playline" });
  const moveLine = () => { line.style.left = (LABEL_W + +playhead.value * pps) + "px"; at.textContent = `Playhead at ${(+playhead.value).toFixed(1)} s`; state.playhead = +playhead.value; };
  const seek = (e, lane) => { const r = lane.getBoundingClientRect(); playhead.value = Math.max(0, (e.clientX - r.left) / pps).toFixed(1); moveLine(); };
  ruler.addEventListener("click", (e) => seek(e, ruler));
  tracks.append(h("div", { class: "trackrow rulerrow" }, h("div", { class: "tlabel small" }, "Seconds"), h("div", { class: "lanewrap" }, ruler)));
  for (const tr of t.tracks) {
    const lane = h("div", { class: "lane", "data-track": tr.id });
    lane.style.width = width + "px";
    lane.addEventListener("click", (e) => { if (e.target === lane) seek(e, lane); });
    for (const cl of tr.clips) {
      const el = h("div", { class: "clip " + tr.kind + (sel === cl.id ? " on" : ""), "data-id": cl.id, title: cl.name, tabindex: 0, role: "button",
        "aria-label": `${cl.name}, ${TRACK_NAMES[tr.kind]}, from ${cl.start.toFixed(1)} s. Arrow keys move it, Delete removes it.` },
        h("span", { class: "grip l" }), h("span", { class: "cname" }, cl.name), h("span", { class: "grip r" }));
      el.style.left = (cl.start * pps) + "px"; el.style.width = Math.max(14, (cl.out - cl.in) * pps) + "px";
      let drag = null;
      el.addEventListener("pointerdown", (e) => { drag = { x: e.clientX, mode: e.target.classList.contains("l") ? "l" : e.target.classList.contains("r") ? "r" : "m", left: cl.start * pps, w: (cl.out - cl.in) * pps };
        el.setPointerCapture(e.pointerId); state.clip = cl.id; });
      el.addEventListener("pointermove", (e) => { if (!drag) return; const dx = e.clientX - drag.x;
        if (drag.mode === "m") el.style.left = Math.max(0, drag.left + dx) + "px";
        else if (drag.mode === "r") el.style.width = Math.max(14, drag.w + dx) + "px";
        else { el.style.left = Math.max(0, drag.left + dx) + "px"; el.style.width = Math.max(14, drag.w - dx) + "px"; } });
      el.addEventListener("pointerup", (e) => { if (!drag) return; const dx = (e.clientX - drag.x) / pps; const mode = drag.mode; drag = null;
        if (Math.abs(dx) < 0.05) { renderTimeline(box, t); return; }
        if (mode === "m") op("move", { clip: cl.id, start: Math.max(0, cl.start + dx).toFixed(2) });
        else if (mode === "r") op("trim", { clip: cl.id, out: (cl.out + dx).toFixed(2) });
        else op("trim", { clip: cl.id, in: Math.max(0, cl.in + dx).toFixed(2) }); });
      el.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") { e.preventDefault(); state.clip = cl.id; renderTimeline(box, t); setTimeout(() => box.querySelector(".clip.on")?.focus(), 0); }
        else if (e.key === "ArrowLeft" || e.key === "ArrowRight") { e.preventDefault(); state.clip = cl.id; state.focusClip = cl.id;
          const d = (e.key === "ArrowLeft" ? -1 : 1) * (e.shiftKey ? 1 : 0.1); op("move", { clip: cl.id, start: Math.max(0, cl.start + d).toFixed(2) }); }
        else if (e.key === "Delete" || e.key === "Backspace") { e.preventDefault(); state.clip = null;
          const next = tr.clips[tr.clips.indexOf(cl) + 1] || tr.clips[tr.clips.indexOf(cl) - 1]; state.focusClip = next ? next.id : null; op("remove", { clip: cl.id }); }
      });
      lane.append(el);
    }
    tracks.append(h("div", { class: "trackrow" }, h("div", { class: "tlabel small" }, TRACK_NAMES[tr.kind] || tr.kind), h("div", { class: "lanewrap" }, lane)));
  }
  playhead.addEventListener("input", moveLine);
  tracks.append(line);
  moveLine();
  // the selected clip
  let inspector = h("p", { class: "muted small" }, "Click a clip to change it. Drag a clip to move it and its edges to trim; with the keyboard, Tab to a clip, then the arrow keys move it and Delete removes it.");
  const found = t.tracks.flatMap((tr) => tr.clips.map((cl) => ({ tr, cl }))).find((x) => x.cl.id === sel);
  if (found) {
    const { tr, cl } = found;
    const num = (label, key, v, step = 0.1) => { const i = h("input", { type: "number", step, min: 0, value: v, class: "num", "aria-label": label });
      i.addEventListener("change", () => op("set", { clip: cl.id, fields: { [key]: i.value } })); return h("label", { class: "row small" }, label, i); };
    let volume = null;
    if (cl.kind === "audio" || cl.kind === "video") {
      const pct = Math.round(100 * Math.pow(10, (cl.volume_db || 0) / 20));
      const v = h("input", { type: "range", min: 0, max: 200, step: 5, value: pct, "aria-label": "Volume (%)", class: "vol" });
      const out = h("span", { class: "small" }, `${pct}%`);
      v.addEventListener("input", () => (out.textContent = `${v.value}%`));
      v.addEventListener("change", () => op("set", { clip: cl.id, fields: { volume_db: (20 * Math.log10(Math.max(1, +v.value) / 100)).toFixed(1) } }));
      volume = h("label", { class: "row small" }, "Volume", v, out);
    }
    inspector = h("div", { class: "row inspector" }, h("strong", {}, cl.name),
      cl.kind === "text" ? (() => { const tx = h("input", { value: cl.text, "aria-label": "Text", class: "wide" });
        tx.addEventListener("change", () => op("set", { clip: cl.id, fields: { text: tx.value } })); return tx; })() : null,
      cl.kind !== "text" ? num("Fade in (s)", "fade_in", cl.fade_in || 0) : null, cl.kind !== "text" ? num("Fade out (s)", "fade_out", cl.fade_out || 0) : null,
      volume,
      h("button", { class: "btn", onclick: () => op("split", { clip: cl.id, at: playhead.value }) }, "Split at the playhead"),
      tr.kind === "voice" ? h("button", { class: "btn", onclick: () => op("transcribe", { clip: cl.id }) }, "Subtitles from this voice") : null,
      tr.kind === "video" && cl.kind !== "text" ? h("button", { class: "btn", title: "Uses the voice that plays under this clip; the talking clip takes its place",
        onclick: () => op("lipsync", { clip: cl.id }) }, "Make the mouth follow the voice") : null,
      h("button", { class: "btn ghost", onclick: () => { state.clip = null; op("remove", { clip: cl.id }); } }, "Remove"));
  }
  // adding
  const libPick = h("select", { "aria-label": "Add from the library" }, h("option", { value: "" }, "Add from the library…"));
  api("library?kind=result").then((items) => items.filter((i) => i.files.video || i.files.image || i.files.audio).slice(0, 60)
    .forEach((i) => libPick.append(h("option", { value: i.id }, `${typeName(i)}: ${i.name}`))));
  libPick.addEventListener("change", () => libPick.value && op("add", { item: libPick.value, start: null }));
  const own = filePicker("Add your own music or clip…", "audio/*,video/*,image/*", async (files) => { const up = await upload(files[0]);
    op("add", { path: up.path, track: files[0].type.startsWith("audio") ? "music" : "video" }); });
  const title = h("input", { "aria-label": "Title text", placeholder: "Title text" });
  const script = h("textarea", { "aria-label": "Script for subtitles", placeholder: "Paste the script to make subtitles from it", rows: 2, class: "wide" });
  const preset = h("select", { "aria-label": "Size of the final video" }, [["landscape", "Landscape 1920×1080"], ["vertical", "Vertical 1080×1920"], ["square", "Square 1080×1080"]].map(([v, l]) => h("option", { value: v, selected: v === t.shape }, l)));
  const fit = h("select", { "aria-label": "Clips of another shape" }, [["bars", "Whole picture, black bars"], ["fill", "Fill the frame (crop the edges)"]].map(([v, l]) => h("option", { value: v, selected: v === (t.fit || "bars") }, l)));
  fit.addEventListener("change", () => op("fit", { fit: fit.value }));
  const preview = t.preview_at ? h("video", { controls: true, class: "tlpreview", src: `/api/timelines/${t.id}/preview?v=${t.preview_at}`, preload: "metadata" }) : null;
  box.replaceChildren(
    h("section", { class: "card" }, h("div", { class: "row between" }, h("h3", {}, t.name), h("span", { class: "muted small" }, `${t.duration.toFixed(1)} s · ${cap(t.shape)}`)),
      h("div", { class: "row" },
        h("button", { class: "btn", disabled: !t.can_undo, onclick: () => op("undo") }, "Undo"),
        h("button", { class: "btn ghost", onclick: () => { state.pps = Math.min(200, pps * 1.5); renderTimeline(box, t); } }, "Zoom in"),
        h("button", { class: "btn ghost", onclick: () => { state.pps = Math.max(8, pps / 1.5); renderTimeline(box, t); } }, "Zoom out"),
        at),
      h("div", { class: "tlscroll" }, tracks, h("div", { class: "playrow" }, playhead)), inspector),
    h("section", { class: "card" }, h("div", { class: "row between" }, h("h3", {}, "Preview"),
        h("div", { class: "row" }, preview ? h("button", { class: "btn", onclick: () => { preview.currentTime = +playhead.value || 0; preview.play(); } }, "Play from the playhead") : null,
          h("button", { class: "btn", onclick: () => op("preview") }, preview ? "Make a new preview" : "Make a preview"))),
      preview || h("p", { class: "muted small" }, "A quick small version to watch before the final video (takes a few seconds).")),
    h("section", { class: "card" }, h("h3", {}, "Make the final video"),
      h("div", { class: "row" }, preset, fit, ...heavyButtons("Make it", (ov) => op("render", { preset: preset.value, overnight: ov }), true))),
    h("section", { class: "card" }, h("h3", {}, "Add"),
      h("div", { class: "row" }, libPick, own),
      h("div", { class: "row" }, title, h("button", { class: "btn", onclick: () => title.value.trim() && op("text", { track: "titles", text: title.value.trim(), start: playhead.value, end: (+playhead.value + 3).toFixed(1), position: "middle" }) }, "Add a title at the playhead")),
      h("div", { class: "row" }, script, h("button", { class: "btn", onclick: () => script.value.trim() && op("subtitles", { text: script.value, start: playhead.value }) }, "Subtitles from the script"))));
  if (state.focusClip) { box.querySelector(`.clip[data-id="${state.focusClip}"]`)?.focus(); state.focusClip = null; }
}

function watchJob(jid, done) {
  const tick = async () => { const j = await api(`jobs/${jid}`).catch(() => null); if (!j) return;
    if (["done", "failed", "stopped", "dismissed"].includes(j.state)) { if (j.state === "failed") toast(j.error_plain || "It stopped.", { error: true }); done(j); return; }
    setTimeout(tick, 1500); };
  setTimeout(tick, 1200);
}

// ------------------------------------------------------------------ the tour: three steps on Home
const TOUR = [
  ["cmdbox-home", "Say what you want", "Type it in your own words and press Plan it — or pick one of the suggestions under the box."],
  ["chips", "Answer what Gemma asks", "Gemma fills in what you said and asks about the rest. Then press Start; long jobs can also wait for tonight."],
  ["home-lists", "Find it again", "What is working, what waits for you and what was just made show here. Everything you make is also in the Library."],
];

function tour(step = 0) {
  $("tourbox")?.remove();
  document.querySelectorAll(".tourspot").forEach((b) => b.classList.remove("tourspot"));
  if (step >= TOUR.length) { try { localStorage.setItem("vyru.tour", "seen"); } catch (e) { /* private mode */ } $("cmd")?.focus(); return; }
  if (state.screen !== "home") show("home");
  const [target, title, text] = TOUR[step];
  $(target)?.classList.add("tourspot");
  $(target)?.scrollIntoView({ block: "center" });
  const next = h("button", { class: "btn primary", onclick: () => tour(step + 1) }, step === TOUR.length - 1 ? "Done" : "Next");
  const box = h("div", { id: "tourbox", class: "tourbox", role: "dialog", "aria-label": "Tour" },
    h("div", { class: "tag" }, `Tour ${step + 1} of ${TOUR.length}`), h("h3", {}, title), h("p", {}, text),
    h("div", { class: "row" }, step ? h("button", { class: "btn ghost", onclick: () => tour(step - 1) }, "Back") : null, next,
      h("button", { class: "btn ghost", onclick: () => tour(TOUR.length) }, "Skip the tour")));
  box.addEventListener("keydown", (e) => { if (e.key === "Escape") { e.preventDefault(); tour(TOUR.length); } });
  document.body.append(box);
  next.focus();
}

// ------------------------------------------------------------------ 3D design and the material maker
async function design3dScreen(c) {
  c.append(commandCard("design3d", "New design", "What do you want to design? Any object: a side table, a cup, a sign, a room…",
    "Gemma asks about anything unclear — real sizes first, since a wrong size is costly — and nothing is built until you press Start. A sketch, photo or floor plan can be the start."));
  const [designs, su] = await Promise.all([api("designs"), api("sketchup").catch(() => ({}))]);
  if (state.plans.design3d) renderPlan("design3d");
  const pickDesign = (id) => { state.design = id; show("design3d"); };
  c.append(h("section", { class: "card" }, h("div", { class: "row between" }, h("h3", {}, `Designs (${designs.length})`),
      h("span", { class: "muted small" }, su.connected ? `SketchUp ${su.hello.sketchup} is connected` : "Built in Blender")),
    designs.length ? h("div", { class: "row" }, designs.map((d) => h("button", { class: "dcard" + (d.id === state.design ? " on" : ""), "aria-pressed": d.id === state.design ? "true" : "false", onclick: () => pickDesign(d.id) },
      (d.files.image || []).length ? h("img", { src: `/api/library/${d.id}/image`, alt: "" }) : null, h("span", {}, d.name)))) : h("p", { class: "muted" }, "No designs yet.")));
  const d = designs.find((x) => x.id === state.design) || null;
  if (d) {
    const act = async (verb, body = {}) => { const res = await api(`designs/${d.id}/${verb}`, { ...body, project: state.project });
      started(res); watchJob(res.job, () => { if (state.screen === "design3d") show("design3d"); }); };
    const change = h("input", { "aria-label": "Change a part", placeholder: "Change one part, for example make the handle 5 mm thicker", class: "wide" });
    change.addEventListener("keydown", (e) => { if (e.key === "Enter" && change.value.trim()) act("edit", { change: change.value.trim() }); });
    const style = h("select", { "aria-label": "Draw it as" }, ["painted", "manhwa", "anime", "cartoon", "realistic"].map((v) => h("option", { value: v }, cap(v))));
    const spec = d.data.spec || { parts: [] };
    const views = d.files.view || [], before = d.files.before || [];
    c.append(h("section", { class: "card" }, h("div", { class: "row between" }, h("h3", {}, d.name), h("button", { class: "btn ghost", onclick: () => openItem(d.id) }, "Open in the Library")),
      h("div", { class: "bigrow" }, views.map((_, n) => bigPicture(d.id, "view", n, `${d.name}, view ${n + 1}`)),
        before.length ? h("div", { class: "pick" }, bigPicture(d.id, "before", 0, "Before the last change"), h("span", { class: "muted small" }, "Before the last change")) : null),
      d.data.last_change ? h("p", { class: "small" }, "Last change: " + d.data.last_change) : null,
      h("div", { class: "row" }, change, h("button", { class: "btn primary", onclick: () => change.value.trim() ? act("edit", { change: change.value.trim() }) : change.focus() }, "Change it"),
        h("button", { class: "btn", disabled: !(d.data.history || []).length, onclick: () => act("undo") }, "Undo")),
      h("div", { class: "row" }, ...heavyButtons("Realistic pictures", (ov) => act("render", { overnight: ov })),
        ...heavyButtons("Turntable video", (ov) => act("turntable", { seconds: 6, overnight: ov }))),
      h("div", { class: "row" }, style, h("button", { class: "btn", onclick: () => act("styled", { style: style.value }) }, "Draw it in this style")),
      h("table", { class: "parts" }, h("caption", { class: "muted small" }, "Parts, in millimetres"), h("tr", {}, h("th", {}, "Part"), h("th", {}, "Shape"), h("th", {}, "Size (mm)"), h("th", {}, "Material")),
        spec.parts.map((p) => h("tr", {}, h("td", {}, cap(p.name)), h("td", {}, cap(p.shape)), h("td", {}, p.size_mm.map((v) => Math.round(v * 10) / 10).join(" × ")), h("td", {}, p.material))))));
  }
  // material maker
  const photo = filePicker("Choose a photo…", "image/*");
  const size = h("input", { "aria-label": "Real size the photo shows", placeholder: "Real size, for example 60 cm" });
  const finish = h("select", { "aria-label": "Finish" }, ["matte", "satin", "honed", "polished"].map((v) => h("option", { value: v }, cap(v))));
  const mname = h("input", { "aria-label": "Material name", placeholder: "Name" });
  const make = async () => {
    if (!photo.input.files[0]) return toast("Choose a photo of the surface first.");
    if (!/^\s*[\d.,]+\s*(mm|cm|m|in|ft)\s*$/.test(size.value)) { size.focus(); return toast("Give the real size with its unit, for example 60 cm."); }
    const up = await upload(photo.input.files[0]);
    const res = await api("materials", { photo: up.path, size: size.value.trim(), finish: finish.value, name: mname.value.trim() || "New material" });
    toast("Making the material — it appears below when ready."); watchJob(res.job, () => { if (state.screen === "design3d") show("design3d"); });
  };
  const mats = await api("library?kind=material");
  c.append(h("section", { class: "card" }, h("h3", {}, "Material maker"),
    h("p", { class: "muted small" }, "A photo of any surface becomes a seamless material: straightened, lighting evened out, with its real size and finish."),
    h("div", { class: "row" }, photo, size, finish, mname, h("button", { class: "btn primary", onclick: make }, "Make the material")),
    mats.length ? h("div", { class: "lgrid" }, mats.map((m) => itemTile(m, `${cap(m.data.finish || "")} · ${Math.round((m.data.size_mm || 0) / 10)} cm`))) : null));
}

const SCREENS = { home: homeScreen, project: projectScreen, queue: queueScreen, templates: templatesScreen, library: libraryScreen,
  timeline: timelineScreen, design3d: design3dScreen, help: helpScreen, system: systemScreen, later: laterScreen };

// ------------------------------------------------------------------ top bar and live updates
const SUN = "M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6L7 7M17 17l1.4 1.4M5.6 18.4L7 17M17 7l1.4-1.4M12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8z";
const MOON = "M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z";

function applyLook(theme, mode) {
  document.documentElement.classList.toggle("light", theme === "light");
  $("theme-icon").setAttribute("d", theme === "light" ? MOON : SUN);
  $("theme").setAttribute("aria-label", theme === "light" ? "Switch to the dark theme" : "Switch to the light theme");
  $("mode-simple").classList.toggle("on", mode !== "advanced"); $("mode-simple").setAttribute("aria-pressed", mode !== "advanced");
  $("mode-advanced").classList.toggle("on", mode === "advanced"); $("mode-advanced").setAttribute("aria-pressed", mode === "advanced");
}

function updateGpu(g) {
  if (!g) return;
  const temp = g.temp_c == null ? "" : ` · ${Math.round(g.temp_c)} °C`;
  const holder = { gemma: "Gemma is using the card", comfyui: "Drawing", blender: "Blender is rendering", audio: "Making sound", checks: "Checking" }[g.holder] || "Graphics card free";
  $("gpu-text").textContent = holder + temp;
  const hot = g.temp_c != null && state.status && g.temp_c >= state.status.thermal.pause_c;
  $("gpu-led").className = "led " + (hot ? "bad" : g.holder ? "warn" : "good");
  if (g.paused) { const was = (state.status && state.status.paused || []).join(); showPaused(g.paused); if (was !== g.paused.join()) refreshJobs(); }
}

function pauseText(reasons) {
  if (reasons.includes("game")) return state.status && state.status.game_resume === "ask" ? "Paused while your game runs — then Vyru asks you" : "Paused while your game runs — Vyru carries on when it closes";
  if (reasons.includes("heat")) return "Paused: the graphics card is hot — Vyru carries on when it cools";
  if (reasons.includes("game_closed")) return "Your game closed — press Resume to carry on";
  return "Paused by you";
}

function showPaused(reasons) {
  const pill = $("paused-pill"), btn = $("pause-all");
  if (state.status) state.status.paused = reasons;
  const yours = reasons.includes("user") || reasons.includes("game_closed");   // what Resume can lift
  if (reasons.length) { pill.textContent = pauseText(reasons); pill.classList.remove("hidden"); } else pill.classList.add("hidden");
  if (yours) { btn.textContent = "Resume"; btn.classList.add("primary"); btn.dataset.paused = "1"; }
  else { btn.textContent = "Pause everything"; btn.classList.remove("primary"); btn.dataset.paused = ""; }
  if (reasons.includes("game")) $("gpu-text").textContent = "Your game has the graphics card";
}

async function refreshStatus() {
  const before = state.status && state.status.mode;
  state.status = await api("status");
  const g = state.status.gpu;
  $("gpu-chip").title = g.total_mb ? `${g.name.replace("NVIDIA GeForce ", "")} · ${Math.round(g.total_mb / 1024)} GB graphics card` : "No NVIDIA card reading";
  applyLook(state.status.theme, state.status.mode); updateGpu(g); showPaused(state.status.paused);
  if (before && before !== state.status.mode) show(state.screen);   // Simple and Advanced show different things
}

function fillProjectPicker() {
  const sel = $("project-pick"); if (!sel) return;
  sel.replaceChildren(h("option", { value: "" }, "No project"), ...state.projects.map((p) => h("option", { value: p.id, selected: p.id === state.project }, p.name)));
}

async function refreshJobs() {
  state.jobs = await api("jobs");
  updateQueuePill();
  if (state.screen === "queue") updateQueue();
  else if (state.screen === "home") homeLists();
}

// the Queue as a pill in the top bar: how many jobs run, a clock that ticks every second, and the jobs themselves
function updateQueuePill() {
  const pill = $("queue-pill"); if (!pill) return;
  const active = state.jobs.filter((j) => ["running", "queued"].includes(j.state));
  const run = active.find((j) => j.state === "running");
  pill.classList.toggle("hidden", !active.length);
  if (!active.length) { pill.open = false; return; }
  $("queue-pill-text").replaceChildren(`${plural(active.length, "job", "jobs")}`,
    run && run.started ? h("span", { class: "live-timer clockonly", "data-started": run.started, "data-progress": 0 }, " · " + clock(Date.now() / 1000 - run.started)) : null);
  const act = (j, verb) => async () => { await api(`jobs/${j.id}/${verb}`, {}); refreshJobs(); };
  $("queue-pill-body").replaceChildren(h("ul", { class: "plainlist" }, active.map((j) => h("li", {},
      h("div", { class: "row between" }, h("strong", {}, j.title), j.state === "running"
        ? (j.started ? h("span", { class: "live-timer clockonly", "data-started": j.started, "data-progress": 0 }, clock(Date.now() / 1000 - j.started)) : h("span", { class: "muted small" }, "running")) : h("span", { class: "muted small" }, "up next")),
      h("div", { class: "muted small" }, j.note || (j.state === "running" ? (j.steps_total > 1 ? `step ${Math.min(j.current_step + 1, j.steps_total)} of ${j.steps_total}${j.step_name ? ": " + j.step_name : ""}` : (j.step_name && j.step_name !== j.title ? j.step_name : "working"))
        : "waiting for the card")),
      h("div", { class: "row" }, j.weight === "heavy" && j.state === "running" ? h("button", { class: "btn ghost", onclick: act(j, "tonight") }, "Move to tonight") : null,
        h("button", { class: "btn ghost", onclick: act(j, "stop") }, "Cancel"))))),
    h("button", { class: "btn", onclick: () => { pill.open = false; show("queue"); } }, "Open the Queue"));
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
    else if (ev.type.startsWith("job:")) { clearTimeout(jobTimer); jobTimer = setTimeout(refreshJobs, 400); }
    else if (ev.type === "paused" || ev.type === "resumed") refreshStatus();
  };
}

document.addEventListener("DOMContentLoaded", async () => {
  document.querySelectorAll(".ri[data-screen]").forEach((b) => b.addEventListener("click", () => { state.itemId = null; show(b.dataset.screen); }));
  document.addEventListener("click", (e) => {   // a click elsewhere closes the More menu and the Queue pill
    for (const d of document.querySelectorAll("#rail-more[open], #queue-pill[open], details.startfrom[open], details.menu[open]")) if (!d.contains(e.target)) d.open = false; });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") for (const d of document.querySelectorAll("#rail-more[open], #queue-pill[open], details.startfrom[open], details.menu[open]")) { d.open = false; d.querySelector("summary")?.focus(); } });
  $("theme").addEventListener("click", () => api("action", { action: "set_theme", params: { value: document.documentElement.classList.contains("light") ? "dark" : "light" } }).then(refreshStatus));
  $("mode-simple").addEventListener("click", () => api("action", { action: "set_mode", params: { value: "simple" } }).then(refreshStatus));
  $("mode-advanced").addEventListener("click", () => api("action", { action: "set_mode", params: { value: "advanced" } }).then(refreshStatus));
  $("pause-all").addEventListener("click", async () => {
    if ($("pause-all").dataset.paused) { await api("resume-all", {}); await refreshStatus(); toast(state.status.paused.length ? pauseText(state.status.paused) + "." : "Carrying on."); }
    else { await api("pause-all", {}); refreshStatus(); toast("Everything is paused and the graphics card is free."); }
  });
  $("project-pick").addEventListener("change", (e) => { setProject(e.target.value); if (["project", "home"].includes(state.screen)) show(state.screen); });
  state.templates = await api("templates").catch(() => []);
  state.projects = await api("projects").catch(() => []);
  if (state.project && !state.projects.some((p) => p.id === state.project)) state.project = null;
  fillProjectPicker();
  await Promise.all([refreshStatus().catch(() => {}), refreshJobs().catch(() => {})]);
  show("home");
  listen();
  let seen = null;
  try { seen = localStorage.getItem("vyru.tour"); } catch (e) { /* private mode */ }
  if (!seen) tour(0);   // the first time Vyru opens: a short tour
});
