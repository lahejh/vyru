// Projects are folders: cards five across (cover, name, count, size); inside, the work grouped the way it was made.
"use strict";

// what's in it, the way you see it (a click-through of 26 Nov 2026: "0 things · 231 MB" and book cards "0 things · 2 KB")
function cardCount(c) {
  if (c.kind === "book") {
    if (!c.chapters) return c.imported ? "Imported book" : "No chapters yet";
    return [c.imported ? "Imported book" : "", plural(c.chapters, "chapter", "chapters"), c.words ? `${c.words.toLocaleString()} words` : "", c.bytes ? gb(c.bytes) : ""].filter(Boolean).join(" · ");
  }
  const n = c.things !== undefined ? c.things : c.items;
  if (!n) return "Empty";
  return [plural(n, "thing", "things"), c.bytes ? gb(c.bytes) : ""].filter(Boolean).join(" · ");
}
function projectCard(c, onOpen) {
  const el = h("button", { class: "pcard", "data-id": c.id, onclick: () => onOpen(c), title: c.my_stuff ? "Where things land when Saving to says My stuff" : null }, coverPic(c),
    c.private ? h("span", { class: "plock", "aria-label": "Private" }, "🔒") : null,
    h("span", { class: "pinfo" }, h("span", { class: "tname" }, c.name), h("span", { class: "small" }, cardCount(c))));
  dropTarget(el, c.id, () => show(state.screen, state.arg));
  return el;
}

SCREENS.projects = async (c) => {
  const [cards, packed] = await Promise.all([api("projects"), api("projects?packed=1")]);
  state.projects = cards; drawWhere();
  const name = h("input", { "aria-label": "New project's name", placeholder: "New project's name" });
  const priv = h("input", { type: "checkbox", "aria-label": "Private" });
  const make = async () => { if (!name.value.trim()) return name.focus();
    const r = await api("projects", { name: name.value.trim(), private: priv.checked }); await refreshProjects(); setProject(r.id); show("project", r.id); };
  name.addEventListener("keydown", (e) => { if (e.key === "Enter") make(); });
  const q = h("input", { "aria-label": "Find a project", placeholder: "Find a project" });
  const grid = h("div", { class: "pgrid" });
  const draw = () => { const w = q.value.trim().toLowerCase();
    grid.replaceChildren(...cards.filter((x) => !w || x.name.toLowerCase().includes(w)).map((x) => projectCard(x, (p) => { show(p.kind === "book" ? "book" : "project", p.id); }))); };
  q.addEventListener("input", draw);
  draw();
  const newBox = h("details", { class: "menu" }, h("summary", { class: "btn primary" }, "+ New project"), h("div", { class: "menubody card" },
    name, h("label", { class: "row small" }, priv, "Private (stays out of Home, search, covers and typing history)"),
    h("button", { class: "btn primary", onclick: make }, "Make it"),
    h("button", { class: "btn ghost", onclick: () => show("books", { new: true }) }, "A book instead? Start it under Books")));
  c.append(h("div", { class: "pagehead" }, h("h2", {}, "Projects"),
      h("div", { class: "row" }, cards.length > 10 ? h("label", { class: "cmdbox" }, q) : null, newBox)),
    grid);
  if (packed.length) c.append(details(`Packed away (${packed.length})`, h("p", { class: "muted small" }, "Packed into one file on this PC to free space. Unpack to use them again."),
    h("ul", { class: "list" }, packed.map((p) => h("li", {}, h("div", { class: "grow" }, p.name, h("div", { class: "muted small" }, plural(p.items, "thing", "things"))),
      h("button", { class: "btn", onclick: async () => { await api(`projects/${p.id}/unpack`, {}); toast(`${p.name} is back.`); show("projects"); } }, "Unpack"))))));
};

// one project: its things, grouped the way they were made; select, move, tag, delete; private; pack away; delete
SCREENS.project = async (c, pid) => {
  await state.leaving;
  pid = pid || state.project || "mystuff";
  let p;
  try { p = await api(`projects/${pid}`); } catch (e) { show("projects"); return; }
  setCrumbs([["Projects", () => show("projects")], p.name]);
  const head = h("section", { class: "card" });
  const body = h("div", { class: "screen" });
  c.append(head, body);
  const reload = () => show("project", pid);
  const rename = h("input", { "aria-label": "Project name", value: p.name, class: "grow" });
  const saveName = async () => { if (rename.value.trim() && rename.value.trim() !== p.name) { await api(`projects/${pid}/update`, { name: rename.value.trim() }); refreshProjects(); toast("Renamed."); } };
  rename.addEventListener("keydown", (e) => { if (e.key === "Enter") saveName(); });
  rename.addEventListener("change", saveName);
  const priv = h("input", { type: "checkbox", checked: p.private || null, "aria-label": "Private" });
  priv.addEventListener("change", async () => { await api(`projects/${pid}/update`, { private: priv.checked }); refreshProjects(); toast(priv.checked ? "Private: it stays out of Home, search, covers and typing history." : "Not private any more."); });
  const del = async () => {
    const typed = h("input", { "aria-label": "Type the project's name", placeholder: p.name });
    let close;
    const box = h("div", { class: "card dangerbox" }, h("h3", {}, `Delete ${p.name}?`),
      h("p", {}, `It and the ${plural(p.items, "thing", "things")} in it go to Recently deleted for 3 days, then they're gone. Shared characters, styles and voices it used stay.`),
      h("label", { class: "field" }, h("strong", {}, "Type the project's name to delete it"), typed),
      h("div", { class: "row" }, h("button", { class: "btn danger", onclick: async () => {
        try { await api(`projects/${pid}/delete`, { name: typed.value }); } catch (e) { return typed.focus(); }
        close(); setProject(null); await refreshProjects();
        toast(`${p.name} is in Recently deleted for 3 days.`, { undo: true, action: { label: "Undo", run: async () => { await api(`projects/${pid}/restore`, {}); await refreshProjects(); show("project", pid); } } });
        show("projects"); } }, "Delete it"), h("button", { class: "btn ghost", onclick: () => close() }, "Cancel")));
    close = dialog(box, typed);
  };
  const pack = async () => {
    if (!(await ask(`Pack ${p.name} away?`, `Everything in it is packed into one file on this PC and the ${gb(p.bytes)} it uses now is freed. Unpack it any time from Projects.`, "Pack it away"))) return;
    const r = await api(`projects/${pid}/pack`, {}); setProject(null); await refreshProjects();
    toast(`Packed away; ${gb(r.freed)} freed.`, { action: { label: "Show the file", run: () => openFolder(r.file) } }); show("projects");
  };
  head.append(h("div", { class: "row between" }, h("button", { class: "btn ghost", onclick: () => show("projects") }, "← All projects"),
      h("div", { class: "row" }, filePicker("Add files", "image/*,video/*,audio/*,.pdf,.docx,.txt,.md", async (files) => { const got = await uploadFiles(files, { project: pid });
        if (got.length) { toast(`Added ${plural(got.length, "file", "files")}.`); reload(); } }, true),
        h("button", { class: "btn", onclick: () => { state.select = selection(items, drawGrid, { after: reload }); drawGrid(); } }, "Choose…"),
        h("details", { class: "menu" }, h("summary", { class: "btn ghost" }, "More ▾"), h("div", { class: "menubody card" },
          p.kind !== "book" && !p.my_stuff ? h("button", { class: "btn ghost", onclick: async () => { await api(`projects/${pid}/update`, { kind: "book" }); await refreshProjects(); show("book", pid); } }, "Open as a book") : null,
          h("button", { class: "btn ghost", onclick: () => useFromOther(pid, reload) }, "Use from another project…"),
          !p.my_stuff ? h("button", { class: "btn ghost", onclick: pack }, "Pack away (free its space)") : null,
          !p.my_stuff ? h("button", { class: "btn danger-ghost", onclick: del }, "Delete the project…") : null)))),
    p.my_stuff ? h("div", { class: "row" }, h("h3", { class: "grow" }, "My stuff"), h("label", { class: "row small", title: "Keeps what's in My stuff out of Home, search, covers and typing history" }, priv, "Private"))
      : h("div", { class: "row" }, rename, h("label", { class: "row small" }, priv, "Private")),
    h("p", { class: "muted small" }, [plural(p.items, "thing", "things"), gb(p.bytes), p.my_stuff ? "what you make with no project open lands here" : ""].filter(Boolean).join(" · ")),
    p.to_look_at ? h("button", { class: "lookat", onclick: () => show("review") }, h("strong", {}, lookWords(p.look_kinds, p.to_look_at)),
      h("span", { class: "muted small" }, " — Vyru wasn't sure about them. Open them to keep them or make them again.")) : null);
  // this project's videos first: open one to keep working on it, or start a new one here
  head.after(h("section", { class: "card" }, h("div", { class: "row between" }, h("h4", {}, "Videos"),
      h("button", { class: "btn", onclick: () => newVideoDialog({ project: pid }) }, "New video")),
    (p.videos || []).length ? h("div", { class: "pgrid" }, p.videos.map((v) => videoCard({ ...v, project_name: p.name, cover: v.has_cover ? `/api/videos/${v.id}/cover?v=${Math.round(v.updated)}` : null }, reload)))
      : h("p", { class: "muted small" }, "No videos in this project yet.")));

  const items = await api(`projects/${pid}/items?limit=2000`);
  const q = h("input", { "aria-label": "Find in this project", placeholder: "Find in this project (words, who's in it)" });
  const types = [...new Set(items.map((i) => i.type))];
  let type = "";
  const drawGrid = () => {
    const words = q.value.trim().toLowerCase();
    const shown = items.filter((i) => (!type || i.type === type) && (!words || `${i.name} ${i.tags.join(" ")}`.toLowerCase().includes(words)));
    if (state.select) state.select.items = shown;
    const groups = groupWork(shown);
    body.replaceChildren(
      h("div", { class: "row between" }, h("div", { class: "row" }, types.length > 1 ? [h("button", { class: "chip" + (!type ? " on" : ""), onclick: () => { type = ""; drawGrid(); } }, "Everything"),
        ...types.map((t) => h("button", { class: "chip" + (type === t ? " on" : ""), onclick: () => { type = t; drawGrid(); } }, t + "s"))] : null),
        h("label", { class: "cmdbox" }, q)),
      state.select ? state.select.bar() : null,
      p.shared_used.length ? h("section", { class: "shelfrow" }, h("h4", {}, "Shared things used here"), h("div", { class: "onerow" }, p.shared_used.map((i) => tile(i, { compact: true, drag: false })))) : null,
      shown.length ? groups.map(([title, list]) => h("section", { class: "group" }, title ? h("h4", {}, title) : null, h("div", { class: "lgrid" }, list.map((i) => tile(i, { after: reload })))))
        : h("section", { class: "card" }, h("p", { class: "muted" }, items.length ? "Nothing matches." : p.my_stuff ? "Nothing here yet." : "Nothing in this project yet. Make something on Home while it's open, or add files.")));
    if (state.select) body.querySelector(".selbar button")?.focus();
  };
  q.addEventListener("input", drawGrid);
  drawGrid();
  // dragging a tile shows the other projects to drop it on
  body.addEventListener("dragstart", async () => {
    if ($("dropstrip")) return;
    const strip = h("div", { class: "dropstrip", id: "dropstrip" }, h("span", { class: "muted small" }, "Drop on a project to move it there:"),
      state.projects.filter((x) => x.id !== pid).map((x) => { const b = h("span", { class: "chip" }, x.name); dropTarget(b, x.id, reload); return b; }));
    document.body.append(strip);
  });
  body.addEventListener("dragend", () => setTimeout(() => $("dropstrip")?.remove(), 200));
};

// the work grouped the way it was made: uploads sent together, a chapter's panels, the rest by day
function groupWork(items) {
  const groups = new Map();
  for (const i of items) {
    const ch = (i.tags.find((t) => /^chapter-\d+$/.test(t)) || "").replace("chapter-", "");
    const key = ch ? `Chapter ${ch} panels` : i.batch ? `Added together · ${dateText(i.created)}` : i.tags.includes("uploaded") ? "Added from your PC" : "";
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(i);
  }
  const named = [...groups.entries()].filter(([k]) => k);
  if (!named.length) return [["", items]];
  return [...named, ...(groups.has("") ? [["Everything else", groups.get("")]] : [])];
}

async function useFromOther(pid, after) {
  let close;
  const q = h("input", { "aria-label": "Find something in your other projects", placeholder: "Find something in your other projects" });
  const grid = h("div", { class: "lgrid small" });
  const run = async () => { const all = await api(`search?q=${encodeURIComponent(q.value)}&private=1`);
    grid.replaceChildren(...all.filter((i) => i.project_id && i.project_id !== pid).slice(0, 40).map((i) => tile(i, { compact: true, drag: false,
      onPick: async () => { await api("library/use", { ids: [i.id], project: pid }); close(); toast(`${i.name} can be used here now (it stays in its own project).`); after(); } }))); };
  q.addEventListener("input", run);
  close = dialog(h("div", { class: "card wide" }, h("h3", {}, "Use from another project"), h("p", { class: "muted small" }, "It stays where it is; this project can use it."), q, grid,
    h("div", { class: "row" }, h("button", { class: "btn ghost", onclick: () => close() }, "Close"))), q);
  run();
}
