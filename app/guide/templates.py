"""Templates: a saved chain of blocks, sensible defaults, and a list of what it
needs to know. Stored as JSON files in templates/; any job can be saved as one."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

NEED_KINDS = ("text", "choice", "number", "size", "range", "image", "item", "yesno", "file")
ITEM_KINDS = ("character", "style_kit", "material", "place", "voice", "pose", "result")
GROUPS = ("Comics", "Characters", "Images", "Edits", "Video", "Audio", "Writing", "3D design", "Export", "System")
KNOWN_CHECKS = ("character_match", "prompt_match", "stray_text", "count", "blur", "story")


class TemplateError(ValueError):
    pass


@dataclass
class Choice:
    value: str
    label: str
    picture: str = ""


@dataclass
class Need:
    key: str
    label: str
    kind: str
    question: str
    required: bool = True
    costly: bool = False          # a wrong guess is costly: always asked, sizes need units
    default: object = None        # used only with "fewer questions", shown and confirmable
    choices: list[Choice] = field(default_factory=list)
    item_kind: str = ""          # one kind, or several as "character|style_kit"
    item_type: str = ""          # narrower still: "Video" offers only results that are videos
    unit_hint: str = ""


@dataclass
class Template:
    id: str
    name: str
    group: str
    description: str
    weight: str
    needs: list[Need]
    steps: list[dict]
    keywords: list[str] = field(default_factory=list)
    checks: list[str] = field(default_factory=list)
    models: list[dict] = field(default_factory=list)
    source: str = ""

    def need(self, key: str) -> Need | None:
        return next((n for n in self.needs if n.key == key), None)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "name": self.name, "group": self.group, "description": self.description,
            "weight": self.weight, "keywords": self.keywords, "checks": self.checks, "models": self.models,
            "needs": [{**n.__dict__, "choices": [c.__dict__ for c in n.choices]} for n in self.needs],
            "steps": self.steps,
        }


def parse_template(data: dict, source: str = "", blocks: dict | None = None) -> Template:
    def req(key):
        if key not in data:
            raise TemplateError(f"{source or data.get('id')}: missing '{key}'")
        return data[key]

    tid = req("id")
    if not re.fullmatch(r"[a-z0-9_]+", tid):
        raise TemplateError(f"{tid}: id must be lowercase letters, digits and _")
    group = req("group")
    if group not in GROUPS:
        raise TemplateError(f"{tid}: unknown group {group}")
    needs, seen = [], set()
    for n in req("needs"):
        kind = n.get("kind")
        if kind not in NEED_KINDS:
            raise TemplateError(f"{tid}.{n.get('key')}: unknown kind {kind}")
        if n["key"] in seen:
            raise TemplateError(f"{tid}: need '{n['key']}' listed twice")
        seen.add(n["key"])
        choices = [Choice(**c) for c in n.get("choices", [])]
        if kind == "choice" and len(choices) < 2:
            raise TemplateError(f"{tid}.{n['key']}: a choice needs at least two options")
        if kind == "item" and (not n.get("item_kind") or any(k not in ITEM_KINDS for k in str(n["item_kind"]).split("|"))):
            raise TemplateError(f"{tid}.{n['key']}: item_kind must be one or more of {ITEM_KINDS}, split by |")
        if not n.get("question"):
            raise TemplateError(f"{tid}.{n['key']}: every need must have a question")
        needs.append(Need(key=n["key"], label=n["label"], kind=kind, question=n["question"],
                          required=n.get("required", True), costly=n.get("costly", kind == "size"),
                          default=n.get("default"), choices=choices, item_kind=n.get("item_kind", ""),
                          item_type=n.get("item_type", ""),
                          unit_hint=n.get("unit_hint", "")))
    steps = req("steps")
    if not steps:
        raise TemplateError(f"{tid}: a template needs at least one step")
    for s in steps:
        if blocks is not None and s.get("block") not in blocks:
            raise TemplateError(f"{tid}: step uses unknown block {s.get('block')}")
        for ref in re.findall(r"\{(\w+)\}", json.dumps(s.get("params", {}))):
            if ref not in seen:
                raise TemplateError(f"{tid}: step refers to {{{ref}}}, which isn't in the needs list")
    checks = data.get("checks", [])
    for c in checks:
        if c not in KNOWN_CHECKS:
            raise TemplateError(f"{tid}: unknown check {c}")
    for m in data.get("models", []):
        if "family" not in m or "fallbacks" not in m:
            raise TemplateError(f"{tid}: every model entry needs a family and fallbacks")
    return Template(id=tid, name=req("name"), group=group, description=req("description"),
                    weight=data.get("weight", "standard"), needs=needs, steps=steps,
                    keywords=data.get("keywords", []), checks=checks, models=data.get("models", []), source=source)


def load_templates(folder: Path, blocks: dict | None = None) -> dict[str, Template]:
    out: dict[str, Template] = {}
    for path in sorted(Path(folder).glob("*.json")):
        t = parse_template(json.loads(path.read_text(encoding="utf-8")), path.name, blocks)
        if t.id in out:
            raise TemplateError(f"Two templates share the id {t.id}")
        out[t.id] = t
    return out


def fill_params(params, values: dict):
    """Put confirmed values into a step's params ({key} placeholders)."""
    if isinstance(params, str):
        m = re.fullmatch(r"\{(\w+)\}", params)
        if m:
            return values.get(m.group(1))
        return re.sub(r"\{(\w+)\}", lambda mm: str(values.get(mm.group(1), "")), params)
    if isinstance(params, list):
        return [fill_params(p, values) for p in params]
    if isinstance(params, dict):
        return {k: fill_params(v, values) for k, v in params.items()}
    return params
