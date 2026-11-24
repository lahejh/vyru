// 3D (the 3D review, 23 Nov 2026): one big view you spin, a prompt bar on top, the overall size, sizes on hover,
// three buttons under the view: Turn it around, Change it, Export.
"use strict";

SCREENS.design3d = async (c, arg) => {
  const pid = state.project || "mystuff";
  const list = await api(`designs?project=${pid}`);
  const want = (arg && arg.id) || state.design;
  const open = [...list.designs].find((d) => d.id === want) || (!(arg && arg.all) && list.designs[0]) || null;
  const bar = h("input", { id: "d3-bar", "aria-label": "Describe what to make, or what to change", placeholder: open ? "Say what to change: make the legs taller, make it oak…" : "Describe what to make, with its size" });
  const reply = h("div");
  const go = async (text) => {
    text = (text || bar.value).trim(); if (!text) return bar.focus();
    if (open && !state.newDesign) { await startJob(`designs/${open.id}/change`, { text }); bar.value = ""; return; }
    const r = await api("designs", { what: text, project: pid });
    if (r.ask_size) return askSize(text);
    state.newDesign = false; bar.value = ""; started(r, "Designing"); watchJob(r.job, (j) => { if (j.state === "done") show("design3d", { id: firstItem(j) }); }, { here: true });
  };
  bar.addEventListener("keydown", (e) => { if (e.key === "Enter") go(); });
  async function askSize(what) {
    const unit = h("select", { "aria-label": "Unit" }, ["cm", "mm", "m", "in"].map((u) => h("option", {}, u)));
    const f = ["Width", "Depth", "Height"].map((l) => h("input", { type: "number", min: 0, step: "any", class: "num", "aria-label": l, placeholder: l.toLowerCase() }));
    reply.replaceChildren(h("div", { class: "card accent" }, h("strong", {}, "How big? A wrong size is costly in 3D, so Vyru asks."),
      h("div", { class: "row" }, ...f.flatMap((x, k) => [x, k < 2 ? h("span", {}, "×") : null]), unit,
        h("button", { class: "btn primary", onclick: async () => { if (f.some((x) => !(+x.value > 0))) return f.find((x) => !(+x.value > 0)).focus();
          const r = await api("designs", { what, project: pid, width: `${f[0].value} ${unit.value}`, depth: `${f[1].value} ${unit.value}`, height: `${f[2].value} ${unit.value}` });
          reply.replaceChildren(); state.newDesign = false; started(r, "Designing"); watchJob(r.job, (j) => { if (j.state === "done") show("design3d", { id: firstItem(j) }); }, { here: true }); } }, "Make it"))));
    f[0].focus();
  }
  const top = h("section", { class: "card" }, h("div", { class: "homebar" }, bar, micButton(bar), h("button", { class: "btn primary", onclick: () => go() }, "Go")), reply);
  c.append(top);
  if (!open || state.newDesign) {
    if (!list.designs.length) c.append(h("section", { class: "card" }, h("p", {}, "Describe something to build, with its size. Vyru lays out the parts, checks them and shows it in 3D."),
      h("div", { class: "row wrap" }, list.examples.map((x) => h("button", { class: "chip", onclick: () => { bar.value = x; bar.focus(); } }, x)))));
    if (list.designs.length) c.append(designList(list.designs));
    c.append(peopleCard(list.people));
    bar.focus();
    return;
  }
  const d = await api(`designs/${open.id}`);
  state.design = d.id;
  const canvas = h("canvas", { class: "v3d", tabindex: 0, "aria-label": `${d.name} in 3D. Drag or use the arrow keys to turn it, the mouse wheel to zoom.` });
  const tip = h("div", { class: "v3dtip hidden", role: "status" });
  const partBox = h("div", { class: "partbox hidden" });
  const fixedLine = d.fixed ? h("p", { class: "fixedline small" }, "Gemma fixed: ", d.fixed) : null;
  if (fixedLine) setTimeout(() => fixedLine.classList.add("folded"), 6000);
  c.append(h("section", { class: "card" },
    h("div", { class: "row between" }, h("div", {}, h("h2", { class: "plain" }, d.name), h("p", { class: "muted small" }, d.size_line, " overall")),
      h("div", { class: "row" }, h("button", { class: "btn ghost", disabled: !d.can_undo, onclick: () => startJob(`designs/${d.id}/change`, { undo: true }) }, "Undo"),
        h("button", { class: "btn ghost", onclick: () => { state.newDesign = true; show("design3d"); } }, "New design"))),
    fixedLine, d.last_change ? h("p", { class: "small" }, d.last_change) : null,
    h("div", { class: "v3dwrap" }, canvas, tip), partBox,
    h("div", { class: "row" }, h("button", { class: "btn", onclick: () => turnIt(d) }, "Turn it around"),
      h("button", { class: "btn", onclick: () => { bar.focus(); bar.placeholder = "Say what to change: make the legs taller, make it oak…"; } }, "Change it"),
      h("button", { class: "btn", onclick: () => exportIt(d) }, "Export"),
      d.sketchup ? h("button", { class: "btn ghost", title: "Brings parts you moved, resized or recoloured in SketchUp into this design", onclick: () => startJob(`designs/${d.id}/from-sketchup`, {}) }, "Get changes from SketchUp") : null),
    d.sketchup_note ? h("p", { class: "muted small" }, d.sketchup_note) : null,
    Object.keys(d.exports).length ? h("p", { class: "muted small" }, "Last exports: ", ...Object.values(d.exports).flatMap((x) => [h("button", { class: "linkbtn", onclick: () => openFolder(x.path) }, x.name), " "])) : null,
    details("Parts", h("ul", { class: "plainlist small" }, d.parts.map((p) => h("li", {}, h("button", { class: "linkbtn", onclick: () => { v.pick(p.name); showPart(p); } }, p.name), ` — ${p.size_line}, ${p.material}`))))));
  if (list.designs.length > 1) c.append(designList(list.designs, d.id));
  const v = viewer3d(canvas, d, {
    onHover: (p, e) => { if (!p) return tip.classList.add("hidden"); tip.textContent = `${p.name} · ${p.size_line}`; tip.classList.remove("hidden");
      const r = canvas.getBoundingClientRect(); tip.style.left = (e.clientX - r.left + 14) + "px"; tip.style.top = (e.clientY - r.top + 10) + "px"; },
    onPick: (p) => p ? showPart(p) : partBox.classList.add("hidden") });
  function showPart(p) {
    const f = p.size_mm.map((mm, k) => h("input", { type: "number", step: "0.1", min: 0, class: "num", value: +(mm / 10).toFixed(1), "aria-label": ["Width", "Depth", "Height"][k] + " in cm" }));
    partBox.replaceChildren(h("strong", {}, p.name), h("span", { class: "muted small" }, ` ${p.material}`),
      h("div", { class: "row" }, ...f.flatMap((x, k) => [x, k < 2 ? h("span", {}, "×") : null]), h("span", {}, "cm"),
        h("button", { class: "btn primary small", onclick: () => startJob(`designs/${d.id}/part`, { name: p.name, size_cm: f.map((x) => +x.value) }) }, "Use these sizes")));
    partBox.classList.remove("hidden");
  }
  async function startJob(path, body) {
    const r = await api(path, body);
    started(r, "Working on the design");
    watchJob(r.job, (j) => { if (j.state === "done") show("design3d", { id: d ? d.id : null }); }, { here: true });
  }
};

function firstItem(j) { for (const s of j.steps || []) for (const i of ((s.result || {}).items || [])) return i; return null; }

function designList(designs, current) {
  return h("section", { class: "card" }, h("h3", {}, "Designs in this project"), h("div", { class: "lgrid" },
    designs.map((i) => { const t = tile(i, { onPick: () => { state.newDesign = false; show("design3d", { id: i.id }); } }); if (i.id === current) t.classList.add("picked"); return t; })));
}

function peopleCard(people) {
  const box = h("section", { class: "card" }, h("h3", {}, "People in 3D"),
    h("p", { class: "muted small" }, "A body from your words, posed by words, drawn in a flat cartoon look — for panels, or rigged for animation."));
  api("designs/mpfb").then((m) => {
    if (!m.installed) { box.append(h("p", { class: "small" }, `This needs ${m.what}: ${m.file}, ${m.size}, from ${m.source}. Nothing is downloaded until you press the button.`),
      h("button", { class: "btn", onclick: async () => { const r = await api("designs/mpfb/install", {}); started(r, "Getting MPFB"); } }, "Download MPFB")); return; }
    const words = h("input", { class: "grow", "aria-label": "Describe the person", placeholder: "For example a tall woman in her thirties, arms crossed" });
    const use = h("select", { "aria-label": "What it's for" }, h("option", { value: "panels" }, "For panels"), h("option", { value: "animation" }, "For animation"));
    box.append(h("div", { class: "row" }, words, use, h("button", { class: "btn primary", onclick: async () => { const r = await api("designs/person", { what: words.value, use: use.value, project: state.project }); if (r.job) started(r, "Making the person"); } }, "Make")));
  }).catch(() => {});
  if (people.length) box.append(h("div", { class: "lgrid" }, people.map((i) => tile(i))));
  return box;
}

async function turnIt(d) {
  const secs = await askText("Turn it around", "How many seconds? (about a minute of rendering per second)", "6");
  if (!secs) return;
  const r = await api(`designs/${d.id}/turn`, { seconds: +secs || 6 });
  started(r, "Turning it around");
  watchJob(r.job, (j) => { if (j.state !== "done") return; const iid = firstItem(j);
    toast("The turntable video is ready.", { action: { label: "Put it in a video", run: async () => { const v = await api("videos", { name: `${d.name}, turning`, project: state.project || "mystuff", add: [iid] }); state.video = v.id; show("videos", { id: v.id }); } } }); });
}

function exportIt(d) {
  let close;
  const row = (kind, label, line) => h("button", { class: "tcard bigstart", onclick: async () => { close(); const r = await api(`designs/${d.id}/export`, { kind });
    started(r, `Exporting: ${label}`); watchJob(r.job, async (j) => { if (j.state !== "done") return; const files = j.steps.flatMap((s) => (s.result || {}).files || []);
      toast(`${label} saved in the project folder.`, { action: { label: "Show in folder", run: () => openFolder(files[0]) } }); }); } }, h("strong", {}, label), h("span", { class: "muted small" }, line));
  close = dialog(h("div", { class: "card wide" }, h("h3", {}, "Export"),
    h("div", { class: "grid three" }, row("pictures", "Pictures", "Realistic pictures from three sides."), row("video", "Video", "It turns around once.")),
    h("h4", {}, "For 3D software or printing"),
    h("div", { class: "grid three" }, row("sketchup", "SketchUp file", d.sketchup ? "Each part a named component." : "Needs SketchUp open with the Vyru add-on."),
      row("blender", "Blender file", "Everything as it's built."), row("stl", "For 3D printing (STL)", "All parts joined into one solid, in millimetres.")),
    h("p", { class: "muted small" }, "Exports land in this project's folder and are never deleted by Vyru."),
    h("button", { class: "btn ghost", onclick: () => close() }, "Close")));
}
