"use strict";
/* Manhwa Studio page. Plain JavaScript, no internet, no libraries. */

const $ = (s, el = document) => el.querySelector(s);
const S = { dirty: false, dragging: false, lastCurrent: null, spoilers: {}, edit: false, scroll: 0 };

function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "style") Object.assign(el.style, v);
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "value") el.value = v;
    else if (k === "checked") el.checked = !!v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat(3)) {
    if (kid == null || kid === false) continue;
    el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return el;
}

async function api(path, body) {
  const opt = { method: body === undefined ? "GET" : "POST", headers: {} };
  if (body !== undefined) {
    opt.headers["Content-Type"] = "application/json";
    opt.headers["X-Manhwa"] = "1";
    opt.body = JSON.stringify(body);
  }
  const r = await fetch(path, opt);
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || `Error ${r.status}`);
  return data;
}

function render(...kids) { $("#view").replaceChildren(...kids.flat().filter(Boolean)); }

function toast(msg, bad) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = "toast" + (bad ? " bad" : "");
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => t.classList.add("hidden"), bad ? 9000 : 3500);
}

async function act(fn, okMsg) {
  try {
    const r = await fn();
    if (okMsg) toast(okMsg);
    return r;
  } catch (e) { toast(e.message, true); throw e; }
}

function modal(title, body, buttons) {
  return new Promise(resolve => {
    const m = $("#modal");
    const close = v => { m.classList.add("hidden"); m.replaceChildren(); resolve(v); };
    m.replaceChildren(h("div", { class: "box" },
      h("h2", {}, title), body,
      h("div", { class: "row", style: { marginTop: "16px", justifyContent: "flex-end" } },
        h("button", { onclick: () => close(null) }, "Cancel"),
        ...buttons.map(([label, value, cls]) => h("button", { class: cls || "primary", onclick: () => close(value()) }, label)))));
    m.classList.remove("hidden");
    m.onclick = e => { if (e.target === m) close(null); };
  });
}

const fmtTime = s => s < 60 ? `${s}s` : s < 3600 ? `${Math.floor(s / 60)}m ${s % 60}s` : `${Math.floor(s / 3600)}h ${Math.floor(s % 3600 / 60)}m`;
const pad4 = n => String(n).padStart(4, "0");
const field = (label, el, hint) => h("div", {}, h("label", {}, label), el, hint ? h("div", { class: "muted small" }, hint) : null);
const markDirty = el => { el.addEventListener("input", () => { S.dirty = true; }); return el; };
const input = (value, attrs) => markDirty(h("input", Object.assign({ type: "text", value: value ?? "" }, attrs || {})));
const area = (value, rows, attrs) => markDirty(h("textarea", Object.assign({ rows: rows || 4, value: value ?? "" }, attrs || {})));
const select = (opts, cur, attrs) => markDirty(h("select", attrs || {}, opts.map(o => {
  const [v, l] = Array.isArray(o) ? o : [o, o];
  return h("option", { value: v, selected: v === cur }, l);
})));

function crumbs(items) {
  $("#crumbs").replaceChildren(...items.flatMap(([label, href], i) =>
    [h("span", {}, "/"), href ? h("a", { href }, label) : h("span", {}, label)]));
}

/* ------------------------------------------------------------------ router */
window.addEventListener("hashchange", () => route(false));
async function route(keepScroll) {
  const y = window.scrollY;
  S.dirty = false;
  const parts = location.hash.replace(/^#\/?/, "").split("/").filter(Boolean);
  try {
    if (!parts.length) await viewProjects();
    else if (parts[0] === "settings") await viewSettings();
    else if (parts[0] === "p") await viewProject(parts[1], parts[2] || "write", parts.slice(3));
    else await viewProjects();
  } catch (e) {
    render(h("div", { class: "card" }, h("h2", {}, "Something went wrong"), h("p", {}, e.message),
      h("a", { href: "#/" }, "Back to projects")));
  }
  if (keepScroll) window.scrollTo(0, y);
}

/* ------------------------------------------------------------------ job bar + polling */
async function poll() {
  try {
    const st = await api("/api/status");
    renderJobbar(st);
    const cur = st.current ? st.current.id : null;
    if (S.lastCurrent && S.lastCurrent !== cur) onJobFinished(st);
    S.lastCurrent = cur;
  } catch (e) { /* server restarting */ }
  setTimeout(poll, 1500);
}

function onJobFinished(st) {
  const last = st.recent[0];
  if (last && last.status === "error") toast(`${last.label} stopped with a problem: ${last.error}`, true);
  else if (last && last.status === "done" && !st.current) toast(`${last.label}: finished`);
  if (!S.dirty && !S.dragging && !$("#modal:not(.hidden)")) route(true);
}

function renderJobbar(st) {
  const bar = $("#jobbar");
  const c = st.current;
  if (!c) { bar.classList.add("hidden"); return; }
  bar.className = "jobbar";
  const pct = c.total ? Math.round(100 * c.done / c.total) : 0;
  bar.replaceChildren(
    h("div", { class: "spin" }),
    h("b", {}, c.label),
    h("span", {}, [c.stage, c.detail].filter(Boolean).join(" · ")),
    c.total ? h("div", { class: "bar" }, h("i", { style: { width: pct + "%" } })) : null,
    c.total ? h("span", { class: "muted small" }, `${c.done}/${c.total}`) : null,
    h("span", { class: "muted small" }, fmtTime(c.elapsed)),
    st.queue.length ? h("span", { class: "pill" }, `${st.queue.length} more queued`) : null,
    h("div", { class: "spacer" }),
    h("button", { onclick: () => act(() => api("/api/stop", {}), "Stopping after the current step…") }, "Stop"));
}

async function queueJob(pid, kind, params, msg) {
  await act(() => api(`/api/projects/${pid}/job`, { kind, params: params || {} }), msg || "Started");
  setTimeout(() => api("/api/status").then(st => { renderJobbar(st); S.lastCurrent = st.current ? st.current.id : S.lastCurrent; }), 300);
}

/* ------------------------------------------------------------------ projects */
async function viewProjects() {
  crumbs([]);
  const { projects } = await api("/api/projects");
  const title = input("", { placeholder: "Project title (only you see it)", style: { flex: 1 } });
  const create = async () => {
    const r = await act(() => api("/api/projects", { title: title.value }));
    location.hash = `#/p/${r.project.id}/setup`;
  };
  title.addEventListener("keydown", e => { if (e.key === "Enter") create(); });
  render(
    h("h1", {}, "Projects"),
    h("div", { class: "card" }, h("h2", {}, "New project"),
      h("div", { class: "row" }, title, h("button", { class: "primary", onclick: create }, "Create"))),
    projects.length
      ? h("div", { class: "projects" }, projects.map(p =>
        h("div", { class: "card", onclick: () => { location.hash = `#/p/${p.id}/write`; } },
          h("h2", {}, p.title), h("div", { class: "muted small" }, `${p.chapters} chapters · ${p.size_mb} MB`))))
      : h("p", { class: "muted" }, "No projects yet. Create one above, or check Settings first."));
}

/* ------------------------------------------------------------------ settings */
async function viewSettings() {
  crumbs([["Settings"]]);
  const { settings: s, workflows, root } = await api("/api/settings");
  const f = {
    ollama_url: input(s.ollama_url), model: select([s.model || ""], s.model || ""), num_ctx: input(s.num_ctx, { type: "number" }),
    comfy_url: input(s.comfy_url), workflow: select([["", "(choose)"], ...workflows], s.workflow),
    comfy_base_dir: input(s.comfy_base_dir, { placeholder: "Leave empty to detect it from ComfyUI" }),
    vision_check: h("input", { type: "checkbox", checked: s.vision_check }),
    strip_width: input(s.strip_width, { type: "number" }), panel_gap: input(s.panel_gap, { type: "number" }),
    scene_gap: input(s.scene_gap, { type: "number" }), font_size: input(s.font_size, { type: "number" }),
  };
  const sizes = {};
  for (const k of ["tall", "wide", "square"]) sizes[k] = [input(s.sizes[k][0], { type: "number", style: { width: "100px" } }),
    input(s.sizes[k][1], { type: "number", style: { width: "100px" } })];
  const checkBox = h("div", { class: "muted" }, "Checking Ollama and ComfyUI…");
  const testImg = h("img", { src: "/cache/test_image.png?t=" + Date.now(), style: { maxWidth: "360px", borderRadius: "8px", marginTop: "10px" },
    onerror: e => e.target.remove() });

  const save = async () => {
    const body = {};
    for (const [k, el] of Object.entries(f)) body[k] = el.type === "checkbox" ? el.checked : el.value;
    body.sizes = Object.fromEntries(Object.entries(sizes).map(([k, [w, hh]]) => [k, [+w.value, +hh.value]]));
    await act(() => api("/api/settings", body), "Settings saved");
    S.dirty = false;
    route(true);
  };

  render(
    h("h1", {}, "Settings"),
    h("div", { class: "grid2" },
      h("div", {},
        h("div", { class: "card" }, h("h2", {}, "Gemma (Ollama)"),
          field("Ollama address", f.ollama_url),
          field("Model", f.model, "The models Ollama has installed appear here after the check on the right."),
          field("Context size (tokens)", f.num_ctx, "16384 fits a chapter plus the story memory. Lower it if the 12 GB card runs out of memory.")),
        h("div", { class: "card" }, h("h2", {}, "ComfyUI"),
          field("ComfyUI address", f.comfy_url),
          field("Workflow", f.workflow, `Files in ${root}\\workflows. Export one from ComfyUI with Workflow > Export (API).`),
          field("ComfyUI folder (optional)", f.comfy_base_dir, "Used to delete ComfyUI's own copy of every picture right after the program saves it."),
          h("label", { class: "inline", style: { marginTop: "12px" } }, f.vision_check,
            "Let Gemma look at every panel and redraw ones with text in them or that don't match (slower)")),
        h("div", { class: "card" }, h("h2", {}, "Panel sizes (pixels)"),
          h("div", { class: "grid2" }, ...["tall", "wide", "square"].map(k =>
            field(k[0].toUpperCase() + k.slice(1), h("div", { class: "row", style: { flexWrap: "nowrap" } }, sizes[k][0], "×", sizes[k][1]))))),
        h("div", { class: "card" }, h("h2", {}, "Strip"),
          h("div", { class: "grid2" }, field("Width", f.strip_width), field("Bubble text size", f.font_size),
            field("Space between panels", f.panel_gap), field("Space at a scene change", f.scene_gap)),
          h("div", { class: "muted small", style: { marginTop: "8px" } },
            "WEBTOON's guide: 800 px wide, at least 200 px between panels, 600–1000 px at a scene change.")),
        h("button", { class: "primary big", onclick: save }, "Save settings")),
      h("div", {},
        h("div", { class: "card" }, h("h2", {}, "Connection check"), checkBox,
          h("div", { class: "row", style: { marginTop: "12px" } },
            h("button", { onclick: () => route(true) }, "Check again"),
            h("button", { onclick: () => act(() => api("/api/test-image", { params: { workflow: f.workflow.value } }), "Drawing a test image…") },
              "Draw a test image")),
          testImg))));

  try {
    const c = await api("/api/check");
    const o = c.ollama, co = c.comfy;
    if (o.ok) {
      const cur = f.model.value;
      f.model.replaceChildren(h("option", { value: "" }, "(choose)"), ...o.models.map(m => h("option", { value: m, selected: m === cur }, m)));
    }
    checkBox.replaceChildren(
      h("h3", {}, "Ollama ", h("span", { class: "pill " + (o.ok ? "good" : "bad") }, o.ok ? "running" : "not reachable")),
      o.ok ? h("div", { class: "small" }, `Version ${o.version} · ${o.models.length} models · loaded on GPU now: ${o.loaded.join(", ") || "none"}`,
        o.model_ok ? null : h("div", { class: "pill warn" }, "Pick a model and save")) : h("div", { class: "small muted" }, o.error),
      h("h3", { style: { marginTop: "14px" } }, "ComfyUI ", h("span", { class: "pill " + (co.ok ? "good" : "bad") }, co.ok ? "running" : "not reachable")),
      co.ok ? h("div", { class: "small" }, `${co.version ? "Version " + co.version + " · " : ""}${co.gpu} · ${co.vram_gb} GB`,
        h("div", {}, co.can_delete_copies ? h("span", { class: "pill good" }, "Can delete ComfyUI's copies")
          : h("span", { class: "pill warn" }, "Can't find ComfyUI's folders: fill in the ComfyUI folder")))
        : h("div", { class: "small muted" }, co.error + " Open Comfy Desktop first."),
      h("h3", { style: { marginTop: "14px" } }, "Workflows"),
      ...(Object.keys(c.workflows).length ? Object.entries(c.workflows).map(([name, w]) =>
        h("div", { class: "small", style: { marginBottom: "8px" } },
          h("span", { class: "pill " + (w.ok ? "good" : "bad") }, w.ok ? "usable" : "problem"), " ", h("b", {}, name),
          w.summary ? h("div", { class: "muted" }, `prompt → ${w.summary.prompt_node || "?"} · seeds: ${w.summary.seed_nodes} · size nodes: ${w.summary.size_nodes}`) : null,
          ...(w.problems || []).map(p => h("div", { class: "muted" }, "• " + p))))
        : [h("div", { class: "small muted" }, "No workflow files yet.")]));
  } catch (e) { checkBox.textContent = e.message; }
}

/* ------------------------------------------------------------------ project */
async function viewProject(pid, tab, rest) {
  const data = await api(`/api/projects/${pid}`);
  crumbs([[data.project.title, `#/p/${pid}/write`]]);
  const tabs = h("div", { class: "tabs" }, [["setup", "Setup"], ["write", "Write & draw"], ["read", "Read"], ["story", "Story (spoilers)"]]
    .map(([k, l]) => h("a", { href: `#/p/${pid}/${k}`, class: k === tab ? "on" : "" }, l)));
  let body;
  if (tab === "setup") body = setupTab(data);
  else if (tab === "read") body = await readTab(data, rest);
  else if (tab === "story") body = await storyTab(data);
  else body = writeTab(data);
  render(tabs, body);
}

/* ---------------- setup */
function setupTab(data) {
  const p = data.project, pid = p.id;
  const save = async (fields, msg) => {
    await act(() => api(`/api/projects/${pid}`, fields), msg || "Saved");
    S.dirty = false;
    route(true);
  };

  // story
  const st = {
    title: input(p.title), premise: area(p.premise, 7, { placeholder: "Your idea: the world, the main character, what kind of story it is, where it should go. A few lines is enough." }),
    language: input(p.language), writing_rules: area(p.writing_rules, 8),
    target_chapters: input(p.target_chapters ?? "", { type: "number", placeholder: "open-ended" }),
    chapter_words: input(p.chapter_words, { type: "number" }), panels_per_chapter: input(p.panels_per_chapter, { type: "number" }),
    batch_size: input(p.batch_size, { type: "number" }),
  };
  const storyCard = h("div", { class: "card" }, h("h2", {}, "1. Story"),
    h("div", { class: "grid2" }, field("Title", st.title), field("Language", st.language)),
    field("Premise", st.premise),
    field("Writing rules", st.writing_rules, "Gemma reads these every time it writes. Add things like how long fights should be or how characters speak."),
    h("div", { class: "grid4" }, field("Total chapters", st.target_chapters, "Empty = open-ended"),
      field("Words per chapter", st.chapter_words, "Written scene by scene, ~800 words each"), field("Panels per chapter", st.panels_per_chapter),
      field("Chapters per batch", st.batch_size)),
    h("div", { class: "row", style: { marginTop: "14px" } },
      h("button", { class: "primary", onclick: () => save(Object.fromEntries(Object.entries(st).map(([k, el]) => [k, el.value]))) }, "Save")));

  // art style
  const locked = !!p.style_locked;
  const style = area(p.art_style, 4, { readonly: locked });
  const negative = area(p.negative, 2, { readonly: locked });
  const wf = select([["", "(use the one from Settings)"], ...data.workflows], p.workflow, { disabled: locked });
  const preset = select([["", "Fill from a preset…"], ...Object.keys(data.presets)], "", { disabled: locked });
  preset.onchange = () => {
    if (!preset.value) return;
    style.value = data.presets[preset.value];
    if (data.preset_negatives && data.preset_negatives[preset.value]) negative.value = data.preset_negatives[preset.value];
    S.dirty = true;
  };
  const styleCard = h("div", { class: "card" }, h("h2", {}, "2. Art style ",
    locked ? h("span", { class: "pill warn" }, "locked") : h("span", { class: "pill" }, "not locked")),
    h("div", { class: "grid2" }, field("Preset", preset), field("ComfyUI workflow", wf)),
    field("Style description (added to every picture)", style),
    field("Things to avoid (negative prompt)", negative, "Not every model uses this."),
    h("div", { class: "row", style: { marginTop: "14px" } },
      locked ? null : h("button", { class: "primary", onclick: () => save({ art_style: style.value, negative: negative.value, workflow: wf.value }) }, "Save"),
      h("button", { onclick: () => queueJob(pid, "style_test", {}, "Drawing 2 test pictures…") }, "Test this style"),
      locked ? h("button", { onclick: async () => {
        const ok = await modal("Unlock the art style?", h("p", {}, "Changing the style after panels exist makes new panels look different from old ones."), [["Unlock", () => true, "danger"]]);
        if (ok) save({ style_locked: false }, "Unlocked");
      } }, "Unlock")
        : h("button", { onclick: () => save({ art_style: style.value, negative: negative.value, workflow: wf.value, style_locked: true }, "Style locked") }, "Lock style")),
    (p.style_tests || []).length ? h("div", { class: "thumbs", style: { marginTop: "14px" } },
      p.style_tests.map(f => h("img", { src: `/files/${pid}/${f}` }))) : null);

  // guide
  const g = p.guide || {};
  const gf = { world: area(g.world, 4), power_system: area(g.power_system, 4), tone: area(g.tone, 2), rules: area(g.rules, 4) };
  const guideCard = h("div", { class: "card" }, h("h2", {}, "3. Story guide"),
    h("p", { class: "muted small" }, "The fixed facts of the world. Leave it empty and Gemma drafts it from your premise when writing starts, or draft it now and edit it."),
    h("div", { class: "grid2" }, field("World", gf.world), field("Power system", gf.power_system), field("Tone", gf.tone), field("Rules that never break", gf.rules)),
    h("div", { class: "row", style: { marginTop: "14px" } },
      h("button", { class: "primary", onclick: () => save({ guide: Object.fromEntries(Object.entries(gf).map(([k, el]) => [k, el.value])) }) }, "Save"),
      h("button", { onclick: async () => {
        if (Object.values(g).some(v => v) && !await modal("Replace the guide?", h("p", {}, "Gemma will write a new guide over this one."), [["Replace", () => true]])) return;
        queueJob(pid, "guide", {}, "Gemma is drafting the guide…");
      } }, "Draft with Gemma")));

  // characters
  const own = data.characters.filter(c => c.origin !== "story");
  const newName = input("", { placeholder: "Name" });
  const newNotes = area("", 2, { placeholder: "Your notes: who they are, their looks, anything you want" });
  const charCard = h("div", { class: "card" }, h("h2", {}, "4. Main characters"),
    h("p", { class: "muted small" }, "Describe each one, let Gemma draft the cards, then draw a few model sheets and click the one you like. Characters Gemma invents while writing are listed in the Story tab."),
    h("div", { class: "row", style: { marginBottom: "12px" } },
      h("button", { onclick: async () => {
        const ok = await modal("Redraft every character's look?",
          h("p", {}, "Gemma rewrites the appearance and face cards of every unlocked character (also the ones it invented) for the current art style. Personalities stay as they are."),
          [["Redraft looks", () => true]]);
        if (ok) queueJob(pid, "character", { all: true, look_only: true }, "Gemma is redrafting the looks…");
      } }, "Redraft all looks for this style")),
    h("div", { class: "chars" }, own.map(c => characterCard(pid, c))),
    h("div", { class: "card tight", style: { marginTop: "14px", background: "var(--panel2)" } }, h("h3", {}, "Add a character"),
      newName, h("div", { style: { height: "8px" } }), newNotes,
      h("div", { class: "row", style: { marginTop: "10px" } }, h("button", { class: "primary", onclick: async () => {
        await act(() => api(`/api/projects/${pid}/character`, { name: newName.value, description: newNotes.value }), "Character added");
        S.dirty = false; route(true);
      } }, "Add"))));

  // danger
  const confirm = input("", { placeholder: `Type "${p.title}" to confirm` });
  const danger = h("div", { class: "card", style: { borderColor: "#5a2a2a" } }, h("h2", {}, "Delete this project"),
    h("p", { class: "muted small" }, "Deletes the whole project folder: the story, its memory, every picture and export. ComfyUI's copies are already deleted as each picture is saved. This can't be undone."),
    h("div", { class: "row" }, confirm, h("button", { class: "danger", onclick: async () => {
      await act(() => api(`/api/projects/${pid}/delete`, { confirm: confirm.value }), "Project deleted");
      location.hash = "#/";
    } }, "Delete everything")));

  return h("div", {}, storyCard, styleCard, guideCard, charCard, danger);
}

function characterCard(pid, c) {
  const f = { name: input(c.name), aliases: input(c.aliases, { placeholder: "Other names, comma separated" }), role: input(c.role),
    description: area(c.description, 2), personality: area(c.personality, 5), appearance: area(c.appearance, 4, { readonly: c.locked }),
    face: area(c.face, 2, { readonly: c.locked }) };
  const lock = h("input", { type: "checkbox", checked: c.locked });
  const save = async () => {
    const body = Object.fromEntries(Object.entries(f).map(([k, el]) => [k, el.value]));
    body.id = c.id; body.locked = lock.checked;
    await act(() => api(`/api/projects/${pid}/character`, body), "Saved");
    S.dirty = false; route(true);
  };
  const pick = file => act(() => api(`/api/projects/${pid}/character/${c.id}/pick`, { file })).then(() => route(true));
  return h("div", { class: "card tight", style: { background: "var(--panel2)" } },
    h("div", { class: "char" },
      h("div", {},
        h("div", { class: "grid2" }, field("Name", f.name), field("Role", f.role)),
        field("Other names", f.aliases), field("Your notes", f.description),
        field("Personality card (for Gemma)", f.personality),
        field("Appearance card (added to every picture they're in)", f.appearance),
        field("Face only (used for close-ups)", f.face),
        h("div", { class: "row", style: { marginTop: "10px" } },
          h("button", { class: "primary", onclick: save }, "Save"),
          h("button", { onclick: () => queueJob(pid, "character", { ids: [c.id] }, "Gemma is drafting the cards…") }, "Draft cards with Gemma"),
          h("label", { class: "inline" }, lock, "Lock look"),
          h("div", { class: "spacer" }),
          h("button", { class: "danger mini", onclick: async () => {
            if (await modal(`Delete ${c.name}?`, h("p", {}, "Removes the character and their sheets."), [["Delete", () => true, "danger"]]))
              act(() => api(`/api/projects/${pid}/character/${c.id}/delete`, {})).then(() => route(true));
          } }, "Delete"))),
      h("div", {},
        h("label", {}, "Model sheet"),
        c.ref ? h("img", { src: `/files/${pid}/${c.ref}`, style: { width: "100%", borderRadius: "8px", border: "2px solid var(--accent)" } })
          : h("div", { class: "refbox" }, "No sheet picked yet"),
        (c.candidates || []).filter(x => x !== c.ref).length ? h("div", {}, h("label", {}, "Options: click one to pick it"),
          h("div", { class: "cands" }, c.candidates.filter(x => x !== c.ref).map(file =>
            h("img", { src: `/files/${pid}/${file}`, onclick: () => pick(file) })))) : null,
        h("button", { style: { marginTop: "10px", width: "100%" }, onclick: () => queueJob(pid, "sheet", { cid: c.id, count: 4 }, "Drawing 4 options…") },
          c.candidates?.length ? "Draw 4 new options" : "Draw 4 model sheet options"))));
}

/* ---------------- write & draw */
function writeTab(data) {
  const p = data.project, pid = p.id, chs = data.chapters;
  const done = chs.filter(c => c.written && c.memory);
  const waiting = done.filter(c => !c.scripted || c.drawn < c.panels);
  const next = done.length ? Math.max(...done.map(c => c.number)) + 1 : 1;
  const count = input(p.batch_size, { type: "number", style: { width: "90px" } });
  const note = input("", { placeholder: "Note for this batch (optional), e.g. more action in this arc", style: { flex: 1, minWidth: "260px" } });
  const ready = !!p.premise.trim();
  const own = data.characters.filter(c => c.origin !== "story");

  const checklist = [
    [ready, "Premise written", "setup"],
    [own.length > 0, "At least one main character", "setup"],
    [own.every(c => c.ref), "Model sheets picked", "setup"],
    [!!(p.workflow || data.workflows.length), "ComfyUI workflow chosen", "settings"],
  ];

  return h("div", {},
    h("div", { class: "card" }, h("h2", {}, "Before you start"),
      h("div", { class: "row" }, checklist.map(([ok, label, where]) =>
        h("a", { href: where === "settings" ? "#/settings" : `#/p/${pid}/setup`, class: "pill " + (ok ? "good" : "warn") }, (ok ? "✓ " : "• ") + label)))),
    h("div", { class: "grid2" },
      h("div", { class: "card" }, h("h2", {}, "Write"),
        h("p", { class: "muted small" }, `Next is chapter ${next}${p.target_chapters ? ` of about ${p.target_chapters}` : ""}. Gemma plans the arc, writes each chapter scene by scene, then updates and double-checks the story memory. You don't have to read anything.`),
        h("div", { class: "row" }, "Chapters:", count, note),
        h("div", { class: "row", style: { marginTop: "12px" } },
          h("button", { class: "primary big", disabled: !ready, onclick: () => queueJob(pid, "write", { count: +count.value, note: note.value }, "Writing started") },
            "Write next chapters"))),
      h("div", { class: "card" }, h("h2", {}, "Make manhwa"),
        h("p", { class: "muted small" }, `${waiting.length} written chapter${waiting.length === 1 ? "" : "s"} waiting to be drawn. Gemma writes the panel scripts, leaves the GPU, then ComfyUI draws every panel.${data.vision_check ? " Gemma then checks each panel and redraws bad ones once." : ""}`),
        h("div", { class: "row", style: { marginTop: "12px" } },
          h("button", { class: "primary big", onclick: () => queueJob(pid, "manhwa", {}, "Making the manhwa") }, "Make manhwa"),
          h("span", { class: "muted small" }, "You can press this while writing is still running: it waits its turn.")))),
    h("div", { class: "card" }, h("h2", {}, "Chapters"),
      chs.length ? h("table", { class: "status" },
        h("tr", {}, ["Chapter", "Text", "Memory", "Panels", "Check", "", ""].map(t => h("th", {}, t))),
        chs.map(c => h("tr", {},
          h("td", {}, c.number),
          h("td", {}, c.written ? `${c.words.toLocaleString()} words` : c.scenes_total ? `scene ${c.scenes_done}/${c.scenes_total}` : "…"),
          h("td", {}, c.memory ? h("span", { class: "pill good" }, "saved") : h("span", { class: "pill" }, "—")),
          h("td", {}, c.scripted ? `${c.drawn}/${c.panels}` : "—"),
          h("td", {}, c.checked ? (c.flagged ? h("span", { class: "pill warn" }, `${c.flagged} flagged`) : h("span", { class: "pill good" }, "ok")) : "—"),
          h("td", {}, c.drawn ? h("a", { href: `#/p/${pid}/read/${c.number}` }, "Read") : ""),
          h("td", {}, c.scripted ? h("button", { class: "mini", onclick: async () => {
            const ok = await modal(`Redo chapter ${c.number}'s panels?`,
              h("p", {}, "Deletes this chapter's panel script and pictures. The story text and memory stay. Then press Make manhwa to draw it again."),
              [["Redo panels", () => true, "danger"]]);
            if (ok) { await act(() => api(`/api/projects/${pid}/chapter/${c.number}/reset`, {}), `Chapter ${c.number} will be redrawn`); route(true); }
          } }, "Redo panels") : "")))) : h("p", { class: "muted" }, "Nothing written yet.")),
    h("div", { class: "muted small" }, `Project size: ${data.stats.size_mb} MB`));
}

/* ---------------- reader */
const FONT = "'Segoe UI', 'Trebuchet MS', Arial, sans-serif";
const SFX_FONT = "Impact, 'Arial Black', 'Segoe UI', sans-serif";
let measureCtx;

function fontFor(type, fs) {
  if (type === "sfx") return `italic 900 ${Math.round(fs * 2)}px ${SFX_FONT}`;
  if (type === "shout") return `800 ${Math.round(fs * 1.08)}px ${FONT}`;
  if (type === "narration") return `500 ${Math.round(fs * 0.92)}px ${FONT}`;
  if (type === "thought") return `italic 500 ${fs}px ${FONT}`;
  return `500 ${fs}px ${FONT}`;
}

function layoutBubble(d, fs) {
  const type = d.type || "speech";
  const text = (type === "shout" || type === "sfx") ? d.text.toUpperCase() : d.text;
  measureCtx = measureCtx || document.createElement("canvas").getContext("2d");
  const font = fontFor(type, fs);
  measureCtx.font = font;
  const size = parseInt(font.match(/(\d+)px/)[1], 10);
  const lineH = Math.round(size * 1.22);
  const full = measureCtx.measureText(text).width;
  let target = Math.sqrt(full * lineH * (type === "narration" ? 6 : 2.6));
  target = Math.max(size * 4, Math.min(type === "narration" ? 520 : type === "sfx" ? 600 : 260, target));
  const lines = [];
  let cur = "";
  for (const w of text.split(/\s+/)) {
    const t = cur ? cur + " " + w : w;
    if (cur && measureCtx.measureText(t).width > target) { lines.push(cur); cur = w; } else cur = t;
  }
  if (cur) lines.push(cur);
  const tw = Math.max(...lines.map(l => measureCtx.measureText(l).width));
  const th = lines.length * lineH;
  let w, hh;
  if (type === "narration") { w = tw + size * 1.4; hh = th + size * 1.0; }
  else if (type === "sfx") { w = tw + 10; hh = th + 6; }
  else if (type === "shout") { w = tw * 1.55 + size * 1.6; hh = th * 1.6 + size * 1.4; }
  else { w = tw * 1.42 + size * 0.9; hh = th * 1.42 + size * 0.7; }
  return { type, text, lines, font, size, lineH, w: Math.ceil(w), h: Math.ceil(hh) };
}

const f1 = n => n.toFixed(1);
const ePt = (cx, cy, rx, ry, deg) => [cx + rx * Math.cos(deg * Math.PI / 180), cy + ry * Math.sin(deg * Math.PI / 180)];
const circ = (x, y, r) => `M${f1(x - r)} ${f1(y)}a${f1(r)} ${f1(r)} 0 1 0 ${f1(2 * r)} 0a${f1(r)} ${f1(r)} 0 1 0 ${f1(-2 * r)} 0Z`;

/* One SVG path string per bubble: used both on the page (SVG) and in the saved image (canvas Path2D). */
function shapePath(b, side) {
  const w = b.w, hh = b.h, cx = w / 2, cy = hh / 2, rx = w / 2, ry = hh / 2, s = b.size;
  if (b.type === "narration") return `M0 0H${w}V${hh}H0Z`;
  if (b.type === "shout") {
    let d = "";
    const N = 22;
    for (let k = 0; k < N; k++) {
      const out = k % 2 === 0;
      const [x, y] = ePt(cx, cy, rx * (out ? 1 : 0.87), ry * (out ? 1 : 0.8), k * 360 / N);
      d += (k ? "L" : "M") + f1(x) + " " + f1(y);
    }
    return d + "Z";
  }
  if (b.type === "thought") {
    const N = Math.max(10, Math.round((w + hh) / 26));
    const pts = [];
    for (let k = 0; k < N; k++) pts.push(ePt(cx, cy, rx * 0.95, ry * 0.9, k * 360 / N));
    let d = `M${f1(pts[0][0])} ${f1(pts[0][1])}`;
    pts.forEach((p, k) => {
      const q = pts[(k + 1) % N];
      const r = Math.hypot(q[0] - p[0], q[1] - p[1]) * 0.62;
      d += `A${f1(r)} ${f1(r)} 0 0 1 ${f1(q[0])} ${f1(q[1])}`;
    });
    const dir = side === "left" ? -1 : 1;
    const bx = cx + dir * rx * 0.35, by = hh + s * 0.55;
    return d + "Z" + circ(bx, by, s * 0.36) + circ(bx + dir * s * 0.75, by + s * 0.85, s * 0.22);
  }
  const c = side === "left" ? 112 : 68;
  const [x1, y1] = ePt(cx, cy, rx, ry, c - 9), [x2, y2] = ePt(cx, cy, rx, ry, c + 9);
  const tip = [cx + (side === "left" ? -1 : 1) * rx * 0.55, hh + s * 1.3];
  return `M${f1(x2)} ${f1(y2)}A${f1(rx)} ${f1(ry)} 0 1 1 ${f1(x1)} ${f1(y1)}L${f1(tip[0])} ${f1(tip[1])}Z`;
}
const fillFor = t => t === "narration" ? "#fbf7ea" : "#ffffff";
const strokeFor = t => t === "shout" ? 3 : t === "narration" ? 2 : 2.5;

function stripModel(ch) {
  const st = ch.settings, W = st.strip_width;
  let y = 80, insets = 0;
  const panels = ch.panels.map((p, i) => {
    if (i > 0) y += p.scene_change ? st.scene_gap : st.panel_gap;
    const [sw, sh] = st.sizes[p.shape] || st.sizes.square;
    // close-ups are smaller inset panels, alternating sides, like real webtoons vary panel width
    const inset = /close-up/.test(p.shot || "") && p.shape !== "wide";
    const w = inset ? Math.round(W * 0.68) : W;
    const x = inset ? (insets++ % 2 ? W - w - 34 : 34) : 0;
    const m = { i, p, top: y, h: Math.round(w * sh / sw), w, x, inset, v: (p.versions || [])[p.chosen || 0] };
    y += m.h;
    return m;
  });
  const bubbles = [];
  const saved = (ch.layout && ch.layout.bubbles) || {};
  for (const m of panels) {
    const raw = (m.v && m.v.check) || {};
    const swap = x => x === "left" ? "right" : x === "right" ? "left" : x === "top-left" ? "top-right" : x === "top-right" ? "top-left" : x;
    const hint = m.v && m.v.flip ? { speaker_side: swap(raw.speaker_side), free_corner: swap(raw.free_corner) } : raw;
    const dl = m.p.dialogue || [];
    const firstSpeaker = (dl.find(d => ["speech", "shout", "thought"].includes(d.type) && d.speaker) || {}).speaker;
    // the side the first speaker is on (from Gemma's look at the picture), else the empty top corner, else left
    let mainSide = hint.speaker_side === "left" || hint.speaker_side === "right" ? hint.speaker_side
      : hint.free_corner === "top-right" ? "right" : "left";
    const cursor = { left: null, right: null };
    const minY = 10 - m.top;  // never above the top of the strip
    dl.forEach((d, j) => {
      const key = `p${m.i + 1}_b${j + 1}`;
      const b = layoutBubble(d, st.font_size);
      let pos = saved[key], auto = !pos;
      if (!pos) {
        if (d.type === "sfx") pos = { x: m.x + m.w * 0.5 - b.w / 2 + (j % 2 ? 90 : -70), y: m.h * 0.42 };
        else {
          let side = d.type === "narration" ? "left" : (d.speaker && firstSpeaker && d.speaker !== firstSpeaker
            ? (mainSide === "left" ? "right" : "left") : mainSide);
          if (d.type === "narration" && hint.speaker_side === "left") side = "right";
          const pad = d.type === "narration" ? 18 : 30;
          let x = side === "left" ? m.x + pad : m.x + m.w - b.w - pad;
          if (m.inset) x = side === "left" ? Math.min(x, m.x - b.w * 0.25) : Math.max(x, m.x + m.w - b.w * 0.75);
          x = Math.max(8, Math.min(W - b.w - 8, x));
          // first bubble on a side sits mostly in the white space above the panel; later ones stack below it
          const y = cursor[side] ?? Math.max(minY, -b.h * 0.8);
          pos = { x, y };
          cursor[side] = y + b.h * 0.85 + 8;
        }
      }
      bubbles.push({ key, b, m, d, j, pos: { x: pos.x, y: pos.y }, auto });
    });
  }
  return { W, total: y + 160, panels, bubbles };
}

const sideOf = (bb, W) => (bb.pos.x + bb.b.w / 2) < W / 2 ? "left" : "right";

function bubbleEl(bb, W) {
  const b = bb.b;
  const el = h("div", { class: "bubble", style: { left: bb.pos.x + "px", top: (bb.m.top + bb.pos.y) + "px", width: b.w + "px", height: b.h + "px",
    transform: b.type === "sfx" ? "rotate(-7deg)" : "" } });
  if (b.type !== "sfx") {
    const NS = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(NS, "svg");
    svg.setAttribute("width", b.w); svg.setAttribute("height", b.h);
    const path = document.createElementNS(NS, "path");
    path.setAttribute("d", shapePath(b, sideOf(bb, W)));
    path.setAttribute("fill", fillFor(b.type)); path.setAttribute("stroke", "#111");
    path.setAttribute("stroke-width", strokeFor(b.type)); path.setAttribute("stroke-linejoin", "round");
    svg.append(path);
    el.append(svg);
  }
  el.append(h("div", { class: "txt", style: { width: b.w + "px", height: b.h + "px", font: b.font, lineHeight: b.lineH + "px",
    color: b.type === "sfx" ? "#e23b2e" : "#111",
    webkitTextStroke: b.type === "sfx" ? `${Math.round(b.size * 0.2)}px #fff` : "", paintOrder: "stroke fill" } },
  b.lines.map(l => h("div", {}, l))));
  return el;
}

function drawBubble(ctx, bb, W) {
  const b = bb.b;
  ctx.save();
  ctx.translate(bb.pos.x, bb.m.top + bb.pos.y);
  if (b.type === "sfx") { ctx.translate(b.w / 2, b.h / 2); ctx.rotate(-7 * Math.PI / 180); ctx.translate(-b.w / 2, -b.h / 2); }
  else {
    const path = new Path2D(shapePath(b, sideOf(bb, W)));
    ctx.fillStyle = fillFor(b.type); ctx.fill(path);
    ctx.lineWidth = strokeFor(b.type); ctx.strokeStyle = "#111"; ctx.lineJoin = "round"; ctx.stroke(path);
  }
  ctx.font = b.font; ctx.textAlign = "center"; ctx.textBaseline = "middle";
  const top = b.h / 2 - b.lines.length * b.lineH / 2;
  b.lines.forEach((l, i) => {
    const ly = top + b.lineH * (i + 0.5);
    if (b.type === "sfx") {
      ctx.lineWidth = b.size * 0.2 * 2; ctx.strokeStyle = "#fff"; ctx.lineJoin = "round"; ctx.strokeText(l, b.w / 2, ly);
      ctx.fillStyle = "#e23b2e";
    } else ctx.fillStyle = "#111";
    ctx.fillText(l, b.w / 2, ly);
  });
  ctx.restore();
}

const panelUrl = (pid, n, v) => `/files/${pid}/chapters/${pad4(n)}/${v.file}?s=${v.seed}`;

async function readTab(data, rest) {
  const pid = data.project.id;
  const readable = data.chapters.filter(c => c.drawn > 0);
  if (!readable.length) return h("div", { class: "card" }, h("p", { class: "muted" }, "No drawn chapters yet. Use Write & draw first."));
  const n = +(rest[0] || readable[0].number);
  const ch = await api(`/api/projects/${pid}/chapter/${n}`);
  const model = stripModel(ch);
  const W = model.W;
  const strip = h("div", { class: "strip" + (S.edit ? " edit" : ""), style: { width: W + "px", height: model.total + "px" } });

  for (const m of model.panels) {
    if (m.v) strip.append(h("img", { class: "panel" + (m.inset ? " inset" : ""), src: panelUrl(pid, n, m.v), draggable: "false",
      style: { top: m.top + "px", left: m.x + "px", width: m.w + "px", height: m.h + "px", transform: m.v.flip ? "scaleX(-1)" : "" } }));
    else strip.append(h("div", { class: "placeholder", style: { top: m.top + "px", left: m.x + "px", width: m.w + "px", height: m.h + "px" } }, "Not drawn yet"));
    if (S.edit) strip.append(panelTools(pid, n, ch, m));
  }
  const saveLayout = () => {
    const map = {};
    for (const bb of model.bubbles) if (!bb.auto) map[bb.key] = bb.pos;
    return api(`/api/projects/${pid}/chapter/${n}/layout`, { bubbles: map });
  };
  for (const bb of model.bubbles) {
    let el = bubbleEl(bb, W);
    strip.append(el);
    if (!S.edit) continue;
    const wire = node => {
      node.addEventListener("pointerdown", e => {
        e.preventDefault();
        S.dragging = true;
        node.setPointerCapture(e.pointerId);
        const sx = e.clientX, sy = e.clientY, ox = bb.pos.x, oy = bb.pos.y;
        const move = ev => {
          bb.pos.x = Math.round(Math.max(-bb.b.w * 0.3, Math.min(W - bb.b.w * 0.7, ox + ev.clientX - sx)));
          bb.pos.y = Math.round(oy + ev.clientY - sy);
          node.style.left = bb.pos.x + "px";
          node.style.top = (bb.m.top + bb.pos.y) + "px";
        };
        const up = async () => {
          node.removeEventListener("pointermove", move);
          node.removeEventListener("pointerup", up);
          S.dragging = false;
          if (bb.pos.x !== ox || bb.pos.y !== oy) {
            bb.auto = false;
            const fresh = bubbleEl(bb, W);  // redraw so the tail points the right way
            node.replaceWith(fresh); wire(fresh);
            await saveLayout().catch(e2 => toast(e2.message, true));
          }
        };
        node.addEventListener("pointermove", move);
        node.addEventListener("pointerup", up);
      });
      node.addEventListener("dblclick", () => editBubbles(pid, n, ch, bb.m.i));
    };
    wire(el);
  }

  const idx = readable.findIndex(c => c.number === n);
  const prev = readable[idx - 1], next = readable[idx + 1];
  const pick = select(readable.map(c => [String(c.number), `Chapter ${c.number}${c.drawn < c.panels ? " (partly drawn)" : ""}`]), String(n));
  pick.onchange = () => { location.hash = `#/p/${pid}/read/${pick.value}`; };
  const editBox = h("input", { type: "checkbox", checked: S.edit, onchange: e => { S.edit = e.target.checked; route(true); } });

  return h("div", {},
    h("div", { class: "reader-tools row" }, pick,
      h("label", { class: "inline" }, editBox, "Edit (drag bubbles, double-click to change words, redo panels)"),
      h("div", { class: "spacer" }),
      S.edit ? h("button", { onclick: async () => {
        await act(() => api(`/api/projects/${pid}/chapter/${n}/layout`, { bubbles: {} }), "Bubbles back to automatic places");
        route(true);
      } }, "Reset bubbles") : null,
      h("button", { onclick: () => exportStrip(pid, n, model) }, "Save as images")),
    h("h2", { style: { textAlign: "center", margin: "6px 0 16px" } }, `Chapter ${n}${ch.title ? ": " + ch.title : ""}`),
    h("div", { class: "stripwrap" }, strip),
    h("div", { class: "chapnav" },
      prev ? h("a", { class: "btn", href: `#/p/${pid}/read/${prev.number}` }, "← Chapter " + prev.number) : null,
      next ? h("a", { class: "btn", href: `#/p/${pid}/read/${next.number}`, onclick: () => setTimeout(() => window.scrollTo(0, 0), 50) }, "Chapter " + next.number + " →") : null));
}

function panelTools(pid, n, ch, m) {
  const p = m.p, vs = p.versions || [], cur = p.chosen || 0, chk = m.v && m.v.check;
  const choose = v => act(() => api(`/api/projects/${pid}/chapter/${n}/choose`, { panel: m.i, version: v })).then(() => route(true));
  return h("div", { class: "ptools", style: { top: (m.top + 8) + "px", right: (ch.settings.strip_width - m.x - m.w + 10) + "px" } },
    chk && chk.ok === false ? h("span", { class: "flag", title: chk.problem || "" },
      chk.has_text ? "⚠ text in picture" : chk.facing_ok === false ? "⚠ facing the wrong way?" : "⚠ may not match") : null,
    m.v ? h("button", { title: "Mirror the picture left-right. Also mirrors scars, hands and writing on clothes.",
      onclick: () => act(() => api(`/api/projects/${pid}/chapter/${n}/flip`, { panel: m.i })).then(() => route(true)) },
      m.v.flip ? "Unflip" : "Flip") : null,
    vs.length > 1 ? h("button", { disabled: cur === 0, onclick: () => choose(cur - 1) }, "◀") : null,
    vs.length > 1 ? h("span", { class: "small" }, `${cur + 1}/${vs.length}`) : null,
    vs.length > 1 ? h("button", { disabled: cur === vs.length - 1, onclick: () => choose(cur + 1) }, "▶") : null,
    h("button", { onclick: () => queueJob(pid, "redo", { chapter: n, panel: m.i }, `Redrawing panel ${m.i + 1}…`) }, "Redo"),
    h("button", { onclick: async () => {
      const note = h("textarea", { rows: 3, placeholder: "What should change? e.g. he holds the sword in his right hand; night, not day" });
      const v = await modal(`Redo panel ${m.i + 1} with a note`, note, [["Redo", () => note.value]]);
      if (v !== null) queueJob(pid, "redo", { chapter: n, panel: m.i, change: v }, `Redrawing panel ${m.i + 1}…`);
    } }, "Redo with note"),
    h("button", { onclick: () => editBubbles(pid, n, ch, m.i) }, "Words"));
}

async function editBubbles(pid, n, ch, i) {
  const rows = (ch.panels[i].dialogue || []).map(d => ({ ...d }));
  const box = h("div", {});
  const draw = () => box.replaceChildren(...rows.map((d, j) => h("div", { class: "card tight", style: { background: "var(--panel2)", marginBottom: "8px" } },
    h("div", { class: "row" },
      h("select", { onchange: e => { d.type = e.target.value; } }, ["speech", "thought", "shout", "narration", "sfx"].map(t => h("option", { value: t, selected: t === d.type }, t))),
      h("input", { type: "text", value: d.speaker || "", placeholder: "speaker", style: { flex: 1 }, oninput: e => { d.speaker = e.target.value; } }),
      h("button", { class: "mini danger", onclick: () => { rows.splice(j, 1); draw(); } }, "Remove")),
    h("textarea", { rows: 2, value: d.text, style: { marginTop: "6px" }, oninput: e => { d.text = e.target.value; } }))),
  rows.length < 3 ? h("button", { onclick: () => { rows.push({ type: "speech", speaker: "", text: "" }); draw(); } }, "+ Add bubble") : h("div", { class: "muted small" }, "3 bubbles is the most per panel."));
  draw();
  const ok = await modal(`Panel ${i + 1}: words`, box, [["Save", () => true]]);
  if (!ok) return;
  await act(() => api(`/api/projects/${pid}/chapter/${n}/edit`, { panel: i, dialogue: rows.filter(d => d.text.trim()) }), "Saved");
  const layout = { ...((ch.layout && ch.layout.bubbles) || {}) };
  for (const k of Object.keys(layout)) if (k.startsWith(`p${i + 1}_`)) delete layout[k];
  await api(`/api/projects/${pid}/chapter/${n}/layout`, { bubbles: layout });
  route(true);
}

function loadImg(src) {
  return new Promise(res => { const im = new Image(); im.onload = () => res(im); im.onerror = () => res(null); im.src = src; });
}

async function exportStrip(pid, n, model) {
  const SLICE = 1280;  // WEBTOON upload size: 800 x 1280 per image
  const parts = Math.ceil(model.total / SLICE);
  toast("Saving…");
  const imgs = await Promise.all(model.panels.map(m => m.v ? loadImg(panelUrl(pid, n, m.v)) : null));
  let folder = "";
  for (let k = 0; k < parts; k++) {
    const c = document.createElement("canvas");
    c.width = model.W; c.height = Math.min(SLICE, model.total - k * SLICE);
    const ctx = c.getContext("2d");
    ctx.fillStyle = "#fff"; ctx.fillRect(0, 0, c.width, c.height);
    ctx.translate(0, -k * SLICE);
    model.panels.forEach((m, i) => {
      if (imgs[i] && m.v.flip) { ctx.save(); ctx.translate(m.x + m.w, 0); ctx.scale(-1, 1); ctx.drawImage(imgs[i], 0, m.top, m.w, m.h); ctx.restore(); }
      else if (imgs[i]) ctx.drawImage(imgs[i], m.x, m.top, m.w, m.h);
      else { ctx.fillStyle = "#e9e7e2"; ctx.fillRect(m.x, m.top, m.w, m.h); }
      if (m.inset) { ctx.lineWidth = 3; ctx.strokeStyle = "#111"; ctx.strokeRect(m.x + 1.5, m.top + 1.5, m.w - 3, m.h - 3); }
    });
    model.bubbles.forEach(bb => drawBubble(ctx, bb, model.W));
    const r = await api(`/api/projects/${pid}/chapter/${n}/export`, { index: k, total: parts, data: c.toDataURL("image/png") });
    folder = r.folder;
  }
  toast(`Saved ${parts} images to ${folder}`);
}

/* ---------------- story (spoilers) */
async function storyTab(data) {
  const pid = data.project.id;
  if (!S.spoilers[pid]) {
    return h("div", { class: "card spoiler-gate" }, h("h2", {}, "This tab shows the story itself"),
      h("p", { class: "muted" }, "The arc plan, chapter summaries, character states, plot threads and the full novel text. It will spoil what you haven't read yet."),
      h("button", { class: "primary", onclick: () => { S.spoilers[pid] = true; route(true); } }, "Show it anyway"));
  }
  const sp = await api(`/api/projects/${pid}/spoilers`);
  const mem = sp.memory;
  const loadText = async (det, n) => {
    if (det.dataset.loaded) return;
    det.dataset.loaded = "1";
    const { text } = await api(`/api/projects/${pid}/text/${n}`);
    det.append(h("div", { class: "prose" }, text));
  };
  const rewindSel = select(sp.snapshots.map(s => [String(s), s === 0 ? "Before chapter 1 (start over)" : `After chapter ${s}`]),
    String(sp.snapshots[sp.snapshots.length - 1] ?? ""));
  return h("div", {},
    h("div", { class: "card" }, h("h2", {}, "Current arc: " + (mem.outline.arc_title || "—")),
      h("p", {}, mem.outline.arc_goal || ""),
      h("details", {}, h("summary", {}, "Planned chapter beats"),
        Object.entries(mem.outline.beats || {}).sort((a, b) => a[0] - b[0]).map(([k, v]) => h("p", { class: "small" }, h("b", {}, `Ch ${k}: `), v)))),
    h("div", { class: "card" }, h("h2", {}, "Chapters"),
      sp.chapters.map(c => {
        const det = h("details", { ontoggle: e => e.target.open && loadText(e.target, c.number) },
          h("summary", {}, `Chapter ${c.number}: ${c.title || "…"}`, h("span", { class: "muted small" }, c.words ? ` · ${c.words} words` : "")),
          mem.summaries[String(c.number)] ? h("p", { class: "small muted" }, mem.summaries[String(c.number)]) : null);
        return det;
      }),
      mem.arcs.length ? h("div", {}, h("h3", { style: { marginTop: "14px" } }, "Condensed arcs"),
        mem.arcs.map(a => h("p", { class: "small" }, h("b", {}, `Ch ${a.from}–${a.to}: `), a.summary))) : null),
    h("div", { class: "card" }, h("h2", {}, "Characters now"),
      sp.characters.map(c => h("div", { style: { marginBottom: "10px" } },
        h("b", {}, c.name), c.origin === "story" ? h("span", { class: "pill", style: { marginLeft: "8px" } }, `added in ch ${c.first_chapter}`) : null,
        c.role ? h("span", { class: "muted" }, " · " + c.role) : null,
        c.state ? h("div", { class: "small" }, c.state) : null,
        c.origin === "story" && c.appearance ? h("div", { class: "small muted" }, "Look: " + c.appearance) : null))),
    h("div", { class: "card" }, h("h2", {}, "Plot threads"),
      mem.threads.length ? mem.threads.map(t => h("div", { class: "small", style: { marginBottom: "4px" } },
        h("span", { class: "pill " + (t.resolved ? "good" : "warn") }, t.resolved ? `closed ch ${t.resolved}` : `open since ch ${t.opened}`), " ", t.text))
        : h("p", { class: "muted" }, "None yet.")),
    h("div", { class: "card", style: { borderColor: "#5a2a2a" } }, h("h2", {}, "Rewind"),
      h("p", { class: "muted small" }, "Deletes every chapter after the point you pick (text and pictures) and puts the story memory back the way it was then. Use it if the story went somewhere you don't like."),
      sp.snapshots.length ? h("div", { class: "row" }, rewindSel, h("button", { class: "danger", onclick: async () => {
        const ok = await modal("Rewind the story?", h("p", {}, "The deleted chapters can't be brought back."), [["Rewind", () => true, "danger"]]);
        if (ok) { await act(() => api(`/api/projects/${pid}/rewind`, { after: +rewindSel.value }), "Rewound"); route(true); }
      } }, "Rewind")) : h("p", { class: "muted small" }, "Nothing to rewind yet.")));
}

/* ------------------------------------------------------------------ start */
route(false);
poll();
