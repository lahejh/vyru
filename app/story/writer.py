"""Writing with a self-checking story memory, ported from Manhwa Studio 1.0.

For each chapter: plan the arc's beats (a batch at a time), split the chapter into scenes, write scene by
scene (saved after every scene, so a stop or crash loses little), then update the story memory and have
Gemma check that update against the chapter text before it is kept. Older chapter summaries are condensed
into arcs so the memory stays small. Chapter length follows the range you set (words per chapter).

Logs get counts and timings only, never story text.
"""
from __future__ import annotations

import json
import re
import secrets
import time

from ..engine.watchdog import PlainError
from . import prompts as P
from .store import StoryStore, find_character, norm


def _proper_name(name: str) -> bool:
    """Looks like a name (Gemma already listed them as people in its character updates)."""
    return bool(name) and name[0].isupper() and len(name) <= 40


def words(text: str) -> int:
    return len((text or "").split())


def clean_prose(text: str) -> str:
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


class Gemma:
    """Gemma through Ollama for one job step: takes the card first (ComfyUI frees its models), answers in
    the JSON shape asked for (one retry if the answer isn't readable), frees the card after each reply."""

    def __init__(self, ctx):
        self.ctx = ctx
        self.app = ctx.app

    def _chat(self, msgs, schema=None, temperature=0.7, num_predict=2048, images=None) -> str:
        self.ctx.safe_point()
        self.ctx.acquire_gpu("gemma")
        if images:
            msgs = [dict(m) for m in msgs]
            msgs[-1]["images"] = list(images)
        t0 = time.time()
        out = self.app.ollama.chat(self.app.guide_model(), msgs, json_format=schema or False,
                                   options={"temperature": temperature, "num_predict": num_predict}, timeout=900)
        info = self.app.ollama.last_info() if callable(getattr(self.app.ollama, "last_info", None)) else {}
        self.last_stop = info.get("done_reason")
        self.app.log.write("gemma_call", kind="json" if schema else "text", secs=round(time.time() - t0, 1),
                           words=words(out), stop=self.last_stop, tokens=info.get("tokens"))
        self.ctx.progress(None)
        return out

    def json(self, msgs, schema, temperature=0.4, num_predict=4096, images=None, salvage=None) -> dict:
        """One answer in the asked JSON shape. An answer that ran into the cap (26 Nov 2026: a 10 s video's shot list
        was cut off twice, 85 s each) is asked for again, shorter and steadier, not the same way twice. salvage(text)
        may keep what a cut-off answer did finish."""
        from ..guide.gemma import parse_json
        ask = list(msgs)
        for attempt in range(2):
            raw = self._chat(ask, schema, temperature if attempt == 0 else min(temperature, 0.2), num_predict, images)
            data = parse_json(raw)
            if isinstance(data, dict):
                return data
            cut = getattr(self, "last_stop", None) == "length"
            self.app.log.write("gemma_bad_json", attempt=attempt + 1, cut=cut)
            kept = salvage(raw) if salvage else None
            if isinstance(kept, dict) and kept:
                self.app.log.write("gemma_salvaged", attempt=attempt + 1)
                return kept
            ask = list(msgs) + [{"role": "user", "content": (
                "Your last answer was too long and was cut off before it ended. Answer the same request again in the "
                "same JSON form, much shorter: every text under 40 words, nothing repeated." if cut else
                "Your last answer wasn't valid JSON. Answer the same request again with the JSON object only.")}]
        raise PlainError("Gemma's answer got cut off or couldn't be read, twice. Retry; if it keeps happening, "
                         "say it in fewer words or try another guide model in Settings.", "bad_json")

    def text(self, msgs, temperature=0.85, num_predict=2048) -> str:
        return self._chat(msgs, None, temperature, num_predict)


class Writer:
    def __init__(self, store: StoryStore, gemma: Gemma, log=None, progress=None, style_text: str = ""):
        self.store, self.gemma, self.log = store, gemma, log
        self.progress = progress or (lambda stage, detail="", fraction=None: None)
        self.style_text = style_text

    def _log(self, event, **fields):
        if self.log:
            self.log.write(event, **fields)

    def story(self) -> dict:
        s = self.store.story()
        s["art_style"] = self.style_text
        return s

    # ------------------------------------------------------------ setup: guide and character cards
    def ensure_guide(self) -> None:
        s = self.story()
        g = s.get("guide") or {}
        if any((g.get(k) or "").strip() for k in ("world", "power_system", "tone", "rules")):
            return
        if not s.get("premise", "").strip() and not self.store.chapter_numbers():
            raise PlainError("Write the story's premise in the Project screen first: what is the story about?",
                             "no_premise")
        self.progress("Story guide", "drafting")
        data = self.gemma.json(P.guide_messages(s, self.store.cast()), P.GUIDE_SCHEMA, 0.6, 2000)
        self.store.update_story({"guide": {k: (data.get(k) or "").strip() for k in ("world", "power_system", "tone", "rules")}})

    def draft_character(self, c: dict, overwrite: bool = False) -> dict:
        data = self.gemma.json(P.character_messages(self.story(), c), P.CHARACTER_SCHEMA, 0.7, 1500)
        fields = {"id": c["id"]}
        for k in ("role", "personality", "appearance", "face"):
            v = (data.get(k) or "").strip()
            if v and (overwrite or not (c.get(k) or "").strip()):
                fields[k] = v
        return self.store.upsert_character(fields)

    def ensure_cards(self) -> None:
        missing = [c for c in self.store.cast() if not c.get("personality") or not c.get("appearance")]
        for i, c in enumerate(missing):
            self.progress("Character cards", f"{i + 1} of {len(missing)}")
            self.draft_character(c)

    # ------------------------------------------------------------ writing
    def next_chapter(self) -> int:
        nums = self.store.chapter_numbers()
        unfinished = next((n for n in nums if not (self.store.chapter(n) or {}).get("memory_done")), None)
        return unfinished if unfinished is not None else (max(nums) + 1 if nums else 1)

    def write_chapters(self, count: int, note: str = "", safe_point=None) -> list[int]:
        """Write `count` chapters after the last one (or finish an unfinished one first)."""
        self.ensure_guide()
        self.ensure_cards()
        if not self.store.path("snapshots", "after_0000.json").exists():
            self.store.snapshot(0)
        start = self.next_chapter()
        done = []
        for i, n in enumerate(range(start, start + count)):
            if safe_point:
                safe_point()
            t0 = time.time()
            self.write_chapter(n, start + count - 1, note, i, count)
            self.update_memory(n)
            self.store.snapshot(n)
            self._log("chapter_done", n=n, secs=round(time.time() - t0))
            done.append(n)
            if self.store.story().get("stop_after_chapter"):   # "Stop after this chapter"
                self.store.update_story({"stop_after_chapter": False})
                break
        return done

    def ensure_outline(self, n: int, batch_end: int, note: str) -> None:
        mem = self.store.memory()
        if str(n) in mem["outline"].get("beats", {}):
            return
        self.progress(f"Chapter {n}", "planning the arc")
        s, cast = self.story(), self.store.cast()
        count = max(5, min(20, batch_end - n + 1))
        pack = P.memory_pack(s, cast, mem, upto=n)
        data = self.gemma.json(P.outline_messages(s, pack, n, count, note), P.OUTLINE_SCHEMA, 0.8, 4000)
        beats = [c for c in data.get("chapters", []) if (c.get("beat") or "").strip()]

        def fn(m):
            m["outline"]["arc_title"] = data.get("arc_title", "")
            m["outline"]["arc_goal"] = data.get("arc_goal", "")
            for i, c in enumerate(beats[:count]):
                m["outline"]["beats"][str(n + i)] = c["beat"].strip()  # trust the order, not Gemma's numbering
            return m
        self.store.update_memory(fn)
        if str(n) not in self.store.memory()["outline"]["beats"]:
            raise PlainError("Gemma returned an empty plan for the next chapters. Press Retry.", "empty_outline")

    def write_chapter(self, n: int, batch_end: int, note: str = "", index: int = 0, count: int = 1) -> None:
        ch = self.store.chapter(n) or {"number": n}
        if ch.get("written"):
            return
        self.ensure_outline(n, batch_end, note)
        s, cast, mem = self.story(), self.store.cast(), self.store.memory()
        beat = mem["outline"]["beats"][str(n)]
        next_beat = mem["outline"]["beats"].get(str(n + 1), "")
        prev_text = self.store.chapter_text(n - 1) if n > 1 else ""
        pack = P.memory_pack(s, cast, mem, upto=n)
        # a long novel: a few exact passages from long-past chapters about who and what this chapter is about
        from .search import earlier_passages
        names = [c["name"] for c in cast if c.get("name") and c["name"].split()[0].lower() in beat.lower()]
        past = earlier_passages(self.store, n, names, beat)
        if past:
            pack += "\n\n=== EARLIER PASSAGES (exact words from long-past chapters, for continuity) ===\n" + past
        target, k = P.words_for(s["lengths"]["chapter_words"])
        if s.get("mode") == "script":   # a script is far shorter than prose for the same story
            target = max(400, round(target * 0.4))
        per_scene = round(target / k)

        if not ch.get("plan"):
            self.progress(f"Chapter {n}", "planning scenes", index / count)
            plan = self.gemma.json(P.scene_plan_messages(s, pack, n, beat, next_beat, P.tail_words(prev_text, 300), k),
                                   P.SCENE_PLAN_SCHEMA, 0.7, 2500)
            scenes = [x for x in plan.get("scenes", []) if (x.get("beat") or "").strip()][:8]
            if not scenes:
                raise PlainError("Gemma returned an empty scene plan. Press Retry.", "empty_plan")
            title = (plan.get("title") or f"Chapter {n}").strip()
            ch.update({"plan": {"title": title, "scenes": scenes}, "title": title, "scenes_text": [""] * len(scenes),
                       "written": False, "memory_done": False, "source": "written"})
            self.store.save_chapter(n, ch)
            self._mark_seen(n, [c for x in scenes for c in x.get("characters", [])])

        scenes = ch["plan"]["scenes"]
        for i, scene in enumerate(scenes):
            if ch["scenes_text"][i]:
                continue
            self.progress(f"Chapter {n}", f"scene {i + 1} of {len(scenes)}", (index + (i + 1) / (len(scenes) + 2)) / count)
            before = P.tail_words(prev_text + "\n\n" + "\n\n".join(t for t in ch["scenes_text"][:i] if t), 350)
            want = round(per_scene * (1.4 if scene.get("is_fight") else 1))
            msgs = P.scene_messages(s, pack, n, ch["title"], scenes, i, before.strip(), want)
            text = clean_prose(self.gemma.text(msgs, 0.85, int(want * 2.2) + 300))
            if words(text) < 0.6 * want:  # too short: ask it to keep going once
                more = want - words(text)
                extra = clean_prose(self.gemma.text(msgs + [{"role": "assistant", "content": text},
                                                            P.continue_message(more)], 0.85, int(more * 2.2) + 300))
                text = (text + "\n\n" + extra).strip()
            ch["scenes_text"][i] = text
            self.store.save_chapter(n, ch)  # saved after every scene

        from .rules import is_on
        joined = "\n\n* * *\n\n".join(ch["scenes_text"])
        body = self.polish(joined) if is_on(s, "repeats") and s.get("mode") != "script" else joined
        self.store.save_chapter_text(n, f"# Chapter {n}: {ch['title']}\n\n{body}\n")
        ch["written"], ch["words"] = True, words(body)
        self.store.save_chapter(n, ch)
        self._log("chapter_written", n=n, words=ch["words"], scenes=len(scenes))

    def polish(self, text: str) -> str:
        """Small models repeat a favourite sentence pattern ("it didn't just X; it Y"). Keep the first use in a
        chapter and have Gemma rewrite the others (only those sentences, nothing else changes)."""
        sentences = re.findall(r"[^.!?\n]*[.!?]+[\"”’*]*", text)
        hits = [x.strip() for x in sentences if P.TICS.search(x)]
        if len(hits) <= 1:
            return text
        repeats = hits[1:][:12]
        data = self.gemma.json(P.polish_messages(self.story(), repeats), P.POLISH_SCHEMA, 0.6, 1500)
        new = [r.strip() for r in (data.get("rewrites") or []) if isinstance(r, str)]
        changed = 0
        for old, rewrite in zip(repeats, new):
            if rewrite and old in text and not P.TICS.search(rewrite):
                text = text.replace(old, rewrite, 1)
                changed += 1
        self._log("chapter_polished", found=len(hits), rewritten=changed)
        return text

    def help_scene(self, instruction: str, n_words: int = 800) -> str:
        """A scene drafted on request, true to the story memory. It's a draft: it doesn't change the memory."""
        s, mem = self.story(), self.store.memory()
        upto = (max(self.store.chapter_numbers()) + 1) if self.store.chapter_numbers() else 1
        pack = P.memory_pack(s, self.store.cast(), mem, upto=upto)
        return clean_prose(self.gemma.text(P.help_scene_messages(s, pack, instruction, n_words), 0.85,
                                           int(n_words * 2.2) + 300))

    def _mark_seen(self, n: int, names: list[str]) -> None:
        with self.store.lock:
            cast = self.store.cast()
            for name in names:
                c = find_character(cast, name)
                if c:
                    c["last_seen"] = max(c.get("last_seen") or 0, n)
            self.store.save_cast(cast)

    # ------------------------------------------------------------ story memory
    def update_memory(self, n: int, check: bool = True, origin: str = "story") -> None:
        ch = self.store.chapter(n) or {}
        if ch.get("memory_done"):
            return
        self.progress(f"Chapter {n}", "updating story memory")
        s, cast, mem = self.story(), self.store.cast(), self.store.memory()
        text = self.store.chapter_text(n)
        pack = P.memory_pack(s, cast, mem, upto=n)
        open_threads = [t for t in mem["threads"] if not t.get("resolved")]
        draft = self.gemma.json(P.memory_messages(pack, n, text, open_threads), P.MEMORY_SCHEMA, 0.3, 3000)
        checked = draft
        if check:
            self.progress(f"Chapter {n}", "checking story memory")
            try:
                checked = self.gemma.json(P.memory_check_messages(n, text, json.dumps(draft, ensure_ascii=False, indent=1),
                                                                  [c["name"] for c in cast], open_threads),
                                          P.MEMORY_SCHEMA, 0.2, 3000)
            except PlainError as e:  # the double-check is a bonus: keep the first draft rather than stop the batch
                if e.code != "bad_json":
                    raise
                self._log("memory_check_skipped", n=n)
                checked = draft
            if not (checked.get("summary") or "").strip():
                checked = draft
        self.apply_memory(n, checked, origin)
        self.compress(n)
        ch = self.store.chapter(n) or {"number": n}
        ch["memory_done"] = True
        self.store.save_chapter(n, ch)

    def apply_memory(self, n: int, upd: dict, origin: str = "story") -> None:
        with self.store.lock:
            mem, cast = self.store.memory(), self.store.cast()
            mem["summaries"][str(n)] = (upd.get("summary") or "").strip()
            known = {norm(x["name"]) for x in cast}
            for cu in upd.get("character_updates", []) or []:
                name = (cu.get("name") or "").strip()
                c = find_character(cast, name)
                if c:
                    c["state"] = (cu.get("state") or c.get("state", "")).strip()
                    c["last_seen"] = n
                    # what you'd see now: it goes into every panel until the story ends it (or you press End this now)
                    if cu.get("look_ends"):
                        c["look_now"] = ""
                    elif (cu.get("look_now") or "").strip():
                        c["look_now"], c["look_since"] = cu["look_now"].strip(), n
                    lasting = (cu.get("lasting") or "").strip()
                    if lasting and lasting.lower() not in [m.lower() for m in c.get("marks") or []]:
                        c["marks"] = list(c.get("marks") or []) + [lasting]   # injuries become scars that stay
                elif _proper_name(name) and norm(name) not in known and not any(
                        norm(name) == norm(x.get("name", "")) for x in upd.get("new_characters", []) or []):
                    # someone the memory already treats as known, but who has no card yet (the hero of an
                    # imported novel is often "updated" rather than "new"): give them one
                    cast.append({"id": "c" + secrets.token_hex(4), "name": name, "aliases": "", "role": "",
                                 "description": "", "personality": "", "appearance": "", "face": "",
                                 "state": (cu.get("state") or "").strip(), "origin": origin,
                                 "confirmed": origin != "import", "first_chapter": n, "last_seen": n, "library_id": ""})
                    known.add(norm(name))
            for nc in upd.get("new_characters", []) or []:
                name = (nc.get("name") or "").strip()
                if not name or name.lower() in ("unnamed", "unknown") or find_character(cast, name):
                    continue
                cast.append({"id": "c" + secrets.token_hex(4), "name": name, "aliases": "", "role": nc.get("role", ""),
                             "description": "", "personality": nc.get("personality", ""),
                             "appearance": nc.get("appearance", ""), "face": "", "state": "", "origin": origin,
                             "confirmed": origin != "import", "first_chapter": n, "last_seen": n, "library_id": ""})
            if (upd.get("time") or upd.get("weather") or "").strip():
                mem.setdefault("timeline", {})[str(n)] = {"time": (upd.get("time") or "").strip(),
                                                          "weather": (upd.get("weather") or "").strip()}
            for k in upd.get("knows", []) or []:
                if (k.get("who") or "").strip() and (k.get("what") or "").strip():
                    mem.setdefault("knows", []).append({"who": k["who"].strip(), "what": k["what"].strip(), "since": n})
            for t in upd.get("threads_opened", []) or []:
                if (t or "").strip():
                    mem["threads"].append({"id": f"T{mem['next_thread']}", "text": t.strip(), "opened": n,
                                           "resolved": None})
                    mem["next_thread"] += 1
            for r in upd.get("threads_resolved", []) or []:
                for tid in re.findall(r"T\d+", r or ""):
                    for t in mem["threads"]:
                        if t["id"] == tid and not t.get("resolved"):
                            t["resolved"] = n
            self.store.save_cast(cast)
            self.store.save_memory(mem)

    def compress(self, n: int, recent: int = 5, size: int = 10) -> None:
        mem = self.store.memory()
        covered = {k for a in mem["arcs"] for k in range(a["from"], a["to"] + 1)}
        old = sorted(int(k) for k in mem["summaries"] if int(k) not in covered and int(k) <= n - recent)
        if len(old) < size:
            return
        chunk = old[:size]
        self.progress(f"Chapter {n}", "condensing older chapters")
        data = self.gemma.json(P.arc_messages(chunk[0], chunk[-1], [(k, mem["summaries"][str(k)]) for k in chunk]),
                               P.ARC_SCHEMA, 0.3, 1200)

        def fn(m):
            m["arcs"].append({"from": chunk[0], "to": chunk[-1], "summary": (data.get("summary") or "").strip()})
            return m
        self.store.update_memory(fn)
