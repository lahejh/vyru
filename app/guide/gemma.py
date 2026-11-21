"""Talking to the guide model. Its job is kept small: understand you, fill in
the form with your own words, ask. Templates, questions and checks do the rest."""
from __future__ import annotations

import json
import re

from .actions import ActionList, BadParams, InventedAction
from .planner import Plan, build_plan, pick_template
from .templates import Template

PLAN_SYSTEM = """You help fill in a form for a creative tool. Reply with JSON only.
Rules:
- Pick the template id that fits the request from the list.
- For each need, fill a value ONLY if the user actually said it. Put the user's exact words in "quote".
- If the user did not say it, leave it out of "filled". Never guess there.
- In "suggestions" you may give your own pick for needs the user did not mention; these are shown as guesses.
Format: {"template": "<id>", "filled": {"<key>": {"value": "...", "quote": "<user's exact words>"}},
"suggestions": {"<key>": "..."}}"""

SUGGEST_SYSTEM = """The user pressed "You choose" for one part of a plan. Pick a sensible value that fits what
they asked for. Reply with JSON only: {"value": ...}. For a size, include the unit (for example "75 cm")."""

ACTION_SYSTEM = """You turn a short instruction into one action call. Reply with JSON only:
{"action": "<name from the list>", "params": {...}}. Use only names from the list. If nothing fits, reply
{"action": "none"}."""


def parse_json(text: str):
    """Small models sometimes wrap JSON in prose or code fences; take the first object."""
    text = text.strip()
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


class Guide:
    def __init__(self, ollama, model_name, templates: dict[str, Template], actions: ActionList, docs=None,
                 log=None, settings=None):
        self.ollama, self.model_name = ollama, model_name   # model_name: callable returning the model to use
        self.templates, self.actions, self.docs = templates, actions, docs
        self.log, self.settings = log, settings

    def _ask(self, system: str, prompt: str) -> dict | None:
        for attempt in range(2):
            raw = self.ollama.generate(self.model_name(), prompt, system=system, json_format=True)
            data = parse_json(raw)
            if isinstance(data, dict):
                return data
            if self.log:
                self.log.write("guide_bad_json", attempt=attempt + 1)
        return None

    def plan(self, user_text: str, template_hint: str | None = None) -> Plan | dict:
        catalog = [{"id": t.id, "name": t.name, "group": t.group, "about": t.description} for t in self.templates.values()]
        if template_hint in self.templates:
            catalog = [c for c in catalog if c["id"] == template_hint]
        first = self._ask(PLAN_SYSTEM, json.dumps({"templates": catalog, "user": user_text}, ensure_ascii=False))
        tid, close = pick_template(user_text, (first or {}).get("template") or template_hint, self.templates)
        if tid is None:
            return {"pick_template": close or list(self.templates)[:6]}
        template = self.templates[tid]
        needs = [{"key": n.key, "label": n.label, "kind": n.kind,
                  "choices": [c.value for c in n.choices]} for n in template.needs]
        help_text = self.docs.relevant(user_text, k=2) if self.docs else []
        second = self._ask(PLAN_SYSTEM, json.dumps(
            {"template": tid, "needs": needs, "user": user_text, "notes": help_text}, ensure_ascii=False))
        level = self.settings.get("question_level") if self.settings else "normal"
        return build_plan(template, user_text, second, level)

    def suggest(self, plan: Plan, key: str):
        """'You choose' with no suggestion yet: ask Gemma for one value for this need."""
        need = plan.template.need(key)
        settled = {k: v.value for k, v in plan.values.items() if v.confirmed}
        data = self._ask(SUGGEST_SYSTEM, json.dumps({
            "suggest_for": {"key": need.key, "label": need.label, "kind": need.kind,
                            "choices": [c.value for c in need.choices], "unit_needed": need.kind == "size"},
            "template": plan.template.name, "user": plan.user_text, "settled": settled}, ensure_ascii=False))
        value = (data or {}).get("value")
        if need.choices and value not in [c.value for c in need.choices]:
            return need.choices[0].value
        return value

    def action(self, instruction: str, context: dict | None = None) -> dict:
        """Map a small instruction to one action. Invented names are caught and retried once."""
        listing = self.actions.describe()
        last_error = None
        for attempt in range(2):
            payload = {"actions": listing, "instruction": instruction, "context": context or {}}
            if last_error:
                payload["previous_error"] = last_error
            data = self._ask(ACTION_SYSTEM, json.dumps(payload, ensure_ascii=False))
            if not data or data.get("action") == "none":
                return {"unclear": True, "suggest": [a["name"] for a in listing[:5]]}
            try:
                action, params = self.actions.validate(data)
                return {"action": action.name, "params": params, "confirm": action.confirm}
            except InventedAction as e:
                last_error = f"there is no action named {e.name}"
                if self.log:
                    self.log.write("guide_invented_action", attempt=attempt + 1)
                if attempt == 1:
                    return {"unclear": True, "suggest": e.close}
            except BadParams as e:
                last_error = str(e)
                if attempt == 1:
                    return {"unclear": True, "suggest": [data.get("action")]}
        return {"unclear": True, "suggest": []}
