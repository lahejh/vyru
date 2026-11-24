// Home: one quiet bar with a type tag, choices that fit the type, one row of results (Home review, 23 Nov 2026).
"use strict";

const TYPES = [
  { key: "Picture", line: "a picture of anything", ex: "A lighthouse on a cliff at dusk, painted" },
  { key: "Video", line: "a short video", ex: "Waves rolling onto a beach at sunset, 10 seconds" },
  { key: "Character", line: "a character you can use again", ex: "A tall courier with a red scarf and short silver hair" },
  { key: "3D", line: "a 3D design with real sizes", ex: "A small oak side table, 50 cm high" },
  { key: "Sound", line: "a voice or a sound", ex: "Rain on a tin roof with distant thunder" },
  { key: "Question", line: "a question about Vyru", ex: "How do I fix part of a picture?" },
];
// the choices under the bar, per type; each ends with "Other…" so you can type your own
const CHOICES = {
  Picture: [["Style", ["Manhwa", "Anime", "Realistic", "Cartoon", "Painted"], "in {} style"],
    ["Shape", ["Square", "Tall", "Wide"], "{} picture"], ["Who", "characters", "with {}"]],
  Video: [["Length", ["5 seconds", "10 seconds", "30 seconds"], "{} long"], ["Shape", ["TV / computer", "Phone", "Square post"], "shaped for {}"],
    ["Who", "characters", "with {}"]],
  Character: [["Style", ["Manhwa", "Anime", "Realistic", "Cartoon", "Painted"], "in {} style"]],
  "3D": [["Size", [], "about {}"], ["Material", ["Oak", "Walnut", "Steel", "Marble", "Fabric"], "made of {}"]],
  Sound: [["Kind", ["A voice line", "A sound effect", "Background ambience"], "{}"]],
  Question: [],
};
const BIG_PAGE = { "3D": "design3d", Book: "books" };

SCREENS.home = (c) => {
  const st = state.home || (state.home = { chosen: {}, starting: null });
  const typeKey = st.type || state.type;
  const T = TYPES.find((t) => t.key === typeKey) || TYPES[0];
  const input = growBox({ id: "cmd", "aria-label": `Describe ${T.line}`, autocomplete: "off",
    placeholder: st.starting ? `Say what to change in ${st.starting.name}` : `Describe ${T.line}, in your own words` }, () => submit());
  const tag = h("button", { class: "typetag", "aria-haspopup": "true", title: "What you're making (click to change)" }, T.key, " ▾");
  const typeMenu = h("div", { class: "menubody card hidden", role: "menu" }, TYPES.map((t) => h("button", { class: "btn ghost", role: "menuitem",
    onclick: () => { st.type = t.key; st.typeChosen = true; state.type = t.key; try { localStorage.setItem("vyru.type", t.key); } catch (e) { /* private */ } st.chosen = {}; show("home"); } }, t.key, h("span", { class: "muted small" }, ` — ${t.line}`))));
  tag.addEventListener("click", () => typeMenu.classList.toggle("hidden"));
  const clip = filePicker("📎", "image/*,video/*,audio/*", async (files) => {
    const got = await uploadFiles(files);
    const pic = got.find((g) => g.item);
    if (pic) { st.starting = { id: pic.item, name: pic.name, fresh: true }; show("home"); toast("Added. Say what to make from it, or what to change."); }
  }, true);
  clip.querySelector("button").setAttribute("aria-label", "Add pictures, videos or sounds");
  clip.querySelector("button").classList.add("icon");
  const mic = micButton(input);
  const plus = h("button", { class: "icon", "aria-label": "Start from an example", title: "Start from an example", onclick: () => show("starts") }, "+");
  const go = h("button", { class: "btn primary", onclick: () => submit() }, st.starting ? "Change it" : "Go");
  const bar = h("div", { class: "homebar", id: "homebar" }, plus, tag, input, mic, clip, go);
  // up-arrow brings back what you typed before (per project; a private project's words stay out)
  let back = -1;
  const dropAttachment = () => {   // × on a picture you attached and didn't use: it isn't kept
    const s0 = st.starting; st.starting = null;
    if (s0 && s0.fresh) api("library/delete", { ids: [s0.id] }, { quiet: true }).then(() => toast("Taken off; the picture is in Recently deleted.",
      { undo: true, action: { label: "Undo", run: async () => { await api("library/restore", { ids: [s0.id] }); st.starting = { ...s0 }; show("home"); } } })).catch(() => {});
  };
  input.addEventListener("keydown", (e) => {
    if (e.key === "Escape") { input.value = ""; input.fit(); dropAttachment(); $("plan-home")?.replaceChildren(); }
    else if (input.value.includes("\n")) { /* several lines: the arrows move in the text */ }
    else if (e.key === "ArrowUp") { const hist = promptHistory(); if (!hist.length) return; e.preventDefault(); back = Math.min(back + 1, hist.length - 1); input.value = hist[back]; }
    else if (e.key === "ArrowDown") { const hist = promptHistory(); if (back <= 0) { back = -1; input.value = ""; return; } e.preventDefault(); back -= 1; input.value = hist[back]; }
  });
  input.addEventListener("input", () => { back = -1; });
  // the choices under the bar
  const choiceRow = h("div", { class: "row choices" });
  const drawChoices = async () => {
    const groups = CHOICES[T.key] || [];
    const chars = groups.some((g) => g[1] === "characters") ? (await api("shared").catch(() => [])).find((s) => s.key === "characters")?.items || [] : [];
    choiceRow.replaceChildren(...groups.map(([label, opts, words]) => {
      const list = opts === "characters" ? chars.filter((x) => x.state === "ready").map((x) => x.name) : opts;
      const now = st.chosen[label];
      const sel = h("select", { class: "optsel" + (now ? " on" : ""), "aria-label": label },
        h("option", { value: "" }, now ? `${label}: ${now}` : label),
        list.map((o) => h("option", { value: o, selected: o === now }, o)), h("option", { value: "__other" }, "Other…"),
        now ? h("option", { value: "__none" }, `No ${label.toLowerCase()} choice`) : null);
      sel.addEventListener("change", async () => {
        if (sel.value === "__other") { const own = await askText(`${label}: your own words`); if (own) st.chosen[label] = own; }
        else if (sel.value === "__none" || !sel.value) delete st.chosen[label];
        else st.chosen[label] = sel.value;
        st.words = Object.fromEntries(groups.map(([l, , w]) => [l, w]));
        drawChoices();
      });
      return sel;
    }), st.starting ? h("span", { class: "chip on" }, h("img", { class: "mini", src: `/api/library/${st.starting.id}/image`, alt: "" }), `Starting from: ${shortValue(st.starting.name, 30)}`,
      h("button", { class: "btn ghost small", "aria-label": "Don't start from it", title: "Take this picture off", onclick: () => { dropAttachment(); show("home"); } }, "✕ Remove")) : null,
    st.reference ? h("span", { class: "chip on" }, `In the style of: ${shortValue(st.reference.name, 30)}`,
      h("button", { class: "linkbtn", "aria-label": "Stop using it as the style", onclick: () => { st.reference = null; show("home"); } }, " ×")) : null);
    st.words = Object.fromEntries(groups.map(([l, , w]) => [l, w]));
  };
  drawChoices();

  const where = currentProject();
  c.append(h("section", { class: "homehead" },
    h("h2", { class: "big" }, where && where.kind === "book" ? `What next for ${where.name}?` : "What do you want to make?"),
    h("p", { class: "muted" }, "Pictures, videos, characters, 3D designs and sounds. Say it in your own words; Gemma only asks when a wrong guess would cost you time."),
    bar, typeMenu, choiceRow, h("div", { id: "plan-home" })));
  const lists = h("div", { id: "home-lists", class: "screen" });
  c.append(lists);
  homeLists(lists);
  onJobsChanged = () => { if (state.screen === "home") homeLists(lists); };
  if (st.plan) renderPlan();
  input.focus();

  async function submit() {
    const text = input.value.trim();
    if (!text) return input.focus();
    rememberPrompt(text);
    if (st.starting) {   // say what to change in the picture you started from
      st.starting.fresh = false;   // used: it's kept
      const res = await api(`library/${st.starting.id}/change`, { change: text, project: state.project });
      input.value = ""; st.starting = null; started(res, "Changing it — it shows under Just made when it's ready"); show("home"); return;
    }
    const looksLikeQuestion = /\?\s*$/.test(text) && !st.typeChosen;
    if (T.key === "Question" || looksLikeQuestion) return answerQuestion(text);
    const chosen = Object.entries(st.chosen).map(([k, v]) => (st.words[k] || "{}").replace("{}", v));
    $("plan-home").replaceChildren(h("p", { class: "muted", role: "status" }, "Gemma is reading it…"));
    try {
      const res = await api("guide/plan", { text, type: T.key, chosen, template: st.template || null });
      if (res.pick_template) { renderPick(res.pick_template); return; }
      st.plan = res; st.template = null;
      if (res.type && res.type !== T.key && res.type !== "Book") {   // your words win: the tag follows them
        st.type = res.type; toast(`That sounds like a ${res.type.toLowerCase()}, so the tag now says ${res.type}.`);
        show("home"); return;
      }
      renderPlan();
    } catch (e) { $("plan-home").replaceChildren(); }
  }

  async function answerQuestion(text) {
    const box = $("plan-home");
    box.replaceChildren(h("p", { class: "muted", role: "status" }, "Looking in Vyru's help…"));
    const r = await api("help/answer", { q: text }).catch(() => null);
    if (!r) return box.replaceChildren();
    box.replaceChildren(h("section", { class: "card accent" }, h("div", { class: "tag" }, "Answer"),
      r.answer ? h("p", {}, r.answer) : h("p", {}, r.pages.length ? "Here's what Vyru's help says:" : "Vyru's help doesn't cover that yet."),
      !r.answer && r.pages.length ? r.pages.slice(0, 2).map(helpText) : null,
      r.answer && r.pages.length ? details("Where this comes from", r.pages.map(helpText)) : null,
      h("div", { class: "row" }, h("button", { class: "btn ghost", onclick: () => show("help", text) }, "Open Help"),
        h("button", { class: "btn ghost", onclick: () => box.replaceChildren() }, "Close"))));
  }
};

function promptHistory() {
  const p = currentProject();
  if (p && p.private) return [];
  try { return JSON.parse(localStorage.getItem("vyru.history." + (state.project || "mystuff")) || "[]"); } catch (e) { return []; }
}
function rememberPrompt(text) {
  const p = currentProject();
  if (p && p.private) return;   // a private project's words stay out of the history
  const list = [text, ...promptHistory().filter((x) => x !== text)].slice(0, 50);
  try { localStorage.setItem("vyru.history." + (state.project || "mystuff"), JSON.stringify(list)); } catch (e) { /* private mode */ }
}

function renderPick(ids) {
  const box = $("plan-home"); if (!box) return;
  box.replaceChildren(h("div", { class: "card accent" }, h("div", { class: "tag" }, "Which of these did you mean?"),
    h("div", { class: "row" }, ids.map((id) => { const t = state.templates.find((x) => x.id === id) || { id, name: id };
      return h("button", { class: "chip", onclick: () => { state.home.template = t.id; $("cmd").focus(); toast(`Now press Go again for ${t.name.toLowerCase()}.`); } }, t.name); }))));
}

function needLabel(tpl, key) { const n = tpl && tpl.needs.find((x) => x.key === key); return n ? n.label : key; }

// Gemma's plan, under the bar: what's settled (click to change), what's still open, the time, Start
function renderPlan() {
  const st = state.home, p = st.plan, box = $("plan-home"); if (!box || !p) return;
  const tpl = state.templates.find((t) => t.id === p.template);
  const said = Object.entries(p.values).filter(([, v]) => v.confirmed);
  const n = p.questions.length;
  const doStart = async (overnight) => {
    const res = await api("guide/approve", { plan: p.id, start_now: !overnight, overnight, project: state.project,
      reference: st.reference ? st.reference.id : null });
    st.plan = null; box.replaceChildren(); $("cmd").value = "";
    started({ ...res, tonight: overnight }, "Started");
    const page = BIG_PAGE[p.type] || (p.weight === "heavy" && p.type === "Video" ? "videos" : null);
    if (page) show(page);
    else homeLists($("home-lists"));
  };
  box.replaceChildren(h("div", { class: "card accent plan" },
    h("div", { class: "row between" }, h("div", {}, h("div", { class: "tag" }, "Gemma's plan"), h("h3", {}, p.template_name)),
      h("span", { class: "chip" }, n ? `${plural(n, "question", "questions")} left` : "Ready")),
    said.length ? h("div", { class: "row small" }, said.map(([k, v]) => h("button", { class: "chip settled", title: `Change: ${String(v.value)}`,
      onclick: async () => { st.plan = await api("guide/reopen", { plan: p.id, key: k }); renderPlan(); } },
      `${needLabel(tpl, k)}: ${shortValue(v.value, 40)}`, v.source === "default" ? h("span", { class: "muted" }, " (usual)") : v.source === "you_choose" ? h("span", { class: "muted" }, " (Gemma chose)") : null))) : null,
    p.questions.map((q) => questionRow(p, q)),
    h("div", { class: "row" }, ...startButtons("Start", p.estimate_s, doStart, true, !p.ready),
      !p.ready ? h("span", { class: "muted small" }, `Answer ${n === 1 ? "the question" : `the ${n} questions`} above to start.`) : null,
      h("button", { class: "btn ghost", onclick: () => { st.plan = null; box.replaceChildren(); $("cmd").focus(); } }, "Change my words"))));
  if (p.ready) box.querySelector(".btn.primary")?.focus();
}

function questionRow(p, q) {
  const st = state.home;
  const send = async (body) => { st.plan = await api("guide/answer", { plan: p.id, key: q.key, ...body }); renderPlan(); };
  const suggestion = q.reason !== "needs_unit" && q.guess != null && q.guess !== "" ? q.guess : null;
  const row = h("div", { class: "q" }, h("div", { class: "row between" }, h("strong", {}, q.text),
    q.reason === "guess" ? h("span", { class: "chip suggest" }, "Gemma's guess: " + shortValue(cap(q.guess), 40))
      : suggestion ? h("span", { class: "chip suggest" }, "Suggested: " + shortValue(cap(suggestion), 40)) : null));
  const opts = h("div", { class: "row" });
  if (q.reason === "needs_unit") {
    ["mm", "cm", "m", "in"].forEach((u) => opts.append(h("button", { class: "chip", onclick: () => send({ value: `${q.guess} ${u}` }) }, `${q.guess} ${u}`)));
    row.append(opts); return row;
  }
  if (q.choices.length) q.choices.forEach((ch) => opts.append(h("button", { class: "chip" + (q.guess === ch.value ? " suggested" : ""), onclick: () => send({ value: ch.value }) }, ch.label)));
  if (q.choices.length || ["text", "number", "size", "range"].includes(q.kind)) {
    const inp = h("input", { "aria-label": q.text, value: q.guess && q.reason !== "missing" && !q.choices.length ? q.guess : "",
      placeholder: q.kind === "size" ? "for example 80 cm" : q.choices.length ? "Other…" : "" });
    inp.addEventListener("keydown", (e) => { if (e.key === "Enter" && inp.value.trim()) send({ value: inp.value.trim() }); });
    opts.append(inp, h("button", { class: "btn", onclick: () => inp.value.trim() && send({ value: inp.value.trim() }) }, "OK"));
  } else if (q.kind === "file") {
    opts.append(filePicker("Choose the file…", ".docx,.txt,.md,.pdf", async (files) => { const up = (await uploadFiles(files, { purpose: "import" }))[0]; if (up) send({ value: up.path }); }));
  } else if (["image", "item"].includes(q.kind)) {
    const need = (state.templates.find((t) => t.id === p.template)?.needs || []).find((x) => x.key === q.key) || {};
    opts.append(pickerRow({ ...q, item_kind: need.item_kind, item_type: need.item_type }, send));
  }
  if (q.reason === "guess") opts.append(h("button", { class: "btn ghost", onclick: async () => { st.plan = await api("guide/confirm", { plan: p.id, key: q.key }); renderPlan(); } }, "Keep Gemma's guess"));
  if (!["image", "item", "file"].includes(q.kind))
    opts.append(h("button", { class: "btn ghost", onclick: () => send({ you_choose: true }) }, suggestion ? `Let Gemma pick (${shortValue(cap(suggestion), 24)})` : "Let Gemma pick"));
  row.append(opts);
  return row;
}

// picking a picture or a library thing for a question
function pickerRow(q, send) {
  const row = h("div", { class: "row" });
  if (q.kind === "image") row.append(filePicker("Choose a picture…", "image/*", async (files) => { const up = (await uploadFiles(files))[0]; if (up && up.item) send({ value: up.item }); }));
  const path = q.kind === "image" ? `search?type=Picture${state.project ? "&project=" + state.project : ""}` : `search?q=`;
  api(path).then((items) => {
    // only what the template can use: a LoRA set takes characters and style kits, a video template only videos
    if (q.kind === "item" && q.item_kind) items = items.filter((i) => q.item_kind.split("|").includes(i.kind) && (!q.item_type || i.type === q.item_type));
    row.append(...items.slice(0, 12).map((i) => h("button", { class: "chip", onclick: () => send({ value: i.id }) },
      i.picture ? h("img", { class: "mini", src: `/api/library/${i.id}/image`, alt: "", onerror: (e) => e.target.remove() }) : null, shortValue(i.name, 30))));
  });
  return row;
}

// Home's lists: where you left off (one slim line), "N to look at", and one row of what was just made
async function homeLists(box) {
  if (!box) return;
  const d = await api(`home${state.project ? "?project=" + state.project : ""}`).catch(() => null);
  if (!d || !box.isConnected) return;
  const st = state.home || {};
  const running = state.jobs.filter((j) => ["running", "queued"].includes(j.state) && (!state.project || j.project_id === state.project)).slice(0, 6);
  const parts = [];
  if (d.first_run && !d.recent.length) {
    parts.push(h("section", { class: "card firstrun" }, h("p", {}, "New here? Try one of these — click it, then press Go:"),
      h("div", { class: "row" }, TYPES.slice(0, 3).map((t) => h("button", { class: "chip", onclick: () => { st.type = t.key; st.typeChosen = true; state.type = t.key; show("home"); setTimeout(() => { $("cmd").value = t.ex; $("cmd").focus(); }, 0); } }, t.ex)))));
  }
  if (d.left_off.length) parts.push(h("div", { class: "leftoff" }, h("span", { class: "muted small" }, "Pick up where you left off:"),
    d.left_off.map((l) => h("button", { class: "chip", onclick: () => { if (l.project) { setProject(l.project); show("book", l.project); } else { show("videos", { id: l.video }); } } },
      l.cover ? h("img", { src: l.cover, alt: "", draggable: "false" }) : null, `${l.what}: ${l.name}`))));
  if (d.to_look_at) parts.push(h("button", { class: "lookat", onclick: () => show("review", { ids: d.look_ids }) },
    h("strong", {}, lookWords(d.look_kinds, d.to_look_at)), h("span", { class: "muted small" }, " — Vyru wasn't sure about them. Open them to keep them or make them again.")));
  const tiles = [...running.map((j) => h("div", { class: "tile working", role: "status" }, h("span", { class: "tpic" }, h("span", { class: "ticon" }, "…")),
      h("span", { class: "tname" }, j.title), h("span", { class: "muted small live-timer", "data-started": j.started || Date.now() / 1000, "data-progress": j.progress || 0 }, j.state === "queued" ? "up next" : ""),
      j.note ? h("span", { class: "small warn" }, friendly(j.note)) : null)),
    ...d.recent.slice(0, Math.max(0, 6 - running.length)).map(resultTile)];
  if (tiles.length) parts.push(h("section", { class: "justmade" }, h("div", { class: "row between" }, h("h3", {}, "Just made"),
    h("button", { class: "btn ghost", onclick: () => state.project ? show("project", state.project) : show("project", "mystuff") }, "See everything")),
    h("div", { class: "onerow" }, tiles)));
  box.replaceChildren(...parts);
}

// "2 videos to look at", "1 picture and 1 video to look at" (it said "pictures" for videos)
function lookWords(k, n) {
  k = k || {};
  const parts = [k.picture ? plural(k.picture, "picture", "pictures") : "", k.video ? plural(k.video, "video", "videos") : ""].filter(Boolean);
  return `${parts.length ? parts.join(" and ") : plural(n, "thing", "things")} to look at`;
}

// plain words for an older check's technical reason
function plainWhy(why, isVideo) {
  return (why || []).map((w) => /^Faces drift from the reference/.test(w) ? (isVideo ? "Vyru thinks a face may have changed in this clip." : "Vyru thinks a face may have changed.") : w);
}

// a result with three actions: Again, Change, More
function resultTile(i) {
  const t = tile(i, { compact: true });
  const again = async (e) => { e.stopPropagation(); started(await api(`library/${i.id}/again`, {}), "Drawing it again"); };
  const change = (e) => { e.stopPropagation(); state.home.starting = { id: i.id, name: i.name }; show("home"); };
  return h("div", { class: "feedwrap" }, t, h("div", { class: "tileacts", role: "group", "aria-label": `Actions for ${i.name}` },
    i.picture && !i.video ? h("button", { class: "btn small", onclick: again }, "Again") : null,
    i.picture && !i.video ? h("button", { class: "btn small", onclick: change }, "Change") : null,
    h("button", { class: "btn small ghost", onclick: (e) => { e.stopPropagation(); openItem(i.id); } }, "More")));
}

// ------------------------------------------------------------------ the microphone: speech turned to text on this PC
function micButton(input) {
  if (!navigator.mediaDevices || !window.MediaRecorder) return null;
  let rec = null, chunks = [];
  const btn = h("button", { class: "icon mic", "aria-label": "Talk instead of typing", title: "Talk instead of typing (heard on this PC only)" }, "🎤");
  btn.addEventListener("click", async () => {
    if (rec) { rec.stop(); return; }
    const s = await api("speech/status").catch(() => null);
    if (s && !s.ready) { speechSetup(s); return; }
    let stream;
    try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); } catch (e) { toast("Vyru couldn't use the microphone. Allow it in the browser, then try again.", { error: true }); return; }
    chunks = [];
    rec = new MediaRecorder(stream);
    rec.ondataavailable = (e) => chunks.push(e.data);
    rec.onstop = async () => {
      stream.getTracks().forEach((t) => t.stop());
      btn.classList.remove("on"); btn.textContent = "🎤"; rec = null;
      const blob = new Blob(chunks, { type: chunks[0] ? chunks[0].type : "audio/webm" });
      const was = input.placeholder; input.placeholder = "Listening back…";
      const r = await fetch("/api/speech/hear", { method: "POST", headers: { "X-Vyru": "1", "Content-Type": "application/octet-stream" }, body: blob });
      const d = await r.json().catch(() => ({}));
      input.placeholder = was;
      if (!r.ok) { toast(d.error || "Vyru couldn't hear that. Try again.", { error: true }); return; }
      input.value = (input.value ? input.value + " " : "") + (d.text || "");
      input.focus();
    };
    rec.start();
    btn.classList.add("on"); btn.textContent = "■"; btn.setAttribute("aria-label", "Stop talking");
    toast("Listening… press the button again when you're done.");
  });
  return btn;
}

function speechSetup(s) {
  let close;
  const box = h("div", { class: "card" }, h("h3", {}, "Talking needs a speech model"),
    h("p", {}, "Vyru turns speech into text on this PC, on the processor. Nothing is sent anywhere. It needs this file first:"),
    h("ul", { class: "plainlist" }, (s.files || []).map((f) => h("li", {}, `${f.name} · ${f.size}`))),
    h("p", { class: "muted small" }, `From ${s.source}. ${s.free ? `Free space on the drive: ${s.free}.` : ""}`),
    h("div", { class: "row" }, h("button", { class: "btn primary", onclick: async () => { const r = await api("speech/download", { approved: true }); close(); started(r, "Downloading the speech model"); } }, `Download (${s.size})`),
      h("button", { class: "btn ghost", onclick: () => close() }, "Not now")));
  close = dialog(box);
}

// ------------------------------------------------------------------ "N to look at": one at a time, inside the project
SCREENS.review = async (c, arg) => {
  const ids = (arg && arg.ids) || (await api(`home${state.project ? "?project=" + state.project : ""}`)).look_ids;
  let k = 0;
  const box = h("div", { class: "screen" });
  c.append(box);
  const draw = async () => {
    if (k >= ids.length) { box.replaceChildren(h("section", { class: "card" }, h("h3", {}, "All looked at"), h("p", { class: "muted" }, "Nothing else waits for you."),
      h("div", { class: "row" }, h("button", { class: "btn primary", onclick: () => show("home") }, "Back to Home")))); return; }
    const it = await api(`library/${ids[k]}`).catch(() => null);
    if (!it) { ids.splice(k, 1); return draw(); }
    const isVideo = !!(it.file_counts || {}).video;
    const why = plainWhy(((it.data || {}).checks || {}).why, isVideo);
    const reason = h("input", { class: "grow", "aria-label": "What's not right", placeholder: "What's not right? (optional, it's used when it's made again)" });
    const next = () => { k += 1; draw(); };
    box.replaceChildren(h("section", { class: "card review" },
      h("div", { class: "row between" }, h("span", { class: "muted" }, `${k + 1} of ${ids.length}${it.project_name ? ` · in ${it.project_name}` : ""}`), h("button", { class: "btn ghost", onclick: () => show("home") }, "Stop looking")),
      h("h3", {}, it.name),
      isVideo ? h("video", { controls: true, preload: "metadata", class: "player", src: `/api/library/${it.id}/file/video/0`, "aria-label": it.name })
        : h("button", { class: "bigpic", onclick: () => viewer(`/api/library/${it.id}/image`, it.name) }, h("img", { src: `/api/library/${it.id}/image`, alt: it.name })),
      h("p", {}, why.length ? why.join(" · ") : "It waits for your look."),
      h("p", { class: "muted small" }, "If it looks right to you, press Keep it."),
      h("div", { class: "row" },
        h("button", { class: "btn primary", onclick: async () => { await api(`review/${it.id}/accept`, {}); next(); } }, "Keep it"),
        isVideo ? null : h("button", { class: "btn", onclick: () => { state.autoFix = it.id; openItem(it.id); } }, "Fix a spot"),
        h("button", { class: "btn", onclick: async () => { started(await api(`library/${it.id}/not_right`, { reason: reason.value.trim() }), isVideo ? "Making it again" : "Drawing it again"); next(); } }, isVideo ? "Make it again" : "Draw it again"),
        h("button", { class: "btn ghost", onclick: () => openItem(it.id) }, "Open it"),
        h("button", { class: "btn ghost", onclick: next }, "Skip")),
      h("div", { class: "row" }, reason)));
    box.querySelector(".btn.primary").focus();
  };
  box.addEventListener("keydown", (e) => { if (e.key === "ArrowRight") { k = Math.min(k + 1, ids.length); draw(); } if (e.key === "ArrowLeft") { k = Math.max(0, k - 1); draw(); } });
  draw();
};
