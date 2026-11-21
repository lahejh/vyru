"""The job queue and the pipeline: guide -> characters -> write chapters -> memory -> panel scripts -> drawing.

Only one job runs at a time, and only one of Gemma or ComfyUI holds the GPU at any moment:
  before ComfyUI draws, every Ollama model is unloaded (and checked);
  before Gemma runs, ComfyUI is told to free its models;
  when the queue is empty, both are released so the PC is free again.
"""
import base64
import json
import math
import os
import re
import secrets
import threading
import time

import prompts as P
import store
from clients import Comfy, Ollama, ServiceError, analyze_workflow, build_workflow, new_seed


class Stopped(Exception):
    pass


LABELS = {
    "guide": "Drafting the story guide",
    "character": "Drafting character cards",
    "sheet": "Drawing model sheet options",
    "style_test": "Testing the art style",
    "test_image": "Drawing a test image",
    "write": "Writing chapters",
    "manhwa": "Making the manhwa",
    "redo": "Redrawing a panel",
}


class Job:
    def __init__(self, kind, pid, params):
        self.id = secrets.token_hex(4)
        self.kind, self.pid, self.params = kind, pid, params or {}
        self.status = "queued"
        self.stage, self.detail, self.done, self.total = "", "", 0, 0
        self.error = ""
        self.created, self.started, self.finished = time.time(), None, None

    def view(self):
        return {"id": self.id, "kind": self.kind, "label": LABELS.get(self.kind, self.kind), "project": self.pid,
                "status": self.status, "stage": self.stage, "detail": self.detail, "done": self.done,
                "total": self.total, "error": self.error, "started": self.started, "finished": self.finished,
                "elapsed": round((self.finished or time.time()) - self.started) if self.started else 0}


def words(text):
    return len((text or "").split())


def clean_prose(text):
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    lines = []
    for line in text.strip().splitlines():
        s = line.strip()
        if re.match(r"^(#+\s|\*\*\s*(scene|chapter)\b|(scene|chapter)\s+\d+\s*[:.\-]?\s*$)", s, re.I):
            continue
        if re.match(r"^\(?(word count|note|end of scene)\b", s, re.I):
            continue
        lines.append(line.rstrip())
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


class Engine:
    def __init__(self):
        self.queue = []
        self.current = None
        self.history = []
        self.cv = threading.Condition()
        self.stop_flag = False
        self.gpu = None
        self.ollama = self.comfy = None
        threading.Thread(target=self._worker, daemon=True, name="jobs").start()

    # ------------------------------------------------------------ queue
    def submit(self, kind, pid, params=None):
        if kind not in LABELS:
            raise ValueError("unknown job")
        job = Job(kind, pid, params)
        with self.cv:
            self.queue.append(job)
            self.cv.notify()
        store.log("job_queued", kind=kind)
        return job.view()

    def stop(self):
        with self.cv:
            for j in self.queue:
                j.status = "stopped"
                self.history.append(j)
            self.queue.clear()
            if self.current:
                self.stop_flag = True
        if self.comfy and self.current:
            self.comfy.interrupt()

    def busy_with(self, pid):
        with self.cv:
            return any(j.pid == pid for j in self.queue) or bool(self.current and self.current.pid == pid)

    def status(self):
        with self.cv:
            return {"current": self.current.view() if self.current else None,
                    "queue": [j.view() for j in self.queue],
                    "recent": [j.view() for j in self.history[-6:]][::-1],
                    "gpu": self.gpu}

    def _worker(self):
        while True:
            with self.cv:
                while not self.queue:
                    self.cv.wait()
                job = self.queue.pop(0)
                self.current, self.stop_flag = job, False
            job.status, job.started = "running", time.time()
            s = store.get_settings()
            self.ollama = Ollama(s["ollama_url"], s["model"], s["num_ctx"])
            self.comfy = Comfy(s["comfy_url"], s.get("comfy_base_dir", ""))
            try:
                getattr(self, "job_" + job.kind)(job)
                job.status = "done"
            except Stopped:
                job.status = "stopped"
            except ServiceError as e:
                job.status, job.error = ("stopped", "") if e.code == "stopped" else ("error", str(e))
                store.log("job_error", kind=job.kind, code=e.code)
            except PermissionError as e:
                job.status, job.error = "error", str(e)
            except Exception as e:  # never log the message: it could contain story text
                job.status, job.error = "error", f"{type(e).__name__}: {e}"
                store.log("job_error", kind=job.kind, code=type(e).__name__)
            job.finished = time.time()
            store.log("job_end", kind=job.kind, status=job.status, secs=round(job.finished - job.started))
            with self.cv:
                self.history = (self.history + [job])[-30:]
                self.current = None
                idle = not self.queue
            if idle:
                self.release()

    def check(self):
        if self.stop_flag:
            raise Stopped()

    # ------------------------------------------------------------ GPU hand-over
    def use_gemma(self):
        if self.gpu != "gemma":
            self.comfy.free()
            self.gpu = "gemma"
            store.log("gpu", owner="gemma")

    def use_comfy(self):
        # checked every time: something else (Open WebUI) may have loaded a model meanwhile
        try:
            loaded = self.ollama.loaded()
        except ServiceError:
            loaded = []
        if loaded or self.gpu != "comfy":
            if not self.ollama.unload_all():
                raise ServiceError("Gemma would not leave the GPU, so drawing was not started.", "unload_failed")
            if self.gpu != "comfy":
                store.log("gpu", owner="comfy")
            self.gpu = "comfy"

    def release(self):
        try:
            if self.ollama:
                self.ollama.unload_all(wait=30)
            if self.comfy:
                self.comfy.free()
        except Exception:
            pass
        self.gpu = None

    # ------------------------------------------------------------ helpers
    def gemma_json(self, msgs, schema, temperature=0.4, num_predict=4096, images=None):
        self.check()
        self.use_gemma()
        t = time.time()
        try:
            out = self.ollama.chat_json(msgs, schema, temperature, num_predict, images)
        except ServiceError:
            store.log("gemma_json_failed", **self.ollama.last)
            raise
        store.log("gemma_call", kind="json", secs=round(time.time() - t, 1), **self.ollama.last)
        return out

    def gemma_text(self, msgs, temperature=0.85, num_predict=2048):
        self.check()
        self.use_gemma()
        t = time.time()
        out = self.ollama.chat(msgs, None, temperature, num_predict)
        store.log("gemma_call", kind="text", secs=round(time.time() - t, 1), words=words(out), **self.ollama.last)
        return out

    def workflow(self, p):
        name = p.get("workflow") or store.get_settings().get("workflow")
        wf = store.load_workflow(name) if name else None
        if not wf:
            raise ServiceError("No ComfyUI workflow chosen. Export one from ComfyUI (Workflow > Export (API)), "
                               "put it in the Manhwa\\workflows folder and pick it in Settings.", "no_workflow")
        info = analyze_workflow(wf)
        if not info["ok"]:
            raise ServiceError("The workflow can't be used: " + " ".join(info["problems"]), "bad_workflow")
        return wf, info

    def draw(self, p, prompt, shape, negative=None):
        self.check()
        self.use_comfy()
        wf, info = self.workflow(p)
        sizes = store.get_settings()["sizes"]
        w, h = sizes.get(shape) or sizes["square"]
        seed = new_seed()
        t = time.time()
        neg = negative if negative is not None else p.get("negative", "")
        neg = ", ".join(x for x in (neg.strip().rstrip(","), P.EXTRA_NEGATIVE) if x)
        graph = build_workflow(wf, info, prompt, neg, seed, w, h)
        png = self.comfy.run(graph, should_stop=lambda: self.stop_flag)[0]
        store.log("comfy_image", shape=shape, secs=round(time.time() - t, 1))
        return png, seed

    # ------------------------------------------------------------ setup jobs
    def job_guide(self, job):
        pid = job.pid
        job.stage = "Story guide"
        p, chars = store.get_project(pid), store.get_characters(pid)
        data = self.gemma_json(P.guide_messages(p, chars), P.GUIDE_SCHEMA, 0.7, 3000)
        guide = {k: (data.get(k) or "").strip() for k in ("world", "power_system", "tone", "rules")}
        store.update_project(pid, {"guide": guide})

    def job_character(self, job):
        pid = job.pid
        ids = job.params.get("ids")
        look_only = bool(job.params.get("look_only"))
        chars = store.get_characters(pid)
        if job.params.get("all"):
            todo = [c for c in chars if not c.get("locked")]
        else:
            todo = [c for c in chars if (c["id"] in ids if ids else not (c.get("personality") and c.get("appearance")))]
        job.total = len(todo)
        for i, c in enumerate(todo):
            job.stage, job.done = "Character looks" if look_only else "Character cards", i
            self.draft_character(pid, c, overwrite=bool(ids) and not look_only, look_only=look_only)
        job.done = len(todo)

    def draft_character(self, pid, c, overwrite=False, look_only=False):
        p = store.get_project(pid)
        data = self.gemma_json(P.character_messages(p, c), P.CHARACTER_SCHEMA, 0.7, 1500)
        upd = {"id": c["id"]}
        if not look_only:
            if overwrite or not c.get("role"):
                upd["role"] = data.get("role", "").strip()
            if overwrite or not c.get("personality"):
                upd["personality"] = data.get("personality", "").strip()
        if not c.get("locked"):
            if overwrite or look_only or not c.get("appearance"):
                upd["appearance"] = data.get("appearance", "").strip()
            if overwrite or look_only or not c.get("face"):
                upd["face"] = data.get("face", "").strip()
        store.upsert_character(pid, upd)

    def job_sheet(self, job):
        pid, cid = job.pid, job.params["cid"]
        count = int(job.params.get("count", 4))
        c = next((x for x in store.get_characters(pid) if x["id"] == cid), None)
        if not c:
            raise ServiceError("Character not found.", "not_found")
        if not c.get("appearance"):
            job.stage = "Appearance card"
            self.draft_character(pid, c)
            c = next(x for x in store.get_characters(pid) if x["id"] == cid)
        p = store.get_project(pid)
        # drop old options that weren't picked
        for f in c.get("candidates", []):
            if f != c.get("ref"):
                try:
                    os.remove(store.safe_project_file(pid, f))
                except OSError:
                    pass
        cands = [c["ref"]] if c.get("ref") else []
        job.total = count
        for i in range(count):
            job.stage, job.done = "Model sheet options", i
            png, seed = self.draw(p, P.sheet_prompt(p["art_style"], c["appearance"]), "wide")
            rel = f"characters/{cid}/sheet_{seed}.png"
            store.write_bytes(store.safe_project_file(pid, rel), png)
            cands.append(rel)
            def fn(chars):
                for x in chars:
                    if x["id"] == cid:
                        x["candidates"] = cands
                return chars
            store.update_json(store.pdir(pid, "characters.json"), fn, [])
        job.done = count

    def job_style_test(self, job):
        pid = job.pid
        p = store.get_project(pid)
        old = p.get("style_tests", [])
        for f in old:
            try:
                os.remove(store.safe_project_file(pid, f))
            except OSError:
                pass
        files = []
        job.total = 2
        for i in range(2):
            job.stage, job.done = "Style test", i
            png, seed = self.draw(p, P.style_test_prompt(p["art_style"]), "tall")
            rel = f"style_test/test_{seed}.png"
            store.write_bytes(store.safe_project_file(pid, rel), png)
            files.append(rel)
            store.update_json(store.pdir(pid, "project.json"), lambda d: d.update({"style_tests": files}) or d)
        job.done = 2

    def job_test_image(self, job):
        p = {"art_style": "Korean webtoon style, clean line art, cel shading", "negative": "text, watermark",
             "workflow": job.params.get("workflow") or store.get_settings().get("workflow")}
        job.stage, job.total = "Test image", 1
        png, _ = self.draw(p, P.style_test_prompt(p["art_style"]), "square")
        store.write_bytes(os.path.join(store.ROOT, "cache", "test_image.png"), png)
        job.done = 1

    # ------------------------------------------------------------ writing
    def job_write(self, job):
        pid = job.pid
        p = store.get_project(pid)
        count = max(1, min(int(job.params.get("count") or p.get("batch_size") or 10), 100))
        note = (job.params.get("note") or "").strip()
        if not p.get("premise", "").strip():
            raise ServiceError("Write a premise in Setup first.", "no_premise")

        g = p.get("guide") or {}
        if not any((g.get(k) or "").strip() for k in ("world", "power_system", "tone", "rules")):
            job.stage = "Story guide"
            self.job_guide(job)
        missing = [c for c in store.get_characters(pid) if not c.get("personality") or not c.get("appearance")]
        for i, c in enumerate(missing):
            job.stage, job.detail = "Character cards", f"{i + 1}/{len(missing)}"
            self.draft_character(pid, c)
        job.detail = ""
        if not os.path.exists(store.pdir(pid, "snapshots", "after_0000.json")):
            store.snapshot(pid, 0)

        nums = store.chapter_numbers(pid)
        start = next((n for n in nums if not (store.get_chapter(pid, n) or {}).get("memory_done")),
                     (max(nums) + 1) if nums else 1)
        job.total = count
        for i, n in enumerate(range(start, start + count)):
            job.done = i
            t = time.time()
            self.write_chapter(job, pid, n, start + count - 1, note)
            self.update_memory(job, pid, n)
            store.snapshot(pid, n)
            store.log("chapter_done", n=n, secs=round(time.time() - t))
        job.done = count
        job.stage, job.detail = "Finished", ""

    def ensure_outline(self, job, pid, n, batch_end, note):
        mem = store.get_memory(pid)
        if str(n) in mem["outline"].get("beats", {}):
            return
        job.stage, job.detail = f"Chapter {n}", "planning the arc"
        p, chars = store.get_project(pid), store.get_characters(pid)
        count = max(5, min(20, batch_end - n + 1))
        pack = P.memory_pack(p, chars, mem, upto=n)
        data = self.gemma_json(P.outline_messages(p, pack, n, count, note), P.OUTLINE_SCHEMA, 0.8, 4000)
        beats = [c for c in data.get("chapters", []) if (c.get("beat") or "").strip()]
        def fn(m):
            m.setdefault("outline", {"beats": {}})
            m["outline"]["arc_title"] = data.get("arc_title", "")
            m["outline"]["arc_goal"] = data.get("arc_goal", "")
            for i, c in enumerate(beats[:count]):
                m["outline"]["beats"][str(n + i)] = c["beat"].strip()  # trust the order, not Gemma's numbering
            return m
        store.update_json(store.pdir(pid, "memory.json"), fn, store.empty_memory())
        if str(n) not in store.get_memory(pid)["outline"]["beats"]:
            raise ServiceError("Gemma returned an empty arc plan.", "empty_outline")

    def write_chapter(self, job, pid, n, batch_end, note):
        ch = store.get_chapter(pid, n) or {"number": n}
        if ch.get("written"):
            return
        self.ensure_outline(job, pid, n, batch_end, note)
        p, chars, mem = store.get_project(pid), store.get_characters(pid), store.get_memory(pid)
        beat = mem["outline"]["beats"][str(n)]
        next_beat = mem["outline"]["beats"].get(str(n + 1), "")
        prev_text = store.read_text(store.chdir_(pid, n - 1, "text.md")) if n > 1 else ""
        pack = P.memory_pack(p, chars, mem, upto=n)
        target = int(p.get("chapter_words") or 2500)
        k = max(2, min(6, round(target / 800)))
        per_scene = round(target / k)

        if not ch.get("plan"):
            job.stage, job.detail = f"Chapter {n}", "planning scenes"
            plan = self.gemma_json(P.scene_plan_messages(p, pack, n, beat, next_beat, P.tail_words(prev_text, 300), k),
                                   P.SCENE_PLAN_SCHEMA, 0.7, 2500)
            scenes = [s for s in plan.get("scenes", []) if (s.get("beat") or "").strip()][:6]
            if not scenes:
                raise ServiceError("Gemma returned an empty scene plan.", "empty_plan")
            ch.update({"plan": {"title": (plan.get("title") or f"Chapter {n}").strip(), "scenes": scenes},
                       "title": (plan.get("title") or f"Chapter {n}").strip(), "scenes_text": [""] * len(scenes),
                       "written": False, "memory_done": False})
            store.save_chapter(pid, n, ch)
            self._mark_seen(pid, n, [c for s in scenes for c in s.get("characters", [])])

        scenes = ch["plan"]["scenes"]
        for i, scene in enumerate(scenes):
            if ch["scenes_text"][i]:
                continue
            job.stage, job.detail = f"Chapter {n}", f"scene {i + 1} of {len(scenes)}"
            before = P.tail_words(prev_text + "\n\n" + "\n\n".join(t for t in ch["scenes_text"][:i] if t), 350)
            want = round(per_scene * (1.4 if scene.get("is_fight") else 1))
            msgs = P.scene_messages(p, pack, n, ch["title"], scenes, i, before.strip(), want)
            text = clean_prose(self.gemma_text(msgs, 0.85, int(want * 2.2) + 300))
            if words(text) < 0.6 * want:  # too short: ask it to keep going once
                more = want - words(text)
                extra = clean_prose(self.gemma_text(msgs + [{"role": "assistant", "content": text},
                                                            P.continue_message(more)], 0.85, int(more * 2.2) + 300))
                text = (text + "\n\n" + extra).strip()
            ch["scenes_text"][i] = text
            store.save_chapter(pid, n, ch)  # saved after every scene, so a stop or crash loses little

        body = "\n\n* * *\n\n".join(ch["scenes_text"])
        store.write_text(store.chdir_(pid, n, "text.md"), f"# Chapter {n}: {ch['title']}\n\n{body}\n")
        ch["written"], ch["words"] = True, words(body)
        store.save_chapter(pid, n, ch)
        store.log("chapter_written", n=n, words=ch["words"], scenes=len(scenes))

    def _mark_seen(self, pid, n, names):
        def fn(chars):
            for name in names:
                c = store.find_character(chars, name)
                if c:
                    c["last_seen"] = max(c.get("last_seen") or 0, n)
            return chars
        store.update_json(store.pdir(pid, "characters.json"), fn, [])

    # ------------------------------------------------------------ story memory
    def update_memory(self, job, pid, n):
        ch = store.get_chapter(pid, n) or {}
        if ch.get("memory_done"):
            return
        job.stage, job.detail = f"Chapter {n}", "updating story memory"
        p, chars, mem = store.get_project(pid), store.get_characters(pid), store.get_memory(pid)
        text = store.read_text(store.chdir_(pid, n, "text.md"))
        pack = P.memory_pack(p, chars, mem, upto=n)
        open_threads = [t for t in mem["threads"] if not t.get("resolved")]
        draft = self.gemma_json(P.memory_messages(pack, n, text, open_threads), P.MEMORY_SCHEMA, 0.3, 3000)
        job.detail = "checking story memory"
        try:
            checked = self.gemma_json(P.memory_check_messages(n, text, json.dumps(draft, ensure_ascii=False, indent=1),
                                                              [c["name"] for c in chars], open_threads),
                                      P.MEMORY_SCHEMA, 0.2, 3000)
        except ServiceError as e:  # the double-check is a bonus: keep the first draft rather than stop the batch
            if e.code != "bad_json":
                raise
            store.log("memory_check_skipped", n=n)
            checked = draft
        if not (checked.get("summary") or "").strip():
            checked = draft
        self.apply_memory(pid, n, checked)
        self.compress(job, pid, n)
        ch = store.get_chapter(pid, n)
        ch["memory_done"] = True
        store.save_chapter(pid, n, ch)

    def apply_memory(self, pid, n, upd):
        mem, chars = store.get_memory(pid), store.get_characters(pid)
        mem["summaries"][str(n)] = (upd.get("summary") or "").strip()
        for cu in upd.get("character_updates", []):
            name = (cu.get("name") or "").strip()
            c = store.find_character(chars, name)
            if c:
                c["state"] = (cu.get("state") or c.get("state", "")).strip()
                c["last_seen"] = n
        for nc in upd.get("new_characters", []):
            name = (nc.get("name") or "").strip()
            if not name or name.lower() in ("unnamed", "unknown") or store.find_character(chars, name):
                continue
            chars.append({"id": "c" + secrets.token_hex(4), "name": name, "aliases": "", "role": nc.get("role", ""),
                          "description": "", "personality": nc.get("personality", ""),
                          "appearance": nc.get("appearance", ""), "state": "", "ref": "", "candidates": [],
                          "locked": False, "origin": "story", "first_chapter": n, "last_seen": n})
        for t in upd.get("threads_opened", []):
            if (t or "").strip():
                mem["threads"].append({"id": f"T{mem['next_thread']}", "text": t.strip(), "opened": n, "resolved": None})
                mem["next_thread"] += 1
        for r in upd.get("threads_resolved", []):
            for tid in re.findall(r"T\d+", r or ""):
                for t in mem["threads"]:
                    if t["id"] == tid and not t.get("resolved"):
                        t["resolved"] = n
        store.save_characters(pid, chars)
        store.save_memory(pid, mem)

    def compress(self, job, pid, n, recent=5, size=10):
        mem = store.get_memory(pid)
        covered = {k for a in mem["arcs"] for k in range(a["from"], a["to"] + 1)}
        old = sorted(int(k) for k in mem["summaries"] if int(k) not in covered and int(k) <= n - recent)
        if len(old) < size:
            return
        chunk = old[:size]
        job.detail = "condensing older chapters"
        data = self.gemma_json(P.arc_messages(chunk[0], chunk[-1], [(k, mem["summaries"][str(k)]) for k in chunk]),
                               P.ARC_SCHEMA, 0.3, 1200)
        def fn(m):
            m["arcs"].append({"from": chunk[0], "to": chunk[-1], "summary": (data.get("summary") or "").strip()})
            return m
        store.update_json(store.pdir(pid, "memory.json"), fn, store.empty_memory())

    # ------------------------------------------------------------ manhwa
    def job_manhwa(self, job):
        pid = job.pid
        store.update_project(pid, {"style_locked": True})
        wanted = job.params.get("chapters")
        nums = []
        for n in store.chapter_numbers(pid):
            st = store.chapter_status(pid, n)
            if not (st["written"] and st["memory"]):
                continue
            if wanted and n not in wanted:
                continue
            unchecked = bool(store.get_settings().get("vision_check")) and st["drawn"] > st["checked"]
            if not st["scripted"] or st["drawn"] < st["panels"] or unchecked or (wanted and n in wanted):
                nums.append(n)
        if not nums:
            raise ServiceError("No written chapters are waiting to be drawn.", "nothing_to_do")
        p = store.get_project(pid)
        self.workflow(p)  # fail early if the workflow is missing
        vision = bool(store.get_settings().get("vision_check"))

        # 1. Gemma: panel scripts, then cards for anyone who will be drawn without one
        todo = [n for n in nums if store.get_script(pid, n) is None]
        job.total = len(todo)
        for i, n in enumerate(todo):
            job.stage, job.done, job.detail = "Panel scripts", i, f"chapter {n}"
            self.make_script(pid, n)
        job.done = len(todo)
        new_names = self.add_missing_characters(pid, [k for k in store.chapter_numbers(pid) if store.get_script(pid, k)])
        missing = [c for c in store.get_characters(pid) if not c.get("appearance") or not c.get("face") or (
            not c.get("locked") and c.get("origin") == "story" and len(c["appearance"].split()) < 35)]
        for i, c in enumerate(missing):
            job.stage, job.detail = "Character cards", f"{i + 1}/{len(missing)}"
            if c.get("appearance"):  # too thin to keep a face and outfit steady: draft a full one
                store.upsert_character(pid, {"id": c["id"], "appearance": ""})
                c = dict(c, appearance="")
            self.draft_character(pid, c)

        # 2. ComfyUI: draw every panel that has no picture yet, and redraw ones whose people only now got a card
        work = []
        for n in [k for k in store.chapter_numbers(pid) if store.get_script(pid, k)]:
            for i, pn in enumerate(store.get_script(pid, n)["panels"]):
                if (n in nums and not pn.get("versions")) or (pn.get("versions") and set(pn.get("characters", [])) & set(new_names)):
                    work.append((n, i))
                    if n not in nums:
                        nums.append(n)
        job.total = len(work)
        for k, (n, i) in enumerate(work):
            job.stage, job.done, job.detail = "Drawing panels", k, f"chapter {n}, panel {i + 1}"
            self.draw_panel(pid, n, i)
        job.done = len(work)

        if not vision:
            return
        # 3. Gemma looks at each new panel: any text in it? does it match the script?
        work = []
        for n in nums:
            for i, pn in enumerate(store.get_script(pid, n)["panels"]):
                v = pn["versions"][pn.get("chosen", 0)] if pn.get("versions") else None
                if v and v.get("check") is None:
                    work.append((n, i))
        job.total = len(work)
        for k, (n, i) in enumerate(work):
            job.stage, job.done, job.detail = "Checking panels", k, f"chapter {n}, panel {i + 1}"
            self.check_panel(pid, n, i)
        job.done = len(work)

        # 4. ComfyUI: one automatic redraw for panels that failed the check
        work = []
        for n in nums:
            for i, pn in enumerate(store.get_script(pid, n)["panels"]):
                v = pn["versions"][pn.get("chosen", 0)] if pn.get("versions") else None
                if v and (v.get("check") or {}).get("ok") is False and len(pn["versions"]) == 1:
                    work.append((n, i, v["check"]))
        job.total = len(work)
        for k, (n, i, chk) in enumerate(work):
            job.stage, job.done, job.detail = "Redrawing flagged panels", k, f"chapter {n}, panel {i + 1}"
            fix = (chk.get("problem") or "").strip()
            if chk.get("single_image") is False:
                fix = ("One single full-frame illustration: no comic page, no panels, no split screen. " + fix).strip()
            if chk.get("duplicate"):
                fix = ("Each character appears only once in the picture. " + fix).strip()
            if chk.get("facing_ok") is False:
                fix = ("Every character must face exactly the direction the action says. " + fix).strip()
            if chk.get("has_text"):
                fix = ("Absolutely no writing, letters or speech bubbles anywhere in the image. " + fix).strip()
            self.draw_panel(pid, n, i, fix, auto=True)
        job.done = len(work)

    def add_missing_characters(self, pid, nums):
        """Named people who appear in 2+ panels but have no card (e.g. "Captain Han") get one,
        so they look the same every time. Groups and extras ("Unnamed", "guards") are left alone."""
        chars = store.get_characters(pid)
        seen = {}
        for n in nums:
            for pn in (store.get_script(pid, n) or {}).get("panels", []):
                for name in pn.get("characters", []):
                    name = (name or "").strip()
                    if not name or store.find_character(chars, name):
                        continue
                    if "(" in name or not name[0].isupper() or any(g in name.lower() for g in P.GENERIC):
                        continue
                    seen[name] = seen.get(name, 0) + 1
        added = []
        for name, count in seen.items():
            if count >= 2:
                added.append(name)
                store.upsert_character(pid, {"name": name, "description": "Appears in the story; give them a distinct look."})
                def fn(cs):
                    for c in cs:
                        if c["name"] == name and not c.get("first_chapter"):
                            c["origin"], c["first_chapter"], c["last_seen"] = "story", min(nums), max(nums)
                    return cs
                store.update_json(store.pdir(pid, "characters.json"), fn, [])
                store.log("character_added_from_panels", panels=count)
        return added

    def make_script(self, pid, n):
        p, chars = store.get_project(pid), store.get_characters(pid)
        ch = store.get_chapter(pid, n)
        text = store.read_text(store.chdir_(pid, n, "text.md"))
        cast = sorted(chars, key=lambda c: (c.get("origin") != "user", -(c.get("last_seen") or 0)))[:30]
        data = self.gemma_json(P.script_messages(p, cast, n, ch.get("title", ""), text, int(p.get("panels_per_chapter") or 12)),
                               P.SCRIPT_SCHEMA, 0.5, 7000)
        panels = normalise_panels(data.get("panels", []), chars)
        if not panels:
            raise ServiceError(f"Gemma returned an empty panel script for chapter {n}.", "empty_script")
        store.save_script(pid, n, {"chapter": n, "title": ch.get("title", ""), "panels": panels, "made": time.time()})
        store.log("script_made", n=n, panels=len(panels))

    def cast_for(self, chars, panel):
        cast = []
        placement = panel.get("placement") or {}
        for name in panel.get("characters", []):
            c = store.find_character(chars, name)
            pl = placement.get(name) or {}
            place = P.place_words(pl.get("position"), pl.get("facing"))
            if c and c.get("appearance"):
                look = re.sub(r"^\s*" + re.escape(c["name"]) + r"\s*[:\-–]\s*", "", c["appearance"])
                age = P.age_of(c["appearance"]) or P.age_of(c.get("face")) or P.age_of(c.get("description"))
                cast.append((c["name"], look, place, age, (c.get("face") or "").strip()))
            elif name:
                cast.append(("Unnamed person" if store._norm(name) in ("unnamed", "unknown", "extra") else name,
                             "a background character in plain clothes drawn as simple flat shapes", place, None, ""))
        return cast

    def draw_panel(self, pid, n, i, change="", auto=False):
        p, chars = store.get_project(pid), store.get_characters(pid)
        panel = store.get_script(pid, n)["panels"][i]
        cast = self.cast_for(chars, panel)
        prompt = P.panel_prompt(p["art_style"], panel, cast, change)
        png, seed = self.draw(p, prompt, panel.get("shape", "square"), negative=P.panel_negative(p.get("negative", ""), cast))
        def fn(sc):
            pn = sc["panels"][i]
            pn.setdefault("versions", [])
            rel = f"panels/p{i + 1:02d}_v{len(pn['versions']) + 1}_{seed % 100000}.png"
            store.write_bytes(store.chdir_(pid, n, rel), png)
            pn["versions"].append({"file": rel, "seed": seed, "note": change, "auto": auto, "check": None,
                                   "made": time.time(), "prompt": prompt})
            pn["chosen"] = len(pn["versions"]) - 1
            return sc
        store.update_script(pid, n, fn)

    def check_panel(self, pid, n, i):
        chars = store.get_characters(pid)
        panel = store.get_script(pid, n)["panels"][i]
        v = panel["versions"][panel.get("chosen", 0)]
        with open(store.chdir_(pid, n, v["file"]), "rb") as f:
            b64 = base64.b64encode(f.read()).decode()
        try:
            res = self.gemma_json(P.check_messages(panel, self.cast_for(chars, panel)), P.CHECK_SCHEMA, 0.1, 400, [b64])
        except ServiceError as e:  # an unreadable answer leaves the panel as it is
            if e.code != "bad_json":
                raise
            res = {"has_text": False, "matches": True, "problem": ""}
            store.log("panel_check_skipped", n=n)
        facing = bool(res.get("facing_ok", True))
        single = bool(res.get("single_image", True))
        dup = bool(res.get("duplicate", False))
        chk = {"ok": (not res.get("has_text")) and bool(res.get("matches", True)) and facing and single and not dup,
               "has_text": bool(res.get("has_text")), "matches": bool(res.get("matches", True)), "facing_ok": facing,
               "single_image": single, "duplicate": dup,
               "problem": (res.get("problem") or "").strip()[:300],
               "speaker_side": res.get("speaker_side") if res.get("speaker_side") in ("left", "center", "right") else "",
               "free_corner": res.get("free_corner") if res.get("free_corner") in ("top-left", "top-right") else ""}
        def fn(sc):
            sc["panels"][i]["versions"][sc["panels"][i].get("chosen", 0)]["check"] = chk
            return sc
        store.update_script(pid, n, fn)
        store.log("panel_checked", ok=chk["ok"], has_text=chk["has_text"])

    def job_redo(self, job):
        pid, n, i = job.pid, int(job.params["chapter"]), int(job.params["panel"])
        job.stage, job.detail, job.total = "Redrawing", f"chapter {n}, panel {i + 1}", 1
        self.draw_panel(pid, n, i, (job.params.get("change") or "").strip())
        job.done = 1


# ------------------------------------------------------------ panel script clean-up (no Gemma needed)
TYPES = {"speech", "thought", "shout", "narration", "sfx"}


def _split_long(text, limit=18):
    """Bubbles stay short: split a long line at sentence ends into pieces of about `limit` words."""
    if len(text.split()) <= limit + 4:
        return [text]
    sentences = re.split(r"(?<=[.!?…])\s+", text)
    out, cur = [], ""
    for snt in sentences:
        if cur and len((cur + " " + snt).split()) > limit:
            out.append(cur)
            cur = snt
        else:
            cur = (cur + " " + snt).strip()
    if cur:
        out.append(cur)
    return out


def normalise_panels(raw, chars):
    out, setting, lighting, wash = [], "", "", ""
    for pn in raw:
        action = (pn.get("action") or "").strip()
        dialogue = []
        for d in pn.get("dialogue", []) or []:
            text = re.sub(r"\s+", " ", (d.get("text") or "")).strip().strip('"')
            if not text:
                continue
            kind = d.get("type") if d.get("type") in TYPES else "speech"
            spk = (d.get("speaker") or "").strip()
            c = store.find_character(chars, spk)
            for piece in _split_long(text):
                dialogue.append({"speaker": c["name"] if c else ("" if kind in ("narration", "sfx") else spk),
                                 "type": kind, "text": piece[:240]})
        if not action and not dialogue:
            continue
        names, placement = [], {}
        for entry in pn.get("characters", []) or []:
            if isinstance(entry, dict):
                name, pos, face = entry.get("name") or "", entry.get("position") or "", entry.get("facing") or ""
            else:
                name, pos, face = entry or "", "", ""
            c = store.find_character(chars, name)
            nm = c["name"] if c else (name or "").strip()  # keep unknown names, so a later fix can still match them
            if nm and nm not in names:
                names.append(nm)
                placement[nm] = {"position": pos, "facing": face}
        scene_change = bool(pn.get("scene_change")) or not out
        if (pn.get("setting") or "").strip():
            setting = pn["setting"].strip()
        if (pn.get("lighting") or "").strip() and (scene_change or not lighting):
            lighting = pn["lighting"].strip()  # one colour plan per scene
        if (pn.get("wash") or "").strip() and (scene_change or not wash):
            wash = pn["wash"].strip()
        shot = (pn.get("shot") or "medium").strip().lower()
        shape = pn.get("shape") if pn.get("shape") in ("tall", "wide", "square") else \
            ("wide" if "wide" in shot or "bird" in shot else "tall" if "full" in shot or "low" in shot else "square")
        base = {"scene_change": scene_change, "shape": shape, "shot": shot, "setting": setting, "lighting": lighting, "wash": wash,
                "characters": names, "placement": placement, "technique": bool(pn.get("technique")),
                "action": action or "A reaction moment.",
                "mood": (pn.get("mood") or "").strip(), "versions": [], "chosen": 0}
        chunks = [dialogue[k:k + 3] for k in range(0, len(dialogue), 3)] or [[]]
        for j, chunk in enumerate(chunks):  # at most 3 bubbles per panel: overflow becomes a follow-up close-up
            panel = dict(base, dialogue=chunk, versions=[])
            if j > 0:
                panel.update({"scene_change": False, "shot": "close-up", "shape": "square",
                              "action": action + " A moment later, closer on the speaker."})
            out.append(panel)
    for k, panel in enumerate(out):
        panel["id"] = f"p{k + 1:02d}"
    return out
