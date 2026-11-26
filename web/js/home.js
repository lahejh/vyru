// Home (the UI build of 26 Nov 2026, from the drawn screens 03 and 05): one question, the kinds as tabs, one bar to
// say it, a few ideas, then Style / Cast / Shape as picture cards beside the one gold button with its time. What's
// being made and what was just made, big; your characters and projects underneath.
"use strict";

const ICONS = {
  Picture: "M4 5h16v14H4zM4 15l4-4 5 5 3-3 4 4M15 9.5a1.5 1.5 0 1 0 0-.01",
  Video: "M3 6h13v12H3zM16 10l5-3v10l-5-3",
  Character: "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 21a8 8 0 0 1 16 0",
  "3D": "M12 2l9 5v10l-9 5-9-5V7zM12 12l9-5M12 12L3 7M12 12v10",
  Sound: "M4 9h4l5-4v14l-5-4H4zM17 8a5 5 0 0 1 0 8M19.5 5.5a9 9 0 0 1 0 13",
};
const icon = (k) => { const s = svgEl("svg", { class: "i", viewBox: "0 0 24 24", "aria-hidden": "true" }, svgEl("path", { d: ICONS[k] || ICONS.Picture })); return s; };
const TYPES = [
  { key: "Picture", line: "a picture of anything", ex: "A lighthouse on a cliff at dusk, painted",
    ideas: ["A rainy harbour at night, lanterns glowing", "Two friends on a rooftop at sunset", "A cosy reading nook, morning light"] },
  { key: "Video", line: "a short video", ex: "Waves rolling onto a beach at sunset, 10 seconds",
    ideas: ["Waves rolling onto a beach at sunset", "A cat stretching in a sunny window", "Rain running down a café window"] },
  { key: "Character", line: "a character you can use again", ex: "A tall courier with a red scarf and short silver hair",
    ideas: ["A tall courier with a red scarf and short silver hair", "A cheerful baker in her sixties", "A young swordsman, calm and quiet"] },
  { key: "3D", line: "a 3D design with real sizes", ex: "A small oak side table, 50 cm high",
    ideas: ["A small oak side table, 50 cm high", "A ceramic mug with a wide handle", "A bookshelf for a narrow hallway"] },
  { key: "Sound", line: "a voice or a sound", ex: "Rain on a tin roof with distant thunder",
    ideas: ["Rain on a tin roof with distant thunder", "A busy café in the morning", "A door creaking open slowly"] },
  { key: "Question", line: "a question about Vyru", ex: "How do I fix part of a picture?", ideas: [] },
];
// the choices beside Make it, per kind: label shown, the words they add to the request, and where the pictures come from
const CHOICES = {
  Picture: [["Style", "styles", "in {} style"], ["Who", "characters", "with {}"], ["Shape", "shapes", "{} picture"]],
  Video: [["Who", "characters", "with {}"], ["Shape", "vshapes", "shaped for {}"], ["Length", "lengths", "{} long"]],
  Character: [["Style", "styles", "in {} style"]],
  "3D": [["Size", "size", "about {}"], ["Material", "materials", "made of {}"]],
  Sound: [["Kind", "kinds", "{}"]],
  Question: [],
};
const CHOICE_NAMES = { Who: "Cast" };
const FIXED = {
  styles: ["Manhwa", "Anime", "Realistic", "Cartoon", "Painted"],
  shapes: [["Wide", "16 / 9", "16:9"], ["Tall", "9 / 16", "9:16"], ["Square", "1 / 1", "1:1"]],
  vshapes: [["TV / computer", "16 / 9", "16:9"], ["Phone", "9 / 16", "9:16"], ["Square post", "1 / 1", "1:1"]],
  lengths: ["5 seconds", "10 seconds", "30 seconds"],
  kinds: ["A voice line", "A sound effect", "Background ambience"],
};
const BIG_PAGE = { "3D": "design3d", Book: "books" };
const ESTIMATE_OF = { Picture: "picture", Character: "character", "3D": "design", Sound: "sound" };

async function shared(key) {
  state.sharedCache = state.sharedCache || {};
  if (!state.sharedCache.at || Date.now() - state.sharedCache.at > 20000) {
    state.sharedCache = { at: Date.now(), shelves: await api("shared").catch(() => []) };
  }
  return ((state.sharedCache.shelves || []).find((s) => s.key === key) || {}).items || [];
}
async function estimates() {
  if (!state.estimates) state.estimates = await api("estimates").catch(() => ({}));
  return state.estimates;
}

SCREENS.home = (c) => {
  const st = state.home || (state.home = { chosen: {}, starting: null });
  const typeKey = st.type || state.type;
  const T = TYPES.find((t) => t.key === typeKey) || TYPES[0];
  const where = currentProject();
  setCrumbs([where && where.kind === "book" ? ["Books", () => show("books")] : null, where && where.kind === "book" ? [where.name, () => show("book", where.id)] : null, "Home"]);
  const input = growBox({ id: "cmd", "aria-label": `Describe ${T.line}`, autocomplete: "off",
    placeholder: st.starting ? `Say what to make from ${st.starting.name}` : "Describe your idea…" }, () => submit());
  const setType = (k) => { st.type = k; st.typeChosen = true; state.type = k; try { localStorage.setItem("vyru.type", k); } catch (e) { /* private */ } st.chosen = {}; show("home"); };
  const tabs = h("div", { class: "typetabs", role: "tablist", "aria-label": "What you're making" },
    TYPES.filter((t) => t.key !== "Question").map((t) => h("button", { class: "typetab" + (t.key === T.key ? " on" : ""), role: "tab", "aria-selected": String(t.key === T.key),
      onclick: () => setType(t.key) }, icon(t.key), t.key)));
  const clip = filePicker("📎", "image/*,video/*,audio/*", async (files) => {
    const got = await uploadFiles(files);
    const one = got.find((g) => g.item);
    if (one) { st.starting = { id: one.item, name: one.name, fresh: true, kind: /\.(mp4|mov|webm|mkv|avi|m4v)$/i.test(one.name || "") ? "video" : /\.(mp3|wav|ogg|m4a|flac|aac)$/i.test(one.name || "") ? "sound" : "picture" };
      show("home"); toast("Added. Say what to make from it."); }
  }, true);
  const clipBtn = clip.querySelector("button");
  clipBtn.setAttribute("aria-label", "Add a picture, a video or a sound"); clipBtn.title = "Add a picture, a video or a sound"; clipBtn.className = "icon";
  const mic = micButton(input);
  const bar = h("div", { class: "askbar", id: "homebar" }, clip, input, mic);
  // up-arrow brings back what you typed before (per project; a private project's words stay out)
  let back = -1;
  const dropAttachment = () => {   // × on a picture you attached and didn't use: it isn't kept
    const s0 = st.starting; st.starting = null;
    if (s0 && s0.fresh) api("library/delete", { ids: [s0.id] }, { quiet: true }).then(() => toast("Taken off; it's in Recently deleted.",
      { undo: true, action: { label: "Undo", run: async () => { await api("library/restore", { ids: [s0.id] }); st.starting = { ...s0 }; show("home"); } } })).catch(() => {});
  };
  input.addEventListener("keydown", (e) => {
    if (e.key === "Escape") { input.value = ""; input.fit(); $("plan-home")?.replaceChildren(); }
    else if (input.value.includes("\n")) { /* several lines: the arrows move in the text */ }
    else if (e.key === "ArrowUp") { const hist = promptHistory(); if (!hist.length) return; e.preventDefault(); back = Math.min(back + 1, hist.length - 1); input.value = hist[back]; }
    else if (e.key === "ArrowDown") { const hist = promptHistory(); if (back <= 0) { back = -1; input.value = ""; return; } e.preventDefault(); back -= 1; input.value = hist[back]; }
  });
  input.addEventListener("input", () => { back = -1; });
  const attached = st.starting ? h("div", { class: "attached" },
    st.starting.kind === "picture" || !st.starting.kind ? h("img", { src: `/api/library/${st.starting.id}/image`, alt: "", onerror: (e) => e.target.remove() }) : h("span", {}, st.starting.kind === "video" ? "▶" : "♪"),
    h("span", { class: "small" }, `From ${shortValue(st.starting.name, 40)}`),
    h("button", { class: "btn quiet small", "aria-label": "Take it off", onclick: () => { dropAttachment(); show("home"); } }, "✕")) : null;
  const ideas = h("div", { class: "ideas" }, (T.ideas || []).map((x) => h("button", { class: "chip", onclick: () => { input.value = x; input.fit(); input.focus(); } }, x)),
    h("button", { class: "chip", title: "Starting points: templates with example pictures made on this PC", onclick: () => show("starts") }, "More ideas…"),
    st.reference ? h("span", { class: "chip on" }, `In the style of ${shortValue(st.reference.name, 30)}`,
      h("button", { class: "linkbtn", "aria-label": "Stop using it as the style", onclick: () => { st.reference = null; show("home"); } }, " ×")) : null);
  const makeTime = h("span", { class: "muted small" });
  const makeBtn = h("button", { class: "btn primary", onclick: () => submit() }, "Make it");
  const cards = h("div", { class: "row" });
  const makerow = h("div", { class: "makerow" }, cards, h("div", { class: "makego" }, makeBtn, makeTime));
  const drawCards = async () => {
    const groups = CHOICES[T.key] || [];
    st.words = Object.fromEntries(groups.map(([l, , w]) => [l, w]));
    cards.replaceChildren(...await Promise.all(groups.map(([label, src]) => choiceCard(label, src, st, drawCards))));
    const t = await estimates();
    let secs = 0;
    if (st.starting) secs = st.starting.kind === "video" ? (t.keep || 300) * 2 : t.picture;
    else if (T.key === "Video") secs = Math.ceil((parseInt(st.chosen.Length, 10) || 5) / 5) * (t.fast || 120);
    else secs = t[ESTIMATE_OF[T.key]] || 0;
    makeTime.textContent = secs ? `Expected time: ${minutes(secs)}` : "";
  };
  drawCards();
  c.append(h("section", { class: "homehero" },
    h("h2", {}, where && where.kind === "book" ? `What next for ${where.name}?` : "What do you want to make?"),
    tabs, bar, attached, ideas, makerow, h("div", { id: "plan-home" })));
  const lists = h("div", { id: "home-lists", class: "screen" });
  c.append(lists);
  homeLists(lists);
  onJobsChanged = () => { if (state.screen === "home") homeLists(lists); };
  onLibraryChanged = () => { if (state.screen === "home") homeLists(lists); };
  if (st.plan) renderPlan();
  input.focus();

  async function submit() {
    const text = input.value.trim();
    if (!text) { input.focus(); toast("Say what you'd like first."); return; }
    rememberPrompt(text);
    if (st.starting) return makeFrom(text);
    const looksLikeQuestion = /\?\s*$/.test(text) && !st.typeChosen;
    if (T.key === "Question" || looksLikeQuestion) return answerQuestion(text);
    const chosen = Object.entries(st.chosen).map(([k, v]) => (st.words[k] || "{}").replace("{}", v));
    $("plan-home").replaceChildren(h("p", { class: "muted center", role: "status" }, "Gemma is reading it…"));
    makeBtn.disabled = true;
    try {
      const res = await api("guide/plan", { text, type: T.key, chosen, template: st.template || null });
      if (res.pick_template) { renderPick(res.pick_template); return; }
      st.plan = res; st.template = null;
      if (res.type && res.type !== T.key && res.type !== "Book") {   // your words win: the tab follows them
        st.type = res.type; toast(`That sounds like a ${res.type.toLowerCase()}, so it's on ${res.type} now.`);
        show("home"); return;
      }
      renderPlan();
    } catch (e) { $("plan-home").replaceChildren(); }
    finally { makeBtn.disabled = false; }
  }

  // something attached: Gemma reads the words, Vyru does the fitting thing (a picture changed or brought to life, a
  // video carried on, a sound put into a video). The click-through of 26 Nov 2026: every attached request was a still edit.
  async function makeFrom(text, how) {
    const s0 = st.starting;
    const box = $("plan-home");
    box.replaceChildren(h("p", { class: "muted center", role: "status" }, "Gemma is reading it…"));
    makeBtn.disabled = true;
    let r;
    try { r = await api(`library/${s0.id}/make`, { text, how: how || null, project: state.project }); } catch (e) { box.replaceChildren(); return; }
    finally { makeBtn.disabled = false; }
    if (r.question) {
      box.replaceChildren(h("div", { class: "card accent plan" }, h("strong", {}, r.question.text),
        r.question.picture ? h("img", { src: r.question.picture, alt: "", class: "askpic" }) : null,
        h("div", { class: "row" }, (r.question.choices || []).map((ch) => typeof ch === "string"
          ? h("button", { class: "chip", onclick: () => makeFrom(ch) }, ch)
          : h("button", { class: "chip", onclick: () => makeFrom(text, ch.how) }, ch.label)),
          h("button", { class: "btn ghost small", onclick: () => box.replaceChildren() }, "Never mind"))));
      return;
    }
    if (r.needs_video) { box.replaceChildren(); return soundIntoVideo(s0); }
    box.replaceChildren();
    s0.fresh = false;   // used: it's kept
    input.value = ""; input.fit(); st.starting = null;
    started(r, { animate: "Bringing it to life", carry_on: "Carrying it on", change: "Changing it" }[r.did] || "Started");
    show("home");
  }

  async function answerQuestion(text) {
    const box = $("plan-home");
    box.replaceChildren(h("p", { class: "muted", role: "status" }, "Looking in Vyru's help…"));
    const r = await api("help/answer", { q: text }).catch(() => null);
    if (!r) return box.replaceChildren();
    box.replaceChildren(h("section", { class: "card accent plan" }, h("div", { class: "tag" }, "Answer"),
      r.answer ? h("p", {}, r.answer) : h("p", {}, r.pages.length ? "Here's what Vyru's help says:" : "Vyru's help doesn't cover that yet."),
      !r.answer && r.pages.length ? r.pages.slice(0, 2).map(helpText) : null,
      r.answer && r.pages.length ? details("Where this comes from", r.pages.map(helpText)) : null,
      h("div", { class: "row" }, h("button", { class: "btn ghost", onclick: () => show("help", text) }, "Open Help"),
        h("button", { class: "btn ghost", onclick: () => box.replaceChildren() }, "Close"))));
  }
};

// a sound attached on Home goes into a video: which one?
async function soundIntoVideo(s0) {
  const d = await api(`videos?all=1${state.project ? "&project=" + state.project : ""}`).catch(() => ({ in_progress: [] }));
  let close;
  const put = async (vid) => { close(); await api(`videos/${vid}/add`, { item: s0.id, track: "music", start: 0 }); s0.fresh = false; state.home.starting = null;
    toast(`${s0.name} is in the video.`); show("videos", { id: vid }); };
  close = dialog(h("div", { class: "card wide" }, h("h3", {}, `Put ${shortValue(s0.name, 40)} into which video?`),
    h("div", { class: "vlist" }, d.in_progress.map((v) => h("button", { class: "pcard", onclick: () => put(v.id) },
      v.cover ? h("span", { class: "pcover" }, h("img", { src: v.cover, alt: "" })) : h("span", { class: "pcover letter" }, "▶"),
      h("span", { class: "pinfo" }, h("span", { class: "tname" }, v.name), h("span", { class: "small" }, v.project_name))))),
    h("div", { class: "row" }, h("button", { class: "btn primary", onclick: async () => { const v = await api("videos", { name: shortValue(s0.name, 40), project: state.project || "mystuff", add: [s0.id] });
      close(); s0.fresh = false; state.home.starting = null; show("videos", { id: v.id }); } }, "A new video with it"),
      h("button", { class: "btn ghost", onclick: () => close() }, "Cancel"))));
}

// one picture card beside Make it: shows what's chosen; a click opens picture cards to choose from
async function choiceCard(label, src, st, redraw) {
  const now = st.chosen[label];
  const name = CHOICE_NAMES[label] || label;
  const card = h("button", { class: "pickcard" + (now ? " set" : ""), "aria-label": `${name}: ${now || "not chosen"}`, onclick: () => openPicker(label, src, st, redraw) });
  const fill = await choicePictures(src, now);
  card.append(...fill, h("span", { class: "shade" }), h("span", { class: "cap" }, name), h("span", { class: "val" }, now || (src === "characters" ? "No one yet" : "Gemma picks")));
  return card;
}
// what fills a card: a picture where there is one, a shape outline, faces
async function choicePictures(src, now) {
  if (src === "characters") {
    const chars = (await shared("characters")).filter((x) => x.state === "ready" || x.picture);
    const names = String(now || "").split(" and ");
    const picked = chars.filter((x) => names.includes(x.name));
    return picked.length ? [h("span", { class: "faces" }, picked.slice(0, 4).map((x) => h("img", { src: `/api/library/${x.id}/image`, alt: "", onerror: (e) => e.target.remove() })))] : [];
  }
  if (src === "shapes" || src === "vshapes") {
    const pick = FIXED[src].find((x) => x[0] === now) || FIXED[src][0];
    const box = h("span", { class: "shapebox" }); box.style.aspectRatio = pick[1];
    return [box];
  }
  if (src === "styles" || src === "materials") {
    const items = await shared(src === "styles" ? "styles" : "materials");
    const it = items.find((x) => x.name === now);
    if (it) return [h("img", { src: `/api/library/${it.id}/image`, alt: "", onerror: (e) => e.target.remove() })];
    if (src === "styles") return [h("span", { class: "stylepic sty-" + String(now || "auto").toLowerCase() })];
  }
  return [];
}
// the picture cards to choose from (Other… for your own words; No choice lets Gemma pick)
async function openPicker(label, src, st, redraw) {
  let close;
  const name = CHOICE_NAMES[label] || label;
  const set = (v) => { if (v) st.chosen[label] = v; else delete st.chosen[label]; close(); redraw(); };
  const options = [];
  if (src === "styles") {
    for (const s of FIXED.styles) options.push([s, [h("span", { class: "stylepic sty-" + s.toLowerCase() })]]);
    for (const it of await shared("styles")) options.push([it.name, [h("img", { src: `/api/library/${it.id}/image`, alt: "", onerror: (e) => e.target.remove() })]]);
  } else if (src === "characters") {
    const chars = (await shared("characters")).filter((x) => x.state === "ready" || x.picture);
    const picked = new Set(String(st.chosen[label] || "").split(" and ").filter(Boolean));
    const grid = h("div", { class: "picker" }, chars.map((x) => { const b = h("button", { class: "pickcard" + (picked.has(x.name) ? " set" : ""), "aria-pressed": String(picked.has(x.name)),
      onclick: () => { picked.has(x.name) ? picked.delete(x.name) : picked.add(x.name); b.classList.toggle("set"); b.setAttribute("aria-pressed", String(picked.has(x.name))); } },
      h("img", { src: `/api/library/${x.id}/image`, alt: "", onerror: (e) => e.target.remove() }), h("span", { class: "shade" }), h("span", { class: "val" }, x.name)); return b; }),
      h("button", { class: "pickcard plain", onclick: () => { close(); state.home = { ...(state.home || {}), type: "Character", chosen: {} }; show("home"); } }, h("span", { class: "val" }, "+ New character")));
    close = dialog(h("div", { class: "card wide" }, h("h3", {}, "Who's in it?"), chars.length ? grid : h("p", { class: "muted" }, "No characters yet. Make one with the Character tab, or name them in your words."),
      h("div", { class: "row" }, h("button", { class: "btn primary", onclick: () => set([...picked].join(" and ")) }, "Done"),
        h("button", { class: "btn ghost", onclick: () => set(null) }, "No one"))));
    return;
  } else if (src === "shapes" || src === "vshapes") {
    for (const [v, ratio, short] of FIXED[src]) { const box = h("span", { class: "shapebox" }); box.style.aspectRatio = ratio; options.push([v, [box], short]); }
  } else if (src === "materials") {
    for (const it of (await shared("materials")).slice(0, 40)) options.push([it.name, [h("img", { src: `/api/library/${it.id}/image`, alt: "", onerror: (e) => e.target.remove() })]]);
  } else if (src === "size") {
    const v = await askText("About how big?", "for example 50 cm high, or 120 × 60 cm", st.chosen[label] || "");
    if (v !== null) { if (v) st.chosen[label] = v; else delete st.chosen[label]; redraw(); }
    return;
  } else for (const v of FIXED[src] || []) options.push([v, []]);
  close = dialog(h("div", { class: "card wide" }, h("h3", {}, name),
    h("div", { class: "picker" }, options.map(([v, pics, short]) => h("button", { class: "pickcard" + (st.chosen[label] === v ? " set" : ""), onclick: () => set(v) },
      ...pics, h("span", { class: "shade" }), short ? h("span", { class: "cap" }, short) : null, h("span", { class: "val" }, v)))),
    h("div", { class: "row" }, h("button", { class: "btn ghost", onclick: async () => { const own = await askText(`${name}: your own words`); if (own) set(own); } }, "Other…"),
      h("button", { class: "btn ghost", onclick: () => set(null) }, "Let Gemma pick"))));
}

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
      reference: st.reference ? st.reference.id : null, who: String(st.chosen.Who || "").split(" and ").filter(Boolean) });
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

// Home's lists: where you left off, "N to look at", what's being made and what was just made (big), then your
// characters and projects
async function homeLists(box) {
  if (!box) return;
  const [d, chars] = await Promise.all([api(`home${state.project ? "?project=" + state.project : ""}`).catch(() => null), shared("characters")]);
  if (!d || !box.isConnected) return;
  const st = state.home || {};
  const running = state.jobs.filter((j) => ["running", "queued"].includes(j.state) && (!state.project || j.project_id === state.project)).slice(0, 4);
  const parts = [];
  if (d.first_run && !d.recent.length) {
    parts.push(h("section", { class: "card firstrun" }, h("p", {}, "New here? Try one of these — click it, then press Make it:"),
      h("div", { class: "row" }, TYPES.slice(0, 3).map((t) => h("button", { class: "chip", onclick: () => { st.type = t.key; st.typeChosen = true; state.type = t.key; show("home"); setTimeout(() => { $("cmd").value = t.ex; $("cmd").focus(); }, 0); } }, t.ex)))));
  }
  if (d.left_off.length) parts.push(h("div", { class: "leftoff" }, h("span", { class: "muted small" }, "Pick up where you left off:"),
    d.left_off.map((l) => h("button", { class: "chip", onclick: () => { if (l.project) show("book", l.project); else show("videos", { id: l.video }); } },
      l.cover ? h("img", { src: l.cover, alt: "", draggable: "false" }) : null, `${l.what}: ${l.name}`))));
  if (d.to_look_at) parts.push(h("button", { class: "lookat", onclick: () => show("review", { ids: d.look_ids }) },
    h("strong", {}, lookWords(d.look_kinds, d.to_look_at)), h("span", { class: "muted small" }, " — Vyru wasn't sure about them. Open them to keep them or make them again.")));
  // what failed lately stays in Just made with Retry, until you retry or dismiss it (26 Nov 2026: a failed video vanished)
  const lately = Date.now() / 1000 - 6 * 3600;
  const failed = state.jobs.filter((j) => j.state === "failed" && j.updated > lately && (!state.project || j.project_id === state.project) && !j.project_gone).slice(0, 2);
  const tiles = [...running.map(makingTile), ...failed.map(failedTile),
    ...d.recent.slice(0, Math.max(0, 4 - running.length - failed.length)).map(resultTile)];
  if (tiles.length) parts.push(h("section", {}, h("div", { class: "sechead" }, h("h3", {}, "Just made"),
    h("button", { class: "seeall", onclick: () => show("project", state.project || "mystuff") }, "See all")), h("div", { class: "bigfour" }, tiles)));
  const people = chars.filter((x) => x.state === "ready" || x.picture).slice(0, 12);
  const projects = state.projects.filter((p) => !p.my_stuff && !p.packed).slice(0, 8);
  parts.push(h("div", { class: "halves" },
    h("section", {}, h("div", { class: "sechead" }, h("h3", {}, "Characters"), h("button", { class: "seeall", onclick: () => show("library") }, "See all")),
      people.length ? h("div", { class: "facesrow" }, people.map((x) => h("button", { class: "facebtn", onclick: () => openItem(x.id) },
        h("span", { class: "av" }, h("img", { src: `/api/library/${x.id}/image`, alt: "", onerror: (e) => e.target.replaceWith(x.name.slice(0, 1)) })), h("span", { class: "nm" }, x.name))))
        : h("p", { class: "muted small" }, "Characters you make show here, ready to use in pictures, videos and books.")),
    h("section", {}, h("div", { class: "sechead" }, h("h3", {}, "Projects"), h("button", { class: "seeall", onclick: () => show("projects") }, "See all")),
      projects.length ? h("div", { class: "minirow" }, projects.map((p) => h("button", { class: "minicard", onclick: () => show(p.kind === "book" ? "book" : "project", p.id) },
        p.cover ? h("img", { src: `/api/library/${p.cover}/image`, alt: "", onerror: (e) => e.target.remove() }) : h("span", { class: "letter" }, p.private ? "🔒" : p.name.slice(0, 1).toUpperCase()),
        h("span", { class: "shade" }), h("span", { class: "name" }, p.name))))
        : h("p", { class: "muted small" }, "No projects yet. Everything you make lands in My stuff until you start one."))));
  box.replaceChildren(...parts);
}

// something being made: round progress, its name, the time left
function failedTile(j) {
  return h("div", { class: "bigtile making failed", role: "alert" }, h("span", { class: "what" }, j.title),
    h("span", { class: "bad small" }, friendly(j.error_plain) || "It didn't finish."),
    h("span", { class: "row" }, h("button", { class: "btn small primary", onclick: retryJob(j) }, "Retry"),
      h("button", { class: "btn small ghost", onclick: async () => { await api(`jobs/${j.id}/dismiss`, {}); refreshJobs(); } }, "Dismiss")));
}
function makingTile(j) {
  const left = j.started && j.progress > 0.05 && j.progress < 1 ? (Date.now() / 1000 - j.started) * (1 - j.progress) / j.progress : 0;
  return h("div", { class: "bigtile making", role: "status" }, ring(j.state === "running" ? j.progress : 0, j.title),
    h("span", { class: "what" }, j.state === "queued" ? `Up next: ${j.title}` : j.title),
    h("span", { class: "muted" }, j.state === "queued" ? jobLine(j) : left ? `${minutes(left)} left` : jobLine(j) || "Starting…"));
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

// a result, big: open it; on hover Again, Change, More
function resultTile(i) {
  const again = async (e) => { e.stopPropagation(); started(await api(`library/${i.id}/again`, {}), "Drawing it again"); };
  const change = (e) => { e.stopPropagation(); state.home.starting = { id: i.id, name: i.name, kind: i.video ? "video" : "picture" }; show("home"); };
  const tileEl = h("button", { class: "bigtile", "data-id": i.id, onclick: () => openItem(i.id), "aria-label": i.name },
    i.picture !== false || i.video ? h("img", { src: pictureSrc(i), alt: "", loading: "lazy", draggable: "false", onerror: (e) => e.target.remove() }) : null,
    h("span", { class: "shade" }), h("span", { class: "kind" }, [i.type, i.versions > 1 ? `${i.versions} versions` : ""].filter(Boolean).join(" · ")), h("span", { class: "name" }, i.name));
  return h("div", { class: "bigwrap" }, tileEl, h("div", { class: "tileacts2", role: "group", "aria-label": `Actions for ${i.name}` },
    i.picture && !i.video ? h("button", { class: "btn small", onclick: again }, "Again") : null,
    h("button", { class: "btn small", onclick: change }, i.video ? "Carry on" : "Change"),
    h("button", { class: "btn small", onclick: (e) => { e.stopPropagation(); openItem(i.id); } }, "More")));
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
