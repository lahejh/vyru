// Videos (the video editor review, 23 Nov 2026): videos in progress in this project, a prompt bar that does the heavy
// lifting, a big player in the video's shape, clips on the left, tracks below for fine-tuning.
"use strict";

const ROW_NAMES = { video: "Video and pictures", voice: "Voices", music: "Music", effects: "Sounds", subtitles: "Subtitles", titles: "Text" };
const SHAPE_PICS = { landscape: ["TV / computer", "16 / 9"], vertical: ["Phone", "9 / 16"], square: ["Square post", "1 / 1"] };

SCREENS.videos = async (c, arg) => {
  const pid = state.project || "mystuff";
  const list = await api(`videos?project=${pid}`);
  const want = (arg && arg.id) || state.video || localStorage.getItem("vyru.video." + pid);
  const open = list.in_progress.find((v) => v.id === want) || (list.in_progress.length === 1 && !(arg && arg.all) ? list.in_progress[0] : null);
  if (open && !(arg && arg.all)) return videoEditor(c, open.id, pid);
  // all my videos: a New video card first
  const newVideo = async (add) => { const v = await api("videos", { name: "New video", project: pid, add: add || [] }); state.video = v.id; show("videos", { id: v.id }); };
  const starts = h("div", { class: "grid three" },
    h("button", { class: "tcard bigstart", onclick: async () => { const v = await api("videos", { name: "New video", project: pid }); state.video = v.id; state.videoStart = "describe"; show("videos", { id: v.id }); } },
      h("strong", {}, "Describe it"), h("span", { class: "muted small" }, "Say what the video should show; Gemma plans the scenes.")),
    h("button", { class: "tcard bigstart", onclick: () => pickClips(pid, (ids) => newVideo(ids)) }, h("strong", {}, "Use my clips"), h("span", { class: "muted small" }, "Pick pictures and clips from this project; they're joined with short fades.")),
    h("label", { class: "tcard bigstart" }, h("strong", {}, "Upload"), h("span", { class: "muted small" }, "Videos, photos or sounds from your PC (up to 500 MB each)."),
      filePicker("Choose files…", "video/*,image/*,audio/*", async (files) => { const got = await uploadFiles(files, { project: pid }); newVideo(got.filter((g) => g.item).map((g) => g.item)); }, true)));
  c.append(h("section", { class: "card" }, h("div", { class: "row between" }, h("h3", {}, "Videos in progress"),
      h("button", { class: "btn primary", onclick: () => newVideo() }, "New video")),
    list.in_progress.length ? h("div", { class: "pgrid" }, list.in_progress.map((v) => h("button", { class: "pcard", onclick: () => { state.video = v.id; show("videos", { id: v.id }); } },
      v.cover_item ? h("span", { class: "pcover" }, h("img", { src: `/api/library/${v.cover_item}/image`, alt: "" })) : h("span", { class: "pcover letter" }, "▶"),
      h("span", { class: "tname" }, v.name), h("span", { class: "muted small" }, `${clock(v.duration)} · ${SHAPE_PICS[v.shape] ? SHAPE_PICS[v.shape][0] : ""}`),
      v.shorter_of ? h("span", { class: "badges small" }, `Shorter version of ${v.shorter_of_name || "another video"}`) : null))) : starts),
    list.in_progress.length ? null : h("p", { class: "muted small" }, "Fly-throughs and turntables of 3D designs arrive here from the 3D page."));
  if (list.finished.length) c.append(h("section", { class: "card" }, h("h3", {}, "Finished videos"), h("div", { class: "lgrid" }, list.finished.map((i) => tile(i)))));
};

function pickClips(pid, done) {
  let close;
  const chosen = new Set();
  const grid = h("div", { class: "lgrid small" });
  api(`projects/${pid}/items?limit=300`).then((items) => grid.replaceChildren(...items.filter((i) => i.picture || i.video).map((i) => {
    const t = tile(i, { compact: true, drag: false, onPick: () => { chosen.has(i.id) ? chosen.delete(i.id) : chosen.add(i.id); t.classList.toggle("picked"); } });
    return t; })));
  close = dialog(h("div", { class: "card wide" }, h("h3", {}, "Pick the clips and pictures, in order"), grid,
    h("div", { class: "row" }, h("button", { class: "btn primary", onclick: () => { close(); done([...chosen]); } }, "Use them"), h("button", { class: "btn ghost", onclick: () => close() }, "Cancel"))));
}

async function videoEditor(c, vid, pid) {
  state.video = vid;
  try { localStorage.setItem("vyru.video." + pid, vid); } catch (e) { /* private mode */ }
  let t = await api(`videos/${vid}`);
  const V = `videos/${vid}`;
  const top = h("div", { class: "row between" }, h("div", { class: "row" }, h("button", { class: "btn ghost", onclick: () => show("videos", { all: true }) }, "← All my videos"),
      h("button", { class: "btn ghost", onclick: async () => { const v = await api("videos", { name: "New video", project: pid }); show("videos", { id: v.id }); } }, "New video")),
    h("div", { class: "row" }, h("button", { class: "btn ghost", id: "v-undo", onclick: () => op("undo") }, "Undo"), h("button", { class: "btn ghost", id: "v-redo", onclick: () => op("redo") }, "Redo")));
  const title = h("input", { class: "titleedit", value: t.name, "aria-label": "Video name" });
  title.addEventListener("change", () => op("rename", { name: title.value }));
  // the prompt bar
  const bar = h("input", { "aria-label": "Tell Vyru what to do with the video", placeholder: "Say what to do: join them, 15 seconds shorter, carry on with…, add a title…" });
  const reply = h("div", { id: "v-reply" });
  const send = async (text) => { text = (text || bar.value).trim(); if (!text) return bar.focus();
    reply.replaceChildren(h("p", { class: "muted small", role: "status" }, "Gemma is reading it…"));
    const r = await api(`${V}/ask`, { text }).catch(() => null); bar.value = "";
    if (!r) return reply.replaceChildren();
    if (r.question) return reply.replaceChildren(h("div", { class: "card accent" }, h("strong", {}, r.question.text),
      h("div", { class: "row" }, r.question.choices.map((ch) => h("button", { class: "chip", onclick: () => send(ch) }, ch)))));
    if (r.plan) return reply.replaceChildren(h("div", { class: "card accent" }, h("div", { class: "tag" }, "The plan"),
      h("ol", {}, r.plan.scenes.map((s, k) => h("li", {}, `Scene ${k + 1}: ${s.text}, about ${Math.round(s.seconds)} seconds`))),
      h("p", { class: "small" }, `This needs your computer's full power: ${minutes(r.plan.estimate_s)}. You can keep working.`),
      h("div", { class: "row" }, ...startButtons("Make it", r.plan.estimate_s, async (ov) => { const d = await api(`${V}/do`, { steps: r.steps, overnight: ov }); reply.replaceChildren();
        toast("On its way — it drops into the video when it's ready."); refreshJobs(); draw(d); }), h("button", { class: "btn ghost", onclick: () => reply.replaceChildren() }, "Not now"))));
    reply.replaceChildren(...[r.reply, ...(r.notes || [])].filter(Boolean).map((x) => h("p", { class: "small" }, x)), (r.jobs || []).length ? h("p", { class: "muted small" }, "Making the rest — it drops in when ready.") : null);
    draw(r); };
  bar.addEventListener("keydown", (e) => { if (e.key === "Enter") send(); });
  const mic = micButton(bar);
  const head = h("section", { class: "card" }, top, title, h("div", { class: "homebar" }, bar, mic, h("button", { class: "btn primary", onclick: () => send() }, "Go")), reply);
  const playerBox = h("div", { class: "playerbox" });
  const strip = h("div", { class: "clipstrip hidden" });
  const save = h("div", { class: "row" });
  const clipsPanel = h("aside", { class: "clipspanel card" });
  const tracksBox = h("div", { class: "card" });
  c.append(head, h("div", { class: "editgrid" }, clipsPanel, h("div", { class: "screen" }, h("section", { class: "card" }, playerBox, strip, save), tracksBox)));
  if (state.videoStart === "describe") { state.videoStart = null; bar.placeholder = "Describe the video: what happens, how long, which shape"; bar.focus(); }

  async function op(verb, body = {}) {
    try { const r = await api(`${V}/${verb}`, body);
      if (r.ask) return askAgain(r, body);
      if (r.job) { started(r, verb === "save" ? "Saving the video" : "Started"); watchJob(r.job, async (j) => { if (verb === "save" && j.state === "done") savedNote(j); else draw(await api(V)); }); return; }
      if (verb === "remove") toast("Removed from this video. The clip is still in your clips.", { undo: true, action: { label: "Undo", run: () => op("undo") } });
      draw(r);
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
    head.querySelector("#v-undo").disabled = !t.can_undo; head.querySelector("#v-redo").disabled = !t.can_redo;
    drawPlayer(); drawTracks(); drawSave();
  }

  // ---------------------------------------------------------- the player: plays the video row live (light copies)
  function drawPlayer() {
    const [, ratio] = SHAPE_PICS[t.shape] || SHAPE_PICS.landscape;
    const vid = h("video", { class: "livevid", playsinline: true, "aria-label": "The video" });
    const img = h("img", { class: "livestill hidden", alt: "" });
    const screen = h("div", { class: "screenbox" }, vid, img);
    screen.style.aspectRatio = ratio;
    const [rw, rh] = ratio.split("/").map((x) => +x);
    screen.style.width = `min(100%, calc(58vh * ${rw} / ${rh}))`;   // the player keeps the video's shape
    const time = h("span", { class: "muted small" }, `0:00 / ${clock(t.duration)}`);
    const play = h("button", { class: "btn primary" }, "Play");
    const clips = t.tracks.find((x) => x.kind === "video").clips.filter((c) => !c.gap);
    let stop = false, timer = null, audios = [];
    const halt = () => { stop = true; clearTimeout(timer); vid.pause(); audios.forEach((a) => a.pause()); audios = []; play.textContent = "Play"; };
    play.addEventListener("click", async () => {
      if (play.textContent === "Stop") return halt();
      stop = false; play.textContent = "Stop";
      const from = state.playhead || 0;
      for (const tr of t.tracks) if (["voice", "music", "effects"].includes(tr.kind)) for (const cl of tr.clips) {
        if (cl.gap || cl.start + (cl.out - cl.in) < from) continue;
        const a = new Audio(`/api/${V}/media/${cl.id}`); a.currentTime = cl.in + Math.max(0, from - cl.start);
        audios.push(a); setTimeout(() => { if (!stop) a.play().catch(() => {}); }, Math.max(0, cl.start - from) * 1000);
        setTimeout(() => a.pause(), Math.max(0, cl.start + (cl.out - cl.in) - from) * 1000);
      }
      const t0 = performance.now() / 1000 - from;
      for (const cl of clips) {
        if (stop) break;
        const end = cl.start + (cl.out - cl.in);
        if (end < from) continue;
        const wait = cl.start - (performance.now() / 1000 - t0);
        if (wait > 0) await new Promise((ok) => { timer = setTimeout(ok, wait * 1000); });
        if (stop) break;
        const into = Math.max(0, performance.now() / 1000 - t0 - cl.start);
        if (cl.kind === "image") { vid.classList.add("hidden"); img.classList.remove("hidden"); img.src = `/api/${V}/media/${cl.id}`;
          img.className = "livestill" + (cl.move ? ` move-${cl.move}` : ""); img.style.animationDuration = `${cl.out - cl.in}s`;
          await new Promise((ok) => { timer = setTimeout(ok, ((cl.out - cl.in) - into) * 1000); }); }
        else { img.classList.add("hidden"); vid.classList.remove("hidden"); vid.src = `/api/${V}/media/${cl.id}`; vid.currentTime = cl.in + into;
          await vid.play().catch(() => {}); await new Promise((ok) => { timer = setTimeout(ok, ((cl.out - cl.in) - into) * 1000); }); vid.pause(); }
        time.textContent = `${clock(Math.min(t.duration, end))} / ${clock(t.duration)}`;
      }
      halt();
    });
    const exact = h("button", { class: "btn ghost", onclick: () => op("preview") }, t.preview_at ? "Watch the exact version again" : "Watch the exact version");
    playerBox.replaceChildren(screen, h("div", { class: "row" }, play, time, exact,
      t.preview_at ? h("button", { class: "linkbtn small", onclick: () => viewerVideo(`/api/${V}/preview?v=${t.preview_at}`) }, "Open the last exact version") : null));
  }

  // ---------------------------------------------------------- save: one button; shapes and versions under More options
  function drawSave() {
    let shape = t.shape;
    const picks = h("div", { class: "row shapes", role: "radiogroup", "aria-label": "Shape" }, Object.entries(SHAPE_PICS).map(([k, [label, ratio]]) => {
      const b = h("button", { class: "shapepick" + (k === shape ? " on" : ""), role: "radio", "aria-checked": String(k === shape), onclick: () => { shape = k; picks.querySelectorAll(".shapepick").forEach((x) => { x.classList.toggle("on", x === b); x.setAttribute("aria-checked", String(x === b)); }); } },
        h("span", { class: "shapebox" }), label);
      b.querySelector(".shapebox").style.aspectRatio = ratio; return b; }));
    const subs = h("select", { "aria-label": "Subtitles" }, h("option", { value: "video" }, "Subtitles on the video, always visible"), h("option", { value: "file" }, "Subtitles as a separate file, can be switched off"));
    const hasSubs = t.tracks.find((x) => x.kind === "subtitles").clips.length;
    save.replaceChildren(h("button", { class: "btn primary", onclick: () => op("save", { shape, subtitles: subs.value }) }, "Save video"), picks, hasSubs ? subs : null,
      details("More options",
        h("div", { class: "row" }, h("button", { class: "btn ghost", onclick: async () => { const s = await askText("How many seconds long?", "for example 30"); if (s) { const v = await api(`${V}/shorter`, { seconds: parseFloat(s) }); toast(`Made ${v.name}, its own video in progress.`); show("videos", { id: v.id }); } } }, "Make a shorter version"),
          t.shape !== shape ? null : null,
          h("button", { class: "btn ghost", onclick: () => cropDialog() }, "Move the crop for other shapes")),
        h("p", { class: "muted small" }, "Saved videos land in this project, named after the video and its shape, and are never deleted by Vyru.")));
  }
  function cropDialog() {
    let close;
    const r = h("input", { type: "range", min: 0, max: 1, step: 0.05, value: t.crop_x ?? 0.5, "aria-label": "Where the crop sits, left to right" });
    close = dialog(h("div", { class: "card" }, h("h3", {}, "Where the crop sits"), h("p", { class: "muted small" }, "When a video is saved in another shape, the frame is cropped. Slide to keep the subject in."), r,
      h("div", { class: "row" }, h("button", { class: "btn primary", onclick: () => { close(); op("crop", { x: +r.value }); } }, "Use it"), h("button", { class: "btn ghost", onclick: () => close() }, "Cancel"))));
  }

  // ---------------------------------------------------------- the clips on the left (Recently deleted at the bottom)
  async function drawClips() {
    const [items, bin] = await Promise.all([api(`projects/${pid}/items?limit=300`), api("bin").catch(() => ({ rows: [] }))]);
    const usable = items.filter((i) => i.picture || i.video || i.audio);
    const gone = bin.rows.filter((r) => r.type === "item" && r.project_id === pid);
    clipsPanel.replaceChildren(h("h3", {}, "Your clips"),
      h("div", { class: "row" }, filePicker("Add from your PC", "video/*,image/*,audio/*", async (files) => { const got = await uploadFiles(files, { project: pid }); await api(`${V}/add-many`, { items: got.filter((g) => g.item).map((g) => g.item) }); draw(await api(V)); drawClips(); }, true)),
      usable.length ? h("div", { class: "cliplist" }, usable.map((i) => h("div", { class: "clipitem" }, tile(i, { compact: true, drag: false, meta: i.type, onPick: () => openItem(i.id) }),
        h("button", { class: "btn small", onclick: () => op("add", { item: i.id, start: state.lineMoved ? state.playhead : null }) }, state.lineMoved ? "Add here" : "Add")))) : h("p", { class: "muted small" }, "No clips in this project yet."),
      details(`Recently deleted (${gone.length})`, gone.length ? h("ul", { class: "plainlist small" }, gone.map((r) => h("li", {}, r.name, " ",
        h("button", { class: "linkbtn", onclick: async () => { await api("bin/restore", { rows: [{ type: "item", id: r.id }] }); toast("Brought back."); drawClips(); draw(await api(V)); } }, "Bring back")))) : h("p", { class: "muted small" }, "Nothing here.")));
  }

  // ---------------------------------------------------------- the rows: video first, + Voice / Music / Sound / Text, the rest only when used
  function drawTracks() {
    const pps = state.pps || Math.max(20, Math.min(120, 900 / Math.max(t.duration, 5)));
    const width = Math.max(600, (t.duration + 10) * pps);
    const rows = h("div", { class: "tracks" });
    const line = h("div", { class: "playline" });
    const setLine = (s) => { state.playhead = Math.max(0, s); line.style.left = (120 + state.playhead * pps) + "px"; };
    const ruler = h("div", { class: "ruler", "aria-hidden": "true" }); ruler.style.width = width + "px";
    const every = pps >= 60 ? 1 : pps >= 25 ? 2 : pps >= 12 ? 5 : 10;
    for (let s = 0; s <= t.duration + 10; s += every) { const tk = h("span", { class: "tick" }, clock(s)); tk.style.left = (s * pps) + "px"; ruler.append(tk); }
    ruler.addEventListener("click", (e) => { const r = ruler.getBoundingClientRect(); setLine((e.clientX - r.left) / pps); state.lineMoved = true; drawClips(); });
    rows.append(h("div", { class: "trackrow rulerrow" }, h("div", { class: "tlabel small" }, ""), h("div", { class: "lanewrap" }, ruler)));
    const tiedOf = {};
    Object.values(t.tied || {}).forEach((ids) => ids.forEach((id) => { tiedOf[id] = ids; }));
    for (const tr of t.tracks) {
      if (tr.kind !== "video" && !tr.clips.length) continue;   // empty rows stay hidden; the way in is the + line
      const lane = h("div", { class: "lane" }); lane.style.width = width + "px";
      for (const cl of tr.clips) {
        const el = h("div", { class: "clip " + tr.kind + (state.clip === cl.id ? " on" : "") + (cl.gap ? " gap" : ""), tabindex: 0, role: "button",
          "aria-label": `${cl.name}${cl.gap ? " (deleted — a gap now)" : ""}, ${ROW_NAMES[tr.kind]}, from ${cl.start.toFixed(1)} s. Arrow keys move it, Delete removes it.` },
          h("span", { class: "grip l" }), h("span", { class: "cname" }, tiedOf[cl.id] ? "⛓ " : "", cl.gap ? `Gap: ${cl.name}` : cl.name), h("span", { class: "grip r" }));
        el.style.left = (cl.start * pps) + "px"; el.style.width = Math.max(14, (cl.out - cl.in) * pps) + "px";
        let drag = null;
        el.addEventListener("pointerdown", (e) => { drag = { x: e.clientX, mode: e.target.classList.contains("l") ? "l" : e.target.classList.contains("r") ? "r" : "m", left: cl.start * pps, w: (cl.out - cl.in) * pps }; el.setPointerCapture(e.pointerId); });
        el.addEventListener("pointermove", (e) => { if (!drag) return; const dx = e.clientX - drag.x;
          if (drag.mode === "m") el.style.left = Math.max(0, drag.left + dx) + "px"; else if (drag.mode === "r") el.style.width = Math.max(14, drag.w + dx) + "px";
          else { el.style.left = Math.max(0, drag.left + dx) + "px"; el.style.width = Math.max(14, drag.w - dx) + "px"; } });
        el.addEventListener("pointerup", (e) => { if (!drag) return; const dx = (e.clientX - drag.x) / pps; const mode = drag.mode; drag = null;
          if (Math.abs(dx) < 0.05) { state.clip = cl.id; drawTracks(); openStrip(tr, cl); return; }
          if (mode === "m") { op("move", { clip: cl.id, start: Math.max(0, cl.start + dx).toFixed(2) }); if (tiedOf[cl.id] && !state.chainTold) { state.chainTold = true; toast("These move together. To move one alone, click it and press Unlink."); } }
          else if (mode === "r") op("trim", { clip: cl.id, out: (cl.out + dx).toFixed(2) });
          else op("trim", { clip: cl.id, in: Math.max(0, cl.in + dx).toFixed(2) }); });
        el.addEventListener("keydown", (e) => {
          if (e.key === "Enter" || e.key === " ") { e.preventDefault(); state.clip = cl.id; drawTracks(); openStrip(tr, cl); }
          else if (e.key === "ArrowLeft" || e.key === "ArrowRight") { e.preventDefault(); op("move", { clip: cl.id, start: Math.max(0, cl.start + (e.key === "ArrowLeft" ? -1 : 1) * (e.shiftKey ? 1 : 0.1)).toFixed(2) }); }
          else if (e.key === "Delete" || e.key === "Backspace") { e.preventDefault(); state.clip = null; op("remove", { clip: cl.id }); }
        });
        lane.append(el);
      }
      rows.append(h("div", { class: "trackrow" }, h("div", { class: "tlabel small" }, ROW_NAMES[tr.kind]), h("div", { class: "lanewrap" }, lane)));
      if (tr.kind === "video") rows.append(h("div", { class: "addline" },
        h("button", { class: "btn small ghost", onclick: () => voiceDialog() }, "+ Voice"),
        smallPick(filePicker("+ Music", "audio/*", async (files) => { const got = await uploadFiles(files, { project: pid }); if (got[0] && got[0].item) { await api(`${V}/add`, { item: got[0].item, track: "music", start: 0 }); draw(await api(V)); toast("Music is made quieter when someone speaks."); } })),
        h("button", { class: "btn small ghost", onclick: async () => { const d = await askText("What sound?", "for example a door creaks open"); if (d) op("ask", { text: `add the sound of ${d}` }).then(() => toast("Making the sound — it drops in when ready.")); } }, "+ Sound"),
        h("button", { class: "btn small ghost", onclick: async () => { const d = await askText("The text", "for example The harbour, 1912"); if (d) op("text", { track: "titles", text: d, start: state.playhead || 0, end: (state.playhead || 0) + 3, position: "middle" }); } }, "+ Text")));
    }
    rows.append(line);
    setLine(state.playhead || 0);
    tracksBox.replaceChildren(h("div", { class: "row between" }, h("span", { class: "muted small" }, `${clock(t.duration)} long`),
      h("div", { class: "row" }, h("button", { class: "btn ghost small", onclick: () => { state.pps = Math.min(200, pps * 1.5); drawTracks(); } }, "Zoom in"),
        h("button", { class: "btn ghost small", onclick: () => { state.pps = Math.max(8, pps / 1.5); drawTracks(); } }, "Zoom out"))),
      h("div", { class: "tlscroll" }, rows));
    // the selected clip's strip opens again after a redraw
    const sel = t.tracks.flatMap((tr) => tr.clips.map((cl) => [tr, cl])).find(([, cl]) => cl.id === state.clip);
    if (sel && !strip.classList.contains("hidden")) openStrip(...sel); else if (!sel) strip.classList.add("hidden");
  }

  // ---------------------------------------------------------- a clip's settings: a strip under the player (never over the clips)
  function openStrip(tr, cl) {
    const fadeNow = cl.fade_in >= 1 ? "long" : cl.fade_in > 0 ? "short" : "none";
    const fades = h("div", { class: "row", role: "group", "aria-label": "Fade" }, h("span", { class: "small muted" }, "Fade:"),
      ["none", "short", "long"].map((k) => h("button", { class: "chip" + (k === fadeNow ? " on" : ""), onclick: () => op("fade", { clip: cl.id, kind: k }) }, k)));
    const parts = [h("strong", {}, cl.name), cl.kind !== "text" ? fades : null];
    if (cl.kind === "text") { const tx = h("input", { value: cl.text, "aria-label": "Text", class: "grow" }); tx.addEventListener("change", () => op("set", { clip: cl.id, fields: { text: tx.value } })); parts.push(tx); }
    if (cl.kind === "image") parts.push(h("div", { class: "row" }, h("span", { class: "small muted" }, "Move the camera:"),
      [["in", "Slowly in"], ["out", "Slowly out"], ["left", "To the left"], ["right", "To the right"], ["none", "Still"]].map(([k, l]) => h("button", { class: "chip" + ((cl.move || "none") === k ? " on" : ""), onclick: () => op("camera", { clip: cl.id, move: k }) }, h("span", { class: `movedemo move-${k}`, "aria-hidden": "true" }), l))),
      h("button", { class: "btn", onclick: () => cl.item ? bringToLife(cl.item, async (verb, body) => { const r = await api(`${V}/do`, { steps: [{ op: "life", clip: cl.name, motion: body.motion }] }); draw(r); toast("Bringing it to life — it takes its place when ready."); }) : toast("Only pictures from your clips can be brought to life.") }, "Bring it to life"));
    if (cl.kind === "video" && tr.kind === "video") parts.push(h("button", { class: "btn", onclick: async () => { const m = await askText("What happens next?", "for example the kite lifts away"); if (m) send(`carry on after ${cl.name}: ${m}`); } }, "Carry on"));
    if (["audio", "video"].includes(cl.kind)) { const pct = Math.round(100 * Math.pow(10, (cl.volume_db || 0) / 20));
      const v = h("input", { type: "range", min: 0, max: 200, step: 5, value: pct, "aria-label": "Volume (%)" }); v.addEventListener("change", () => op("set", { clip: cl.id, fields: { volume_db: (20 * Math.log10(Math.max(1, +v.value) / 100)).toFixed(1) } }));
      parts.push(h("label", { class: "row small" }, "Volume", v)); }
    if (tr.kind === "voice") parts.push(h("button", { class: "btn ghost", onclick: () => op("transcribe", { clip: cl.id }) }, "Subtitles from this voice"));
    if (tr.kind === "video" && cl.kind !== "text") parts.push(h("button", { class: "btn ghost", title: "Uses the voice that plays under this clip", onclick: () => op("lipsync", { clip: cl.id }) }, "Make the mouth follow the voice"));
    const tied = Object.values(t.tied || {}).find((ids) => ids.includes(cl.id));
    parts.push(tied ? h("button", { class: "btn ghost", onclick: () => op("untie", { clip: cl.id }) }, "⛓ Unlink") : null,
      h("button", { class: "btn ghost", onclick: () => op("split", { clip: cl.id, at: state.playhead || 0 }) }, "Split at the line"),
      details("More", h("div", { class: "row small" }, "Exact fade (seconds)", numIn(cl, "fade_in"), numIn(cl, "fade_out"))),
      h("button", { class: "btn ghost", onclick: () => { state.clip = null; op("remove", { clip: cl.id }); } }, "Remove from this video"),
      h("button", { class: "btn ghost", onclick: () => { strip.classList.add("hidden"); state.clip = null; drawTracks(); } }, "Close"));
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

  draw();
  drawClips();
  onJobsChanged = async () => { if (state.screen === "videos" && state.video === vid && !state.clip) { const fresh = await api(V).catch(() => null); if (fresh && JSON.stringify(fresh.tracks) !== JSON.stringify(t.tracks)) draw(fresh); } };
}

function smallPick(el) { el.classList.add("small", "ghost"); return el; }

function viewerVideo(src) {
  let close;
  close = dialog(h("div", { class: "viewer" }, h("video", { controls: true, autoplay: true, src, class: "player" }), h("div", { class: "row" }, h("button", { class: "btn", onclick: () => close() }, "Close"))));
}
