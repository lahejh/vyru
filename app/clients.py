"""Talks to Ollama (Gemma) and ComfyUI on this PC only. No proxies, no internet."""
import copy
import json
import os
import random
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

# Never route local traffic through a system proxy.
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class ServiceError(Exception):
    """A problem with Ollama or ComfyUI. `code` is a short technical token safe for the log."""
    def __init__(self, msg, code="service_error"):
        super().__init__(msg)
        self.code = code


def _host(url):
    return urllib.parse.urlparse(url).netloc


def http(url, payload=None, timeout=60, raw=False, method=None):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, method=method or ("POST" if data is not None else "GET"),
                                 headers={"Content-Type": "application/json"})
    try:
        with _OPENER.open(req, timeout=timeout) as r:
            body = r.read()
    except urllib.error.HTTPError as e:
        detail = e.read()[:2000].decode("utf-8", "replace")
        raise ServiceError(f"{_host(url)} answered HTTP {e.code}: {detail}", f"http_{e.code}")
    except (urllib.error.URLError, OSError, TimeoutError) as e:
        raise ServiceError(f"Can't reach {_host(url)}. Is it running?", "unreachable")
    if raw:
        return body
    return json.loads(body) if body else {}


# ====================================================================== Ollama
class Ollama:
    def __init__(self, url, model, num_ctx=16384):
        self.url = url.rstrip("/")
        self.model = model
        self.num_ctx = int(num_ctx or 16384)
        self._caps = None
        self.last = {}
        self.send_think = True   # ask Ollama to turn thinking off; dropped if this Ollama rejects it
        self.extra = 0           # extra token room, raised when the model thinks anyway

    def tags(self):
        return [m["name"] for m in http(self.url + "/api/tags", timeout=10).get("models", [])]

    def loaded(self):
        return [m.get("name") or m.get("model") for m in http(self.url + "/api/ps", timeout=10).get("models", [])]

    def version(self):
        return http(self.url + "/api/version", timeout=10).get("version", "")

    def capabilities(self):
        """What the model can do (e.g. 'vision', 'thinking'), asked once per job."""
        if self._caps is None:
            try:
                self._caps = http(self.url + "/api/show", {"model": self.model}, timeout=30).get("capabilities") or []
            except ServiceError:
                self._caps = []
        return self._caps

    def _raw(self, messages, schema, temperature, num_predict, images, timeout):
        if not self.model:
            raise ServiceError("No Gemma model chosen. Pick one in Settings.", "no_model")
        msgs = copy.deepcopy(messages)
        if images:
            msgs[-1]["images"] = images
        payload = {
            "model": self.model, "messages": msgs, "stream": False, "keep_alive": "30m",
            "options": {"num_ctx": self.num_ctx, "temperature": temperature, "num_predict": int(num_predict)},
        }
        if schema:
            payload["format"] = schema
        payload["options"]["num_predict"] = int(num_predict) + self.extra
        if self.send_think:
            payload["think"] = False  # thinking would eat the answer's token budget
        try:
            r = http(self.url + "/api/chat", payload, timeout=timeout)
        except ServiceError as e:
            if not (self.send_think and e.code == "http_400" and "think" in str(e).lower()):
                raise
            self.send_think = False
            payload.pop("think", None)
            r = http(self.url + "/api/chat", payload, timeout=timeout)
        msg = r.get("message") or {}
        if msg.get("thinking") and not self.extra:
            self.extra = 6000  # it thinks even when asked not to: leave room for thinking plus the answer
        self.last = {"done": r.get("done_reason") or "", "tokens": int(r.get("eval_count") or 0),
                     "content_chars": len(msg.get("content") or ""), "thinking_chars": len(msg.get("thinking") or "")}
        return msg

    def chat(self, messages, schema=None, temperature=0.8, num_predict=2048, images=None, timeout=1200):
        return self._raw(messages, schema, temperature, num_predict, images, timeout).get("content") or ""

    def chat_json(self, messages, schema, temperature=0.4, num_predict=4096, images=None):
        budget = max(int(num_predict), 4096)
        msg = self._raw(messages, schema, temperature, budget, images, 1200)
        text = msg.get("content") or ""
        data = parse_json(text) or parse_json(msg.get("thinking") or "")
        if data is None:  # one retry with a bigger budget and a firm reminder
            retry = list(messages)
            if text.strip():
                retry.append({"role": "assistant", "content": text[:4000]})
            retry.append({"role": "user", "content": "Reply with only the JSON object, complete, and nothing else."})
            msg = self._raw(retry, schema, 0.2, min(budget * 2, 12000), images, 1200)
            data = parse_json(msg.get("content") or "") or parse_json(msg.get("thinking") or "")
        if data is None:
            why = {"length": "it ran out of room before finishing"}.get(self.last.get("done"), "its answer was not JSON")
            raise ServiceError(f"Gemma did not return valid JSON twice in a row ({why}, "
                               f"{self.last.get('tokens', 0)} tokens).", "bad_json")
        return data

    def unload_all(self, wait=60):
        """Ask Ollama to drop every loaded model from the GPU, then wait until it has."""
        try:
            names = self.loaded()
        except ServiceError:
            return True  # Ollama not running = nothing on the GPU
        for n in names:
            try:
                http(self.url + "/api/generate", {"model": n, "keep_alive": 0}, timeout=60)
            except ServiceError:
                pass
        end = time.time() + wait
        while time.time() < end:
            try:
                if not self.loaded():
                    return True
            except ServiceError:
                return True
            time.sleep(1)
        return False


def parse_json(text):
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    m = re.search(r"\{.*\}", text, re.S)
    if m:
        try:
            return json.loads(m.group(0))
        except json.JSONDecodeError:
            return None
    return None


# ====================================================================== ComfyUI
class Comfy:
    def __init__(self, url, base_dir=""):
        self.url = url.rstrip("/")
        self.base_dir = base_dir
        self.current = None  # prompt id currently running (for Stop)

    def stats(self):
        return http(self.url + "/system_stats", timeout=10)

    def folders(self):
        """Where ComfyUI keeps output and temp images, so the program can delete its copies.
        Taken from Settings, or worked out from the arguments ComfyUI was started with."""
        out = temp = None
        if self.base_dir:  # the ComfyUI folder that contains main.py
            out, temp = os.path.join(self.base_dir, "output"), os.path.join(self.base_dir, "temp")
            try:
                argv = self.stats().get("system", {}).get("argv", []) or []
                if "--output-directory" in argv:
                    out = argv[argv.index("--output-directory") + 1]
            except (ServiceError, IndexError):
                pass
        else:
            try:
                argv = self.stats().get("system", {}).get("argv", []) or []
            except ServiceError:
                argv = []
            def arg(name):
                for i, a in enumerate(argv):
                    if a == name and i + 1 < len(argv):
                        return argv[i + 1]
                    if a.startswith(name + "="):
                        return a.split("=", 1)[1]
                return None
            base = arg("--base-directory")
            if base:
                out, temp = os.path.join(base, "output"), os.path.join(base, "temp")
            if arg("--output-directory"):
                out = arg("--output-directory")
            if arg("--temp-directory"):
                temp = os.path.join(arg("--temp-directory"), "temp")
            if not base and argv and argv[0].endswith("main.py"):
                if os.path.isabs(argv[0]):
                    root = os.path.dirname(argv[0])
                else:  # Comfy Desktop starts ComfyUI with a relative path; try where it installs ComfyUI
                    root = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Comfy-Desktop", "ComfyUI-Installs",
                                        "ComfyUI", "ComfyUI")
                if os.path.isdir(root):
                    out = out or os.path.join(root, "output")
                    temp = temp or os.path.join(root, "temp")
        return {"output": out, "temp": temp}

    def free(self):
        try:
            http(self.url + "/free", {"unload_models": True, "free_memory": True}, timeout=30)
            return True
        except ServiceError:
            return False  # not running = not using the GPU

    def interrupt(self):
        try:
            if self.current:
                http(self.url + "/queue", {"delete": [self.current]}, timeout=10)
            http(self.url + "/interrupt", {}, timeout=10)
        except ServiceError:
            pass

    def run(self, workflow, timeout=1800, should_stop=None):
        """Queue one workflow, wait, return a list of PNG bytes. Deletes ComfyUI's own copies afterwards."""
        r = http(self.url + "/prompt", {"prompt": workflow, "client_id": uuid.uuid4().hex}, timeout=30)
        pid = r.get("prompt_id")
        if not pid:
            raise ServiceError("ComfyUI did not accept the workflow: " + json.dumps(r)[:800], "rejected")
        self.current = pid
        end = time.time() + timeout
        try:
            while True:
                if should_stop and should_stop():
                    self.interrupt()
                    raise ServiceError("Stopped.", "stopped")
                hist = http(self.url + "/history/" + pid, timeout=30)
                item = hist.get(pid)
                if item:
                    status = item.get("status") or {}
                    if status.get("status_str") == "error":
                        msg = "ComfyUI failed while drawing."
                        for m in status.get("messages", []):
                            if m and m[0] == "execution_error":
                                d = m[1] if len(m) > 1 else {}
                                msg = f"ComfyUI error in {d.get('node_type', '?')}: {d.get('exception_message', '')}"
                        raise ServiceError(msg, "exec_error")
                    break  # ComfyUI only adds a prompt to history when it has finished
                if time.time() > end:
                    raise ServiceError("ComfyUI took too long.", "timeout")
                time.sleep(1)
        finally:
            self.current = None
        images = []
        dirs = None
        for node_out in item["outputs"].values():
            for im in node_out.get("images", []) or []:
                q = urllib.parse.urlencode({"filename": im["filename"], "subfolder": im.get("subfolder", ""),
                                            "type": im.get("type", "output")})
                images.append(http(self.url + "/view?" + q, timeout=120, raw=True))
                dirs = dirs or self.folders()
                self._delete_copy(dirs, im)
        if not images:
            raise ServiceError("ComfyUI finished but returned no image. Does the workflow end in a Save/Preview Image node?",
                               "no_image")
        return images

    @staticmethod
    def _delete_copy(dirs, im):
        base = dirs.get(im.get("type", "output"))
        if not base:
            return False
        base = os.path.realpath(base)
        path = os.path.realpath(os.path.join(base, im.get("subfolder", ""), im["filename"]))
        if path.startswith(base + os.sep) and os.path.isfile(path):
            try:
                os.remove(path)
                return True
            except OSError:
                return False
        return False


# ====================================================================== workflow handling
TEXT_KEYS = ("text", "prompt", "text_g", "text_l", "positive", "string", "value", "user_prompt")


def _is_link(v):
    return isinstance(v, list) and len(v) == 2 and isinstance(v[0], str) and isinstance(v[1], int)


def analyze_workflow(wf):
    """Find where the prompt, negative, seed and size go in an exported API-format workflow."""
    res = {"ok": False, "positive": None, "negative": None, "seeds": [], "sizes": [], "saves": [],
           "placeholders": False, "problems": []}
    if not isinstance(wf, dict) or not wf:
        res["problems"].append("The file is empty or not a workflow.")
        return res
    if "nodes" in wf and "links" in wf:
        res["problems"].append("This is the normal workflow format. In ComfyUI use Workflow > Export (API) instead.")
        return res
    nodes = {k: v for k, v in wf.items() if isinstance(v, dict) and "class_type" in v}
    if not nodes:
        res["problems"].append("No ComfyUI nodes found in the file.")
        return res

    for nid, n in nodes.items():
        for k, v in (n.get("inputs") or {}).items():
            if isinstance(v, str) and ("%%PROMPT%%" in v or "%%NEGATIVE%%" in v):
                res["placeholders"] = True
                if "%%PROMPT%%" in v:
                    res["positive"] = [nid, k]
                if "%%NEGATIVE%%" in v:
                    res["negative"] = [nid, k]
            if k in ("seed", "noise_seed") and isinstance(v, int):
                res["seeds"].append([nid, k])
        inp = n.get("inputs") or {}
        if isinstance(inp.get("width"), int) and isinstance(inp.get("height"), int):
            res["sizes"].append(nid)
        if n["class_type"] in ("SaveImage", "Image Save", "SaveImageWebsocket"):
            res["saves"].append(nid)

    latent = [nid for nid in res["sizes"] if re.search(r"latent|empty", nodes[nid]["class_type"], re.I)]
    if latent:
        res["sizes"] = latent

    def trace(start):
        seen, queue = set(), [start]
        while queue:
            nid = queue.pop(0)
            if nid in seen or nid not in nodes:
                continue
            seen.add(nid)
            for k, v in (nodes[nid].get("inputs") or {}).items():
                if k in TEXT_KEYS and isinstance(v, str):
                    return [nid, k]
            for v in (nodes[nid].get("inputs") or {}).values():
                if _is_link(v):
                    queue.append(v[0])
            if len(seen) > 40:
                break
        return None

    if not res["placeholders"]:
        order = sorted(nodes.items(), key=lambda kv: (0 if "positive" in (kv[1].get("inputs") or {}) else
                                                      1 if re.search("guider|sampler", kv[1]["class_type"], re.I) else 2))
        for nid, n in order:
            inp = n.get("inputs") or {}
            for key in ("positive", "conditioning"):
                if _is_link(inp.get(key)):
                    res["positive"] = trace(inp[key][0])
                    break
            if res["positive"]:
                if _is_link(inp.get("negative")):
                    neg = trace(inp["negative"][0])
                    if neg and neg != res["positive"]:
                        res["negative"] = neg
                break
        if not res["positive"]:  # last resort: a text node titled "positive"
            for nid, n in nodes.items():
                title = ((n.get("_meta") or {}).get("title") or "").lower()
                for k in TEXT_KEYS:
                    if isinstance((n.get("inputs") or {}).get(k), str) and "neg" not in title:
                        res["positive"] = [nid, k]
                        break
                if res["positive"]:
                    break

    if not res["positive"]:
        res["problems"].append("Couldn't find the prompt box. Type %%PROMPT%% into the prompt box in ComfyUI, then export again.")
    if not res["seeds"]:
        res["problems"].append("No seed found. Every redo would draw the same picture.")
    if not res["sizes"]:
        res["problems"].append("No image size node found. Panels will all be the workflow's default size.")
    res["ok"] = bool(res["positive"])
    res["summary"] = {
        "prompt_node": nodes[res["positive"][0]]["class_type"] if res["positive"] else None,
        "negative_node": nodes[res["negative"][0]]["class_type"] if res["negative"] else None,
        "seed_nodes": len(res["seeds"]), "size_nodes": len(res["sizes"]), "save_nodes": len(res["saves"]),
    }
    return res


def build_workflow(wf, info, prompt, negative, seed, width, height):
    w = copy.deepcopy(wf)
    nid, key = info["positive"]
    cur = w[nid]["inputs"][key]
    w[nid]["inputs"][key] = cur.replace("%%PROMPT%%", prompt) if "%%PROMPT%%" in cur else prompt
    if info.get("negative"):
        nid, key = info["negative"]
        cur = w[nid]["inputs"][key]
        w[nid]["inputs"][key] = cur.replace("%%NEGATIVE%%", negative) if "%%NEGATIVE%%" in cur else negative
    for nid, key in info["seeds"]:
        w[nid]["inputs"][key] = seed
    for nid in info["sizes"]:
        w[nid]["inputs"]["width"] = int(width)
        w[nid]["inputs"]["height"] = int(height)
        if isinstance(w[nid]["inputs"].get("batch_size"), int):
            w[nid]["inputs"]["batch_size"] = 1
    # Preview instead of Save: ComfyUI keeps it only in its temp folder (and the program deletes it anyway).
    for nid in info["saves"]:
        images = w[nid]["inputs"].get("images")
        w[nid] = {"class_type": "PreviewImage", "inputs": {"images": images}, "_meta": {"title": "Preview Image"}}
    return w


def new_seed():
    return random.randint(1, 2**48)
