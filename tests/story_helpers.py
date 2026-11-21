"""Small helpers for the writing tests (no tests here)."""


class FakeGemma:
    """Answers every JSON question with the same made-up answer."""

    def __init__(self, answer):
        self.answer = answer
        self.calls = 0

    def json(self, msgs, schema, *a, **k):
        self.calls += 1
        return self.answer

    def text(self, msgs, *a, **k):
        self.calls += 1
        return "Made-up prose."
