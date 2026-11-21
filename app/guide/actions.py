"""The fixed list of actions. Buttons and Gemma go through the same list, so
an invented tool name (Gemma's known quirk) is caught and never run."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

PARAM_TYPES = {"text": str, "number": (int, float), "id": str, "yesno": bool, "choice": str}


class InventedAction(LookupError):
    def __init__(self, name: str, close: list[str]):
        super().__init__(f"No action called {name!r}")
        self.name, self.close = name, close


class BadParams(ValueError):
    pass


@dataclass
class Action:
    name: str
    help: str
    params: dict[str, str]                       # name -> type
    handler: Callable | None = None
    undo: Callable | None = None                 # returns the inverse call, or None
    choices: dict[str, tuple] = field(default_factory=dict)
    optional: tuple = ()
    confirm: bool = False                        # needs a yes before it runs (deletes, long renders)


class ActionList:
    def __init__(self):
        self.actions: dict[str, Action] = {}

    def add(self, action: Action) -> Action:
        if action.name in self.actions:
            raise ValueError(f"duplicate action {action.name}")
        self.actions[action.name] = action
        return action

    def validate(self, call: dict) -> tuple[Action, dict]:
        if not isinstance(call, dict) or not isinstance(call.get("action"), str):
            raise BadParams("An action call needs an 'action' name.")
        name = call["action"]
        action = self.actions.get(name)
        if not action:
            raise InventedAction(name, self.closest(name))
        params = call.get("params") or {}
        if not isinstance(params, dict):
            raise BadParams("params must be an object")
        extra = set(params) - set(action.params)
        if extra:
            raise BadParams(f"{name} has no setting(s): {', '.join(sorted(extra))}")
        for key, kind in action.params.items():
            if key not in params:
                if key in action.optional:
                    continue
                raise BadParams(f"{name} needs {key}")
            if not isinstance(params[key], PARAM_TYPES[kind]) or (kind == "number" and isinstance(params[key], bool)):
                raise BadParams(f"{name}: {key} must be {kind}")
            if kind == "choice" and params[key] not in action.choices.get(key, ()):
                raise BadParams(f"{name}: {key} must be one of {action.choices.get(key)}")
        return action, params

    def closest(self, name: str, n: int = 3) -> list[str]:
        words = set(name.lower().replace("-", "_").split("_"))
        scored = sorted(self.actions, key=lambda a: -len(words & set(a.split("_"))))
        return [a for a in scored[:n] if words & set(a.split("_"))]

    def run(self, call: dict, history=None, scope: str = "global", confirmed: bool = False):
        action, params = self.validate(call)
        if action.confirm and not confirmed:
            return {"needs_confirm": True, "action": action.name, "params": params}
        if not action.handler:
            raise NotImplementedError(f"{action.name} isn't built yet")
        inverse = action.undo(params) if action.undo else None
        result = action.handler(**params)
        if history is not None and inverse is not None:
            history.record(scope, action.name, params, inverse)
        return result

    def describe(self) -> list[dict]:
        return [{"name": a.name, "help": a.help, "params": a.params, "confirm": a.confirm}
                for a in sorted(self.actions.values(), key=lambda a: a.name)]
