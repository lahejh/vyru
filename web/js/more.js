// Jobs, Starting points, Settings and Help (More screens review, 23 Nov 2026): no More menu; plain places, plain words.
"use strict";

// ------------------------------------------------------------------ Jobs
function jobRow(j) {
  const running = j.state === "running";
  const busy = running && !(j.progress > 0);
  const act = (verb) => async () => { await api(`jobs/${j.id}/${verb}`, {}); refreshJobs(); };
  const tonight = j.state === "waiting" && j.overnight;
  const b = [];
  if (j.state === "waiting" && !tonight) b.push(h("button", { class: "btn", onclick: act("start") }, "Start now"), h("button", { class: "btn ghost", onclick: act("tonight") }, `Run overnight (from ${tonightAt()})`));
  if (tonight) b.push(h("button", { class: "btn", onclick: act("start") }, "Start now"));
  if (["queued", "waiting"].includes(j.state)) b.push(h("button", { class: "btn ghost", onclick: act("next") }, "Do this next"));
  if (j.state === "paused") b.push(h("button", { class: "btn", onclick: act("start") }, "Carry on"));
  if (["failed", "stopped"].includes(j.state)) b.push(h("button", { class: "btn", onclick: act("start") }, "Try again"), h("button", { class: "btn ghost", onclick: act("dismiss") }, "Dismiss"));
  if (["running", "queued"].includes(j.state)) b.push(h("button", { class: "btn ghost", onclick: act("pause") }, "Pause"));
  if (running && j.weight === "heavy") b.push(h("button", { class: "btn ghost", onclick: act("tonight"), title: "Stops at the next safe point and carries on overnight" }, "Move to overnight"));
  if (["running", "queued", "waiting", "paused"].includes(j.state)) b.push(h("button", { class: "btn ghost", onclick: act("stop") }, "Cancel"));
  if (j.state === "done" && (j.items || []).length) b.push(h("button", { class: "btn", onclick: () => openItem(j.items[j.items.length - 1]) }, j.items.length > 1 ? "See the results" : "See the result"));
  if (j.state === "done" && j.made_gone) b.push(h("span", { class: "muted small" }, "You deleted what it made"));
  const status = { running: ["good", "Running"], queued: ["", "Up next"], waiting: ["warn", tonight ? "Overnight" : "Needs a yes"], paused: ["warn", "Paused"],
    failed: ["bad", "Didn't finish"], stopped: ["", "Cancelled"], done: ["good", "Done"], dismissed: ["", "Dismissed"] }[j.state] || ["", j.state];
  const meta = [];
  if (running && j.note) meta.push(friendly(j.note));
  if (running && j.steps_total > 1) meta.push(`step ${Math.min(j.current_step + 1, j.steps_total)} of ${j.steps_total}${j.step_name ? ": " + j.step_name : ""}`);
  if (tonight) meta.push(`starts at ${tonightAt()}, stops by ${hhmm(state.status && state.status.overnight ? state.status.overnight[1] : "07:00")}`);
  if (j.state === "waiting" && !tonight) meta.push("a long job: it starts when you say so");
  if (j.state === "queued") meta.push(jobLine(j));
  if (j.state === "done") meta.push(`finished ${timeText(j.updated)}`);
  const thumb = j.cover ? h("img", { class: "jobthumb", src: j.cover, alt: "", loading: "lazy", draggable: "false", onerror: (e) => e.target.replaceWith(h("span", { class: "jobthumb" })) }) : h("span", { class: "jobthumb" });
  return h("li", { "data-id": j.id, "data-sig": `${j.note || ""}${j.state}|${Math.round((j.progress || 0) * 100)}|${j.step_name}|${(j.items || []).length}|${j.error_plain || ""}` },
    h("span", { class: "status " + status[0] }, status[1]),
    h("div", { class: "grow row" }, thumb, h("div", { class: "grow" }, h("div", {}, j.title, j.project_name ? h("span", { class: "projchip" }, j.project_name) : null), meta.length || (running && j.started) ? h("div", { class: "muted small" }, meta.join(" · "),
        running && j.started ? h("span", { class: "live-timer", "data-started": j.started, "data-progress": j.progress || 0 }, (meta.length ? " · " : "") + liveTime(j.started, j.progress)) : null) : null,
      j.error_plain ? h("div", { class: "bad small" }, friendly(j.error_plain), " ", startButton(friendly(j.error_plain), j.error_code)) : null)),
    running || j.state === "queued" ? (() => { const bar = h("div", { class: busy ? "bar busy" : "bar", role: "progressbar", "aria-label": "Progress" }, h("span"));
      if (!busy) bar.firstChild.style.width = Math.round((j.progress || 0) * 100) + "%"; return bar; })() : h("span", { class: "barspace" }),
    h("div", { class: "acts" }, ...b));
}
// what needs you first, then what's running and next; finished jobs by project, today open, older folded
const JOB_GROUPS = [["Waiting for you", (j) => ["paused", "failed"].includes(j.state) || (j.state === "waiting" && !j.overnight)],
  ["Running", (j) => j.state === "running"], ["Up next", (j) => j.state === "queued"],
  ["Overnight", (j) => j.state === "waiting" && !!j.overnight]];

SCREENS.jobs = (c) => {
  const box = h("div", { class: "screen" });
  const older = h("div");
  c.append(h("div", { class: "pagehead" }, h("h2", {}, "Jobs"), h("button", { class: "btn ghost", onclick: () => pauseAll(!userPaused()) }, userPaused() ? "Resume" : "Pause everything")),
    h("div", { class: "jobscard" }, cardRow()), h("section", { class: "card" }, h("p", { class: "muted small" }, "One job uses your computer's full power at a time; games and heat pause it."), box), older);
  const draw = () => {
    const shown = JOB_GROUPS.map(([n, t]) => [n, state.jobs.filter(t)]).filter(([, l]) => l.length);
    const day = Date.now() / 1000 - 86400;
    const today = state.jobs.filter((j) => ["done", "stopped"].includes(j.state) && j.updated > day && !j.project_gone);
    const byProject = new Map();
    for (const j of today) { const k = j.project_name || "My stuff"; if (!byProject.has(k)) byProject.set(k, []); byProject.get(k).push(j); }
    box.replaceChildren(...(shown.length ? shown.map(([n, l]) => h("div", { class: "qgroup" }, h("h4", {}, `${n} (${l.length})`), h("ul", { class: "list jobs" }, l.map(jobRow))))
      : [h("p", { class: "muted" }, "Nothing running or waiting.")]),
      today.length ? h("div", { class: "qgroup" }, h("h4", {}, `Finished today (${today.length})`),
        [...byProject.entries()].map(([name, l], k) => h("details", { class: "jobgroup", open: k === 0 && byProject.size < 4 ? true : null },
          h("summary", {}, `${name} (${l.length})`), h("ul", { class: "list jobs" }, l.map(jobRow))))) : null);
    const old = state.jobs.filter((j) => ["done", "stopped", "dismissed"].includes(j.state) && j.updated <= day && !j.project_gone);
    older.replaceChildren(old.length ? details(`Older jobs (${old.length})`, h("ul", { class: "list jobs" }, old.slice(0, 100).map(jobRow))) : "");
  };
  onJobsChanged = () => { if (state.screen === "jobs") draw(); };
  refreshJobs();   // drawn fresh: a project you just deleted takes its jobs with it
  api("summary").then((s) => c.append(h("section", { class: "card" }, h("h3", {}, `Overnight summary · since ${timeText(s.since)}`),
    h("p", {}, `${s.finished} finished · ${s.failed.length} didn't finish · ${s.waiting_for_you.length} waiting for you · ${plural(s.heat_pauses, "pause", "pauses")} because your computer was hot`),
    s.dust_warning ? h("p", { class: "warn" }, "Your computer keeps reaching its temperature limit — that usually means dust or poor airflow.") : null))).catch(() => {});
};

// ------------------------------------------------------------------ Starting points (Home's +)
SCREENS.starts = async (c) => {
  const d = await api("starts");
  const q = h("input", { "aria-label": "Find a starting point", placeholder: "Find a starting point, for example comic, voice, room" });
  const body = h("div", { class: "screen" });
  const use = (s) => { state.home = { ...(state.home || {}), type: s.type || "Picture", template: s.template || null, chosen: {} }; show("home");
    setTimeout(() => { if (s.text) { $("cmd").value = s.text; $("cmd").fit && $("cmd").fit(); } $("cmd").focus(); }, 0); };
  const card = (s) => { const pic = h("img", { class: "tpic-ex", src: s.example || "", alt: "", loading: "lazy", onerror: () => pic.remove() });
    return h("div", { class: "tcard" }, h("button", { class: "tcardbtn", onclick: () => use(s) }, s.example ? pic : null, h("strong", {}, s.name),
      h("span", { class: "muted small" }, s.line), h("span", { class: "muted small" }, s.estimate_s ? minutes(s.estimate_s) : "")),
      s.needs_download ? h("button", { class: "btn ghost small", onclick: () => show("settings", { model: s.needs_download }) }, "Needs a download · See what it needs") : null,
      s.mine ? h("button", { class: "linkbtn small", onclick: async () => { await api("starts/remove", { id: s.id }); show("starts"); } }, "Remove") : null); };
  const draw = () => {
    const w = q.value.toLowerCase().split(/\s+/).filter(Boolean);
    const match = (s) => w.every((x) => `${s.name} ${s.line} ${s.group}`.toLowerCase().includes(x));
    const mine = d.mine.filter(match);
    const groups = {};
    d.all.filter(match).forEach((s) => (groups[s.group] = groups[s.group] || []).push(s));
    body.replaceChildren(mine.length ? h("section", { class: "card" }, h("h3", {}, "Mine"), h("div", { class: "grid" }, mine.map(card))) : null,
      ...Object.entries(groups).map(([g, l]) => h("section", { class: "card" }, h("h3", {}, g), h("div", { class: "grid" }, l.map(card)))));
  };
  q.addEventListener("input", draw);
  c.append(h("section", { class: "card" }, h("label", { class: "cmdbox" }, q), h("p", { class: "muted small" }, "Pick one, then say what you want in your own words. Save your own from any result or plan.")), body);
  draw();
};

// ------------------------------------------------------------------ Settings: everyday first, technical numbers folded at the bottom
const EVERYDAY = ["theme", "text_size", "overnight_start", "overnight_end", "game_pause", "game_resume"];
const TECHNICAL = ["max_redraws", "question_level", "temp_pause_c", "temp_resume_c", "temp_sustain_s", "check_device", "update_check", "internet_allowed",
  "low_space_gb", "guide_model", "comfy_output_dir", "blender_exe", "aitoolkit_dir", "aitoolkit_python"];

function settingsForm(meta, values, keys) {
  const form = h("div", { class: "fields" });
  meta.filter((m) => keys.includes(m.key)).sort((a, b) => keys.indexOf(a.key) - keys.indexOf(b.key)).forEach((m) => {
    const v = values[m.key];
    let input;
    if (m.choices.length) input = h("select", { name: m.key }, m.choices.map((ch) => h("option", { value: ch, selected: ch === v }, cap(ch))));
    else if (typeof v === "boolean") input = h("select", { name: m.key }, h("option", { value: "true", selected: v }, "On"), h("option", { value: "false", selected: !v }, "Off"));
    else if (/^\d\d:\d\d$/.test(String(v))) input = h("input", { name: m.key, type: "time", value: v, "aria-label": m.label });
    else input = h("input", { name: m.key, value: v, type: typeof v === "number" ? "number" : "text" });
    form.append(h("label", { class: "field" }, h("strong", {}, m.label), input, h("span", { class: "muted small" }, m.help)));
  });
  const save = async () => {
    const changes = {};
    form.querySelectorAll("[name]").forEach((el) => { const v = values[el.name];
      changes[el.name] = typeof v === "number" ? Number(el.value) : typeof v === "boolean" ? el.value === "true" : el.value; });
    await api("settings", { changes }); toast("Saved."); refreshStatus(); applyTextSize(changes.text_size);
  };
  return [form, h("div", { class: "row" }, h("button", { class: "btn primary", onclick: save }, "Save"))];
}
function applyTextSize(size) { if (size) document.documentElement.dataset.text = size; }

SCREENS.settings = async (c, arg) => {
  const line = h("section", { class: "card statusline" }, h("p", { class: "muted" }, "Checking…"));
  const everyday = h("section", { class: "card" }, h("h3", {}, "Everyday"));
  const games = h("section", { class: "card", id: "games-card" }, h("h3", {}, "Games"));
  const programs = h("section", { class: "card" }, h("h3", {}, "Programs Vyru works with"));
  const storage = h("section", { class: "card", id: "storage" }, h("h3", {}, "Space"));
  const models = h("section", { class: "card", id: "models" }, h("h3", {}, "Models"));
  const training = h("section", { class: "card", id: "training" }, h("h3", {}, "Teaching faces (training)"));
  const sketch = h("section", { class: "card" }, h("h3", {}, "SketchUp"));
  const backups = h("section", { class: "card" }, h("h3", {}, "Backups"));
  const check = h("section", { class: "card" }, h("h3", {}, "Check that Vyru works"));
  const tech = h("div");
  c.append(line, everyday, games, programs, storage, models, training, sketch, backups, check, tech);
  const { values, meta } = await api("settings");
  everyday.append(...settingsForm(meta, values, EVERYDAY));
  tech.append(details("Technical settings", ...settingsForm(meta, values, TECHNICAL)));
  gamesCard(games);
  const services = await api("services").catch(() => ({}));
  const NAMES = { comfyui: ["The part that makes pictures and videos", "Comfy Desktop"], ollama: ["The part that runs Gemma", "Ollama"] };
  const down = Object.entries(services).filter(([, up]) => !up);
  line.replaceChildren(h("p", { class: down.length ? "warn" : "ok" }, down.length ? `${down.map(([k]) => NAMES[k] ? NAMES[k][0] : k).join(" and ")} isn't running.` : "Everything is running."));
  programs.append(h("ul", { class: "list" }, Object.entries(services).map(([k, up]) => h("li", {}, h("span", { class: "status " + (up ? "good" : "bad") }, up ? "Running" : "Not running"),
    h("div", { class: "grow" }, NAMES[k] ? NAMES[k][0] : k, h("div", { class: "muted small" }, NAMES[k] ? NAMES[k][1] : "")),
    up ? null : h("button", { class: "btn", onclick: async () => { const r = await api("services/start", { name: k }); toast(r.started ? "Starting it — this can take a minute." : r.note); } }, "Start it")))));
  storageCard(storage);
  modelsCard(models, arg && arg.model);
  trainingCard(training);
  sketchupCard(sketch);
  backupCard(backups);
  check.append(h("p", { class: "muted small" }, "Vyru's own tests with stand-ins (a few minutes). Nothing of yours is touched."),
    h("div", { class: "row" }, h("button", { class: "btn", onclick: async () => { await api("selfcheck", {}); toast("Checking — the answer appears here when it's done.");
      const poll = async () => { const r = await api("selfcheck/latest"); if (r.summary) check.querySelector(".answer").textContent = r.summary; else setTimeout(poll, 5000); }; setTimeout(poll, 8000); } }, "Check now"),
      h("span", { class: "answer small" })),
    details("Save a problem report", h("p", { class: "muted small" }, "A file on this PC with Vyru's technical log, versions and settings — never your stories, pictures or what you typed. You decide who gets it."),
      h("button", { class: "btn ghost", onclick: async () => { const r = await api("problem-report", {}); toast("Saved.", { action: { label: "Show in folder", run: () => openFolder(r.path) } }); } }, "Save a problem report")));
  if (arg === "training") training.scrollIntoView();
  if (arg && arg.model) models.scrollIntoView();
};

async function gamesCard(box) {
  const g = await api("games");
  const set = async (body) => { await api("games", body); toast("Saved."); gamesCard(box); refreshStatus(); };
  const mark = (name, counts) => h("button", { class: "btn ghost", onclick: () => set({ name, counts }) }, counts === true ? "This is a game" : counts === false ? "This isn't a game" : "Let Vyru decide");
  const add = h("input", { "aria-label": "Program name", placeholder: "Program name, for example mygame.exe" });
  const choices = [...g.my_games.map((n) => [n, true]), ...g.not_games.map((n) => [n, false])];
  box.replaceChildren(h("h3", {}, "Games"),
    h("p", { class: "muted small" }, "When a game starts, Vyru stops at the next safe point so the game runs smoothly, then carries on."),
    g.programs.length ? h("ul", { class: "list" }, g.programs.map((p) => h("li", {}, h("span", { class: "status " + (p.counts ? "warn" : "") }, p.counts ? "A game" : "Not a game"),
      h("div", { class: "grow" }, h("div", {}, p.name), h("div", { class: "muted small" }, p.why)), mark(p.name, !p.counts)))) : h("p", { class: "muted small" }, "No other program is using your computer's full power now."),
    choices.length ? h("ul", { class: "list" }, choices.map(([n, counts]) => h("li", {}, h("span", { class: "status " + (counts ? "warn" : "") }, counts ? "You said: a game" : "You said: not a game"), h("div", { class: "grow" }, n), mark(n, null)))) : null,
    h("div", { class: "row" }, add, h("button", { class: "btn ghost", onclick: () => add.value.trim() ? set({ name: add.value.trim(), counts: true }) : add.focus() }, "This is a game"),
      h("button", { class: "btn ghost", onclick: () => add.value.trim() ? set({ name: add.value.trim(), counts: false }) : add.focus() }, "This isn't a game")));
}

async function storageCard(box) {
  const s = await api("storage");
  const total = s.disk_total || 1;
  const seg = (bytes, cls, label) => { const el = h("span", { class: "seg " + cls, title: `${label}: ${gb(bytes)}` }); el.style.width = Math.max(0.5, 100 * bytes / total) + "%"; return el; };
  const other = Math.max(0, total - s.disk_free - s.vyru);
  const list = [["previews", "Light copies of big videos", s.previews], ["bin", `Recently deleted (${s.bin_count})`, s.bin], ["working", "Vyru's old working files", null],
    ["versions", "Versions you didn't pick", null]];
  const ticks = list.map(([k, label, bytes]) => { const cb = h("input", { type: "checkbox", value: k, checked: k !== "versions" || null });
    return h("label", { class: "row small" }, cb, label, bytes != null ? h("span", { class: "muted" }, ` · ${gb(bytes)}`) : null); });
  box.replaceChildren(h("h3", {}, "Space"),
    h("div", { class: "spacebar", role: "img", "aria-label": `Vyru uses ${gb(s.vyru)}; ${gb(s.disk_free)} free` }, seg(s.vyru, "vyru", "Vyru"), seg(other, "other", "Other files"), seg(s.disk_free, "free", "Free")),
    h("p", { class: "small" }, `Vyru ${gb(s.vyru)} (projects ${gb(s.projects)}) · ${gb(s.disk_free)} free`),
    h("h4", {}, "Free up"), ...ticks,
    h("div", { class: "row" }, h("button", { class: "btn", onclick: async () => {
      const what = ticks.map((t) => t.querySelector("input")).filter((x) => x.checked).map((x) => x.value);
      if (!what.length) return;
      if (!(await ask("Free up space?", "What you left ticked is deleted for good.", "Free it up", { danger: true }))) return;
      const r = await api("cleanup/free-up", { what }); toast(`Freed ${gb(r.freed)}.`); storageCard(box); } }, "Free up"),
      h("button", { class: "btn ghost", onclick: () => show("bin") }, "Open Recently deleted")),
    s.biggest.length ? [h("h4", {}, "Biggest projects"), h("ul", { class: "list" }, s.biggest.map((p) => h("li", {}, h("div", { class: "grow" }, p.name, h("div", { class: "muted small" }, gb(p.bytes))),
      p.my_stuff ? null : h("button", { class: "btn ghost", onclick: async () => { if (!(await ask(`Pack ${p.name} away?`, `It's packed into one file and ${gb(p.bytes)} is freed. Unpack it any time.`, "Pack it away"))) return;
        await api(`projects/${p.id}/pack`, {}); toast("Packed away."); refreshProjects(); storageCard(box); } }, "Pack away"))))] : null);
}

async function modelsCard(box, focus) {
  const m = await api("models");
  const approve = async (s) => { const res = await api("models/download", { id: s.id, approved: true }); started(res, `Downloading ${s.name}`); watchJob(res.job, () => modelsCard(box)); };
  const ready = m.installed.filter((x) => !x.missing.length).length;
  box.replaceChildren(h("h3", {}, "Models"),
    h("p", { class: "muted small" }, `${ready} of ${m.installed.length} sets are complete. Nothing is downloaded unless you press Download, after seeing the files, their size and where they come from.`),
    h("ul", { class: "list" }, m.installed.map((x) => h("li", {}, h("span", { class: "status " + (x.missing.length ? "warn" : "good") }, x.missing.length ? "Files missing" : "Ready"),
      h("div", { class: "grow" }, x.name, h("div", { class: "muted small" }, x.used_by), x.missing.length ? details("Which files", h("p", { class: "small" }, x.missing.join(", "))) : null)))),
    m.suggested.length ? [h("h4", {}, "Not installed yet"), h("ul", { class: "list" }, m.suggested.filter((s) => !s.installed).map((s) => h("li", { class: focus === s.id ? "focus" : "" },
      h("div", { class: "grow" }, s.name, h("div", { class: "muted small" }, `${s.purpose} · ${s.size} · from ${s.source}${s.fits_12gb ? "" : " · too big for this card"}`),
        details("Files", h("ul", { class: "plainlist small" }, s.files.map((f) => h("li", {}, f))), h("p", { class: "small muted" }, `Licence: ${s.licence}`))),
      h("button", { class: "btn", disabled: !m.internet_allowed, onclick: () => approve(s) }, `Download (${s.size})`))))] : null);
}

async function trainingCard(box) {
  const t = await api("training").catch(() => null);
  if (!t) { box.remove(); return; }
  box.replaceChildren(h("h3", {}, "Teaching faces (training)"),
    h("p", { class: "muted small" }, "Vyru teaches a face with AI Toolkit on this PC: it starts it hidden when you press Teach it and closes it when done."),
    h("p", { class: t.found ? "ok" : "warn" }, t.found ? `AI Toolkit found: ${t.folder}` : "AI Toolkit wasn't found on this PC."),
    t.found ? h("p", { class: "small" }, t.tested ? `Tested on this PC: ${t.tested}` : "Not tested on this PC's card yet.") : h("p", { class: "small" }, t.how));
}

async function sketchupCard(box) {
  const su = await api("sketchup").catch(() => null);
  if (!su) { box.replaceChildren(h("h3", {}, "SketchUp"), h("p", { class: "muted" }, "Couldn't look for SketchUp.")); return; }
  const row = (v) => h("li", {}, h("span", { class: "status " + (v.installed ? (v.update ? "warn" : "good") : "") }, v.installed ? (v.update ? "Update ready" : "Installed") : "Not installed"),
    h("div", { class: "grow" }, `SketchUp ${v.year}`),
    v.update || !v.installed ? h("button", { class: "btn", onclick: async () => { const r = await api("sketchup/install", { year: v.year }); toast(r.note || "Done."); sketchupCard(box); } }, v.installed ? "Update" : "Install") : null,
    v.installed ? h("button", { class: "btn ghost", onclick: async () => { const r = await api("sketchup/try", { year: v.year }); toast(r.note); } }, "Try it") : null);
  box.replaceChildren(h("h3", {}, "SketchUp"),
    h("p", { class: "muted small" }, "Vyru builds buildings, rooms and furniture in SketchUp as named components. 'Try it' opens SketchUp on a new, empty file — never the model you have open."),
    su.connected ? h("p", { class: "ok small" }, `Connected to SketchUp ${su.hello.sketchup}.`) : null,
    su.versions.length ? h("ul", { class: "list" }, su.versions.map(row)) : h("p", { class: "muted" }, "No SketchUp found on this PC; designs are built in Blender."));
}

async function backupCard(box) {
  const b = await api("backups").catch(() => null);
  if (!b) return;
  const when = b.last && b.last.ok ? timeText(b.last.time || 0) || "recently" : "none yet";
  const pick = h("select", { "aria-label": "Backup to bring back" }, b.list.map((x) => h("option", { value: x.id }, x.when.replace("T", " "))));
  box.replaceChildren(h("h3", {}, "Backups"),
    h("p", {}, `${b.setting === "off" ? "Off" : "Every day"} · last: ${when} · on ${b.folder} · ${gb(b.bytes)} of ${b.limit_gb} GB`),
    h("p", { class: "muted small" }, "Only what can't be made again, kept on this PC's own disks (never a cloud drive)."),
    h("div", { class: "row" }, h("button", { class: "btn ghost", onclick: async () => { await api("backups/run", {}); toast("Backing up."); } }, "Back up now"),
      b.list.length ? [pick, h("button", { class: "btn ghost", onclick: async () => { const r = await api("backups/restore", { id: pick.value }); toast(r.note, { action: { label: "Show in folder", run: () => openFolder(r.folder) } }); } }, "Bring back as a copy")] : null));
}

// ------------------------------------------------------------------ Help: the same question box as Home, answered from Vyru's own pages
const HELP_STARTERS = ["How do I make a character?", "What does Run overnight do?", "Why did Vyru pause?", "How do I fix part of a picture?",
  "How do I make a video?", "Where are my files?"];
const SHORTCUTS = [["Enter", "Go / Start"], ["Escape", "Clear the bar, close a window"], ["↑ in the bar", "What you typed before"], ["← →", "Previous / next picture"],
  ["Delete", "Into Recently deleted"], ["Shift+Delete", "Delete for good"], ["Shift+click", "Choose a run of things"]];

SCREENS.help = (c, first) => {
  const q = h("input", { "aria-label": "Ask about Vyru", placeholder: "Ask anything about Vyru, in your own language" });
  const out = h("div", { class: "screen" });
  const askIt = async (text) => {
    if (!text.trim()) return q.focus();
    q.value = text;
    out.replaceChildren(h("p", { class: "muted", role: "status" }, "Looking in Vyru's help…"));
    const r = await api("help/answer", { q: text }).catch(() => null);
    if (!r) return out.replaceChildren();
    out.replaceChildren(h("section", { class: "card accent" }, r.answer ? h("p", {}, r.answer) : h("p", {}, r.pages.length ? "Here's what Vyru's help says:" : "Vyru's help doesn't cover that yet."),
      r.pages.length ? (r.answer ? details("Where this comes from", r.pages.map(helpText)) : r.pages.map(helpText)) : null,
      showMeFor(r.pages)));
  };
  q.addEventListener("keydown", (e) => { if (e.key === "Enter") askIt(q.value); });
  c.append(h("section", { class: "card" }, h("label", { class: "cmdbox" }, q, h("button", { class: "btn primary", onclick: () => askIt(q.value) }, "Ask")),
    h("div", { class: "row" }, HELP_STARTERS.map((s) => h("button", { class: "chip", onclick: () => askIt(s) }, s)))), out,
    details("Keyboard shortcuts", h("table", { class: "help" }, SHORTCUTS.map(([k, v]) => h("tr", {}, h("td", {}, k), h("td", {}, v))))),
    details("What's new", h("ul", { class: "plainlist" }, ["Projects are folders; things land in the open project, else My stuff.", "The Library is the Shared area: characters, styles, voices, materials, places, sounds.",
      "Recently deleted keeps things 3 days.", "Books has its own place; Videos is the video editor.", "Say what to change under every picture.", "Talk instead of typing (heard on this PC only)."].map((x) => h("li", {}, x)))));
  if (first) askIt(first);
};

// "Show me": unfolds whatever the button is in, then outlines it (from the [show: …] marks in Vyru's help)
function showMeFor(pages) {
  const marks = [...new Set((pages || []).join("\n").match(/\[show:\s*([^\]]+)\]/g) || [])].map((m) => m.replace(/\[show:\s*|\]/g, "").split("@"));
  if (!marks.length) return null;
  return h("div", { class: "row" }, marks.map(([label, screen]) => h("button", { class: "btn ghost", onclick: () => showMe(screen, label) }, `Show me: ${label}`)));
}
function showMe(screen, label) {
  show(screen || state.screen);
  setTimeout(() => {
    const btn = [...document.querySelectorAll("button, summary, a")].find((b) => b.textContent.trim().toLowerCase().startsWith(label.trim().toLowerCase()));
    if (!btn) { toast(`"${label}" isn't on this page right now.`); return; }
    let d = btn.closest("details"); while (d) { d.open = true; d = d.parentElement.closest("details"); }
    btn.classList.add("tourspot"); btn.scrollIntoView({ block: "center" }); btn.focus();
    setTimeout(() => btn.classList.remove("tourspot"), 4000);
  }, 600);
}
