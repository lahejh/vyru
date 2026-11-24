// Checks of web/js/core.js in Node, with a made-up page around it (no browser needed). Run by
// tests/test_review_fixes.py: prints "ok <name>" per check, or throws.
"use strict";
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const stub = () => new Proxy(function () {}, { get: (t, k) => (k === Symbol.toPrimitive ? () => "" : k === "then" ? undefined : stub()), apply: () => stub() });
const listeners = {};
const fetched = [];
const ctx = {
  console, setTimeout, clearTimeout, setInterval: () => 0, JSON, Promise, URLSearchParams, Map, Set,
  Element: function () {}, HTMLElement: function () {}, Node: function () {}, Event: function () {},
  document: new Proxy({}, { get: (t, k) => (k === "addEventListener" ? (n, f) => { (listeners["doc:" + n] = listeners["doc:" + n] || []).push(f); } : stub()) }),
  localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  location: { hash: "" }, navigator: {}, matchMedia: () => ({ matches: false, addEventListener() {} }),
  fetch: (url, opts) => { fetched.push({ url, opts }); return Promise.resolve({ ok: true, json: async () => ({}) }); },
};
ctx.window = new Proxy(ctx, { get: (t, k) => (k === "addEventListener" ? (n, f) => { (listeners[n] = listeners[n] || []).push(f); } : k in t ? t[k] : stub()) });
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(__dirname, "..", "..", "web", "js", "core.js"), "utf8"), ctx, { filename: "core.js" });
const run = (code) => vm.runInContext(code, ctx);
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

(async () => {
  // a finished job doesn't pull you away once you've moved on: a note to open it instead
  run(`var toasts = []; toast = (t, o) => toasts.push({ t, o }); var opened = 0;
       api = async () => ({ state: "done", title: "Made-up chapter" });
       state.screen = "book"; state.arg = { id: "b1" };
       watchJob("j1", () => { opened++; }, { here: true });
       state.screen = "videos"; state.arg = null;`);
  await wait(1500);
  if (run("opened") !== 0) throw new Error("the finished job pulled the page away");
  if (!run("toasts.some((x) => x.o && x.o.action && x.o.action.label === 'Open')")) throw new Error("no note to open it");
  console.log("ok watchJob stays where you are");

  run(`opened = 0; state.screen = "book"; state.arg = { id: "b1" }; watchJob("j2", () => { opened++; }, { here: true });`);
  await wait(1500);
  if (run("opened") !== 1) throw new Error("still on the page: it should open");
  run(`opened = 0; watchJob("j3", () => { opened++; }); state.screen = "home";`);
  await wait(1500);
  if (run("opened") !== 1) throw new Error("without here, done always runs");
  console.log("ok watchJob opens when you're still there");

  // Back remembers where you came from; arrowing between items keeps it
  run(`for (const k of ["item", "search", "projects", "home"]) SCREENS[k] = async () => {};`);
  run(`state.screen = "search"; state.arg = { q: "made-up" }; show("item", "i1"); show("item", "i2");`);
  const from = run("state.cameFrom");
  if (!from || from.screen !== "search" || from.arg.q !== "made-up") throw new Error("cameFrom: " + JSON.stringify(from));
  console.log("ok item Back remembers search");

  // closing the page with an unused attached picture: it goes to Recently deleted; leaving Home keeps it
  run(`state.home = { starting: { id: "made-up-pic", name: "pier", fresh: true } }; show("projects");`);
  if (!run("state.home.starting")) throw new Error("leaving Home dropped the attachment");
  (listeners.pagehide || []).forEach((f) => f());
  const del = fetched.find((x) => x.url === "/api/library/delete");
  if (!del || !del.opts.keepalive || JSON.parse(del.opts.body).ids[0] !== "made-up-pic" || del.opts.headers["X-Vyru"] !== "1")
    throw new Error("pagehide didn't drop the unused picture");
  fetched.length = 0;
  run(`state.home.starting.fresh = false;`);
  (listeners.pagehide || []).forEach((f) => f());
  if (fetched.length) throw new Error("a used picture was dropped");
  console.log("ok attachment kept while away, dropped on close");
})().catch((e) => { console.error("FAIL " + e.message); process.exit(1); });
