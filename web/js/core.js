// Vyru page: the shared parts. Plain JavaScript, no outside libraries; everything stays on this PC.
"use strict";

const state = { screen: "home", arg: null, plans: {}, templates: [], status: null, jobs: [], projects: [],
  project: localStorage.getItem("vyru.project") || null, type: localStorage.getItem("vyru.type") || "Picture",
  history: [], select: null };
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

// SVG needs its own namespace (h() makes HTML elements)
function svgEl(tag, attrs, ...kids) {
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs || {})) if (v !== null && v !== undefined) el.setAttribute(k, v);
  el.append(...kids);
  return el;
}
// round progress for something being made: the share done, or turning while Vyru can't tell yet
function ring(progress, label) {
  const r = 42, len = 2 * Math.PI * r;
  const fill = svgEl("circle", { class: "fill", cx: 50, cy: 50, r });
  fill.style.strokeDasharray = `${len}`;
  const p = Math.max(0, Math.min(1, Number(progress) || 0));
  fill.style.strokeDashoffset = `${p > 0 ? len * (1 - p) : len * 0.75}`;
  return h("div", { class: "ring" + (p > 0 ? "" : " busy"), role: "progressbar", "aria-label": label || "Progress", "aria-valuenow": p > 0 ? Math.round(p * 100) : null },
    svgEl("svg", { viewBox: "0 0 100 100" }, svgEl("circle", { class: "track", cx: 50, cy: 50, r }), fill),
    h("span", { class: "pct" }, p > 0 ? `${Math.round(p * 100)}%` : ""));
}

async function api(path, body, opts = {}) {
  const o = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json", "X-Vyru": "1" }, body: JSON.stringify(body) };
  const r = await fetch("/api/" + path, o);
  if (body !== undefined && /^(library|projects|review|bin)\b/.test(path)) state.sharedCache = null;   // a change: lists read afresh
  const data = await r.json().catch(() => ({}));
  if (!r.ok) { if (!opts.quiet) toast(friendly(data.error) || "Something went wrong.", { error: true, fix: data.code }); const e = new Error(data.error || r.status); e.data = data; e.status = r.status; throw e; }
  return data;
}

// plain words for the programs behind Vyru (beginners' test, 23 Nov 2026)
// (24 Nov 2026: "the part of Vyru that makes pictures and videos" confused more than "ComfyUI"; the messages now name
// the program and say what it is themselves)
function friendly(text) {
  if (!text) return text;
  return String(text).replace(/Comfy Desktop/g, "ComfyUI").replace(/the graphics card/g, "your computer's full power");
}

// ------------------------------------------------------------------ words and times (in this PC's own format)
const LABELS = { manhwa: "Manhwa", anime: "Anime", realistic: "Realistic", cartoon: "Cartoon", painted: "Painted",
  matte: "Matte", satin: "Satin", honed: "Honed", polished: "Polished", landscape: "TV / computer", vertical: "Phone", square: "Square post",
  auto: "Automatic", ask: "Ask me first", off: "Off", on: "On", fewer: "Fewer", normal: "Normal", more: "More", cpu: "Processor",
  gpu: "Graphics card", daily: "Daily", weekly: "Weekly", never: "Never", monthly: "Monthly", dark: "Dark", light: "Light",
  original: "Your video's own sound", model: "The video model's sound", none: "Silence",
  h3: "MiniMax H3 (with sound)", wan22: "Wan 2.2 (sharper, no sound)" };
const cap = (s) => LABELS[s] || (s ? String(s)[0].toUpperCase() + String(s).slice(1) : "");
const STYLES = ["manhwa", "anime", "realistic", "cartoon", "painted"];
const dateText = (t) => t ? new Date(t * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short", year: new Date(t * 1000).getFullYear() === new Date().getFullYear() ? undefined : "numeric" }) : "";
const clockText = (t) => new Date(t * 1000).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
const timeText = (t) => t ? new Date(t * 1000).toLocaleString(undefined, { weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }) : "";
function hhmm(text) { const m = /^(\d\d):(\d\d)$/.exec(String(text || "")); if (!m) return text || "";
  return new Date(2000, 0, 1, +m[1], +m[2]).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" }); }
const tonightAt = () => hhmm(state.status && state.status.overnight ? state.status.overnight[0] : "01:00");
function minutes(s) { s = Math.round(s || 0); if (s < 60) return s < 45 ? `about ${Math.max(5, Math.round(s / 5) * 5)} seconds` : "about a minute"; const m = Math.round(s / 60); return m < 60 ? `about ${m} minute${m === 1 ? "" : "s"}` : `about ${Math.floor(m / 60)} h ${m % 60} min`; }
function shortMin(s) { s = Math.round(s || 0); return s < 90 ? `${Math.max(5, Math.round(s / 5) * 5)} s` : `${Math.round(s / 60)} min`; }
function clock(s) { s = Math.max(0, Math.round(s)); const hh = Math.floor(s / 3600), mm = Math.floor(s / 60) % 60, ss = s % 60;
  return (hh ? `${hh}:${String(mm).padStart(2, "0")}` : `${mm}`) + `:${String(ss).padStart(2, "0")}`; }
function liveTime(started, progress) { const t = Date.now() / 1000 - started; const p = Number(progress) || 0;
  return `running ${clock(t)}` + (p > 0.05 && p < 1 && t > 20 ? ` · ${minutes(t * (1 - p) / p)} left` : ""); }
setInterval(() => document.querySelectorAll(".live-timer").forEach((el) => {
  const s = +el.dataset.started; if (!s) return;
  el.textContent = el.classList.contains("clockonly") ? clock(Date.now() / 1000 - s) : liveTime(s, +el.dataset.progress);
}), 1000);
function plural(n, one, many) { return `${n} ${n === 1 ? one : many}`; }
function shortValue(v, n = 80) { const s = String(v); return s.length > n ? s.slice(0, n) + "…" : s; }
function gb(bytes) { bytes = Number(bytes) || 0; if (!bytes) return "nothing"; return bytes >= 1e9 ? (bytes / 1e9).toFixed(1) + " GB" : bytes >= 1e6 ? Math.round(bytes / 1e6) + " MB" : Math.max(1, Math.round(bytes / 1e3)) + " KB"; }
const TYPE_ICON = { Picture: "▣", Video: "▶", Sound: "♪", Character: "☺", Style: "◐", Material: "▤", "3D design": "⬡", Voice: "♫", Pose: "✦", "3D file": "⬡", Book: "❐" };

// ------------------------------------------------------------------ messages: they carry their next step
let toastTimer, toastSticky = null, lastToast = { text: "", at: 0 };
function toast(text, opts = {}) {
  const t = $("toast");
  if (text === lastToast.text && Date.now() - lastToast.at < 4000 && !t.classList.contains("hidden")) return;
  lastToast = { text, at: Date.now() };
  clearTimeout(toastTimer);
  t.className = "toast" + (opts.error ? " err" : "");
  t.setAttribute("role", opts.error ? "alert" : "status");
  const fix = opts.error && /isn't running|didn't answer|isn't answering/.test(text) ? startButton(text) : null;
  t.replaceChildren(h("span", { class: "grow" }, text), fix,
    opts.action ? h("button", { class: "btn", onclick: () => { t.classList.add("hidden"); opts.action.run(); } }, opts.action.label) : null,
    h("button", { class: "btn ghost", "aria-label": "Close the message", onclick: () => t.classList.add("hidden") }, "Close"));
  toastSticky = opts.undo ? t : null;   // an Undo stays until you click elsewhere
  if (!opts.error && !opts.undo) toastTimer = setTimeout(() => t.classList.add("hidden"), opts.action ? 12000 : 6000);
  $("announce").textContent = text;
}
document.addEventListener("pointerdown", (e) => { if (toastSticky && !toastSticky.contains(e.target)) { toastSticky.classList.add("hidden"); toastSticky = null; } }, true);

// "Start it" for the part of Vyru that makes pictures (Comfy Desktop) or runs Gemma (Ollama), when it can be found
function startButton(text, code) {
  if (code !== undefined && !["ollama_down", "comfy_down", "service_down"].includes(code)) return null;
  if (code === undefined && !/isn't running|didn't answer|isn't answering/.test(text)) return null;
  const which = /ComfyUI|picture and video maker|pictures and videos/.test(text) ? "comfyui" : /Ollama|Gemma/.test(text) ? "ollama" : null;
  if (!which) return null;
  return h("button", { class: "btn", onclick: async () => { const r = await api("services/start", { name: which });
    toast(r.started ? "Starting it — this can take a minute. Then try again." : r.note); } }, "Start it");
}

function started(res, what = "Started") {
  if (res && res.tonight) toast(`Waiting for tonight: it starts at ${tonightAt()}.`, { action: { label: "See jobs", run: () => openJobs() } });
  else toast(`${what}. You can keep working.`, { action: { label: "See jobs", run: () => openJobs() } });
  refreshJobs();
}
function openFolder(path) { api("open-folder", { path }).then((r) => { if (r.ok === false) toast("The folder is: " + r.folder); }).catch(() => {}); }
function openFile(path) { api("open-file", { path }).then((r) => { if (r.ok === false) toast("The file is: " + r.file); }).catch(() => {}); }

// a long job: how long it takes first; above about five minutes, Start now or Run overnight
function startButtons(label, seconds, run, primary = true, disabled = false) {
  const long = (seconds || 0) > 300;
  const time = seconds ? h("span", { class: "muted small" }, minutes(seconds)) : null;
  if (!long) return [h("button", { class: "btn" + (primary ? " primary" : ""), disabled, onclick: () => run(false) }, label), time];
  return [h("span", { class: "split", role: "group", "aria-label": label },
    h("button", { class: "btn" + (primary ? " primary" : ""), disabled, onclick: () => run(false) }, "Start now"),
    h("button", { class: "btn", disabled, title: `Starts at ${tonightAt()} and stops by ${hhmm(state.status && state.status.overnight ? state.status.overnight[1] : "07:00")}`,
      onclick: () => run(true) }, `Run overnight (from ${tonightAt()})`)), time];
}

// a file picker that looks like the rest of the page
function filePicker(label, accept, onPick, multiple = false) {
  const input = h("input", { type: "file", accept, class: "hidden", multiple: multiple || null, "aria-label": label });
  input.addEventListener("change", () => { if (input.files.length && onPick) onPick([...input.files]); input.value = ""; });
  const wrap = h("span", { class: "filepick" }, h("button", { class: "btn", type: "button", onclick: () => input.click() }, label), input);
  wrap.input = input;
  return wrap;
}

// a text box that grows with what you type (Enter sends, Shift+Enter starts a new line)
// the video model chip, like the style chip: tap to switch; hidden when only one model is on this PC
function modelChip(models, current, onPick) {
  if (!models || models.length < 2) return null;
  const sel = h("select", { class: "modelchip", "aria-label": "Video model", title: "Which video model makes the new parts" },
    models.map((m) => h("option", { value: m.id, selected: m.id === current || null }, LABELS[m.id] || m.name)));
  sel.addEventListener("change", () => onPick(sel.value));
  return sel;
}

// keep faces (MiniMax H3 from the people's own pictures, about four times slower) or fast; automatic by default
const FACES = [["auto", "Faces: automatic"], ["on", "Keep faces · slower"], ["off", "Fast"]];
function facesChip(current, ready, onPick) {
  if (!ready) return null;
  const sel = h("select", { class: "modelchip", "aria-label": "Keep faces or fast",
    title: "Keep faces: the people are drawn from their own pictures in the video every few seconds, so they stay the same (about 5 minutes for every 5 seconds). Fast: each part carries on from the last frame (about 1½ minutes). Automatic keeps faces for people in longer carry-ons, zoom-outs and new places." },
    FACES.map(([v, label]) => h("option", { value: v, selected: v === (current || "auto") || null }, label)));
  sel.addEventListener("change", () => onPick(sel.value));
  return sel;
}

function growBox(attrs, onEnter) {
  const box = h("textarea", { rows: 1, class: "growbox", ...attrs });
  const fit = () => { box.style.height = "auto"; const want = box.value ? box.scrollHeight : 44;
    box.style.height = Math.min(Math.max(want, 44), 220) + "px"; box.style.overflowY = box.scrollHeight > 220 ? "auto" : "hidden"; };
  box.addEventListener("input", fit);
  box.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); onEnter(); } });
  box.fit = fit;
  return box;
}

// dialogs keep the keyboard inside until they close, then give it back
const openDialogs = [];   // the top one answers Escape and Tab (a name box over Who's in this video? closed both)
function dialog(el, first) {
  const before = document.activeElement;
  el.setAttribute("role", "dialog"); el.setAttribute("aria-modal", "true");
  el.classList.add("dlg");
  const back = h("div", { class: "dlgback" }, el);
  back.addEventListener("pointerdown", (e) => { if (e.target === back) close(); });
  const close = () => { back.remove(); document.removeEventListener("keydown", key, true);
    const at = openDialogs.indexOf(back); if (at >= 0) openDialogs.splice(at, 1);
    if (before && before.focus) before.focus(); };
  const key = (e) => {
    if (openDialogs[openDialogs.length - 1] !== back) return;
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); return; }
    if (e.key !== "Tab") return;
    const f = [...el.querySelectorAll("button, input, select, textarea, a[href], [tabindex='0']")].filter((x) => !x.disabled && x.offsetParent !== null);
    if (!f.length) return;
    if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus(); }
    else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
  };
  document.addEventListener("keydown", key, true);
  openDialogs.push(back);
  document.body.append(back);
  (first || el.querySelector("input, button"))?.focus();
  return close;
}

function confirmRow(text, label, yes, no) {
  const row = h("div", { class: "confirm" }, h("span", { class: "grow" }, text),
    h("button", { class: "btn danger", onclick: () => { row.remove(); yes(); } }, label),
    h("button", { class: "btn ghost", onclick: () => { row.remove(); if (no) no(); } }, "Cancel"));
  setTimeout(() => row.querySelector("button")?.focus(), 0);
  return row;
}

// a few words in a small window (instead of the browser's own prompt)
function askText(title, placeholder = "", value = "") {
  return new Promise((ok) => {
    let close;
    const inp = h("input", { "aria-label": title, placeholder, value, class: "wide" });
    const done = (v) => { close(); ok(v); };
    // Enter's own click is stopped: focus goes back to the button that opened this, which would open it again
    // (a click-through of 25 Nov 2026: renaming a card with Enter asked for the name twice)
    inp.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); done(inp.value.trim() || null); } });
    close = dialog(h("div", { class: "card" }, h("h3", {}, title), inp,
      h("div", { class: "row" }, h("button", { class: "btn primary", onclick: () => done(inp.value.trim() || null) }, "OK"),
        h("button", { class: "btn ghost", onclick: () => done(null) }, "Cancel"))), inp);
  });
}
function railOn(key) {
  document.querySelectorAll(".ri[data-screen]").forEach((b) => { const on = b.dataset.screen === key;
    b.classList.toggle("on", on); on ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current"); });
}

// a question in a small window: yes / no
function ask(title, text, yesLabel, opts = {}) {
  return new Promise((ok) => {
    let close;
    const done = (v) => { close(); ok(v); };
    const box = h("div", { class: "card" }, h("h3", {}, title), text ? h("p", {}, text) : null, opts.extra || null,
      h("div", { class: "row" }, h("button", { class: "btn " + (opts.danger ? "danger" : "primary"), onclick: () => done(true) }, yesLabel),
        h("button", { class: "btn ghost", onclick: () => done(false) }, opts.noLabel || "Cancel")));
    close = dialog(box);
  });
}

// "Details": technical things folded away (no Simple/Advanced any more)
function details(title, ...kids) {
  return h("details", { class: "details" }, h("summary", {}, title || "Details"), h("div", { class: "detailsbody" }, kids));
}

function helpText(s) {
  const out = [];
  let table = null;
  for (const raw of String(s).split("\n")) {
    const l = raw.trim();
    if (l.startsWith("|")) {
      if (/^\|[\s:|-]+\|$/.test(l)) continue;
      const cells = l.replace(/^\||\|$/g, "").split("|").map((x) => x.trim());
      if (!table) { table = h("table", { class: "help" }); out.push(table); }
      table.append(h("tr", {}, cells.map((x) => h("td", {}, x.replace(/`/g, "")))));
      continue;
    }
    table = null;
    if (!l) continue;
    out.push(/^#+\s/.test(l) ? h("h4", {}, l.replace(/^#+\s*/, "")) : h("p", {}, l.replace(/\*\*/g, "").replace(/`/g, "")));
  }
  return h("div", { class: "helptext" }, out);
}

// ------------------------------------------------------------------ uploads: up to 500 MB, in pieces, with progress
async function uploadFiles(files, opts = {}) {
  const out = [];
  const batch = files.length > 1 ? Math.random().toString(36).slice(2, 10) : "";
  for (const file of files) {
    if (file.size > 500 * 1024 * 1024) { toast(`${file.name} is bigger than 500 MB. Make a shorter or smaller copy first.`, { error: true }); continue; }
    const bar = progressToast(`Sending ${file.name}`);
    try {
      const st = await api("uploads/start", { name: file.name, size: file.size, project: opts.project === undefined ? state.project : opts.project,
        purpose: opts.purpose || "", batch });
      let at = 0;
      while (at < file.size) {
        const piece = file.slice(at, at + st.piece);
        const r = await fetch(`/api/uploads/${st.upload}/piece?offset=${at}`, { method: "POST", headers: { "X-Vyru": "1", "Content-Type": "application/octet-stream" }, body: piece });
        const d = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(d.error || "The upload stopped.");
        at = d.received;
        bar.set(at / file.size);
      }
      out.push(await api(`uploads/${st.upload}/finish`, {}));
      bar.done();
    } catch (e) { bar.done(); toast(e.message || "The upload stopped. Try again.", { error: true }); }
  }
  return out;
}
function progressToast(label) {
  const box = $("uploads");
  const fill = h("span");
  const row = h("div", { class: "upl", role: "status" }, h("span", { class: "small" }, label), h("div", { class: "bar" }, fill));
  box.append(row);
  return { set: (p) => { fill.style.width = Math.round(p * 100) + "%"; }, done: () => setTimeout(() => row.remove(), 600) };
}

// ------------------------------------------------------------------ tiles: one per thing (versions stack under it)
function pictureSrc(i) { return `/api/library/${i.id}/image`; }
function tile(i, opts = {}) {
  const pic = h("span", { class: "tpic" }, h("span", { class: "ticon", "aria-hidden": "true" }, TYPE_ICON[i.type] || "▣"));
  if (i.picture !== false || i.video) { const img = h("img", { src: pictureSrc(i), alt: "", loading: "lazy", draggable: "false", onerror: () => img.remove() }); pic.prepend(img); }
  const badges = [i.versions > 1 ? `${i.versions} versions` : "", i.review ? "to look at" : "", i.locked ? "protected" : "", i.builtin ? "comes with Vyru" : ""].filter(Boolean);
  const meta = opts.meta !== undefined ? opts.meta : [i.type, dateText(i.taken || i.created)].filter(Boolean).join(" · ");
  const sel = state.select;
  const picked = sel && sel.ids.has(i.id);
  const el = h("button", { class: "tile" + (picked ? " picked" : "") + (opts.compact ? " compact" : ""), draggable: opts.drag === false ? null : "true",
    "aria-pressed": sel ? String(!!picked) : null, "data-id": i.id,
    onclick: (e) => {
      if (sel) { sel.toggle(i, e.shiftKey); return; }
      if (opts.onPick) return opts.onPick(i);
      openItem(i.id);
    } },
    sel ? h("span", { class: "tick", "aria-hidden": "true" }, picked ? "✓" : "") : null,
    pic, h("span", { class: "tname" }, i.name), meta ? h("span", { class: "muted small" }, meta) : null,
    badges.length ? h("span", { class: "badges small" }, badges.join(" · ")) : null);
  el.addEventListener("dragstart", (e) => { const ids = sel && sel.ids.has(i.id) ? [...sel.ids] : [i.id];
    e.dataTransfer.setData("application/x-vyru-items", JSON.stringify(ids)); e.dataTransfer.effectAllowed = "move"; });
  el.addEventListener("keydown", (e) => {
    if (e.key === "Delete" && !sel) { e.preventDefault(); deleteItems([i.id], opts.after, e.shiftKey); }
  });
  return el;
}

function openItem(id) { show("item", id); }

// a selection over a grid: a bar with the count and the actions (Move, Tag, Delete); Select all skips built-ins
function selection(items, redraw, opts = {}) {
  const sel = { ids: new Set(), last: null, items };
  sel.toggle = (i, range) => {
    if (range && sel.last) { const a = items.findIndex((x) => x.id === sel.last), b = items.findIndex((x) => x.id === i.id);
      for (const x of items.slice(Math.min(a, b), Math.max(a, b) + 1)) sel.ids.add(x.id); }
    else sel.ids.has(i.id) ? sel.ids.delete(i.id) : sel.ids.add(i.id);
    sel.last = i.id; redraw();
  };
  sel.all = () => { const every = items.filter((x) => !x.builtin && !x.locked); const on = every.every((x) => sel.ids.has(x.id));
    every.forEach((x) => on ? sel.ids.delete(x.id) : sel.ids.add(x.id)); sel.wasAll = !on; redraw(); };
  sel.bar = () => {
    const n = sel.ids.size;
    const every = items.filter((x) => !x.builtin && !x.locked);
    return h("div", { class: "selbar", role: "toolbar", "aria-label": "Chosen things" },
      h("strong", {}, n ? `${n} chosen` : "Click things to choose them"),
      h("button", { class: "btn ghost", onclick: sel.all }, every.length && every.every((x) => sel.ids.has(x.id)) ? "Choose none" : "Choose all"),
      opts.move !== false ? h("button", { class: "btn", disabled: !n, onclick: () => moveDialog([...sel.ids], () => { sel.ids.clear(); opts.after && opts.after(); }) }, "Move to…") : null,
      h("button", { class: "btn", disabled: !n, onclick: () => tagDialog([...sel.ids], () => { opts.after && opts.after(); }) }, "Tag"),
      h("button", { class: "btn danger-ghost", disabled: !n, title: "Shift+click deletes for good, skipping Recently deleted",
        onclick: (e) => deleteItems([...sel.ids], () => { sel.ids.clear(); opts.after && opts.after(); }, e.shiftKey, sel.wasAll) }, "Delete"),
      h("button", { class: "btn ghost", onclick: () => { state.select = null; redraw(); } }, "Done"));
  };
  return sel;
}

// delete: into Recently deleted (3 days) with Undo right there; Shift skips Recently deleted; a built-in asks first
async function deleteItems(ids, after, forGood = false, selectAll = false) {
  if (forGood && !(await ask(`Delete ${plural(ids.length, "thing", "things")} for good?`, "Shift+Delete skips Recently deleted, so this can't be undone.", "Delete for good", { danger: true }))) return;
  const r = await api("library/delete", { ids, for_good: forGood, select_all: selectAll });
  const n = r.deleted.length;
  const notes = [];
  if (r.locked) notes.push(`${plural(r.locked, "protected thing stays", "protected things stay")}`);
  if (typeof r.builtin === "number" && r.builtin) notes.push(`${plural(r.builtin, "thing that comes with Vyru was", "things that come with Vyru were")} skipped`);
  if (Array.isArray(r.builtin) && r.builtin.length) {
    const b = r.builtin[0];
    if (await ask(`${b.name} comes with Vyru`, "Delete it anyway? It goes to Recently deleted for 3 days.", "Delete it")) {
      const again = await api("library/delete", { ids: r.builtin.map((x) => x.id), confirm_builtin: true });
      n + again.deleted.length && toast(`Deleted ${plural(n + again.deleted.length, "thing", "things")}.`, { undo: true, action: { label: "Undo", run: async () => { await api("library/restore", { ids: [...r.deleted, ...again.deleted] }); toast("Brought back."); if (after) after(); } } });
      if (after) after();
      return;
    }
  }
  if (n) toast(`${forGood ? "Deleted for good" : "Moved to Recently deleted"}: ${plural(n, "thing", "things")}.` + (notes.length ? ` ${notes.join("; ")}.` : ""),
    forGood ? {} : { undo: true, action: { label: "Undo", run: async () => { await api("library/restore", { ids: r.deleted }); toast("Brought back."); if (after) after(); } } });
  else toast(notes.length ? notes.join("; ") + "." : "Nothing was deleted.");
  if (after) after();
}

async function moveDialog(ids, after) {
  const cards = await api("projects");
  let close;
  const go = async (pid) => { const r = await api("library/move", { ids, project: pid }); close();
    toast(`Moved ${plural(r.moved.length, "thing", "things")}.` + (r.shared_stayed ? ` ${plural(r.shared_stayed, "shared thing stays", "shared things stay")} in the Shared area.` : ""));
    if (after) after(); };
  const name = h("input", { placeholder: "Or a new project's name", "aria-label": "New project name" });
  const box = h("div", { class: "card" }, h("h3", {}, `Move ${plural(ids.length, "thing", "things")} to…`),
    h("div", { class: "pgrid small" }, cards.map((c) => h("button", { class: "pcard mini", onclick: () => go(c.id) }, coverPic(c), h("span", { class: "tname" }, c.name)))),
    h("div", { class: "row" }, name, h("button", { class: "btn", onclick: async () => { if (!name.value.trim()) return name.focus();
      const r = await api("projects", { name: name.value.trim() }); go(r.id); } }, "Make it and move")),
    h("div", { class: "row" }, h("button", { class: "btn ghost", onclick: () => close() }, "Cancel")));
  close = dialog(box);
}

async function tagDialog(ids, after) {
  let close;
  const words = h("input", { placeholder: "Tags, comma between (for example harbour, night)", "aria-label": "Tags", class: "wide" });
  const go = async (remove) => { const list = words.value.split(",").map((x) => x.trim()).filter(Boolean); if (!list.length) return words.focus();
    await api("library/tag", remove ? { ids, remove: list } : { ids, add: list }); close(); toast(remove ? "Tags taken off." : "Tagged."); if (after) after(); };
  words.addEventListener("keydown", (e) => { if (e.key === "Enter") go(false); });
  const box = h("div", { class: "card" }, h("h3", {}, `Tag ${plural(ids.length, "thing", "things")}`), words,
    h("div", { class: "row" }, h("button", { class: "btn primary", onclick: () => go(false) }, "Add the tags"),
      h("button", { class: "btn ghost", onclick: () => go(true) }, "Take these tags off"), h("button", { class: "btn ghost", onclick: () => close() }, "Cancel")));
  close = dialog(box);
}

// a project's cover picture (or its first letter; a private project shows a lock)
function coverPic(c) {
  if (c.private) return h("span", { class: "pcover letter lock", "aria-hidden": "true" }, c.name.slice(0, 1).toUpperCase());
  if (c.cover) { const img = h("img", { src: `/api/library/${c.cover}/image`, alt: "", loading: "lazy" }); const s = h("span", { class: "pcover" }, img);
    img.addEventListener("error", () => s.replaceChildren(c.name.slice(0, 1).toUpperCase())); return s; }
  return h("span", { class: "pcover letter", "aria-hidden": "true" }, c.kind === "book" ? "❐" : c.name.slice(0, 1).toUpperCase());
}

// drop things on a project card to move them there
function dropTarget(el, pid, after) {
  el.addEventListener("dragover", (e) => { if (e.dataTransfer.types.includes("application/x-vyru-items")) { e.preventDefault(); el.classList.add("drop"); } });
  el.addEventListener("dragleave", () => el.classList.remove("drop"));
  el.addEventListener("drop", async (e) => { e.preventDefault(); el.classList.remove("drop");
    const ids = JSON.parse(e.dataTransfer.getData("application/x-vyru-items") || "[]"); if (!ids.length) return;
    const r = await api("library/move", { ids, project: pid }); toast(`Moved ${plural(r.moved.length, "thing", "things")}.`); if (after) after(); });
}

// a picture full size (Esc or a click outside closes it)
function viewer(src, label) {
  let close;
  const box = h("div", { class: "viewer", "aria-label": label },
    h("img", { src, alt: label }),
    h("div", { class: "row" }, h("span", { class: "muted small grow" }, label),
      h("a", { class: "btn ghost", href: src, target: "_blank", rel: "noopener" }, "Open in a new tab"),
      h("button", { class: "btn", onclick: () => close() }, "Close")));
  close = dialog(box, null);
}

// opts.here: done() takes you somewhere, so it runs only if you're still where you started it; after you've moved on
// you get a note to open it instead of being pulled away (code review, 24 Nov 2026: Books and 3D jumped screens)
function watchJob(jid, done, opts = {}) {
  const from = { screen: state.screen, arg: JSON.stringify(state.arg === undefined ? null : state.arg) };
  const stillHere = () => state.screen === from.screen && JSON.stringify(state.arg === undefined ? null : state.arg) === from.arg;
  const tick = async () => { const j = await api(`jobs/${jid}`, undefined, { quiet: true }).catch(() => null); if (!j) return;
    if (["done", "failed", "stopped", "dismissed"].includes(j.state)) { if (j.state === "failed") failedToast(j);
      if (!opts.here || stillHere()) done(j);
      else if (j.state === "done") toast(`Ready: ${j.title || "what you started"}.`, { action: { label: "Open", run: () => done(j) } });
      return; }
    setTimeout(tick, 1500); };
  setTimeout(tick, 1200);
}

// closing Vyru's page with a picture attached on Home that was never used: it isn't kept (Recently deleted, 3 days)
window.addEventListener("pagehide", () => {
  const s0 = state.home && state.home.starting;
  if (!s0 || !s0.fresh) return;
  try { fetch("/api/library/delete", { method: "POST", keepalive: true, headers: { "Content-Type": "application/json", "X-Vyru": "1" }, body: JSON.stringify({ ids: [s0.id] }) }); } catch (e) { /* closing */ }
});

// ------------------------------------------------------------------ Saving to: where new things land (else My stuff)
// It changes only when you pick another place here (the UI check of 26 Nov 2026: "Saving to" changed silently as he
// opened things). Opening a project or a book shows it; it doesn't move where your next things land.
function setProject(id) {
  state.project = id || null;
  try { localStorage.setItem("vyru.project", state.project || ""); } catch (e) { /* private mode */ }
  drawWhere();
}
function currentProject() { return state.projects.find((p) => p.id === state.project) || null; }
function drawWhere() {
  const p = currentProject();
  const el = $("where"); if (!el) return;
  const btn = h("button", { class: "savingto", "aria-haspopup": "true", title: p ? `New things land in ${p.name}` : "No project picked, so new things land in My stuff" },
    h("span", {}, "Saving to:"), h("strong", {}, p ? p.name : "My stuff"), h("span", { "aria-hidden": "true" }, "▾"));
  btn.addEventListener("click", (e) => { e.stopPropagation(); openSaveDrop(el); });
  el.replaceChildren(btn);
}
function openSaveDrop(where) {
  const old = where.querySelector(".savedrop"); if (old) { old.remove(); return; }
  closeDrops();
  const pick = (id) => { setProject(id); drop.remove(); toast(`New things land in ${currentProject() ? currentProject().name : "My stuff"}.`); if (state.screen === "home") show("home"); };
  const drop = h("div", { class: "savedrop", role: "menu" },
    state.projects.filter((x) => !x.packed).map((x) => h("button", { role: "menuitem", class: (x.my_stuff ? !state.project : x.id === state.project) ? "on" : "",
      onclick: () => pick(x.my_stuff ? null : x.id) }, x.cover ? h("img", { class: "mini", src: `/api/library/${x.cover}/image`, alt: "" }) : h("span", { class: "mini" }),
      h("span", { class: "grow" }, x.name), x.kind === "book" ? h("span", { class: "muted small" }, "book") : null)),
    h("button", { role: "menuitem", onclick: async () => { drop.remove(); const n = await askText("A new project's name"); if (!n) return;
      const r = await api("projects", { name: n }); await refreshProjects(); pick(r.id); } }, h("span", { class: "mini" }), h("span", { class: "muted" }, "New project…")));
  drop.dataset.drop = "1";
  where.append(drop);
}
async function refreshProjects() { state.projects = await api("projects").catch(() => state.projects); if (state.project && !state.projects.some((p) => p.id === state.project)) setProject(null); drawWhere(); }

// ------------------------------------------------------------------ where you are: the line at the top
const TITLES = { home: "Home", projects: "Projects", project: "Projects", books: "Books", book: "Books", videos: "Videos", design3d: "3D",
  library: "Library", item: "Library", search: "Search", bin: "Recently deleted", jobs: "Jobs", starts: "Starting points",
  settings: "Settings", help: "Help", review: "To look at" };
const RAIL_OF = { project: "projects", book: "books", item: "library", search: "library", bin: "library", review: "home", starts: "home", jobs: null };
const SCREENS = {};

// crumbs: [label, () => go] pairs, the last one is where you are. A screen calls it once it knows its names.
function setCrumbs(list) {
  const el = $("crumbs"); if (!el) return;
  const parts = [];
  list.filter(Boolean).forEach((c, k, all) => {
    const [label, go, how] = Array.isArray(c) ? c : [c, null];
    if (k) parts.push(h("span", { class: "sep", "aria-hidden": "true" }, "›"));
    if (k === all.length - 1 && go && how === "rename") parts.push(h("button", { class: "crumb here", title: "Click to rename", onclick: go }, label, h("span", { class: "pen", "aria-hidden": "true" }, " ✎")));
    else parts.push(k === all.length - 1 || !go ? h("span", { class: "here" }, label) : h("button", { class: "crumb", onclick: go }, label));
  });
  el.replaceChildren(...parts);
  const last = list.filter(Boolean).slice(-1)[0];
  document.title = `${Array.isArray(last) ? last[0] : last || "Vyru"} · Vyru`;
}

function show(screen, arg = null) {
  // leaving a screen: an empty new video isn't kept
  if (state.leave) { const f = state.leave; state.leave = null; try { state.leaving = Promise.resolve(f()).catch(() => {}); } catch (e) { /* only tidying */ } }
  // a picture attached on Home stays attached while you look somewhere else (code review, 24 Nov 2026); it goes to
  // Recently deleted only when you take it off, or close Vyru without using it (pagehide, below)
  // where you came from, for an item page's Back (arrowing from one item to the next keeps it)
  if (screen === "item" && state.screen && state.screen !== "item") state.cameFrom = { screen: state.screen, arg: state.arg };
  state.screen = screen; state.arg = arg; state.select = null;
  onJobsChanged = null; onLibraryChanged = null; state.video = null;   // each screen sets its own; a left video never asks again (409s)
  closeDrops();
  railOn(RAIL_OF[screen] !== undefined ? RAIL_OF[screen] : screen);
  $("screen-title").textContent = TITLES[screen] || "";
  $("announce").textContent = TITLES[screen] || "";
  setCrumbs([TITLES[screen] || "Home"]);
  // each visit draws into its own box, so a slow screen never fills the one you moved on to
  const c = h("div", { class: "screen" });
  $("content").replaceChildren(c);
  (SCREENS[screen] || SCREENS.home)(c, arg);
  window.scrollTo(0, 0);
}

// ------------------------------------------------------------------ drop-downs and menus close like other apps'
// (a click-through of 26 Nov 2026: New project, More ▾, ⋯ and Home's type menu never closed)
function closeDrops(except) {
  document.querySelectorAll("details.menu[open], details.cardmenu[open]").forEach((d) => { if (d !== except && !d.contains(except || null)) d.removeAttribute("open"); });
  document.querySelectorAll("[data-drop]").forEach((d) => { if (d !== except && !(except && d.contains(except))) d.remove(); });
  for (const [btn, drop] of [["jobs-pill", "jobs-drop"], ["guide-btn", "guide-drop"]]) {
    const dd = $(drop); if (!dd || dd === except || (except && dd.contains(except))) continue;
    dd.classList.add("hidden"); $(btn)?.setAttribute("aria-expanded", "false");
  }
}
document.addEventListener("pointerdown", (e) => {
  const inside = e.target.closest && e.target.closest("details.menu, details.cardmenu, [data-drop], .jobsdrop, .guidedrop, #jobs-pill, #guide-btn, .savingto, .dlgback");
  if (!inside) closeDrops();
  else if (e.target.closest("details.menu, details.cardmenu")) closeDrops(e.target.closest("details.menu, details.cardmenu"));
}, true);
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !openDialogs.length) closeDrops(); });

// ------------------------------------------------------------------ the top bar: the making pill and its Jobs drop-down
function pauseText(st) {
  const reasons = st.paused || [];
  const names = (st.games || []).join(", ");
  if (reasons.includes("game")) return names ? `Paused: ${names} is running (a game)` : "Paused while your game runs";
  if (reasons.includes("heat")) return "Paused: your computer is hot — Vyru carries on when it cools";
  if (reasons.includes("game_closed")) return "Your game closed — press Resume to carry on";
  if (reasons.includes("test")) return "Waiting: a Vyru check is using the graphics card — your jobs carry on after it";
  if (reasons.includes("user")) return "Paused by you";
  return "";
}
function drawPause() {
  const st = state.status || {}, pill = $("paused");
  const reasons = st.paused || [];
  pill.replaceChildren();
  if (reasons.length) {
    pill.append(h("span", {}, pauseText(st)));
    if (reasons.includes("game") && (st.games || []).length)
      pill.append(h("button", { class: "linkbtn small", onclick: async () => { for (const n of st.games) await api("games", { name: n, counts: false });
        toast(`Marked ${st.games.join(", ")} as not a game. Carrying on.`); refreshStatus(); } }, "This isn't a game"));
    if (reasons.includes("user") || reasons.includes("game_closed"))
      pill.append(h("button", { class: "linkbtn small", onclick: () => pauseAll(false) }, "Resume"));
    pill.classList.remove("hidden");
  } else pill.classList.add("hidden");
}
async function pauseAll(on) {
  if (on) { await api("pause-all", {}); await refreshStatus(); toast("Everything is paused, and your computer's full power is free."); }
  else { await api("resume-all", {}); await refreshStatus(); toast(state.status.paused.length ? pauseText(state.status) + "." : "Carrying on."); }
  drawJobsDrop();
}
const userPaused = () => { const r = (state.status || {}).paused || []; return r.includes("user") || r.includes("game_closed"); };

// what a job is doing or waiting for, in one line
function jobLine(j) {
  if (j.state === "failed") return friendly(j.error_plain) || "It didn't finish.";
  if (j.state === "running") {
    const parts = [];
    if (j.note) parts.push(friendly(j.note));
    else if (j.steps_total > 1) parts.push(`step ${Math.min(j.current_step + 1, j.steps_total)} of ${j.steps_total}${j.step_name ? ": " + j.step_name : ""}`);
    else if (j.step_name && j.step_name !== j.title) parts.push(j.step_name);
    return parts.join(" · ");
  }
  if (j.state === "queued") {
    const run = state.jobs.find((x) => x.state === "running");
    const paused = ((state.status || {}).paused || []).length;
    return paused ? pauseText(state.status) : run ? `Waiting for ${shortValue(run.title, 40).toLowerCase()} to finish` : "Starting…";
  }
  if (j.state === "waiting") return j.overnight ? `Starts tonight at ${tonightAt()}` : "A long job: it starts when you say so";
  if (j.state === "paused") return "Paused";
  if (j.state === "done") return `Finished ${timeText(j.updated)}`;
  if (j.state === "stopped") return "Stopped";
  return j.state;
}
function jobThumb(j) {
  return j.cover ? h("img", { class: "jt", src: j.cover, alt: "", loading: "lazy", draggable: "false", onerror: (e) => e.target.replaceWith(h("span", { class: "jt" })) }) : h("span", { class: "jt" });
}
function slimJob(j) {
  const act = (verb) => async (e) => { e.stopPropagation(); await api(`jobs/${j.id}/${verb}`, {}); refreshJobs(); };
  const running = j.state === "running";
  const bar = running || j.state === "queued" ? (() => { const busy = !(j.progress > 0); const b = h("div", { class: busy ? "bar busy" : "bar", role: "progressbar", "aria-label": "Progress" }, h("span"));
    if (!busy) b.firstChild.style.width = Math.round((j.progress || 0) * 100) + "%"; return b; })() : null;
  const timer = running && j.started ? h("span", { class: "live-timer", "data-started": j.started, "data-progress": j.progress || 0 }, liveTime(j.started, j.progress)) : null;
  const line = jobLine(j);
  const right = j.state === "failed" ? h("div", { class: "row" }, startButton(j.error_plain || "", j.error_code), h("button", { class: "btn small", onclick: (e) => { e.stopPropagation(); retryJob(j)(); } }, "Retry"),
      h("button", { class: "x", "aria-label": "Dismiss", title: "Dismiss", onclick: act("dismiss") }, "×"))
    : j.state === "waiting" && !j.overnight ? h("button", { class: "btn small", onclick: act("start") }, "Start")
    : j.state === "paused" ? h("button", { class: "btn small", onclick: act("start") }, "Carry on")
    : ["running", "queued", "waiting"].includes(j.state) ? h("button", { class: "x", "aria-label": `Stop ${j.title}`, title: "Stop", onclick: act("stop") }, "×")
    : j.state === "done" && (j.items || []).length ? h("button", { class: "btn small ghost", onclick: (e) => { e.stopPropagation(); closeDrops(); openItem(j.items[j.items.length - 1]); } }, "Open") : null;
  return h("div", { class: "jobrow", "data-id": j.id }, jobThumb(j),
    h("div", { class: "grow" }, h("div", { class: "jname" }, j.title), h("div", { class: "jline" + (j.state === "failed" ? " bad" : "") }, line, line && timer ? " · " : "", timer), bar), right);
}
function cardRow() {
  const c = (state.status || {}).card;
  if (!c || !c.total_gb) return null;
  const b = h("div", { class: "bar" }, h("span")); b.firstChild.style.width = Math.min(100, Math.round(100 * c.used_gb / c.total_gb)) + "%";
  return h("div", { class: "cardrow" }, h("span", {}, `Graphics card ${c.used_gb.toFixed(1)} / ${c.total_gb} GB`), b,
    (c.holders || []).length ? h("span", {}, (c.holders || []).slice(0, 3).map((x) => x.mb ? `${x.name} ${(x.mb / 1024).toFixed(1)} GB` : x.name).join(", ")) : null);
}
function drawJobsDrop() {
  const drop = $("jobs-drop"); if (!drop || drop.classList.contains("hidden")) return;
  const day = Date.now() / 1000 - 86400;
  const live = state.jobs.filter((j) => ["running", "queued", "waiting", "paused", "failed"].includes(j.state) && !j.project_gone);
  const order = { failed: 0, running: 1, paused: 2, waiting: 3, queued: 4 };
  live.sort((a, b) => order[a.state] - order[b.state]);
  const done = state.jobs.filter((j) => j.state === "done" && j.updated > day && !j.project_gone).slice(0, 4);
  drop.replaceChildren(cardRow(),
    live.length ? live.slice(0, 8).map(slimJob) : h("div", { class: "empty" }, "Nothing being made right now."),
    done.length ? [h("div", { class: "muted small" }, "Finished today"), done.map(slimJob)] : null,
    h("div", { class: "foot2" }, h("button", { class: "seeall", onclick: () => { closeDrops(); show("jobs"); } }, "See all jobs"),
      h("button", { class: "btn small ghost", onclick: () => pauseAll(!userPaused()) }, userPaused() ? "Resume" : "Pause everything")));
}
function openJobs() {
  const drop = $("jobs-drop"), pill = $("jobs-pill"); if (!drop) return show("jobs");
  const open = drop.classList.contains("hidden");
  closeDrops();
  if (!open) return;
  drop.classList.remove("hidden"); pill.setAttribute("aria-expanded", "true");
  drop.replaceChildren(h("div", { class: "empty" }, "…"));
  refreshJobs();   // fresh: a project you just deleted takes its jobs with it
}
function drawJobsPill() {
  const pill = $("jobs-pill"); if (!pill) return;
  const making = state.jobs.filter((j) => ["running", "queued"].includes(j.state)).length;
  const needs = state.jobs.filter((j) => ["failed", "paused"].includes(j.state) || (j.state === "waiting" && !j.overnight)).length;
  pill.classList.toggle("making", !!making); pill.classList.toggle("needs", !making && !!needs);
  pill.replaceChildren(h("span", { class: "led " + (making ? "warn" : needs ? "bad" : "good") }),
    making ? `${making} making` : needs ? `${needs} need${needs === 1 ? "s" : ""} you` : "Nothing running",
    making && needs ? h("span", { class: "bad" }, ` · ${needs} need${needs === 1 ? "s" : ""} you`) : "");
  const run = state.jobs.find((j) => j.state === "running");
  pill.title = run ? `${run.title}: ${jobLine(run) || "working"}` : "Jobs";
  drawJobsDrop();
}
// the bottom line: how full the graphics card is and what holds it
function drawCardLine() {
  const el = $("cardline"); if (!el) return;
  const c = (state.status || {}).card;
  if (!c || !c.total_gb) { el.textContent = "Nothing leaves your PC"; return; }
  const who = (c.holders || []).slice(0, 3).map((x) => x.mb ? `${x.name} ${(x.mb / 1024).toFixed(1)} GB` : x.name).join(", ");
  el.replaceChildren("Graphics card ", h("span", { class: "num" + (c.used_gb > c.total_gb * 0.85 ? " full" : "") }, c.used_gb.toFixed(1)), ` / ${c.total_gb} GB`,
    who ? ` · ${who}` : "", " · Nothing leaves your PC");
}
async function refreshStatus() {
  state.status = await api("status", undefined, { quiet: true });
  document.documentElement.classList.toggle("light", state.status.theme === "light");
  drawPause(); drawJobsPill(); drawCardLine();
}
// a job that fails says so once, with Retry right on the message (26 Nov 2026: "Press Retry" had no button there)
const failToasted = new Set();
function retryJob(j) { return async () => { await api(`jobs/${j.id}/start`, {}); toast(`Trying again: ${j.title}.`); refreshJobs(); }; }
function failedToast(j) {
  if (failToasted.has(j.id)) return;
  failToasted.add(j.id);
  toast(`${j.title} didn't finish. ${friendly(j.error_plain) || ""}`.trim(), { error: true, action: { label: "Retry", run: retryJob(j) } });
}
async function refreshJobs() {
  const before = Object.fromEntries((state.jobs || []).map((j) => [j.id, j.state]));
  state.jobs = await api("jobs", undefined, { quiet: true }).catch(() => state.jobs);
  for (const j of state.jobs) if (j.state === "failed" && before[j.id] && before[j.id] !== "failed") failedToast(j);
  drawJobsPill();
  if (typeof onJobsChanged === "function") onJobsChanged();
}
let onJobsChanged = null;
// something in the library changed (here or in a job): no list keeps a deleted, renamed or moved thing
// (26 Nov 2026: a deleted character stayed on Home's Characters row until a browser refresh)
let onLibraryChanged = null;
const LIST_SCREENS = ["library", "project", "projects", "bin", "review"];
let libTimer = null;
function libraryChanged(changes) {
  state.sharedCache = null;
  clearTimeout(libTimer);
  libTimer = setTimeout(() => {
    if (typeof onLibraryChanged === "function") return onLibraryChanged(changes);
    const quiet = changes.length && changes.every((c) => ["add", "set_files", "retag", "use"].includes(c));   // a job adding its results
    if (!LIST_SCREENS.includes(state.screen) || state.select || openDialogs.length || quiet) return;
    const a = document.activeElement;
    if (a && ["INPUT", "TEXTAREA"].includes(a.tagName) && a.value) return;   // never under your typing
    const y = window.scrollY;
    refreshProjects().catch(() => {}).then(() => { show(state.screen, state.arg); setTimeout(() => window.scrollTo(0, y), 60); });
  }, 300);
}
setInterval(() => { if (!document.hidden) refreshStatus().catch(() => {}); }, 15000);   // the card line stays current

// ------------------------------------------------------------------ Gemma guide: ask about Vyru from anywhere
function openGuide() {
  const drop = $("guide-drop"), btn = $("guide-btn");
  const open = drop.classList.contains("hidden");
  closeDrops();
  if (!open) return;
  drop.classList.remove("hidden"); btn.setAttribute("aria-expanded", "true");
  const out = h("div", { class: "helptext" });
  const q = growBox({ "aria-label": "Ask Gemma about Vyru", placeholder: "Ask anything about Vyru, for example how do I fix part of a picture?" }, () => askIt());
  const askIt = async () => {
    const text = q.value.trim(); if (!text) return q.focus();
    out.replaceChildren(h("p", { class: "muted small", role: "status" }, "Gemma is looking in Vyru's help…"));
    const r = await api("help/answer", { q: text }).catch(() => null);
    if (!r) return out.replaceChildren(h("p", { class: "muted small" }, "Gemma couldn't answer just now."));
    out.replaceChildren(r.answer ? h("p", {}, r.answer) : h("p", {}, r.pages.length ? "Here's what Vyru's help says:" : "Vyru's help doesn't cover that yet."),
      !r.answer && r.pages.length ? r.pages.slice(0, 1).map(helpText) : null,
      h("button", { class: "seeall", onclick: () => { closeDrops(); show("help", text); } }, "Open Help"));
  };
  drop.replaceChildren(h("div", { class: "homebar" }, q, micButton(q), h("button", { class: "btn primary small", onclick: askIt }, "Ask")), out);
  q.focus();
}

function listen() {
  const es = new EventSource("/api/events");
  let jobTimer, lost = false;
  es.onerror = () => {
    if (lost) return;
    lost = true;
    document.body.append(h("div", { id: "offline", class: "offline", role: "status" },
      "Vyru isn't answering. It may have been closed: start it again with Vyru.bat. This page reconnects by itself."));
  };
  es.onopen = () => { if (!lost) return; lost = false; $("offline")?.remove(); refreshStatus().catch(() => {}); refreshJobs().catch(() => {}); toast("Vyru is back."); };
  es.onmessage = (m) => {
    const ev = JSON.parse(m.data);
    if (ev.type === "gpu") { if (state.status) { const was = (state.status.paused || []).join() + (state.status.games || []).join(); state.status.paused = ev.data.paused || []; state.status.games = ev.data.games || [];
      if (was !== state.status.paused.join() + state.status.games.join()) { drawPause(); refreshJobs(); } } }
    else if (ev.type === "settings") refreshStatus();
    else if (ev.type.startsWith("job:")) { clearTimeout(jobTimer); jobTimer = setTimeout(() => { refreshJobs(); refreshStatus().catch(() => {}); }, 400); }
    else if (ev.type === "paused" || ev.type === "resumed") refreshStatus();
    else if (ev.type === "library") libraryChanged(ev.data.changes || []);
  };
}

document.addEventListener("DOMContentLoaded", async () => {
  document.querySelectorAll(".ri[data-screen]").forEach((b) => b.addEventListener("click", () => show(b.dataset.screen)));
  $("jobs-pill").addEventListener("click", (e) => { e.stopPropagation(); openJobs(); });
  $("guide-btn")?.addEventListener("click", (e) => { e.stopPropagation(); openGuide(); });
  // drop files from your PC anywhere: they go into the open project. Dragging Vyru's own pictures never makes a copy
  // (a real report, 24 Nov 2026: three copies called "image" appeared after dragging thumbnails around)
  let innerDrag = false;
  document.addEventListener("dragstart", () => { innerDrag = true; }, true);
  document.addEventListener("dragend", () => { innerDrag = false; }, true);
  document.addEventListener("dragover", (e) => { if (e.dataTransfer && [...e.dataTransfer.types].includes("Files")) e.preventDefault(); });
  document.addEventListener("drop", async (e) => {
    if (innerDrag || (e.dataTransfer && [...e.dataTransfer.types].includes("application/x-vyru-items"))) { innerDrag = false; if (!e.defaultPrevented) e.preventDefault(); return; }
    if (!e.dataTransfer || !e.dataTransfer.files.length || e.defaultPrevented) return;
    e.preventDefault();
    const got = await uploadFiles([...e.dataTransfer.files]);
    if (got.length) { toast(`Added ${plural(got.length, "file", "files")} to ${currentProject() ? currentProject().name : "My stuff"}.`); show(state.screen, state.arg); }
  });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && state.select) { state.select = null; show(state.screen, state.arg); } });
  drawWhere();
  // the first screen draws at once; the card line and jobs fill in as they come (a busy card made nvidia-smi slow and
  // the page stayed blank while a video was being made)
  refreshStatus().catch(() => {}); refreshJobs().catch(() => {});
  state.templates = await api("templates").catch(() => []);
  await refreshProjects().catch(() => {});
  show(location.hash ? location.hash.slice(1) : "home");
  listen();
});
