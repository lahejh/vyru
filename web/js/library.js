// The Library is the Shared area: characters, styles, voices, materials, places and sounds, used by every project.
// Search finds anything (words, who's in it, dates, project); Recently deleted keeps things 3 days.
"use strict";

const NEW_SHARED = {
  characters: ["New character", () => { state.home = { ...(state.home || {}), type: "Character", chosen: {} }; show("home"); }],
  styles: ["New style from your pictures", () => newStyleKit()],
  voices: ["New voice from a recording", () => newVoice()],
  materials: ["New material from a photo", () => show("design3d", { materials: true })],
  places: ["New 3D place or prop", () => show("design3d")],
};

SCREENS.library = async (c) => {
  const shelves = await api("shared");
  const q = h("input", { "aria-label": "Search everything", placeholder: "Search everything: words, who's in it…" });
  q.addEventListener("keydown", (e) => { if (e.key === "Enter" && q.value.trim()) show("search", { q: q.value.trim() }); });
  c.append(h("div", { class: "pagehead" }, h("h2", {}, "Library"),
    h("div", { class: "row" }, h("label", { class: "cmdbox" }, q), h("button", { class: "btn ghost", onclick: () => show("bin") }, "Recently deleted"))));
  // one row per kind, picture first; See all opens the row (with Choose… to delete or tag several)
  for (const s of shelves) {
    if (!s.items.length && !NEW_SHARED[s.key]) continue;
    const all = s.items;
    let open = false;
    const strip = h("div", { class: "libstrip" });
    const slot = h("div", { class: "selslot" });
    const drawShelf = () => {
      if (state.select && state.select.shelf === s.key) state.select.items = all;
      strip.classList.toggle("open", open);
      if (open || state.select) strip.replaceChildren(...all.map((i) => tile(i, { meta: i.builtin ? "comes with Vyru" : dateText(i.created), drag: false, after: () => show("library") })));
      else strip.replaceChildren(...all.slice(0, NEW_SHARED[s.key] ? 5 : 6).map(libCard),
        NEW_SHARED[s.key] ? h("button", { class: "libcard new", onclick: NEW_SHARED[s.key][1] }, `+ ${NEW_SHARED[s.key][0]}`) : null);
      slot.replaceChildren(state.select && state.select.shelf === s.key ? state.select.bar() : "");
    };
    const seeAll = all.length > 5 ? h("button", { class: "seeall", onclick: () => { open = !open; seeAll.textContent = open ? "Show less" : `See all ${all.length}`; drawShelf(); } }, `See all ${all.length}`) : null;
    drawShelf();
    c.append(h("section", { class: "librow" }, h("div", { class: "sechead" }, h("h3", {}, s.label),
      h("div", { class: "row" }, all.length ? h("button", { class: "btn quiet small", onclick: () => { open = true; state.select = selection(all, drawShelf, { move: false, after: () => show("library") });
        state.select.shelf = s.key; drawShelf(); } }, "Choose…") : null, seeAll)), slot,
      all.length || NEW_SHARED[s.key] ? strip : h("p", { class: "muted small" }, "None yet.")));
  }
};

// a Library thing as a picture card (opens its page)
function libCard(i) {
  const pic = i.picture !== false ? h("img", { src: pictureSrc(i), alt: "", loading: "lazy", onerror: (e) => e.target.replaceWith(h("span", { class: "letter" }, TYPE_ICON[i.type] || "▣")) })
    : h("span", { class: "letter" }, TYPE_ICON[i.type] || "▣");
  return h("button", { class: "libcard", "data-id": i.id, title: i.builtin ? "Comes with Vyru" : i.name, onclick: () => openItem(i.id) }, pic, h("span", { class: "shade" }), h("span", { class: "name" }, i.name));
}

// search everything: words (names, tags, what you asked for, notes), who's in it, dates, project; private ones only when ticked
SCREENS.search = async (c, arg) => {
  arg = arg || {};
  const q = h("input", { "aria-label": "Words", placeholder: "Words, for example the rainy pier with the red umbrella", value: arg.q || "" });
  const who = h("input", { "aria-label": "Who's in it", placeholder: "Who's in it", value: arg.who || "" });
  const since = h("input", { type: "date", "aria-label": "From", value: arg.since || "" });
  const until = h("input", { type: "date", "aria-label": "Until", value: arg.until || "" });
  const proj = h("select", { "aria-label": "Project" }, h("option", { value: "" }, "Every project"), state.projects.map((p) => h("option", { value: p.id, selected: p.id === arg.project }, p.name)));
  const priv = h("input", { type: "checkbox", "aria-label": "Include private projects", checked: arg.private || null });
  const grid = h("div", { class: "lgrid" });
  const note = h("p", { class: "muted small" });
  let items = [];
  const draw = () => { if (state.select) state.select.items = items;
    grid.replaceChildren(...items.map((i) => tile(i, { after: run }))); slot.replaceChildren(state.select ? state.select.bar() : ""); };
  const slot = h("div");
  const run = async () => {
    const qs = new URLSearchParams({ q: q.value, who: who.value, since: since.value, until: until.value, project: proj.value, private: priv.checked ? "1" : "0" });
    items = await api("search?" + qs);
    note.textContent = items.length ? `${plural(items.length, "thing", "things")} found${priv.checked ? "" : " (private projects left out)"}.` : "Nothing found. Try other words, or tick private projects.";
    draw();
  };
  for (const el of [q, who]) el.addEventListener("keydown", (e) => { if (e.key === "Enter") run(); });
  for (const el of [since, until, proj, priv]) el.addEventListener("change", run);
  c.append(h("section", { class: "card" }, h("div", { class: "row" }, h("label", { class: "cmdbox grow" }, q), h("button", { class: "btn primary", onclick: run }, "Search")),
    h("div", { class: "row small" }, who, h("label", { class: "row" }, "From", since), h("label", { class: "row" }, "until", until), proj,
      h("label", { class: "row" }, priv, "Include private projects"),
      h("button", { class: "btn ghost", onclick: () => { state.select = selection(items, draw, { after: run }); draw(); } }, "Choose…")), note), slot, grid);
  run();
};

// Recently deleted: 3 days, then the files are freed. Empty clears it now; Delete for good clears one now.
SCREENS.bin = async (c) => {
  const d = await api("bin");
  const rowOf = (r) => ({ type: r.type, id: r.id });
  const restore = async (rows) => { const x = await api("bin/restore", { rows: rows.map(rowOf) }); toast(`Brought back ${plural(x.restored, "thing", "things")}.`); refreshProjects(); show("bin"); };
  const forget = async (rows) => {
    if (!(await ask(`Delete ${rows.length === 1 ? rows[0].name : plural(rows.length, "thing", "things")} for good?`, "This can't be undone.", "Delete for good", { danger: true }))) return;
    await api("bin/forget", { rows: rows.map(rowOf) }); toast("Deleted for good."); show("bin"); };
  const label = { item: "", project: "Project · ", video: "Video in progress · ", chapters: "Book · " };
  c.append(h("section", { class: "card" }, h("div", { class: "row between" }, h("h3", {}, `Recently deleted (${d.rows.length})`),
      h("div", { class: "row" }, d.rows.length ? h("button", { class: "btn", onclick: () => restore(d.rows) }, "Bring everything back") : null,
        d.rows.length ? h("button", { class: "btn danger-ghost", onclick: async () => {
          if (!(await ask("Empty Recently deleted?", `${plural(d.rows.length, "thing is", "things are")} deleted for good. This can't be undone.`, "Empty it", { danger: true }))) return;
          await api("bin/empty", {}); toast("Emptied."); show("bin"); } }, "Empty") : null)),
    h("p", { class: "muted small" }, `Things wait here ${d.days} days, then they're gone. Shift+Delete on something skips this place.`),
    d.rows.length ? h("ul", { class: "list" }, d.rows.map((r) => h("li", {},
      r.type === "item" && r.has_picture ? h("img", { class: "thumb", src: `/api/library/${r.id}/image?deleted=1`, alt: "", onerror: (e) => e.target.remove() }) : null,
      h("div", { class: "grow" }, h("div", {}, (label[r.type] || "") + r.name), h("div", { class: "muted small" }, `deleted ${timeText(r.deleted_at)} · ${r.days_left >= 1 ? `${Math.floor(r.days_left)} more day${Math.floor(r.days_left) === 1 ? "" : "s"}` : "goes today"}`)),
      h("div", { class: "acts" }, h("button", { class: "btn", onclick: () => restore([r]) }, "Bring back"), h("button", { class: "btn ghost", onclick: () => forget([r]) }, "Delete for good")))))
      : h("p", { class: "muted" }, "Nothing here.")));
};

async function newStyleKit() {
  let close;
  const name = h("input", { "aria-label": "Name", placeholder: "Name, for example Harbour watercolour" });
  const box = h("div", { class: "card" }, h("h3", {}, "New style from your pictures"),
    h("p", { class: "muted small" }, "Choose a few pictures in the look you want; Vyru keeps their style to draw new pictures in it."), name,
    h("div", { class: "row" }, filePicker("Choose the pictures…", "image/*", async (files) => {
      const got = await uploadFiles(files, { purpose: "style" });
      await api("library/style_kit", { frames: got.map((g) => g.path), name: name.value.trim() || "My style" });
      close(); toast("Saving the style — it appears in the Library in a moment."); setTimeout(() => show("library"), 1500); }, true),
      h("button", { class: "btn ghost", onclick: () => close() }, "Cancel")));
  close = dialog(box, name);
}

async function newVoice(character) {
  let close;
  const name = h("input", { "aria-label": "Name", placeholder: "Name of the voice" });
  const box = h("div", { class: "card" }, h("h3", {}, "New voice from a recording"),
    h("p", { class: "muted small" }, "10 to 30 seconds of one person speaking clearly, without music."), name,
    h("div", { class: "row" }, filePicker("Choose the recording…", "audio/*,video/*", async (files) => {
      const got = await uploadFiles(files, { purpose: "voice" });
      if (!got[0]) return;
      await api("library/voice", { sample: got[0].path, name: name.value.trim() || "New voice", character });
      close(); toast("Saving the voice — it appears under Voices when ready."); }),
      h("button", { class: "btn ghost", onclick: () => close() }, "Cancel")));
  close = dialog(box, name);
}
