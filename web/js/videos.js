// Videos, rebuilt for everyday use (screen report of 24 Nov 2026), the way common editors work: a list of your videos
// with real names, pictures and their project; New video asks a name and a project and opens empty; the clips of
// that project on the left with "+ Add" and "In this video"; a big player with a seek bar; click a clip to select it
// and Remove / Split / Group right there; Delete, Space and Ctrl+Z work; Undo says what it undoes; what's being made
// shows on the video itself.
"use strict";

const ROW_NAMES = { video: "Video and pictures", voice: "Voices", music: "Music", effects: "Sounds", subtitles: "Subtitles", titles: "Text" };
const SHAPE_PICS = { landscape: ["TV / computer", "16 / 9"], vertical: ["Phone", "9 / 16"], square: ["Square post", "1 / 1"] };

// ------------------------------------------------------------------ your videos
SCREENS.videos = async (c, arg) => {
  if (arg && arg.id) return videoEditor(c, arg.id);
  await state.leaving;   // an empty video you just left is gone first
  const d = await api(`videos?all=1${state.project ? "&project=" + state.project : ""}`);
  const mine = d.in_progress;
  const head = h("section", { class: "card" }, h("div", { class: "row between" }, h("h3", {}, "Your videos"),
    h("button", { class: "btn primary", onclick: () => newVideoDialog() }, "New video")));
  c.append(head);
  if (!mine.length) {
    c.append(h("section", { class: "card emptystart" }, h("p", {}, "No videos yet. Start one:"),
      h("div", { class: "grid three" },
        h("button", { class: "tcard bigstart", onclick: () => newVideoDialog({ then: "describe" }) }, h("strong", {}, "Describe it"), h("span", { class: "muted small" }, "Say what the video should show; Gemma plans the scenes.")),
        h("button", { class: "tcard bigstart", onclick: () => newVideoDialog({ then: "clips" }) }, h("strong", {}, "Use my clips"), h("span", { class: "muted small" }, "Pictures and clips from a project, joined with short fades.")),
        h("button", { class: "tcard bigstart", onclick: () => newVideoDialog({ then: "upload" }) }, h("strong", {}, "Upload"), h("span", { class: "muted small" }, "Videos, photos or sounds from your PC.")))));
    return;
  }
  // the open project's videos first, then the others, each under its project's name
  const groups = new Map();
  for (const v of mine) { const k = v.project_id; if (!groups.has(k)) groups.set(k, { name: v.project_name, list: [] }); groups.get(k).list.push(v); }
  const order = [...groups.entries()].sort((a, b) => (b[0] === (state.project || "mystuff")) - (a[0] === (state.project || "mystuff")));
  for (const [pid, g] of order) c.append(h("section", { class: "card" }, h("div", { class: "row between" }, h("h4", {}, g.name),
      h("button", { class: "linkbtn small", onclick: () => { setProject(pid === "mystuff" ? null : pid); show("project", pid); } }, "Open the project")),
    h("div", { class: "pgrid" }, g.list.map((v) => videoCard(v)))));
  if (d.finished.length) c.append(h("section", { class: "card" }, h("h4", {}, "Saved videos"), h("div", { class: "lgrid" }, d.finished.map((i) => tile(i)))));
};

function videoCard(v, after = () => show("videos")) {
  const open = () => show("videos", { id: v.id });
  const cover = v.cover ? h("span", { class: "pcover" }, h("img", { src: v.cover, alt: "", loading: "lazy", draggable: "false",
    onerror: (e) => e.target.replaceWith(h("span", { class: "ticon" }, "▶")) })) : h("span", { class: "pcover letter" }, "▶");
  const menu = h("details", { class: "menu cardmenu" }, h("summary", { class: "btn ghost small", "aria-label": `More for ${v.name}` }, "⋯"),
    h("div", { class: "menubody card" },
      h("button", { class: "btn ghost", onclick: async () => { const n = await askText("Rename the video", "", v.name); if (n) { await api(`videos/${v.id}/rename`, { name: n }); after(); } } }, "Rename"),
      h("button", { class: "btn danger-ghost", onclick: () => deleteVideo(v, after) }, "Delete")));
  return h("div", { class: "vcardwrap" }, h("button", { class: "pcard", onclick: open }, cover, h("span", { class: "tname" }, v.name),
    h("span", { class: "muted small" }, `${clock(v.duration)} · ${SHAPE_PICS[v.shape] ? SHAPE_PICS[v.shape][0] : ""} · ${dateText(v.updated)}`),
    v.shorter_of ? h("span", { class: "badges small" }, `Shorter version of ${v.shorter_of_name || "another video"}`) : null), menu);
}

async function deleteVideo(v, after) {
  await api(`videos/${v.id}/delete`, {});
  toast(`${v.name} is in Recently deleted for 3 days.`, { undo: true, action: { label: "Undo", run: async () => { await api("bin/restore", { rows: [{ type: "video", id: v.id }] }); toast("Brought back."); if (after) after(); } } });
  if (after) after();
}

// New video: a name and a project, then it opens empty (or straight into describing, picking clips or uploading)
async function newVideoDialog(opts = {}) {
  const cards = await api("projects").catch(() => state.projects);
  let close;
  const name = h("input", { "aria-label": "Video name", placeholder: "Name, for example Beach day", class: "wide" });
  const where = h("select", { "aria-label": "Project" }, cards.filter((p) => p.kind !== "book").map((p) => h("option", { value: p.id, selected: p.id === (opts.project || state.project || "mystuff") }, p.name)));
  const go = async () => {
    const pid = where.value;
    const v = await api("videos", { name: name.value.trim() || "New video", project: pid });
    close();
    if (pid !== "mystuff") setProject(pid);
    state.videoStart = opts.then || null;
    show("videos", { id: v.id });
  };
  name.addEventListener("keydown", (e) => { if (e.key === "Enter") go(); });
  close = dialog(h("div", { class: "card" }, h("h3", {}, "New video"), name, h("label", { class: "field" }, h("strong", {}, "In the project"), where),
    h("div", { class: "row" }, h("button", { class: "btn primary", onclick: go }, "Make it"), h("button", { class: "btn ghost", onclick: () => close() }, "Cancel"))), name);
}

// pick pictures and clips from any project (each stays where it is; the video only uses it)
function pickClips(pid, done) {
  let close;
  const chosen = [];
  const grid = h("div", { class: "lgrid small" });
  const q = h("input", { "aria-label": "Find pictures and clips", placeholder: "Find pictures and clips in all your projects" });
  const fill = async () => {
    const items = q.value.trim() ? await api(`search?q=${encodeURIComponent(q.value.trim())}`).catch(() => []) : await api(`projects/${pid}/items?limit=300`).catch(() => []);
    grid.replaceChildren(...items.filter((i) => i.picture || i.video).map((i) => {
      const t = tile(i, { compact: true, drag: false, onPick: () => { const k = chosen.indexOf(i.id); k >= 0 ? chosen.splice(k, 1) : chosen.push(i.id); t.classList.toggle("picked"); } });
      if (chosen.includes(i.id)) t.classList.add("picked");
      return t; }));
  };
  q.addEventListener("input", fill);
  close = dialog(h("div", { class: "card wide" }, h("h3", {}, "Pick pictures and clips, in order"), q, grid,
    h("div", { class: "row" }, h("button", { class: "btn primary", onclick: () => { close(); done([...chosen]); } }, "Add them"), h("button", { class: "btn ghost", onclick: () => close() }, "Cancel"))), q);
  fill();
}

// ------------------------------------------------------------------ one video
async function videoEditor(c, vid) {
  let t;
  try { t = await api(`videos/${vid}`); } catch (e) { show("videos"); return; }
  state.video = vid;
  const pid = t.project_id || "mystuff";
  const V = `videos/${vid}`;
  state.sel = new Set();
  state.playhead = 0;
  // leaving a video you never put anything in: it isn't kept (like an empty draft in other apps)
  state.leave = () => api(`${V}/discard`, {}, { quiet: true }).catch(() => {});

  // ---------------------------------------------------------- the top: back, project, name, undo, the prompt bar
  const undoBtn = h("button", { class: "btn ghost", onclick: () => op("undo") });
  const redoBtn = h("button", { class: "btn ghost", onclick: () => op("redo") });
  const title = h("input", { class: "titleedit", value: t.name, "aria-label": "Video name" });
  title.addEventListener("change", () => title.value.trim() && op("rename", { name: title.value.trim() }));
  const reply = h("div", { id: "v-reply" });
  const bar = growBox({ "aria-label": "Tell Vyru what to do with the video", placeholder: "Say what to do, e.g. carry on for 20 seconds, make it shorter, add a title" }, () => send());
  const head = h("section", { class: "card" },
    h("div", { class: "row between" }, h("div", { class: "row" }, h("button", { class: "btn ghost", onclick: () => show("videos") }, "← Your videos"),
        h("button", { class: "chip", title: "Open the project this video is in", onclick: () => { setProject(pid === "mystuff" ? null : pid); show("project", pid); } }, `In: ${t.project_name}`)),
      h("div", { class: "row" }, undoBtn, redoBtn)),
    title, h("div", { class: "homebar" }, bar, modelChip(t.video_models, t.video_model, async (m) => {
        const r = await api(`${V}/model`, { model: m }); t = r; toast(`New parts of this video are made with ${LABELS[m] || m}.`); }),
      facesChip(t.keep_faces, t.keep_faces_ready, async (f) => {
        const r = await api(`${V}/faces`, { keep_faces: f }); t = r;
        toast({ on: "New parts keep the faces (slower).", off: "New parts are made fast.", auto: "Vyru keeps faces when it matters." }[f]); }),
      micButton(bar), h("button", { class: "btn primary", onclick: () => send() }, "Go")), reply);

  async function send(text, steps) {
    text = (text || bar.value).trim();
    if (!text && !steps) return bar.focus();
    reply.replaceChildren(h("p", { class: "muted small", role: "status" }, "Gemma is reading it…"));
    const r = steps ? { plan: { scenes: [], estimate_s: 0 }, steps, title: text } : await api(`${V}/ask`, { text }).catch(() => null);
    bar.value = ""; bar.fit();
    if (!r) return reply.replaceChildren();
    if (r.question) return reply.replaceChildren(h("div", { class: "card accent" }, h("strong", {}, r.question.text),
      h("div", { class: "row" }, r.question.choices.map((ch) => typeof ch === "string"
        ? h("button", { class: "chip", onclick: () => send(ch) }, ch)
        : h("button", { class: "chip", onclick: () => planOrDo({ steps: ch.steps, title: r.title }) }, ch.label)),
        h("button", { class: "btn ghost small", onclick: () => reply.replaceChildren() }, "Never mind"))));
    if (r.plan) return planOrDo(r);
    reply.replaceChildren(...[r.reply, ...(r.notes || [])].filter(Boolean).map((x) => h("p", { class: "small" }, x)));
    draw(r);
  }
  async function planOrDo(r) {
    const scenes = (r.plan && r.plan.scenes && r.plan.scenes.length) ? r.plan.scenes : (r.steps || []).flatMap((s) => s.op === "carry_on"
      ? (s.scenes || []).map((x) => ({ text: typeof x === "string" ? x : x.what, seconds: (x && x.seconds) || 5 })) : s.op === "build" ? [{ text: s.description, seconds: s.seconds || 20 }] : []);
    const est = (r.plan && r.plan.estimate_s) || Math.round(scenes.reduce((a, x) => a + Math.max(5, x.seconds), 0) / 5 * 300);
    const doIt = async (ov) => { const d = await api(`${V}/do`, { steps: r.steps, overnight: ov, title: r.title });
      reply.replaceChildren(...(d.notes || []).map((x) => h("p", { class: "small", role: "status" }, x))); draw(d); refreshJobs();
      if ((d.jobs || []).length) toast(ov ? `It starts tonight at ${tonightAt()}; the new parts appear in the video when they're ready.` : "Making it — the new parts appear in the video when they're ready. You can keep working."); };
    const pl = r.plan || {};
    reply.replaceChildren(h("div", { class: "card accent" }, h("div", { class: "tag" }, "The plan"),
      pl.from ? h("p", { class: "small" }, `Carries on from ${pl.from} with the same people, ${({ original: "its own background sound", model: "the video model's sound", none: "no sound" })[pl.sound] || "its own background sound"}; the new part goes ${pl.where}.`) : null,
      h("ol", {}, scenes.map((s, k) => h("li", {}, `${s.text}, about ${Math.round(s.seconds)} seconds`))),
      h("p", { class: "small" }, `It takes ${minutes(est)} of your computer's full power. You can keep working.`),
      h("div", { class: "row" }, ...startButtons("Make it", est, doIt), h("button", { class: "btn ghost", onclick: () => reply.replaceChildren() }, "Not now"))));
  }

  // ---------------------------------------------------------- the middle: clips of this project, the player, saving
  const clipsPanel = h("aside", { class: "clipspanel card" });
  const playerCard = h("section", { class: "card" });
  const tracksBox = h("section", { class: "card timelinecard" });
  c.append(head, h("div", { class: "editgrid" }, clipsPanel, h("div", { class: "screen" }, playerCard, tracksBox)));

  async function op(verb, body = {}) {
    try {
      const r = await api(`${V}/${verb}`, body);
      if (r.ask) return askAgain(r, body);
      if (r.job) { started(r, verb === "save" ? "Saving the video" : "Started"); if (verb === "preview") watchPreview(r.job); else watchJob(r.job, async (j) => { if (verb === "save" && j.state === "done") savedNote(j); else draw(await api(V)); }); return; }
      draw(r);
      return r;
    } catch (e) { /* the message is already shown */ }
  }
  async function askAgain(r, body) {
    const keep = await ask("Saved before", r.ask, "Keep both", { noLabel: "Replace it" });
    op("save", { ...body, again: keep ? "keep" : "replace" });
  }
  async function savedNote(j) {
    const full = await api(`jobs/${j.id}`);
    const files = full.steps.flatMap((s) => (s.result || {}).files || []);
    toast("Saved.", { action: { label: "Show in folder", run: () => openFolder(files[0]) } });
  }

  function draw(next) {
    if (next) t = next;
    undoBtn.textContent = t.can_undo ? `Undo: ${shortValue(t.undo_label || "", 28)}` : "Undo";
    undoBtn.disabled = !t.can_undo; undoBtn.title = "Ctrl+Z";
    redoBtn.textContent = t.can_redo ? `Redo: ${shortValue(t.redo_label || "", 22)}` : "Redo";
    redoBtn.disabled = !t.can_redo; redoBtn.title = "Ctrl+Y";
    if (document.activeElement !== title) title.value = t.name;
    for (const id of [...state.sel]) if (!allClips().some(([, cl]) => cl.id === id)) state.sel.delete(id);
    drawPlayer(); drawTracks(); drawClips();
  }
  const allClips = () => t.tracks.flatMap((tr) => tr.clips.map((cl) => [tr, cl]));
  const videoClips = () => t.tracks.find((x) => x.kind === "video").clips.filter((x) => !x.gap);
  const clipEnd = (cl) => cl.start + (cl.out - cl.in);

  // ---------------------------------------------------------- the player: play, pause, seek bar, time
  const vidEl = h("video", { class: "livevid", playsinline: true, "aria-label": "The video" });
  const imgEl = h("img", { class: "livestill hidden", alt: "", draggable: "false" });
  const emptyEl = h("div", { class: "screenempty" });
  const screen = h("div", { class: "screenbox" }, vidEl, imgEl, emptyEl);
  const playBtn = h("button", { class: "btn primary playbtn", "aria-label": "Play", title: "Play / pause (Space)" }, "▶ Play");
  const seek = h("input", { type: "range", min: 0, step: 0.05, value: 0, class: "seek", "aria-label": "Where in the video" });
  const timeEl = h("span", { class: "muted small timecode" });
  const exactBox = h("div", { class: "row" });
  const pendingBox = h("div");
  const save = h("div", { class: "row" });
  let playing = false, t0 = 0, from = 0, raf = null, current = null, audios = [];

  function clipAt(s) { return videoClips().find((cl) => s >= cl.start && s < clipEnd(cl)) || null; }
  function setTime(s) { timeEl.textContent = `${clock(Math.floor(s))} / ${clock(t.duration)}`; seek.value = s; }
  function showAt(s, play) {
    const cl = clipAt(s);
    if (!cl) { if (current) { vidEl.pause(); vidEl.classList.add("hidden"); imgEl.classList.add("hidden"); current = null; } return; }
    const into = s - cl.start;
    if (cl.kind === "image") {
      if (current !== cl.id) { vidEl.pause(); vidEl.classList.add("hidden"); imgEl.classList.remove("hidden"); imgEl.src = `/api/${V}/media/${cl.id}`;
        imgEl.className = "livestill" + (cl.move && cl.move !== "none" ? ` move-${cl.move}` : ""); imgEl.style.animationDuration = `${cl.out - cl.in}s`; current = cl.id; }
    } else {
      if (current !== cl.id) { imgEl.classList.add("hidden"); vidEl.classList.remove("hidden"); vidEl.src = `/api/${V}/media/${cl.id}`; current = cl.id;
        vidEl.currentTime = cl.in + into; if (play) vidEl.play().catch(() => {}); }
      else if (!play || Math.abs(vidEl.currentTime - (cl.in + into)) > 0.4) { vidEl.currentTime = cl.in + into; }
      if (play && vidEl.paused) vidEl.play().catch(() => {});
      if (!play && !vidEl.paused) vidEl.pause();
    }
  }
  function moveTo(s, keepPlaying = playing) {
    s = Math.max(0, Math.min(s, t.duration || 0));
    const was = keepPlaying;
    if (playing) pause();
    state.playhead = s; setTime(s); placeLine(); showAt(s, false);
    if (was) play();
  }
  function play() {
    if (!videoClips().length && !t.duration) return;
    if (state.playhead >= t.duration - 0.05) state.playhead = 0;
    playing = true; playBtn.textContent = "❚❚ Pause"; playBtn.setAttribute("aria-label", "Pause");
    from = state.playhead; t0 = performance.now() / 1000;
    for (const tr of t.tracks) if (["voice", "music", "effects"].includes(tr.kind)) for (const cl of tr.clips) {
      if (cl.gap || clipEnd(cl) <= from) continue;
      const a = new Audio(`/api/${V}/media/${cl.id}`); a.volume = Math.min(1, Math.pow(10, (cl.volume_db || 0) / 20));
      a.currentTime = cl.in + Math.max(0, from - cl.start);
      const wait = Math.max(0, cl.start - from) * 1000;
      a._timer = setTimeout(() => { if (playing) a.play().catch(() => {}); }, wait);
      a._stop = setTimeout(() => a.pause(), (clipEnd(cl) - from) * 1000);
      audios.push(a);
    }
    tick();
  }
  function pause() {
    playing = false; cancelAnimationFrame(raf); vidEl.pause();
    audios.forEach((a) => { clearTimeout(a._timer); clearTimeout(a._stop); a.pause(); }); audios = [];
    playBtn.textContent = "▶ Play"; playBtn.setAttribute("aria-label", "Play");
  }
  function tick() {
    if (!playing) return;
    const now = from + (performance.now() / 1000 - t0);
    if (now >= t.duration) { state.playhead = t.duration; setTime(t.duration); placeLine(); pause(); return; }
    state.playhead = now; setTime(now); placeLine(); showAt(now, true);
    raf = requestAnimationFrame(tick);
  }
  playBtn.addEventListener("click", () => playing ? pause() : play());
  seek.addEventListener("input", () => moveTo(+seek.value, false));
  seek.addEventListener("change", () => moveTo(+seek.value));

  function drawPlayer() {
    const [, ratio] = SHAPE_PICS[t.shape] || SHAPE_PICS.landscape;
    screen.style.aspectRatio = ratio;
    const [rw, rh] = ratio.split("/").map((x) => +x);
    screen.style.width = `min(100%, calc(56vh * ${rw} / ${rh}))`;
    seek.max = Math.max(0.1, t.duration);
    setTime(state.playhead || 0);
    const empty = !allClips().length;
    emptyEl.replaceChildren(empty ? h("div", {}, h("strong", {}, "This video is empty"), h("p", { class: "small" }, "Add clips or pictures from the left, upload from your PC, or say what the video should show in the bar above.")) : "");
    emptyEl.classList.toggle("hidden", !empty);
    current = null; showAt(state.playhead || 0, false);
    const busy = (t.pending || []).length;
    pendingBox.replaceChildren(...(t.pending || []).map((p) => h("div", { class: "pending card accent", role: "status" },
      h("div", { class: "row between" }, h("strong", {}, p.state === "running" ? "Being made for this video" : "Waiting its turn"),
        h("button", { class: "btn ghost small", onclick: async () => { await api(`jobs/${p.job}/stop`, {}); draw(await api(V)); refreshJobs(); } }, "Cancel")),
      h("p", { class: "small" }, `${p.title}${p.parts > 1 ? ` · part ${Math.min(p.done + 1, p.parts)} of ${p.parts}` : ""}`, p.note ? ` · ${p.note}` : ""),
      (() => { const b = h("div", { class: p.progress > 0 ? "bar" : "bar busy", role: "progressbar", "aria-label": "Progress" }, h("span")); if (p.progress > 0) b.firstChild.style.width = Math.round(p.progress * 100) + "%"; return b; })())));
    exactBox.replaceChildren(h("button", { class: "btn ghost", disabled: empty || null, title: "Puts everything together exactly as Save video would, to watch it", onclick: () => op("preview") }, "Watch the exact version"),
      t.preview_at ? h("button", { class: "linkbtn small", onclick: () => viewerVideo(`/api/${V}/preview?v=${t.preview_at}`) }, "Watch the last one again") : null);
    playerCard.replaceChildren(h("div", { class: "playerbox" }, screen, h("div", { class: "row playrow" }, playBtn, seek, timeEl), exactBox), pendingBox, save);
    playBtn.disabled = empty;
    drawSave(busy);
  }
  function watchPreview(jid) {
    exactBox.replaceChildren(h("span", { class: "muted small", role: "status" }, "Putting the exact version together…"), h("span", { class: "bar busy" }, h("span")));
    watchJob(jid, async (j) => { t = await api(V); drawPlayer(); if (j.state === "done") viewerVideo(`/api/${V}/preview?v=${t.preview_at}`); });
  }

  // ---------------------------------------------------------- save: one button; shapes and versions under More options
  function drawSave(busy) {
    let shape = t.shape;
    const picks = h("div", { class: "row shapes", role: "radiogroup", "aria-label": "Shape" }, Object.entries(SHAPE_PICS).map(([k, [label, ratio]]) => {
      const b = h("button", { class: "shapepick" + (k === shape ? " on" : ""), role: "radio", "aria-checked": String(k === shape), onclick: () => { shape = k; picks.querySelectorAll(".shapepick").forEach((x) => { x.classList.toggle("on", x === b); x.setAttribute("aria-checked", String(x === b)); }); } },
        h("span", { class: "shapebox" }), label);
      b.querySelector(".shapebox").style.aspectRatio = ratio; return b; }));
    const subs = h("select", { "aria-label": "Subtitles" }, h("option", { value: "video" }, "Subtitles on the video, always visible"), h("option", { value: "file" }, "Subtitles as a separate file, can be switched off"));
    const hasSubs = t.tracks.find((x) => x.kind === "subtitles").clips.length;
    save.replaceChildren(h("button", { class: "btn primary", disabled: !allClips().length || null, title: busy ? "Parts are still being made; saving now leaves them out" : "", onclick: () => op("save", { shape, subtitles: subs.value }) }, "Save video"), picks, hasSubs ? subs : null,
      details("More options",
        h("div", { class: "row" }, h("button", { class: "btn ghost", onclick: async () => { const s = await askText("How many seconds long?", "for example 30"); if (s) { const v = await api(`${V}/shorter`, { seconds: parseFloat(s) }); toast(`Made ${v.name}, its own video.`); show("videos", { id: v.id }); } } }, "Make a shorter version"),
          h("button", { class: "btn ghost", onclick: () => cropDialog() }, "Move the crop for other shapes"),
          h("button", { class: "btn danger-ghost", onclick: () => deleteVideo(t, () => show("videos")) }, "Delete this video")),
        h("p", { class: "muted small" }, "Saved videos land in this project, named after the video and its shape, and are never deleted by Vyru.")));
  }
  function cropDialog() {
    let close;
    const r = h("input", { type: "range", min: 0, max: 1, step: 0.05, value: t.crop_x ?? 0.5, "aria-label": "Where the crop sits, left to right" });
    close = dialog(h("div", { class: "card" }, h("h3", {}, "Where the crop sits"), h("p", { class: "muted small" }, "When a video is saved in another shape, the frame is cropped. Slide to keep the subject in."), r,
      h("div", { class: "row" }, h("button", { class: "btn primary", onclick: () => { close(); op("crop", { x: +r.value }); } }, "Use it"), h("button", { class: "btn ghost", onclick: () => close() }, "Cancel"))));
  }

  // ---------------------------------------------------------- the clips of this project, on the left
  let kind = "";
  async function drawClips() {
    const items = await api(`projects/${pid}/items?limit=300`).catch(() => []);
    const usable = items.filter((i) => i.picture || i.video || i.audio);
    const used = new Set(t.used || []);
    const inVideo = { has: (id) => used.has(id) || usable.some((i) => i.id === id && used.has(i.stack)) };
    const shown = usable.filter((i) => !kind || (kind === "video" ? i.video : kind === "audio" ? i.audio : i.picture && !i.video));
    const add = async (i) => { const at = state.lineMoved ? state.playhead : null; await op("add", { item: i.id, start: at }); toast(`${i.name} is in the video.`); };
    clipsPanel.replaceChildren(h("h3", {}, "Add to the video"),
      h("div", { class: "row" }, filePicker("Upload from your PC", "video/*,image/*,audio/*", async (files) => { const got = await uploadFiles(files, { project: pid });
        const ids = got.filter((g) => g.item).map((g) => g.item); if (ids.length) { draw(await api(`${V}/add-many`, { items: ids })); toast(`Added ${plural(ids.length, "file", "files")} to the video and to ${t.project_name}.`); } }, true)),
      h("div", { class: "row small" }, [["", "All"], ["video", "Clips"], ["picture", "Pictures"], ["audio", "Sounds"]].map(([k, l]) => h("button", { class: "chip" + (kind === k ? " on" : ""), onclick: () => { kind = k; drawClips(); } }, l))),
      shown.length ? h("div", { class: "cliplist" }, shown.map((i) => h("div", { class: "clipitem" + (inVideo.has(i.id) ? " used" : "") },
        tile(i, { compact: true, drag: false, meta: inVideo.has(i.id) ? "✓ In this video" : i.type, onPick: () => add(i) }),
        h("button", { class: "btn small", title: state.lineMoved ? "Adds it where the line is" : "Adds it at the end", onclick: () => add(i) }, "+ Add"))))
        : h("p", { class: "muted small" }, usable.length ? "Nothing of this kind here." : `Nothing in ${t.project_name} yet. Upload from your PC, or pick from another project.`),
      h("button", { class: "linkbtn small", onclick: () => pickClips(pid, async (ids) => { if (ids.length) draw(await api(`${V}/add-many`, { items: ids })); }) }, "From another project…"));
  }

  // ---------------------------------------------------------- the timeline: click to select; Remove / Split / Group right there
  let pps = 0;
  const line = h("div", { class: "playline" });
  function placeLine() { line.style.left = (120 + (state.playhead || 0) * pps) + "px"; }
  function drawTracks() {
    const pend = (t.pending || []).reduce((a, p) => a + (p.seconds || 5), 0);
    // the whole video fits the width you have, unless you zoom in
    const room = Math.max(400, (tracksBox.clientWidth || 900) - 170);
    pps = state.pps || Math.max(4, Math.min(120, room / Math.max(t.duration + pend + 1, 5)));
    const width = Math.max(room, (t.duration + pend + 1) * pps);
    const rows = h("div", { class: "tracks" });
    const ruler = h("div", { class: "ruler", "aria-label": "Click to move the line here", title: "Click or drag to move the line" }); ruler.style.width = width + "px";
    const every = pps >= 60 ? 1 : pps >= 25 ? 2 : pps >= 12 ? 5 : 10;
    for (let s = 0; s <= width / pps; s += every) { const tk = h("span", { class: "tick" }, clock(s)); tk.style.left = (s * pps) + "px"; ruler.append(tk); }
    let scrub = false;
    const at = (e) => { const r = ruler.getBoundingClientRect(); return (e.clientX - r.left) / pps; };
    ruler.addEventListener("pointerdown", (e) => { scrub = true; ruler.setPointerCapture(e.pointerId); state.lineMoved = true; moveTo(at(e), false); });
    ruler.addEventListener("pointermove", (e) => { if (scrub) moveTo(at(e), false); });
    ruler.addEventListener("pointerup", () => { scrub = false; drawClips(); });
    rows.append(h("div", { class: "trackrow rulerrow" }, h("div", { class: "tlabel small" }, ""), h("div", { class: "lanewrap" }, ruler)));
    const tiedOf = {};
    Object.values(t.tied || {}).forEach((ids) => ids.forEach((id) => { tiedOf[id] = ids; }));
    for (const tr of t.tracks) {
      if (tr.kind !== "video" && !tr.clips.length) continue;   // empty rows stay hidden; the way in is the + line
      const lane = h("div", { class: "lane" }); lane.style.width = width + "px";
      lane.addEventListener("pointerdown", (e) => { if (e.target === lane) { state.sel.clear(); drawTracks(); } });
      for (const cl of tr.clips) lane.append(clipBox(tr, cl, tiedOf));
      if (tr.kind === "video") {   // what's being made for this video: boxes that fill in when ready
        let x = t.duration;
        for (const p of t.pending || []) { const box = h("div", { class: "clip pendingclip", title: p.title }, h("span", { class: "cname" }, p.state === "running" ? "Being made…" : "Waiting its turn"));
          box.style.left = (x * pps) + "px"; box.style.width = Math.max(40, (p.seconds || 5) * pps) + "px"; lane.append(box); x += p.seconds || 5; }
      }
      rows.append(h("div", { class: "trackrow" }, h("div", { class: "tlabel small" }, ROW_NAMES[tr.kind]), h("div", { class: "lanewrap" }, lane)));
      if (tr.kind === "video") rows.append(h("div", { class: "addline" },
        h("button", { class: "btn small ghost", onclick: () => voiceDialog() }, "+ Voice"),
        smallPick(filePicker("+ Music", "audio/*", async (files) => { const got = await uploadFiles(files, { project: pid }); if (got[0] && got[0].item) { await api(`${V}/add`, { item: got[0].item, track: "music", start: 0 }); draw(await api(V)); toast("Music is made quieter when someone speaks."); } })),
        h("button", { class: "btn small ghost", onclick: async () => { const d = await askText("What sound?", "for example a door creaks open"); if (d) { await send(`add the sound of ${d}`); } } }, "+ Sound"),
        h("button", { class: "btn small ghost", onclick: async () => { const d = await askText("The text", "for example The harbour, 1912"); if (d) op("text", { track: "titles", text: d, start: state.playhead || 0, end: (state.playhead || 0) + 3, position: "middle" }); } }, "+ Text")));
    }
    rows.append(line);
    placeLine();
    const selBar = selectionBar();
    tracksBox.replaceChildren(h("div", { class: "row between" }, h("span", { class: "muted small" }, `${clock(t.duration)} long${allClips().length ? " · click a clip to select it · drag its edges to trim" : ""}`),
      h("div", { class: "row" }, h("button", { class: "btn ghost small", onclick: () => { state.pps = Math.min(200, pps * 1.5); drawTracks(); } }, "Zoom in"),
        h("button", { class: "btn ghost small", onclick: () => { state.pps = Math.max(8, pps / 1.5); drawTracks(); } }, "Zoom out"))),
      selBar, h("div", { class: "tlscroll" }, rows), strip);
    if (state.sel.size === 1) openStrip(...allClips().find(([, cl]) => state.sel.has(cl.id)) || []); else strip.classList.add("hidden");
    if (!allClips().length) tracksBox.append(h("p", { class: "muted small" }, "Your clips will line up here, one after another."));
  }

  function clipBox(tr, cl, tiedOf) {
    const on = state.sel.has(cl.id);
    const el = h("div", { class: "clip " + tr.kind + (on ? " on" : "") + (cl.gap ? " gap" : ""), tabindex: 0, role: "button", "aria-pressed": String(on),
      "aria-label": `${cl.name}${cl.gap ? " (deleted — a gap now)" : ""}, ${ROW_NAMES[tr.kind]}, from ${cl.start.toFixed(1)} s. Delete removes it; arrow keys move it.` },
      h("span", { class: "grip l", title: "Drag to trim the start" }), h("span", { class: "cname" }, tiedOf[cl.id] ? "⛓ " : "", cl.gap ? `Gap: ${cl.name}` : cl.name), h("span", { class: "grip r", title: "Drag to trim the end" }));
    el.style.left = (cl.start * pps) + "px"; el.style.width = Math.max(14, (cl.out - cl.in) * pps) + "px";
    let drag = null;
    const tip = h("span", { class: "dragtip hidden" });
    el.append(tip);
    el.addEventListener("pointerdown", (e) => { e.stopPropagation(); drag = { x: e.clientX, mode: e.target.classList.contains("l") ? "l" : e.target.classList.contains("r") ? "r" : "m", left: cl.start * pps, w: (cl.out - cl.in) * pps }; el.setPointerCapture(e.pointerId); });
    el.addEventListener("pointermove", (e) => { if (!drag) return; const dx = e.clientX - drag.x; if (Math.abs(dx) < 3) return;
      tip.classList.remove("hidden");
      if (drag.mode === "m") { el.style.left = Math.max(0, drag.left + dx) + "px"; tip.textContent = `starts at ${clock(Math.max(0, cl.start + dx / pps))}`; }
      else if (drag.mode === "r") { el.style.width = Math.max(14, drag.w + dx) + "px"; tip.textContent = `${Math.max(0.1, (drag.w + dx) / pps).toFixed(1)} s long`; }
      else { el.style.left = Math.max(0, drag.left + dx) + "px"; el.style.width = Math.max(14, drag.w - dx) + "px"; tip.textContent = `${Math.max(0.1, (drag.w - dx) / pps).toFixed(1)} s long`; } });
    el.addEventListener("pointerup", (e) => { if (!drag) return; const dx = (e.clientX - drag.x) / pps; const mode = drag.mode; drag = null; tip.classList.add("hidden");
      if (Math.abs(dx) < 0.05) {   // a click: select it (Ctrl or Shift adds it to the ones already chosen)
        if (e.ctrlKey || e.metaKey || e.shiftKey) state.sel.has(cl.id) ? state.sel.delete(cl.id) : state.sel.add(cl.id);
        else { state.sel.clear(); state.sel.add(cl.id); }
        if (tr.kind === "video") moveTo(Math.max(cl.start, Math.min(state.playhead, clipEnd(cl) - 0.05)), false);
        drawTracks(); return; }
      if (mode === "m") { op("move", { clip: cl.id, start: Math.max(0, cl.start + dx).toFixed(2) }); if (tiedOf[cl.id] && !state.chainTold) { state.chainTold = true; toast("These move together. To move one alone, select it and press Ungroup."); } }
      else if (mode === "r") op("trim", { clip: cl.id, out: Math.max(cl.in + 0.1, cl.out + dx).toFixed(2) });
      else op("trim", { clip: cl.id, in: Math.max(0, Math.min(cl.out - 0.1, cl.in + dx)).toFixed(2) }); });
    el.addEventListener("keydown", (e) => {
      if (e.key === "Enter") { e.preventDefault(); state.sel.clear(); state.sel.add(cl.id); drawTracks(); }
      else if (e.key === "ArrowLeft" || e.key === "ArrowRight") { e.preventDefault(); e.stopPropagation(); op("move", { clip: cl.id, start: Math.max(0, cl.start + (e.key === "ArrowLeft" ? -1 : 1) * (e.shiftKey ? 1 : 0.1)).toFixed(2) }); }
    });
    return el;
  }

  // the chosen clips: what you can do with them, right above the timeline
  function selectionBar() {
    const chosen = allClips().filter(([, cl]) => state.sel.has(cl.id));
    if (!chosen.length) return h("div", { class: "selline muted small" }, allClips().length ? "Nothing selected." : "");
    const one = chosen.length === 1 ? chosen[0][1] : null;
    const tied = one && Object.values(t.tied || {}).find((ids) => ids.includes(one.id));
    const canSplit = one && !one.gap && state.playhead > one.start + 0.05 && state.playhead < clipEnd(one) - 0.05;
    return h("div", { class: "selline row", role: "toolbar", "aria-label": "The selected clips" },
      h("strong", {}, one ? one.name : `${chosen.length} clips selected`),
      h("button", { class: "btn small", onclick: () => removeChosen() }, one ? "🗑 Remove from the video" : "🗑 Remove them"),
      one ? h("button", { class: "btn small ghost", disabled: !canSplit || null, title: canSplit ? "Cuts it in two at the line" : "Move the line inside the clip first (click the clip or the ruler)", onclick: () => { op("split", { clip: one.id, at: state.playhead }); } }, "✂ Split at the line") : null,
      chosen.length > 1 ? h("button", { class: "btn small ghost", title: "Grouped clips move together", onclick: () => op("tie", { clips: chosen.map(([, cl]) => cl.id) }) }, "⛓ Group them") : null,
      tied ? h("button", { class: "btn small ghost", onclick: () => op("untie", { clip: one.id }) }, "Ungroup") : null,
      h("button", { class: "btn small ghost", onclick: () => { state.sel.clear(); drawTracks(); } }, "Done"),
      h("span", { class: "muted small" }, "Delete key removes · Ctrl+click picks more"));
  }
  async function removeChosen() {
    const ids = [...state.sel];
    if (!ids.length) return;
    state.sel.clear();
    if (ids.length === 1) await op("remove", { clip: ids[0] });
    else await op("remove-many", { clips: ids });   // one Undo step for all of them
    toast(ids.length === 1 ? "Removed from the video. It's still in your clips." : `Removed ${ids.length} clips from the video. They're still in your clips.`,
      { action: { label: "Undo", run: async () => { await api(`${V}/undo`, {}).catch(() => {}); draw(await api(V)); } } });
  }

  // ---------------------------------------------------------- one clip's settings, under the timeline
  const strip = h("div", { class: "clipstrip hidden" });
  function openStrip(tr, cl) {
    if (!tr || !cl) return strip.classList.add("hidden");
    const fadeNow = cl.fade_in >= 1 ? "long" : cl.fade_in > 0 ? "short" : "none";
    const parts = [];
    if (cl.kind !== "text") parts.push(h("div", { class: "row", role: "group", "aria-label": "Fade" }, h("span", { class: "small muted" }, "Fade in and out:"),
      ["none", "short", "long"].map((k) => h("button", { class: "chip" + (k === fadeNow ? " on" : ""), onclick: () => op("fade", { clip: cl.id, kind: k }) }, k))));
    if (cl.kind === "text") { const tx = h("input", { value: cl.text, "aria-label": "Text", class: "grow" }); tx.addEventListener("change", () => op("set", { clip: cl.id, fields: { text: tx.value } })); parts.push(tx); }
    if (cl.kind === "image") parts.push(h("div", { class: "row" }, h("span", { class: "small muted" }, "Move the camera:"),
      [["in", "Slowly in"], ["out", "Slowly out"], ["left", "To the left"], ["right", "To the right"], ["none", "Still"]].map(([k, l]) => h("button", { class: "chip" + ((cl.move || "none") === k ? " on" : ""), onclick: () => op("camera", { clip: cl.id, move: k }) }, h("span", { class: `movedemo move-${k}`, "aria-hidden": "true" }), l))),
      h("button", { class: "btn", onclick: () => cl.item ? bringToLife(cl.item, async (verb, body) => { const r = await api(`${V}/do`, { steps: [{ op: "life", clip: cl.name, motion: body.motion }], title: `bring ${cl.name} to life` }); draw(r); refreshJobs(); toast("Bringing it to life — it takes its place when ready."); }) : toast("Only pictures from your clips can be brought to life.") }, "Bring it to life"));
    if (cl.kind === "video" && tr.kind === "video") parts.push(h("button", { class: "btn", onclick: async () => { const m = await askText("What happens next?", "for example they walk to the water, for 10 seconds"); if (m) send(`carry on after ${cl.name}: ${m}`); } }, "Carry on from here"));
    if (["audio", "video"].includes(cl.kind)) { const pct = Math.round(100 * Math.pow(10, (cl.volume_db || 0) / 20));
      const v = h("input", { type: "range", min: 0, max: 200, step: 5, value: pct, "aria-label": "Volume (%)" }); v.addEventListener("change", () => op("set", { clip: cl.id, fields: { volume_db: (20 * Math.log10(Math.max(1, +v.value) / 100)).toFixed(1) } }));
      parts.push(h("label", { class: "row small" }, "Volume", v)); }
    if (tr.kind === "voice") parts.push(h("button", { class: "btn ghost", onclick: () => op("transcribe", { clip: cl.id }) }, "Subtitles from this voice"));
    if (tr.kind === "video" && cl.kind !== "text") parts.push(h("button", { class: "btn ghost", title: "Uses the voice that plays under this clip", onclick: () => op("lipsync", { clip: cl.id }) }, "Make the mouth follow the voice"));
    if (cl.item) parts.push(h("button", { class: "btn ghost", onclick: () => openItem(cl.item) }, "Open it"));
    parts.push(details("Exact numbers", h("div", { class: "row small" }, "Fade in (s)", numIn(cl, "fade_in"), "Fade out (s)", numIn(cl, "fade_out"))));
    strip.replaceChildren(h("div", { class: "row wrap" }, parts));
    strip.classList.remove("hidden");
  }
  function numIn(cl, key) { const i = h("input", { type: "number", step: 0.1, min: 0, value: cl[key] || 0, class: "num", "aria-label": key === "fade_in" ? "Fade in seconds" : "Fade out seconds" });
    i.addEventListener("change", () => op("set", { clip: cl.id, fields: { [key]: i.value } })); return i; }

  // ---------------------------------------------------------- "Who speaks?": voices you can listen to; any pasted text works as a script
  async function voiceDialog() {
    const vs = await api("videos/voices");
    let close;
    const text = h("textarea", { rows: 5, "aria-label": "What is said", placeholder: "Type a line, or paste a whole script (any layout works)" });
    const list = h("div");
    const who = h("select", { "aria-label": "Who speaks" }, vs.map((v) => h("option", { value: v.id }, v.name)));
    const check = async () => {
      if (!text.value.trim()) return text.focus();
      const r = await api(`${V}/script`, { text: text.value });
      if (!r.lines.length || r.lines.length === 1 && !/:/.test(text.value)) {   // one plain line: spoken by the voice you picked
        await api(`${V}/script`, { lines: [{ who: "", line: text.value.trim(), voice: who.value }] }); close(); toast("Speaking it — it drops in when ready."); refreshJobs(); return; }
      const names = [...new Set(r.lines.map((l) => l.who))];
      const picks = Object.fromEntries(names.map((n) => [n, h("select", { "aria-label": `${n}'s voice` }, vs.map((v) => h("option", { value: v.id }, v.name)))]));
      list.replaceChildren(h("h4", {}, "Who says what — check it"), h("ul", { class: "plainlist small" }, r.lines.map((l) => h("li", {}, h("strong", {}, l.who), ": ", l.line))),
        h("div", { class: "fields" }, names.map((n) => h("label", { class: "field" }, h("strong", {}, n), picks[n]))),
        h("button", { class: "btn primary", onclick: async () => { await api(`${V}/script`, { lines: r.lines.map((l) => ({ ...l, voice: picks[l.who].value })) });
          close(); toast("Speaking the lines, with subtitles from the same script."); refreshJobs(); } }, "Speak them"));
    };
    close = dialog(h("div", { class: "card wide" }, h("h3", {}, "Who speaks?"),
      h("div", { class: "row" }, who, ...vs.filter((v) => v.sample).slice(0, 6).map((v) => h("button", { class: "btn ghost small", onclick: () => new Audio(v.sample).play() }, `▶ ${v.name}`))),
      text, h("div", { class: "row" }, h("button", { class: "btn", onclick: check }, "Next"), h("button", { class: "btn ghost", onclick: () => close() }, "Cancel")), list), text);
  }

  // ---------------------------------------------------------- keys, like other editors: Space, Delete, Ctrl+Z / Ctrl+Y, arrows
  const keys = (e) => {
    if (state.screen !== "videos" || state.video !== vid || !c.isConnected) { document.removeEventListener("keydown", keys); return; }
    if (e.target.matches("input, textarea, select") || document.querySelector(".dlgback")) return;
    const k = e.key.toLowerCase();
    if ((e.ctrlKey || e.metaKey) && k === "z" && !e.shiftKey) { e.preventDefault(); if (t.can_undo) op("undo"); }
    else if ((e.ctrlKey || e.metaKey) && (k === "y" || (k === "z" && e.shiftKey))) { e.preventDefault(); if (t.can_redo) op("redo"); }
    else if (e.key === " " && !e.target.matches("button")) { e.preventDefault(); playing ? pause() : play(); }
    else if ((e.key === "Delete" || e.key === "Backspace") && state.sel.size) { e.preventDefault(); removeChosen(); }
    else if (e.key === "Escape" && state.sel.size) { state.sel.clear(); drawTracks(); }
  };
  document.addEventListener("keydown", keys);

  draw();
  if (state.videoStart === "describe") { state.videoStart = null; bar.placeholder = "Describe the video: what happens, how long, which shape"; bar.focus(); }
  else if (state.videoStart === "clips") { state.videoStart = null; pickClips(pid, async (ids) => { if (ids.length) draw(await api(`${V}/add-many`, { items: ids })); }); }
  else if (state.videoStart === "upload") { state.videoStart = null; setTimeout(() => clipsPanel.querySelector(".filepick input")?.click(), 0); }
  onJobsChanged = async () => { if (state.screen === "videos" && state.video === vid && !playing) { const fresh = await api(V, undefined, { quiet: true }).catch(() => null);
    if (fresh && (JSON.stringify(fresh.tracks) !== JSON.stringify(t.tracks) || JSON.stringify(fresh.pending) !== JSON.stringify(t.pending))) draw(fresh); } };
}

function smallPick(el) { el.querySelector("button").classList.add("small", "ghost"); return el; }

function viewerVideo(src) {
  let close;
  close = dialog(h("div", { class: "viewer" }, h("video", { controls: true, autoplay: true, src, class: "player" }), h("div", { class: "row" }, h("button", { class: "btn", onclick: () => close() }, "Close"))));
}
