"""Rank discrete operations using Compact's echoed Metal vocabulary. No source tokens."""
import hashlib
from pathlib import Path
import re

from modai.orchestration.scheduler import InferencePaused


VERSION = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


class OperationGuide:
    def __init__(self, vocabulary, menus):
        self.vocabulary, self.menus = vocabulary, menus
        self.reset([], False)

    def option(self, step, token):
        try:
            raw = self.vocabulary.token(token)
        except (KeyError, ValueError):
            return None
        if not re.fullmatch(rb" ?[a-zA-Z0-9]+", raw):
            return None
        word = raw.strip().decode("ascii").lower()
        for index, name in enumerate(self.menus[step]):
            if word in (name, chr(97 + index), str(index + 1)):
                return name
        return None

    def reset(self, prefix, fenced, *, concise=False):
        self.confirmed = False
        self.ids, self.choices, self.ranks = [], [], []
        if len(prefix) >= len(self.menus):
            raise InferencePaused("Invalid operation checkpoint length")
        for step, token in enumerate(prefix):
            name = self.option(step, token)
            if not name:
                raise InferencePaused("Invalid operation checkpoint token")
            self.ids.append(token)
            self.choices.append(name)
            # Only the winner survived a cold restart. Do not infer missing ranks.
            self.ranks.append({name: None})

    def choose(self, ranked):
        step = len(self.ids)
        if step >= len(self.menus):
            return -1
        scores = {}
        for rank, token in enumerate(ranked):
            name = self.option(step, token)
            if name:
                scores.setdefault(name, rank)
            if len(scores) == len(self.menus[step]):
                break
        if not scores:
            return -1
        name = next(iter(scores))
        self.choices.append(name)
        self.ids.append(ranked[scores[name]])
        self.ranks.append(scores)
        return scores[name]

    def complete(self, outputs):
        self.confirmed = len(outputs) == len(self.menus) and self.ids == outputs
        return self.confirmed

    def stats(self):
        return dict(operations=self.choices, ranks=self.ranks)
