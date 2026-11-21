"""Quality checks: measuring tools first (blur, stray text, people and object
count, prompt match, character match), then Gemma for the story side (built
with Writing), then you. A failed picture is redrawn automatically with a new
seed and words aimed at what failed, up to the "Automatic redraws" setting;
what still fails goes to the review tray with its reasons.
"""
from .marks import Marks, family
from .models import ModelMissing, ModelStore
from .run import CHECK_ORDER, LATER, Request, badness, check_image, fixes_for, plain

__all__ = ["CHECK_ORDER", "LATER", "Marks", "ModelMissing", "ModelStore", "Request", "badness", "check_image",
           "family", "fixes_for", "plain"]
