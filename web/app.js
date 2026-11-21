// Vyru page. Plain JavaScript, no outside libraries; everything stays on this PC.
"use strict";

const state = { screen: "home", plan: null, templateHint: null, templates: [], status: null, jobs: [] };
const $ = (id) => document.getElementById(id);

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
  const c = $("content"); c.replaceChildren();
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
  c.append(h("section", { class: "card" }, h("h3", {}, "Waiting for you"),
    waiting.length ? h("ul", { class: "list" }, waiting.map(jobRow)) : h("p", { class: "muted" }, "Nothing is waiting.")));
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
    h("img", { class: "thumb", src: `/api/library/${i.id}/image`, alt: "Picture waiting for review", loading: "lazy" }),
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
  } else {
    opts.append(h("span", { class: "muted small" }, "Pick it from the Library — the picker arrives with that part of the build."));
  }
  if (q.reason === "guess") opts.append(h("button", { class: "btn ghost", onclick: async () => { state.plan = await api("guide/confirm", { plan: p.id, key: q.key }); renderPlan(); } }, "Keep Gemma's guess"));
  opts.append(h("button", { class: "btn ghost", onclick: () => send({ you_choose: true }) }, "You choose"));
  row.append(opts);
  return row;
}

async function approve(overnight) {
  const res = await api("guide/approve", { plan: state.plan.id, start_now: !overnight, overnight });
  state.plan = null; toast(overnight ? "Queued for the overnight window." : "Started — follow it in the Queue.");
  await refreshJobs(); show("queue");
  return res;
}

// ------------------------------------------------------------------ Queue
function jobRow(j) {
  const bar = h("div", { class: "bar" }, h("span"));
  bar.firstChild.style.width = Math.round((j.progress || 0) * 100) + "%";
  const act = (verb) => async () => { await api(`jobs/${j.id}/${verb}`, {}); refreshJobs(); };
  const buttons = [];
  if (["waiting", "paused", "stopped", "failed"].includes(j.state)) buttons.push(h("button", { class: "btn primary", onclick: act("start") }, j.state === "failed" ? "Retry" : "Start"));
  if (["running", "queued"].includes(j.state)) buttons.push(h("button", { class: "btn", onclick: act("pause") }, "Pause"));
  if (["running", "queued", "waiting", "paused"].includes(j.state)) buttons.push(h("button", { class: "btn ghost", onclick: act("stop") }, "Stop"));
  const led = { running: "good", failed: "bad", waiting: "warn", paused: "warn" }[j.state] || "";
  return h("li", {}, h("span", { class: "led " + led }), h("div", { class: "grow" }, h("div", {}, j.title),
    h("div", { class: "muted small" }, `${j.state} · ${j.weight}`), j.error_plain ? h("div", { class: "bad small" }, j.error_plain) : null),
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

function libraryScreen(c) {
  const q = h("input", { "aria-label": "Search the library", placeholder: "Search characters, styles, materials, results…" });
  const kind = h("select", { "aria-label": "Kind" }, ["", "character", "style_kit", "material", "place", "voice", "pose", "result"].map((k) => h("option", { value: k }, k ? k.replace("_", " ") : "Everything")));
  const list = h("ul", { class: "list" });
  const run = async () => {
    const items = await api(`library?q=${encodeURIComponent(q.value)}&kind=${kind.value}`);
    const reject = (id) => async () => { await api(`library/${id}/reject`, {}); toast("Back in the review tray on Home."); run(); };
    list.replaceChildren(...(items.length ? items.map((i) => h("li", {},
      i.kind === "result" && (i.files.image || []).length ? h("img", { class: "thumb", src: `/api/library/${i.id}/image`, alt: "", loading: "lazy" }) : null,
      h("div", { class: "grow" }, h("div", {}, i.name), h("div", { class: "muted small" }, `${i.kind.replace("_", " ")} · v${i.version}${i.locked ? " · locked" : ""}${i.tags.includes("review") ? " · in the review tray" : ""}`)),
      i.kind === "result" && !i.tags.includes("review") ? h("button", { class: "btn ghost", onclick: reject(i.id), title: "Not right after all: back to the review tray" }, "Reject") : null)) : [h("li", { class: "muted" }, "Nothing here yet.")]));
  };
  q.addEventListener("input", run); kind.addEventListener("change", run);
  c.append(h("section", { class: "card" }, h("div", { class: "row" }, h("label", { class: "cmdbox" }, q), kind), list));
  run();
}

function helpScreen(c) {
  const q = h("input", { "aria-label": "Ask about Vyru", placeholder: "Ask about any screen, block, template or setting" });
  const out = h("div", { class: "card" });
  q.addEventListener("keydown", async (e) => { if (e.key !== "Enter") return;
    const res = await api("help?q=" + encodeURIComponent(q.value));
    out.replaceChildren(...(res.sections.length ? res.sections.map((s) => h("pre", { class: "log" }, s)) : [h("p", { class: "muted" }, "Nothing found in the docs.")])); });
  c.append(h("section", { class: "card" }, h("label", { class: "cmdbox" }, q)), out);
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
  c.append(services, installed, check, settings);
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

const SCREENS = { home: homeScreen, queue: queueScreen, templates: templatesScreen, library: libraryScreen,
  help: helpScreen, system: systemScreen, later: laterScreen };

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
  let jobTimer;
  es.onmessage = (m) => {
    const ev = JSON.parse(m.data);
    if (ev.type === "gpu") updateGpu(ev.data);
    else if (ev.type === "settings") refreshStatus();
    else if (ev.type.startsWith("job:")) { clearTimeout(jobTimer); jobTimer = setTimeout(refreshJobs, 250); }
    else if (ev.type === "paused" || ev.type === "resumed") refreshStatus();
  };
}

document.addEventListener("DOMContentLoaded", async () => {
  document.querySelectorAll(".ri").forEach((b) => b.addEventListener("click", () => show(b.dataset.screen)));
  $("theme").addEventListener("click", () => api("action", { action: "set_theme", params: { value: document.documentElement.classList.contains("light") ? "dark" : "light" } }));
  $("mode-simple").addEventListener("click", () => api("action", { action: "set_mode", params: { value: "simple" } }));
  $("mode-advanced").addEventListener("click", () => api("action", { action: "set_mode", params: { value: "advanced" } }));
  $("pause-all").addEventListener("click", async () => { await api("pause-all", {}); refreshStatus(); toast("Everything is paused and the card is free."); });
  state.templates = await api("templates").catch(() => []);
  await Promise.all([refreshStatus().catch(() => {}), refreshJobs().catch(() => {})]);
  show("home");
  listen();
});
