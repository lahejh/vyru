"""Plans that never guess silently.

Gemma reads what you said and proposes values for the template's needs, each
with the exact words of yours it came from. Vyru then checks every one:

* a value backed by your own words counts as said (for free text, your words
  themselves are used, so nothing gets embroidered);
* anything else is only "Gemma's guess" and becomes a question;
* every need that is still open becomes a question with picture choices and
  a "You choose" button;
* nothing can start until every need is settled and you say yes.

The audit() check proves no need was skipped, whatever Gemma did.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field

from .templates import Need, Template, fill_params

YOU_CHOOSE = "__you_choose__"
CHECKED_BLOCKS = ("image.draw", "comfy.workflow", "check.image", "comic.draw_panels", "check.story")  # steps whose pictures get the template's checks
SOURCES = ("stated", "answered", "you_choose", "guess", "default")
UNITS = {"mm": 1.0, "millimetre": 1.0, "millimeter": 1.0, "cm": 10.0, "centimetre": 10.0, "centimeter": 10.0,
         "m": 1000.0, "metre": 1000.0, "meter": 1000.0, "in": 25.4, "inch": 25.4, "inches": 25.4, '"': 25.4,
         "ft": 304.8, "foot": 304.8, "feet": 304.8}
_SIZE = re.compile(r"(-?\d+(?:[.,]\d+)?)\s*(mm|millimet(?:re|er)s?|cm|centimet(?:re|er)s?|m|met(?:re|er)s?|"
                   r"in(?:ch(?:es)?)?|\"|ft|foot|feet)?\b", re.I)


NUMBER_WORDS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
    "seventeen eighteen nineteen twenty".split())}
_THOUSANDS = re.compile(r"(?<=\d)[,.\u202f\u00a0 ](?=\d{3}\b)")
_RANGE = re.compile(r"(\d+)\s*(?:-|–|—|to|and|until)\s*(\d+)", re.I)


def _digits(text) -> str:
    """'2,000 to 2 500' -> '2000 to 2500' (thousands separators gone; ranges and numbers read the same)."""
    return _THOUSANDS.sub("", str(text))


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s.,\-\"]", " ", str(text).lower())).strip()


def quote_found(quote: str, user_text: str) -> bool:
    q = norm(quote)
    return len(q) >= 2 and q in norm(user_text)


@dataclass
class Value:
    value: object
    source: str
    confirmed: bool
    quote: str = ""

    def to_dict(self):
        return {"value": self.value, "source": self.source, "confirmed": self.confirmed,
                "label": "Gemma's guess" if self.source == "guess" else ""}


@dataclass
class Question:
    key: str
    text: str
    kind: str
    choices: list[dict] = field(default_factory=list)
    guess: object = None
    reason: str = "missing"   # missing | guess | needs_unit | invalid

    def to_dict(self):
        return {"key": self.key, "text": self.text, "kind": self.kind, "choices": self.choices,
                "guess": self.guess, "reason": self.reason, "you_choose": True}


@dataclass
class Plan:
    template: Template
    user_text: str
    values: dict[str, Value] = field(default_factory=dict)
    questions: list[Question] = field(default_factory=list)
    suggestions: dict[str, object] = field(default_factory=dict)  # Gemma's picks for "You choose"
    approved: bool = False
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    dropped: list[str] = field(default_factory=list)  # keys Gemma made up, not in the needs list

    # ----------------------------------------------------------- state
    def open_keys(self) -> set[str]:
        return {q.key for q in self.questions}

    def audit(self) -> list[str]:
        """Needs that are neither settled nor asked. Must always be empty."""
        settled = {k for k, v in self.values.items() if v.confirmed}
        asked = self.open_keys()
        return [n.key for n in self.template.needs if n.required and n.key not in settled and n.key not in asked]

    @property
    def ready(self) -> bool:
        return not self.questions and not self.audit() and all(
            self.values.get(n.key) and self.values[n.key].confirmed for n in self.template.needs if n.required)

    def approve(self) -> None:
        if not self.ready:
            raise PlanNotReady(self.open_keys() or set(self.audit()))
        self.approved = True

    def confirmed_values(self) -> dict:
        out = {}
        for n in self.template.needs:
            v = self.values.get(n.key)
            out[n.key] = v.value if v and v.confirmed else (n.default if n.default is not None else "")
        return out

    def steps(self) -> list[dict]:
        if not self.approved:
            raise PlanNotReady({"approval"})
        vals = self.confirmed_values()
        out = [{"name": s["name"], "block": s["block"], "params": fill_params(s.get("params", {}), vals)}
               for s in self.template.steps]
        from ..checks import CHECK_ORDER
        measured = [c for c in self.template.checks if c in CHECK_ORDER]
        for s in out:  # the template's checks list decides which checks its pictures get
            if s["block"] in CHECKED_BLOCKS and "checks" not in s["params"]:
                s["params"]["checks"] = measured
        return out

    def to_dict(self) -> dict:
        return {"id": self.id, "template": self.template.id, "template_name": self.template.name,
                "group": self.template.group, "type": type_of(self.template.group),
                "values": {k: v.to_dict() for k, v in self.values.items()},
                "questions": [q.to_dict() for q in self.questions], "ready": self.ready,
                "approved": self.approved, "weight": self.template.weight,
                "estimate_s": getattr(self, "estimate_s", None)}


TYPES = {"Images": "Picture", "Edits": "Picture", "Export": "Picture", "Comics": "Picture", "Characters": "Character",
         "Video": "Video", "Audio": "Sound", "3D design": "3D", "Writing": "Book"}


def type_of(group: str) -> str:
    """The type tag on Home's bar for a template's group."""
    return TYPES.get(group, "Picture")


class PlanNotReady(RuntimeError):
    def __init__(self, keys):
        super().__init__("still open: " + ", ".join(sorted(keys)))
        self.keys = keys


# ----------------------------------------------------------------- checking values

def parse_size(text: str) -> tuple[float | None, str | None]:
    m = _SIZE.search(str(text))
    if not m:
        return None, None
    number = float(m.group(1).replace(",", "."))
    unit = (m.group(2) or "").lower()
    if not unit:
        return number, None
    for key in UNITS:
        if unit == key or unit.rstrip("s") == key:
            return number, key
    return number, None


def check_value(need: Need, value, quote: str, user_text: str):
    """Return (clean value, problem or None). Problems: 'invalid', 'needs_unit', 'unsupported'."""
    if need.kind == "text":
        # use the user's own words, never Gemma's embroidery
        return (quote.strip(), None) if quote_found(quote, user_text) else (value, "unsupported")
    if need.kind == "choice":
        for c in need.choices:
            if norm(value) in (norm(c.value), norm(c.label)):
                words_ok = norm(c.value) in norm(quote) or norm(c.label) in norm(quote) or norm(value) in norm(quote)
                return c.value, (None if words_ok and quote_found(quote, user_text) else "unsupported")
        return value, "invalid"
    if need.kind == "number":
        try:
            num = float(str(value).replace(",", "."))
        except ValueError:
            return value, "invalid"
        num = int(num) if num.is_integer() else num
        said = re.search(rf"\b{re.escape(str(num))}\b", _digits(norm(quote))) or \
            any(NUMBER_WORDS.get(w) == num for w in norm(quote).split())
        # a quote of just the number ("3") is enough when that number is in your words exactly once
        alone = norm(quote) == str(num) and len(re.findall(rf"\b{re.escape(str(num))}\b", _digits(norm(user_text)))) == 1
        ok = (quote_found(quote, user_text) or alone) and said
        return num, (None if ok else "unsupported")
    if need.kind == "range":
        if isinstance(value, (list, tuple)) and len(value) == 2:
            value = f"{value[0]}-{value[1]}"
        elif isinstance(value, dict) and {"min", "max"} <= set(value):
            value = f"{value['min']}-{value['max']}"
        m = _RANGE.search(_digits(value))  # "2000-2500", "2,000 to 2,500 words", "between 2000 and 2500"
        if not m:
            return value, "invalid"
        lo, hi = sorted((int(m.group(1)), int(m.group(2))))
        q = _digits(quote)
        ok = quote_found(quote, user_text) and str(lo) in q and str(hi) in q
        return f"{lo}-{hi}", (None if ok else "unsupported")
    if need.kind == "size":
        number, unit = parse_size(value)
        if number is None:
            return value, "invalid"
        if not quote_found(quote, user_text):
            return value, "unsupported"
        q_number, q_unit = parse_size(quote)
        if q_number != number:
            return value, "unsupported"
        if not q_unit:
            return f"{number:g}", "needs_unit"  # the number is yours, the unit isn't: ask
        return f"{number:g} {q_unit}", None
    if need.kind == "yesno":
        v = str(value).lower() in ("true", "yes", "1", "on")
        return v, (None if quote_found(quote, user_text) else "unsupported")
    # image, item and file: chosen in the interface, never from words alone
    return value, "unsupported"


def _question_for(need: Need, reason: str, guess=None) -> Question:
    text = need.question
    if reason == "needs_unit":
        text = f"{need.label}: is {guess} in mm, cm, m or inches?"
    return Question(key=need.key, text=text, kind=need.kind,
                    choices=[c.__dict__ for c in need.choices], guess=guess, reason=reason)


# ----------------------------------------------------------------- building and answering

def build_plan(template: Template, user_text: str, proposal: dict | None, question_level: str = "normal") -> Plan:
    """proposal is Gemma's answer: {"filled": {key: {"value": ..., "quote": ...}}, "suggestions": {key: value}}."""
    proposal = proposal or {}
    plan = Plan(template=template, user_text=user_text)
    filled = proposal.get("filled") or {}
    if not isinstance(filled, dict):
        filled = {}
    plan.suggestions = {k: v for k, v in (proposal.get("suggestions") or {}).items() if template.need(k)}
    plan.dropped = [k for k in filled if not template.need(k)]

    for need in template.needs:
        entry = filled.get(need.key)
        if need.kind in ("image", "item", "file"):
            entry = None   # a picture, library item or file is picked in the page, never guessed from words
            plan.suggestions.pop(need.key, None)
        if isinstance(entry, dict) and entry.get("value") not in (None, ""):
            value, problem = check_value(need, entry.get("value"), str(entry.get("quote", "")), user_text)
            if problem is None:
                plan.values[need.key] = Value(value, "stated", True, str(entry.get("quote", "")))
                continue
            if problem == "invalid":
                plan.questions.append(_question_for(need, "invalid"))
                continue
            plan.values[need.key] = Value(value, "guess", False, str(entry.get("quote", "")))
            plan.questions.append(_question_for(need, problem if problem == "needs_unit" else "guess", value))
            continue
        # nothing said about this need
        if not need.required and question_level != "more":
            if need.default is not None:
                plan.values[need.key] = Value(need.default, "default", True)
            continue
        # Gemma asks only when a wrong guess is costly (3D sizes, video length, heavy jobs); otherwise the usual
        # value is used and shown as a chip you can click to change (Home review, 23 Nov 2026)
        costly = need.costly or (template.weight == "heavy" and need.kind in ("number", "range", "choice"))
        usual = need.default
        if usual is None and need.kind == "choice" and need.choices:   # a choice with no set default: Gemma's pick,
            usual = plan.suggestions.get(need.key) or need.choices[0].value   # else the first (a real check: Home asked the style)
        if question_level != "more" and usual is not None and not costly:
            plan.values[need.key] = Value(usual, "default", True)
            continue
        plan.questions.append(_question_for(need, "missing", plan.suggestions.get(need.key)))
    return plan


def answer(plan: Plan, key: str, value) -> Plan:
    """Apply your answer to one question. YOU_CHOOSE lets Gemma decide that part."""
    need = plan.template.need(key)
    if need is None:
        raise KeyError(key)
    if value == YOU_CHOOSE:
        pick = plan.suggestions.get(key)
        if pick in (None, ""):
            pick = plan.values[key].value if key in plan.values else need.default
        if pick in (None, "") and need.choices:
            pick = need.choices[0].value
        if pick in (None, ""):
            raise ValueError("Gemma has no suggestion for this one yet")
        if need.kind == "size":
            number, unit = parse_size(pick)
            if number is None or unit is None:
                raise ValueError("Gemma can't pick the unit of a real size — choose mm, cm, m or inches")
            pick = f"{number:g} {unit}"
        plan.values[key] = Value(pick, "you_choose", True)
    else:
        if need.kind == "choice" and value not in [c.value for c in need.choices]:
            raise ValueError(f"{value!r} isn't one of the choices")
        if need.kind == "size":
            number, unit = parse_size(value)
            if number is None or unit is None:
                raise ValueError("Give the size with its unit, for example 80 cm")
            value = f"{number:g} {unit}"
        if need.kind == "range":
            m = _RANGE.search(_digits(value))
            if not m:
                raise ValueError("Give a range, for example 2500-3500")
            value = "-".join(str(n) for n in sorted((int(m.group(1)), int(m.group(2)))))
        if need.kind == "number":
            word = NUMBER_WORDS.get(str(value).strip().lower())
            try:
                num = float(_digits(value).replace(",", ".")) if word is None else float(word)
            except ValueError:
                raise ValueError("Give a number, for example 3") from None
            value = int(num) if num.is_integer() else num
        plan.values[key] = Value(value, "answered", True)
    plan.questions = [q for q in plan.questions if q.key != key]
    plan.approved = False  # any change needs a fresh yes
    return plan


def reopen(plan: Plan, key: str) -> Plan:
    """Change a settled answer: it becomes a question again, with the old value as the suggestion."""
    need = plan.template.need(key)
    if need is None:
        raise KeyError(key)
    old = plan.values.pop(key, None)
    plan.questions = [q for q in plan.questions if q.key != key]
    if old is not None and need.kind not in ("image", "item", "file"):
        plan.suggestions[key] = old.value
    plan.questions.insert(0, _question_for(need, "missing", plan.suggestions.get(key)))
    return plan


def confirm_guess(plan: Plan, key: str) -> Plan:
    """You accept Gemma's guess as it is."""
    v = plan.values.get(key)
    if not v:
        raise KeyError(key)
    return answer(plan, key, v.value)


def pick_template(user_text: str, gemma_choice: str | None, templates: dict[str, Template]) -> tuple[str | None, list[str]]:
    """Gemma picks the template; if it names one that doesn't exist, Vyru offers the closest few."""
    if gemma_choice in templates:
        return gemma_choice, []
    words = set(norm(user_text).split())
    scored = []
    for t in templates.values():
        vocab = set(norm(" ".join([t.name, t.description, *t.keywords])).split())
        score = len(words & vocab)
        if score:
            scored.append((score, t.id))
    scored.sort(key=lambda s: (-s[0], s[1]))
    return None, [tid for _, tid in scored[:4]]
