// One thing's own page: the work big, "Say what to change" under it, where it came from and its versions,
// then the main actions in plain words; details folded. Pictures, videos, characters and 3D are built the same way.
"use strict";

function bigPicture(id, role, n, label) {
  const src = `/api/library/${id}/file/${role}/${n}`;
  return h("button", { class: "bigpic", title: "See it full size", "aria-label": `See full size: ${label}`, onclick: () => viewer(src, label) }, h("img", { src, alt: label }));
}

SCREENS.item = async (c, id) => {
  let it;
  try { it = await api(`library/${id}`); } catch (e) { show("library"); return; }
  const fc = it.file_counts || {};
  const isPic = it.kind === "result" && fc.image && !fc.video;
  const act = async (verb, body = {}) => {
    const res = await api(`library/${id}/${verb}`, body);
    if (res.job) { started(res); drawPending(); }
    else if (res.path) toast("Saved.", { action: { label: "Show in folder", run: () => openFolder(res.path) } });
    else toast("Done.");
    if (!res.job) show("item", res.id && res.id !== id ? res.id : id);
    return res;
  };
  const card = (it.data || {}).card || {};
  const where = it.project_id ? state.projects.find((p) => p.id === it.project_id) : null;
  // new things made from here land in this thing's project, however you got here (Library, search, Jobs): the code
  // review of 24 Nov 2026 found them landing in whichever project was open before
  const ownProject = it.project_id && !it.shared ? it.project_id : undefined;
  const intoOwnProject = () => { if (ownProject) setProject(ownProject === "mystuff" ? null : ownProject); };
  const section = where ? (where.kind === "book" ? "books" : "projects") : "library";
  railOn(section);
  setCrumbs([[{ books: "Books", projects: "Projects", library: "Library" }[section], () => show(section)],
    where ? [where.name, () => show(where.kind === "book" ? "book" : "project", where.id)] : null, it.name]);
  // the strip on top: back to where it lives, prev / next with the arrow keys
  const siblings = it.project_id ? await api(`projects/${it.project_id}/items?limit=400`).catch(() => []) : [];
  const at = siblings.findIndex((s) => s.id === id);
  const go = (d) => { const s = siblings[at + d]; if (s) show("item", s.id); };
  // Back takes you where you came from (search, Jobs, the Library, Home...), else to where it lives (code review,
  // 24 Nov 2026: Back always went to its project)
  const from = state.cameFrom && state.cameFrom.screen !== "item" ? state.cameFrom : null;
  const fromId = from && ["project", "book"].includes(from.screen) ? (from.arg && from.arg.id) || from.arg : null;
  const fromLabel = from ? (fromId ? ((state.projects.find((x) => x.id === fromId) || {}).name || TITLES[from.screen]) : TITLES[from.screen] || "where you were") : null;
  const top = h("div", { class: "row between" },
    h("button", { class: "btn ghost", onclick: () => from ? show(from.screen, from.arg) : it.project_id ? show(where && where.kind === "book" ? "book" : "project", it.project_id) : show("library") },
      `← Back to ${fromLabel || (where ? where.name : "the Library")}`),
    siblings.length > 1 && at >= 0 ? h("div", { class: "row small muted" }, h("button", { class: "btn ghost", disabled: at <= 0, onclick: () => go(-1), "aria-label": "Previous" }, "‹"),
      `${at + 1} of ${siblings.length}`, h("button", { class: "btn ghost", disabled: at >= siblings.length - 1, onclick: () => go(1), "aria-label": "Next" }, "›")) : null);
  c.addEventListener("keydown", (e) => { if (e.target.matches("input, textarea, select")) return; if (e.key === "ArrowLeft") go(-1); if (e.key === "ArrowRight") go(1); });
  const parts = [top];

  // the work itself, big
  const work = h("section", { class: "card work" });
  if (it.kind === "character") {
    if (it.data.state === "choose_sheet") work.append(h("h3", {}, "Pick the sheet you like"),
      h("div", { class: "optgrid" }, Array.from({ length: fc.option || 0 }, (_, n) => h("div", { class: "pick" }, bigPicture(id, "option", n, `Sheet option ${n + 1}`),
        h("button", { class: "btn", onclick: () => act("pick", { option: n + 1 }) }, `Use option ${n + 1}`)))),
      sheetFeedback(act));
    if (fc.sheet) work.append(h("div", { class: "bigrow" }, Array.from({ length: fc.sheet }, (_, n) => bigPicture(id, "sheet", n, `${it.name}'s reference sheet`))));
    if (fc.reference) work.append(h("h4", {}, "Expressions"), h("div", { class: "bigrow" }, Array.from({ length: fc.reference }, (_, n) => bigPicture(id, "reference", n, `${it.name}'s expressions`))));
  } else if (fc.video) work.append(...Array.from({ length: fc.video }, (_, n) => h("video", { controls: true, preload: "metadata", class: "player", src: `/api/library/${id}/file/${fc.preview ? "preview" : "video"}/${n}`, "aria-label": `${it.name}, video` })));
  else if (fc.audio) work.append(...Array.from({ length: fc.audio }, (_, n) => h("audio", { controls: true, preload: "metadata", src: `/api/library/${id}/file/audio/${n}`, "aria-label": `${it.name}, sound` })));
  else if (it.kind === "voice" && fc.sample) work.append(h("audio", { controls: true, preload: "metadata", src: `/api/library/${id}/file/sample/0`, "aria-label": "Voice sample" }));
  else if (it.kind === "place") work.append(h("div", { class: "bigrow" }, Array.from({ length: fc.view || fc.image || 0 }, (_, n) => bigPicture(id, fc.view ? "view" : "image", n, `${it.name}, view ${n + 1}`))));
  else if (it.kind === "material") work.append(h("div", { class: "bigrow" }, bigPicture(id, fc.albedo ? "albedo" : "image", 0, it.name)),
    h("p", { class: "muted small" }, `${cap(it.data.finish || "")} · the picture shows ${Math.round((it.data.size_mm || 0) / 10)} cm of the real surface`));
  else if (it.kind === "style_kit" && fc.sample) work.append(h("div", { class: "bigrow" }, Array.from({ length: fc.sample }, (_, n) => bigPicture(id, "sample", n, `Style picture ${n + 1}`))));
  else if (fc.image) work.append(h("div", { class: "bigrow" }, Array.from({ length: fc.image }, (_, n) => bigPicture(id, "image", n, it.name))));
  const title = h("input", { class: "titleedit", value: it.name, "aria-label": "Name" });
  title.addEventListener("change", () => title.value.trim() && title.value.trim() !== it.name && act("rename", { name: title.value.trim() }));
  work.prepend(h("div", { class: "row between" }, title, h("span", { class: "muted small" }, [it.type || "", dateText(it.data.taken || it.created)].filter(Boolean).join(" · "),
    it.project_name ? h("button", { class: "projchip", title: "Open the project it's in", onclick: () => { if (it.project_id) show(where && where.kind === "book" ? "book" : "project", it.project_id); } }, `In ${it.project_name}`) : null)));
  if (it.kind === "result" && fc.video) work.append(facesStrip(id));
  if (fc.new_part) work.append(h("div", { class: "row" }, h("span", { class: "muted small" }, `Your video up to ${clock((it.recipe || {}).started_at || 0)}, then ${Math.round((it.recipe || {}).seconds || 0)} new seconds.`),
    h("button", { class: "btn ghost small", onclick: () => viewerVideo(`/api/library/${id}/file/new_part/0`) }, "Watch only the new part")));
  if (it.description) work.append(h("p", { class: "muted small" }, it.description));
  parts.push(work);

  // what's being made from it: right here, with progress; when it's ready, a button to open it
  const pendingBox = h("div", { role: "status" });
  let watching = new Set((it.pending || []).map((p) => p.job));
  const pendingRow = (p) => h("section", { class: "card accent pending" }, h("div", { class: "row between" },
      h("strong", {}, p.state === "running" ? "Being made from this" : "Waiting its turn"),
      h("button", { class: "btn ghost small", onclick: async () => { await api(`jobs/${p.job}/stop`, {}); refreshJobs(); drawPending(); } }, "Cancel")),
    h("p", { class: "small" }, p.title, p.note ? ` · ${friendly(p.note)}` : ""),
    (() => { const b = h("div", { class: p.progress > 0 ? "bar" : "bar busy", role: "progressbar", "aria-label": "Progress" }, h("span")); if (p.progress > 0) b.firstChild.style.width = Math.round(p.progress * 100) + "%"; return b; })());
  async function drawPending() {
    const fresh = await api(`library/${id}`, undefined, { quiet: true }).catch(() => null);
    if (!fresh || state.screen !== "item" || state.arg !== id) return;
    const now = new Set(fresh.pending.map((p) => p.job));
    for (const jid of watching) if (!now.has(jid)) {   // finished while you were here
      const j = await api(`jobs/${jid}`, undefined, { quiet: true }).catch(() => null);
      const made = j && j.state === "done" ? (j.steps || []).flatMap((s) => (s.result || {}).items || []).filter((x) => x !== id).pop() : null;
      if (made) toast(`Ready: ${j.title}.`, { action: { label: "Open it", run: () => openItem(made) } });
    }
    watching = now;
    pendingBox.replaceChildren(...fresh.pending.map(pendingRow));
  }
  pendingBox.replaceChildren(...(it.pending || []).map(pendingRow));
  parts.push(pendingBox);
  onJobsChanged = () => { if (state.screen === "item" && state.arg === id) drawPending(); };

  // "Say what to change", right under the picture
  if (isPic) {
    const send = () => say.value.trim() ? act("change", { change: say.value.trim() }).then(() => { say.value = ""; say.fit(); }) : say.focus();
    const say = growBox({ "aria-label": "Say what to change", placeholder: "Say what to change, for example make the sky stormy" }, () => send());
    parts.push(h("section", { class: "card saybar" }, h("div", { class: "row" }, h("label", { class: "cmdbox grow" }, say), h("button", { class: "btn primary", onclick: send }, "Change it")),
      h("p", { class: "muted small" }, "Everything you don't mention stays as it is. It's made as a new picture; this one stays.")));
  }

  // checks that didn't pass
  const checks = (it.data || {}).checks || {};
  if (it.tags.includes("review")) {
    const isVideo = !!fc.video;
    const reason = h("input", { class: "grow", "aria-label": "What's not right", placeholder: "What's not right? (optional)" });
    parts.push(h("section", { class: "card warnbox" }, h("h3", {}, "Vyru wasn't sure about this one"),
      h("p", {}, plainWhy(checks.why, isVideo).join(" · ") || "It waits for your look."),
      h("p", { class: "muted small" }, "If it looks right to you, press Keep it."),
      h("div", { class: "row" }, h("button", { class: "btn primary", onclick: async () => { await api(`review/${id}/accept`, {}); toast("Kept."); show("item", id); } }, "Keep it"),
        isVideo ? null : h("button", { class: "btn", onclick: () => $("fix-spot")?.click() }, "Fix a spot"),
        h("button", { class: "btn", onclick: () => act("not_right", { reason: reason.value.trim() }) }, isVideo ? "Make it again" : "Draw it again")),
      h("div", { class: "row" }, reason)));
  }

  // where it came from, what was made from it, and its versions
  const versions = it.versions_stack > 1 ? await api(`library/${id}/versions`).catch(() => []) : [];
  if (it.origin || (it.children || []).length || versions.length > 1) parts.push(h("section", { class: "card" },
    versions.length > 1 ? [h("h4", {}, `${versions.length} versions — the one with ✓ is shown in the project`),
      h("div", { class: "onerow" }, versions.map((v) => h("div", { class: "vpick" }, tile(v, { compact: true, drag: false, meta: v.chosen ? "✓ shown" : dateText(v.created), onPick: () => show("item", v.id) }),
        v.chosen ? null : h("button", { class: "btn small ghost", onclick: async () => { await api(`library/${v.id}/choose`, {}); toast("That version is shown now."); show("item", id); } }, "Show this one"))))] : null,
    it.origin ? h("div", { class: "row small" }, h("span", { class: "muted" }, "Made from:"), h("button", { class: "chip", onclick: () => openItem(it.origin.id) }, it.origin.name)) : null,
    (it.children || []).length ? h("div", { class: "row small" }, h("span", { class: "muted" }, it.kind === "character" ? "Pictures with this character:" : "Made from this:"),
      it.children.map((ch) => h("button", { class: "chip", onclick: () => openItem(ch.id) }, ch.name))) : null));

  // the main actions, in plain words
  const mainActs = [];
  if (isPic) {
    mainActs.push(h("button", { class: "btn", onclick: () => cropPicture(id, it.name, async (box) => { const r = await api(`library/${id}/crop`, { box }); toast("Cropped. It's a new version; the original is kept.", { action: { label: "See the original", run: () => show("item", id) } }); show("item", r.id); }) }, "Crop"),
      h("button", { class: "btn", id: "fix-spot", onclick: () => markSpot(id, it.name, (box, change) => act("fix", { box, change })) }, "Fix a spot"),
      h("button", { class: "btn", onclick: () => act("upscale") }, "Sharper and bigger"),
      h("button", { class: "btn", onclick: () => act("cutout") }, "Cut out the subject"),
      h("button", { class: "btn", onclick: () => { intoOwnProject(); state.home = { ...(state.home || {}), reference: { id, name: it.name } }; show("home"); toast("Your next picture is drawn in this style."); } }, "Draw more in this style"),
      h("button", { class: "btn", onclick: () => bringToLife(id, act) }, "Bring it to life"),
      it.recipe && it.recipe.asked ? h("button", { class: "btn", onclick: () => act("again") }, "Again") : null);
  }
  if (it.kind === "result" && fc.video) {
    const motion = h("input", { class: "grow", "aria-label": "What happens next", placeholder: "What happens next, for example from 3:15 they sit down and order" });
    let faces = "auto";
    let vmodel = it.video_model;
    const length = carryLength(() => faces, it.times, () => vmodel);
    const chip = modelChip(it.video_models, vmodel, (m) => { vmodel = m; });
    // Keep faces / Fast as two chips with their times, like the Videos page (automatic when neither is lit)
    const tm = it.times || {};
    const fchip = it.keep_faces_ready ? h("span", { class: "facechips" }, [["on", "☺ Keep faces", tm.keep || 300], ["off", "Fast", tm.fast || 120]].map(([v, label, per]) => {
      const b = h("button", { class: "facechip", "aria-pressed": "false", onclick: () => { faces = faces === v ? "auto" : v;
        fchip.querySelectorAll(".facechip").forEach((x) => { const on = x === b && faces === v; x.classList.toggle("on", on); x.setAttribute("aria-pressed", String(on)); }); length.refresh(); } },
        label, h("span", { class: "muted", title: `${minutes(per)} for every 5 seconds` }, `· ${shortMin(per)} / 5 s`));
      return b; })) : null;
    const go = () => carryOn(id, { motion: motion.value.trim(), seconds: length.value(), video_model: vmodel, ...(faces === "auto" ? {} : { keep_faces: faces }) }).then((ok) => { if (ok) motion.value = ""; });
    motion.addEventListener("keydown", (e) => { if (e.key === "Enter") go(); });
    parts.push(h("section", { class: "card carrycard" }, h("h3", {}, "Carry on"),
      h("div", { class: "carryrow" }, motion, h("button", { class: "btn primary", onclick: go }, "Carry on")),
      h("div", { class: "row" }, length.el, chip, fchip)));
    mainActs.push(h("button", { class: "btn", onclick: () => whoIsIn(id) }, "Who's in this video?"),
      h("button", { class: "btn", onclick: () => act("smooth") }, "Smoother"),
      h("button", { class: "btn", onclick: () => toVideos(id, ownProject) }, "Use in a video"));
  }
  if (it.kind === "result" && fc.audio) mainActs.push(h("button", { class: "btn", onclick: () => toVideos(id, ownProject) }, "Use in a video"));
  if (mainActs.length) parts.push(h("section", { class: "card" }, h("div", { class: "row mainacts" }, mainActs)));

  // characters, voices, designs: their own parts
  if (it.kind === "character") parts.push(...characterParts(it, id, act, card));
  if (it.kind === "voice") parts.push(voiceParts(it, id, act));
  if (it.kind === "place") parts.push(h("section", { class: "card" }, h("div", { class: "row" }, h("button", { class: "btn primary", onclick: () => { intoOwnProject(); show("design3d", { id }); } }, "Open in 3D"))));

  // keeping and sharing it
  parts.push(h("section", { class: "card" }, h("div", { class: "row" },
    it.kind === "result" ? h("button", { class: "btn ghost", onclick: () => moveDialog([id], () => show("item", id)) }, "Move to project…") : null,
    h("button", { class: "btn ghost", onclick: () => act(it.locked ? "unlock" : "lock") }, it.locked ? "Allow deleting and changing" : "Protect from deleting"),
    it.kind === "result" ? h("button", { class: "btn ghost", onclick: () => act("save_copy") }, "Save a copy") : null,
    h("button", { class: "btn ghost", onclick: () => act("export") }, "Pack for another Vyru computer"),
    it.kind === "result" && !it.shared ? h("button", { class: "btn ghost", title: "Keep it in the Shared area so every project can use it", onclick: () => api(`library/${id}/share`, {}).then(() => { toast("It's in the Shared area now."); show("item", id); }) }, "Share with every project") : null,
    h("button", { class: "btn danger-ghost", disabled: it.locked, title: it.locked ? "It's protected. Allow deleting first." : "Shift+click deletes for good",
      onclick: (e) => deleteItems([id], () => it.project_id ? show("project", it.project_id) : show("library"), e.shiftKey) }, "Delete")),
    it.locked ? h("p", { class: "muted small" }, "Protected: it can't be deleted, and changes make a new version.") : null));

  // details, folded: how it was made
  const r = it.recipe || {};
  const facts = [r.model ? `Made by ${r.model}${r.model_why ? ` — ${r.model_why}` : ""}` : "", r.seed != null ? `Seed ${r.seed}` : "", r.workflow ? `Recipe: ${r.workflow}` : "",
    r.width ? `${r.width}×${r.height}` : "", (r.asked || {}).prompt ? `Asked: ${(r.asked || {}).prompt}` : "", it.tags.length ? `Tags: ${it.tags.join(", ")}` : ""].filter(Boolean);
  if (facts.length) parts.push(details("Details", h("ul", { class: "plainlist small" }, facts.map((f) => h("li", {}, f)))));
  c.replaceChildren(...parts);
  if (state.autoFix === id) { state.autoFix = null; $("fix-spot")?.click(); }
};

function sheetFeedback(act) {
  const what = h("input", { class: "grow", "aria-label": "What's wrong with these", placeholder: "Or say what's wrong, for example the hair should be shorter" });
  return h("div", { class: "row" }, h("button", { class: "btn ghost", onclick: () => act("more_options", { wrong: what.value.trim() }) }, "Four more"), what);
}

function characterParts(it, id, act, card) {
  const out = [];
  const look = h("textarea", { rows: 3, "aria-label": "How they look" }); look.value = card.look || "";
  const outfit = h("input", { "aria-label": "What they usually wear", value: card.outfit || "" });
  const always = h("input", { "aria-label": "Always the same", value: (card.fixed_traits || []).join(", ") });
  const changes = h("input", { "aria-label": "Changes with the scene", value: (card.changes || []).join(", ") });
  out.push(h("section", { class: "card" }, h("h3", {}, "How they look"),
    h("label", { class: "field" }, h("strong", {}, "Look"), look),
    h("div", { class: "fields" }, h("label", { class: "field" }, h("strong", {}, "Usually wears"), outfit),
      h("label", { class: "field" }, h("strong", {}, "Always the same"), always, h("span", { class: "muted small" }, "For example a scar or a tattoo; comma between.")),
      h("label", { class: "field" }, h("strong", {}, "Changes with the scene"), changes, h("span", { class: "muted small" }, "For example hair (wet, tied up), clothes, injuries."))),
    h("div", { class: "row" }, h("button", { class: "btn", onclick: () => act("card", { look: look.value, outfit: outfit.value, fixed_traits: always.value, changes: changes.value }) }, "Save"),
      h("span", { class: "muted small" }, "New pictures use it at once; the sheet stays as it is."))));
  out.push(h("section", { class: "card" }, h("div", { class: "row" },
    h("button", { class: "btn primary", disabled: it.data.state !== "ready", onclick: () => { state.home = { ...(state.home || {}), type: "Picture", chosen: { Who: it.name } }; show("home"); } }, `New picture with ${it.name}`),
    it.data.state !== "ready" ? h("span", { class: "muted small" }, "Pick a sheet first.") : null)));
  // voice
  const voices = h("select", { "aria-label": "Voice" }, h("option", { value: "" }, "No voice yet"));
  api("shared").then((sh) => (sh.find((s) => s.key === "voices")?.items || []).forEach((v) => voices.append(h("option", { value: v.id, selected: v.id === it.data.voice }, v.name))));
  voices.addEventListener("change", () => voices.value && api(`library/${id}/voice`, { voice: voices.value }).then(() => toast("Voice linked.")));
  out.push(h("section", { class: "card" }, h("h3", {}, "Voice"), h("div", { class: "row" }, voices, h("button", { class: "btn ghost", onclick: () => newVoice(id) }, "New voice from a recording…"))));
  out.push(teachFace(it, id, act));
  return out;
}

// "Teach Vyru her face" (a LoRA): suggested for returning main characters; trained on this PC's AI Toolkit
function teachFace(it, id, act) {
  const box = h("section", { class: "card" }, h("h3", {}, `Teach Vyru ${it.data.pronoun || "this"} face`), h("p", { class: "muted small" }, "Looking…"));
  api(`lora/${id}/status`).then((s) => {
    const rows = [h("h3", {}, "Teach Vyru this face"),
      h("p", { class: "muted small" }, "For a main character who comes back often: Vyru learns the face from the sheet and the panels you picked, so every picture looks like them. Until then, the sheet keeps them looking right.")];
    if (!s.ready) rows.push(h("p", { class: "warn" }, s.why), s.fix ? h("button", { class: "btn ghost", onclick: () => show("settings", "training") }, s.fix) : null);
    else if (s.trained) rows.push(h("p", { class: "ok" }, `Learned${s.passed != null ? ` · test: ${s.passed} of ${s.total} pictures look like them` : ""}.`),
      h("div", { class: "row" }, h("button", { class: "btn ghost", onclick: () => act("teach_face", { again: true }) }, "Try again"), s.tries ? h("span", { class: "muted small" }, `try ${s.tries} of 3`) : null));
    else rows.push(h("p", { class: "small" }, `Training set: ${plural(s.pictures || 0, "picture", "pictures")} (${s.pictures >= 18 ? "enough" : "Vyru makes the rest from the sheet"}). About ${minutes(s.estimate_s || 3600)}.`),
      h("div", { class: "row" }, ...startButtons("Teach it", s.estimate_s || 3600, (ov) => act("teach_face", { overnight: ov }), false)));
    box.replaceChildren(...rows);
  }).catch(() => box.remove());
  return box;
}

function voiceParts(it, id, act) {
  const line = h("input", { class: "grow", "aria-label": "Test line", placeholder: "A line to hear, for example: The lanterns are lit." });
  return h("section", { class: "card" }, h("div", { class: "row" }, line, h("button", { class: "btn", onclick: () => act("test_line", { text: line.value }) }, "Say it")));
}

// "Bring it to life": three motions suggested from the picture itself, or your own words. When Gemma can't look,
// it says why; Make the clip waits for words (a click-through of 26 Nov 2026: the ideas never came, empty words went)
async function bringToLife(id, act) {
  let close;
  const words = h("input", { class: "grow", "aria-label": "What moves", placeholder: "What moves? For example her hair in the wind" });
  const sugg = h("div", { class: "row" }, h("span", { class: "muted small", role: "status" }, "Gemma looks at the picture…"));
  const secs = h("select", { "aria-label": "How long" }, [5, 8, 10].map((s) => h("option", { value: s }, `${s} seconds`)));
  const est = h("span", { class: "muted small" });
  const go = h("button", { class: "btn primary", disabled: true }, "Make the clip");
  const ready = () => { go.disabled = !words.value.trim(); };
  words.addEventListener("input", ready);
  let per = 120;
  const time = () => { est.textContent = `About ${minutes(per * Math.ceil(+secs.value / 5))}. You can keep working.`; };
  secs.addEventListener("change", time);
  api(`library/${id}/motions`).then((r) => {
    per = r.estimate_s || per; time();
    sugg.replaceChildren(...(r.motions || []).map((m) => h("button", { class: "chip", onclick: () => { words.value = m; ready(); words.focus(); } }, m)),
      !(r.motions || []).length ? h("span", { class: "muted small" }, r.why || "No ideas this time. Type what moves.") : null);
  }).catch(() => sugg.replaceChildren(h("span", { class: "muted small" }, "Gemma couldn't look just now. Type what moves.")));
  time();
  go.addEventListener("click", () => { if (!words.value.trim()) return words.focus(); close(); act("animate", { motion: words.value.trim(), seconds: +secs.value }); });
  words.addEventListener("keydown", (e) => { if (e.key === "Enter" && words.value.trim()) go.click(); });
  const box = h("div", { class: "card" }, h("h3", {}, "Bring it to life"), h("div", { class: "row" }, words, secs), sugg, est,
    h("div", { class: "row" }, go, h("button", { class: "btn ghost", onclick: () => close() }, "Cancel")));
  close = dialog(box, words);
}

async function toVideos(id, project) {
  const v = await api("videos", { name: "New video", project: project === undefined ? state.project : project, add: [id] });
  show("videos", { id: v.id });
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
    e.preventDefault(); e.stopPropagation();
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

// Carry on: how long (5 s to 2 min, or your own), and Gemma's question when it isn't clear what happens next
function carryLength(faces = () => "auto", times = {}, model = () => "h3") {
  const pick = h("select", { "aria-label": "How long to carry on", title: "How long the new part is" },
    [["5", "5 seconds"], ["10", "10 seconds"], ["20", "20 seconds"], ["30", "30 seconds"], ["60", "1 minute"], ["other", "Other…"]]
      .map(([v, label]) => h("option", { value: v }, label)));
  let own = null;
  const value = () => pick.value === "other" ? (own || 5) : parseInt(pick.value, 10);
  // per five seconds, as this PC measured it (keep faces, fast, Wan); automatic keeps faces past one piece
  const time = h("span", { class: "muted small", title: "How long making it takes" });
  const showTime = () => { const f = faces(); const keep = f === "on" || (f === "auto" && value() > 5);
    const per = model() === "wan22" ? (times.wan || 360) : keep ? (times.keep || 300) : (times.fast || 120);
    time.textContent = minutes(Math.ceil(value() / 5) * per); };
  pick.addEventListener("change", async () => {
    if (pick.value === "other") {
      const n = Math.round(parseFloat(await askText("How many seconds? (up to 120)", "for example 45")));
      const o = pick.querySelector('option[value="other"]');
      if (n >= 2) { own = Math.min(n, 120); o.textContent = `${own} seconds`; } else { pick.value = "5"; own = null; o.textContent = "Other…"; }
    }
    showTime();
  });
  showTime();
  return { el: h("span", { class: "row" }, pick, time), value, refresh: showTime };
}

async function carryOn(id, body) {
  const res = await api(`library/${id}/carry_on`, body).catch(() => null);
  if (!res) return;
  if (res.job) { started(res, res.note || "Carrying on"); return true; }
  if (!res.question) return;
  let close;
  const own = h("input", { class: "grow", "aria-label": "What happens next", placeholder: "Or say what happens next" });
  // the answer keeps what you chose beside the box: Keep faces or Fast, the model, the length (a click-through of
  // 26 Nov 2026: the follow-up question dropped them)
  const pickIt = (what) => { if (!what) return own.focus(); close(); carryOn(id, { ...body, motion: undefined, what, at: res.at, seconds: res.seconds }); };
  own.addEventListener("keydown", (e) => { if (e.key === "Enter") pickIt(own.value.trim()); });
  close = dialog(h("div", { class: "card" }, h("h3", {}, res.question.text),
    res.question.picture ? h("img", { src: res.question.picture, alt: "Where the video carries on from", class: "askpic" }) : null,
    (res.question.choices || []).length ? h("div", { class: "row" }, res.question.choices.map((ch) => h("button", { class: "chip", onclick: () => pickIt(ch) }, ch))) : null,
    h("div", { class: "row" }, own, h("button", { class: "btn primary", onclick: () => pickIt(own.value.trim()) }, "Carry on"),
      h("button", { class: "btn ghost", onclick: () => close() }, "Cancel"))), own);
}

// Crop: drag the frame (or its corners) over the part to keep; shapes like other apps offer
function cropPicture(id, label, done) {
  const img = h("img", { src: `/api/library/${id}/file/image/0`, alt: label, draggable: "false" });
  const box = h("div", { class: "cropbox", tabindex: "0", "aria-label": "The part to keep: drag it; drag a corner to change its size" });
  const stage = h("div", { class: "cropstage" }, img, box);
  let r = { x: 0.1, y: 0.1, w: 0.8, h: 0.8 }, ratio = 0;
  const put = () => { Object.assign(box.style, { left: r.x * 100 + "%", top: r.y * 100 + "%", width: r.w * 100 + "%", height: r.h * 100 + "%" }); };
  const fit = (want) => { ratio = want; if (!want) return put();
    const W = img.naturalWidth || 1, H = img.naturalHeight || 1;
    let w = 0.9, hh = (w * W / want) / H;
    if (hh > 0.9) { hh = 0.9; w = (hh * H * want) / W; }
    r = { x: (1 - w) / 2, y: (1 - hh) / 2, w, h: hh }; put(); };
  img.addEventListener("load", put);
  let drag = null;
  stage.addEventListener("pointerdown", (e) => { const b = stage.getBoundingClientRect(); const px = (e.clientX - b.left) / b.width, py = (e.clientY - b.top) / b.height;
    const near = (a, z) => Math.abs(a - z) < 0.04;
    const corner = (near(px, r.x + r.w) && near(py, r.y + r.h)) ? "se" : (near(px, r.x) && near(py, r.y)) ? "nw" : null;
    drag = { px, py, r: { ...r }, corner, inside: px > r.x && px < r.x + r.w && py > r.y && py < r.y + r.h }; stage.setPointerCapture(e.pointerId); });
  stage.addEventListener("pointermove", (e) => { if (!drag) return; const b = stage.getBoundingClientRect();
    const dx = (e.clientX - b.left) / b.width - drag.px, dy = (e.clientY - b.top) / b.height - drag.py;
    const clamp = (v, a, z) => Math.max(a, Math.min(z, v));
    if (drag.corner === "se") { r.w = clamp(drag.r.w + dx, 0.05, 1 - r.x); r.h = ratio ? r.w * (img.naturalWidth / img.naturalHeight) / ratio : clamp(drag.r.h + dy, 0.05, 1 - r.y); }
    else if (drag.corner === "nw") { const nx = clamp(drag.r.x + dx, 0, drag.r.x + drag.r.w - 0.05); r.w = drag.r.w + (drag.r.x - nx); r.x = nx;
      if (ratio) { const nh = r.w * (img.naturalWidth / img.naturalHeight) / ratio; r.y = drag.r.y + drag.r.h - nh; r.h = nh; } else { const ny = clamp(drag.r.y + dy, 0, drag.r.y + drag.r.h - 0.05); r.h = drag.r.h + (drag.r.y - ny); r.y = ny; } }
    else if (drag.inside) { r.x = clamp(drag.r.x + dx, 0, 1 - r.w); r.y = clamp(drag.r.y + dy, 0, 1 - r.h); }
    r.h = Math.min(r.h, 1 - r.y); put(); });
  stage.addEventListener("pointerup", () => { drag = null; });
  const shapes = h("div", { class: "row" }, [["Free", 0], ["Square", 1], ["16:9", 16 / 9], ["9:16", 9 / 16], ["4:5", 4 / 5]].map(([l, v]) =>
    h("button", { class: "chip" + (v === 0 ? " on" : ""), onclick: (e) => { shapes.querySelectorAll(".chip").forEach((x) => x.classList.toggle("on", x === e.currentTarget)); fit(v); } }, l)));
  let close;
  close = dialog(h("div", { class: "card wide" }, h("h3", {}, "Crop"), h("p", { class: "muted small" }, "Drag the frame over the part to keep; drag its corners to change its size. The original stays."),
    shapes, stage, h("div", { class: "row" }, h("button", { class: "btn primary", onclick: () => { close(); done([r.x, r.y, r.x + r.w, r.y + r.h]); } }, "Crop it"),
      h("button", { class: "btn ghost", onclick: () => close() }, "Cancel"))), box);
  put();
}


// Who's in this video? (agreed 26 Nov 2026): a strip of faces on the video's page, found by themselves after upload.
// Tap a face to name it or fix it; Carry on keeps those faces. The cards (drawn screen 08): a big picture with the name,
// its pictures (click one to move it), This is… (this card's pictures go to the one you pick, which keeps its name),
// Not this one, Add a picture (a file, a pasted snip or a moment of the video), Save to Library. Only Done is gold.
const KIND_WORD = { character: "Character", animal: "Animal", creature: "Creature", thing: "Thing" };
function facesStrip(id) {
  const box = h("div", { class: "facestrip", role: "status" }, h("span", { class: "lab" }, "Finding who's in this video…"));
  let tries = 0;
  const fill = async () => {
    let cast;
    try { cast = await api(`library/${id}/cast`, { peek: true }, { quiet: true }); } catch (e) {
      box.replaceChildren(h("span", { class: "lab" }, "Vyru couldn't look through this video."), h("button", { class: "linkbtn small", onclick: () => { tries = 0; fill(); } }, "Try again")); return; }
    if (!box.isConnected && tries) return;
    if (cast.building) { if (tries++ < 90) setTimeout(fill, 4000); return; }
    const cards = (cast.cards || []).filter((c) => c.pictures && c.pictures.length);
    box.replaceChildren(h("span", { class: "lab" }, cards.length ? "In this video — Carry on keeps these faces. Tap one to name it or fix it." : "Vyru didn't find anyone it can tell apart in this video."),
      ...cards.map((c) => h("button", { class: "facebtn", title: `${c.name}: tap to name it or fix it`, onclick: () => whoIsIn(id, c.id, fill) },
        h("span", { class: "av" }, h("img", { src: `/api/library/${id}/cast/${c.id}/0`, alt: "", onerror: (e) => e.target.remove() })), h("span", { class: "nm" }, c.name))),
      cards.length ? null : h("button", { class: "linkbtn small", onclick: () => whoIsIn(id, null, fill) }, "Look again"));
  };
  setTimeout(fill, 0);
  return box;
}

async function whoIsIn(id, focus, after) {
  const box = h("div", { class: "card castbox" }, h("p", { class: "muted", role: "status" }, "Looking through the whole video…"));
  let close = dialog(box);
  let said = "";
  const draw = (cast) => {
    const cards = cast.cards || [];
    said = cast.said || "";
    const change = async (body) => { try { const r = await api(`library/${id}/cast`, body); draw(r); if (after) after(); } catch (e) { /* the message is shown once */ } };
    const byId = Object.fromEntries(cards.map((c) => [c.id, c]));
    box.replaceChildren(h("div", { class: "row between" }, h("h2", {}, "Who's in this video?"), h("span", { class: "muted small" }, "Carry on keeps these faces; names go into what you ask for.")),
      cards.length ? null : h("p", { class: "muted" }, "Vyru didn't find anyone it could tell apart in this video."),
      ...(cast.questions || []).map((q) => h("section", { class: "card" },
        h("div", { class: "row" }, h("img", { src: `/api/library/${id}/cast/q/${encodeURIComponent(q.id)}`, alt: "Someone Vyru couldn't place", class: "castpic" }),
          h("strong", {}, `${q.choices.map((c) => (byId[c] || {}).name).filter(Boolean).join(" or ")}?`)),
        h("div", { class: "row small" }, q.choices.filter((c) => byId[c]).map((c) => h("button", { class: "btn small", onclick: () => change({ op: "answer", q: q.id, id: c }) }, byId[c].name)),
          h("button", { class: "btn small ghost", onclick: () => change({ op: "answer", q: q.id, id: "" }) }, "Neither")))),
      h("div", { class: "castgrid" }, cards.map((c) => castCard(c, cards, change, cast, focus === c.id))),
      findRow(change),
      h("div", { class: "row between" }, h("button", { class: "btn ghost", onclick: (e) => { const b = e.target; b.disabled = true; b.textContent = "Looking through the whole video…"; change({ again: true }).finally(() => { b.disabled = false; b.textContent = "Look again"; }); } }, "Look again"),
        h("button", { class: "btn primary", onclick: () => close() }, "Done")));
    if (focus) setTimeout(() => box.querySelector(".castcard.focus")?.scrollIntoView({ block: "nearest" }), 30);
  };
  const castCard = (c, cards, change, cast, isFocus) => {
    const others = cards.filter((o) => o.id !== c.id);
    const person = c.kind === "person" || c.kind === "character";
    const head = h("div", { class: "casthead" }, h("img", { src: `/api/library/${id}/cast/${c.id}/0`, alt: "", onerror: (e) => e.target.remove() }),
      h("span", { class: "nm" }, c.name),
      h("button", { class: "pen", "aria-label": `Rename ${c.name}`, title: "Rename", onclick: async () => { const name = await askText(`A name for ${c.name}`, "for example Mona", c.name); if (name) change({ op: "rename", id: c.id, name }); } }, "✎"),
      said && said.includes(c.name) ? h("span", { class: "said" }, said) : null);
    const card = h("section", { class: "castcard" + (isFocus ? " focus" : ""), title: person ? "Drop a picture here (clothes, armour) to give them a new look" : null,
      ondragover: (e) => e.preventDefault(),
      ondrop: async (e) => { e.preventDefault(); const f = [...(e.dataTransfer.files || [])].find((x) => x.type.startsWith("image/")); if (f) newLook(c, f, change); } },
      head,
      h("div", { class: "castmeta" }, `${KIND_WORD[c.kind] || "Person"} · seen ${c.seen} times${c.private ? " · private" : ""}`),
      h("div", { class: "castpics" }, c.pictures.map((pic, n) => h("button", { "aria-label": `${c.name}, picture ${n + 1}${others.length ? ": click to move it to someone else" : ""}`,
        title: others.length ? "Not them? Click to move this picture to the right card" : null,
        onclick: others.length ? async () => { const to = await pickCard(`Who is in this picture?`, others); if (to) change({ op: "move", id: c.id, picture: pic, to }); } : null },
        h("img", { src: `/api/library/${id}/cast/${c.id}/${n}`, alt: "" })))),
      h("div", { class: "castbtns" },
        others.length ? h("button", { class: "btn", title: "This card is really someone else: its pictures go to that card, which keeps its name",
          onclick: async () => { const to = await pickCard(`${c.name} is really…`, others); if (to) change({ op: "this_is", id: c.id, to }); } }, "This is… →") : h("span"),
        h("button", { class: "btn ghost", onclick: () => change({ op: "remove", id: c.id }) }, "Not this one"),
        h("button", { class: "btn ghost", onclick: () => addPicture(c, change) }, "+ Add a picture"),
        (cast.saved || {})[c.auto_name] ? h("span", { class: "muted small center" }, "Saved to the Library")
          : h("button", { class: "btn ghost", onclick: () => change({ op: "save", id: c.id }).then(() => toast(`${c.name} is in the Library now, to use in other videos.`)) }, "Save to Library"),
        person ? filePicker("New look from a picture", "image/*", (files) => newLook(c, files[0], change)) : null,
        person ? h("button", { class: "btn ghost", onclick: async () => { const w = await askText(`How does ${c.name}'s body change?`, "for example thinner, or more muscular"); if (w) change({ op: "body", id: c.id, words: w }); } }, "Change body") : null),
      (c.looks || []).length ? h("div", { class: "castmeta row" }, h("span", {}, "Next carry-on:"),
        h("select", { "aria-label": `${c.name}'s look`, onchange: (e) => change({ op: "wear", id: c.id, look: e.target.value }) },
          h("option", { value: "", selected: c.wearing == null || null }, "As in the video"),
          c.looks.map((l, n) => h("option", { value: String(n), selected: c.wearing === n || null }, l.name)))) : null,
      c.looks_like ? h("div", { class: "castmeta row" }, h("span", {}, `Looks like ${c.looks_like.name}?`),
        h("button", { class: "btn small", onclick: () => change({ op: "looks_like", id: c.id, yes: true }) }, "Yes"),
        h("button", { class: "btn small ghost", onclick: () => change({ op: "looks_like", id: c.id, yes: false }) }, "No")) : null);
    return card;
  };
  // a picture of your own on a card: a file, a snip you paste, or a moment of the video
  const addPicture = (c, change) => {
    let close2;
    const vid = h("video", { src: `/api/library/${id}/file/video/0`, controls: true, preload: "metadata", class: "player", "aria-label": "Pick a moment" });
    const fromFile = async (file) => { const up = (await uploadFiles([file], { purpose: "look" }))[0]; if (!up || !up.item) return; close2(); change({ op: "add_picture", id: c.id, item: up.item }); };
    const paste = (e) => { const f = [...(e.clipboardData || {}).files || []].find((x) => x.type.startsWith("image/")); if (f) { e.preventDefault(); fromFile(f); } };
    document.addEventListener("paste", paste);
    close2 = dialog(h("div", { class: "card wide" }, h("h3", {}, `Add a picture of ${c.name}`),
      h("p", { class: "muted small" }, "Paste a snip (Ctrl+V), choose a file, or pick a moment of the video. A face is cut out and remembered."),
      h("div", { class: "row" }, filePicker("Choose a file…", "image/*", (files) => fromFile(files[0]))), vid,
      h("div", { class: "row" }, h("button", { class: "btn primary", onclick: () => { close2(); change({ op: "add_picture", id: c.id, at: vid.currentTime || 0 }); } }, "Use this moment"),
        h("button", { class: "btn ghost", onclick: () => close2() }, "Cancel"))));
    const stop = setInterval(() => { if (!document.contains(vid)) { document.removeEventListener("paste", paste); clearInterval(stop); } }, 1000);
  };
  const newLook = async (c, file, change) => {
    const up = (await uploadFiles([file], { purpose: "look" }))[0]; if (!up) return;
    const take = await chooseTake(c.name); if (!take) return;
    change({ op: "look", id: c.id, picture: up.item, ...take });
  };
  try { draw(await api(`library/${id}/cast`, {})); } catch (e) { box.replaceChildren(h("p", {}, "Vyru couldn't look through the video."), h("button", { class: "btn", onclick: () => close() }, "Close")); }
}


// Something that isn't a person or an animal gets a card only when you name it ("the red umbrella")
function findRow(change) {
  const words = h("input", { class: "grow", "aria-label": "Something else in the video", placeholder: "Something else? Name it, for example the red umbrella" });
  const btn = h("button", { class: "btn" }, "Find");
  const find = () => { const w = words.value.trim(); if (!w || btn.disabled) return;
    btn.disabled = true; btn.textContent = "Looking…";   // a minute or so: it looks through the video's pictures
    change({ op: "find", words: w }).finally(() => { btn.disabled = false; btn.textContent = "Find"; }); };
  btn.onclick = find;
  words.addEventListener("keydown", (e) => { if (e.key === "Enter") find(); });
  return h("div", { class: "row" }, words, btn);
}


// "Move to…": which card a picture belongs on
function pickCard(question, cards) {
  return new Promise((ok) => {
    let close;
    const pick = (v) => { close(); ok(v); };
    close = dialog(h("div", { class: "card" }, h("h3", {}, question),
      h("div", { class: "row" }, cards.map((o) => h("button", { class: "btn", onclick: () => pick(o.id) }, o.name)),
        h("button", { class: "btn ghost", onclick: () => pick(null) }, "Cancel"))));
  });
}


// "What should Mona take?" from a picture dropped on her card
function chooseTake(name) {
  return new Promise((ok) => {
    let close;
    const pick = (v) => { close(); ok(v); };
    const box = h("div", { class: "card" }, h("h3", {}, `What should ${name} take from this picture?`),
      h("div", { class: "row" },
        h("button", { class: "btn", onclick: () => pick({ take: "clothes" }) }, "Only the clothes"),
        h("button", { class: "btn", onclick: () => pick({ take: "clothes_body" }) }, "Clothes and body shape"),
        h("button", { class: "btn", onclick: () => pick({ take: "all_but_face" }) }, "Everything except the face"),
        h("button", { class: "btn ghost", onclick: async () => { const w = await askText("What should they take?", "for example only the helmet"); pick(w ? { take: "typed", words: w } : null); } }, "Something else…"),
        h("button", { class: "btn ghost", onclick: () => pick(null) }, "Cancel")));
    close = dialog(box);
  });
}
