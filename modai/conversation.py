"""What was said in this terminal session, so a follow-up keeps its context across answers and models.

The local model sees the recent turns within a character budget that fits its
window. A short follow-up to a live answer ("peki Ankara?", "ya yarın?",
"peki euro?") is rewritten into a full question MODAI can answer from sources,
and the rewrite is shown, so nothing is inferred silently. The history lives in
memory only and survives a model switch: the next model continues the same
conversation.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

from modai import live

FOLLOW_UP_SECONDS = 1800  # a live answer older than this is no longer "the previous question"


@dataclass
class Turn:
    question: str
    answer: str
    kind: str  # chat · about · live · inspect · task
    model: str = ""  # the model that wrote the answer; empty when MODAI wrote it from facts or sources
    meta: dict = field(default_factory=dict)
    at: float = field(default_factory=time.time)


_LEAD = re.compile(r"^(?:(?:peki|ya|ve|bir\s+de|o\s+zaman|şimdi|what\s+about|how\s+about|and)\b[\s,]*)+", re.I)
_TIME = re.compile(r"\b(?:yarın\w*|bugün\w*|hafta\w*|\d{1,2}\s*(?:günlük|gün)\b|tomorrow|today|week\w*|"
                   r"\d{1,2}\s*-?days?)", re.I)
_LOCATIVE = re.compile(r"\w['’](?:da|de|ta|te|daki|deki)\b", re.I)
_CHATTER = re.compile(r"^(?:teşekkür\w*|sağ\s*ol\w*|tamam\w*|ok(?:ey)?\b|güzel|harika|süper|anladım|evet|"
                      r"hayır|thanks?|thank\s+you|great|nice|yes|no)\b", re.I)
_AMOUNT = re.compile(r"(?<![\w.,])\d+(?:[.,]\d+)?(?![\w%])")
# Words that are never a place: "peki neden?" asks why, not about a town called Neden, and
# "peki hangisi daha hızlı?" compares two things; it is not a village in Sumatra.
_NOT_PLACE = re.compile(r"^(?:ne\w{0,3}|niye|niçin|nasıl\w*|kim\w*|hangi\w*|hani|nere\w*|o|bu|şu|öyle|böyle|"
                        r"şöyle|sonra|önce|şimdi|daha|en|çok|az|bence|sence|belki|gerçekten|cidden|mesela|"
                        r"örneğin|sen|ben|biz|siz|onlar|why|how|what|who|which|where|when|then|more|less)$", re.I)


def _named_place(text):
    """A place is named with a locative ("Ankara'da") or a capital letter ("İzmir"), not by any leftover word."""
    words = live._WEATHER.sub(" ", text).split()
    return bool(_LOCATIVE.search(text) or any(word[:1].isupper() and not _NOT_PLACE.match(word) for word in words))


class Conversation:
    LIMIT = 12

    def __init__(self):
        self.turns: list[Turn] = []

    def add(self, question, answer, kind, model="", meta=None):
        self.turns.append(Turn(" ".join(str(question).split()), str(answer).strip()[:4000], kind, model,
                               dict(meta or {})))
        del self.turns[:-self.LIMIT]

    def clear(self):
        count = len(self.turns)
        self.turns.clear()
        return count

    @property
    def last(self):
        return self.turns[-1] if self.turns else None

    def previous_model(self):
        """The model that wrote the latest model answer, to notice a handover to another model."""
        return next((turn.model for turn in reversed(self.turns) if turn.model), "")

    def messages(self, budget, turns=6):
        """Recent turns as chat messages, newest kept first, within about `budget` characters."""
        chosen, room = [], budget
        for turn in reversed(self.turns[-turns:]):
            answer = turn.answer
            if len(turn.question) + len(answer) > room:
                answer = answer[:max(0, min(room - len(turn.question), budget // 2))].rstrip()
                if len(answer) < 80:
                    break
                answer += " …"
            chosen.append(turn if answer == turn.answer else Turn(turn.question, answer, turn.kind))
            room -= len(turn.question) + len(answer)
        rows = []
        for turn in reversed(chosen):
            rows += [{"role": "user", "content": turn.question}, {"role": "assistant", "content": turn.answer}]
        return rows

    def followup(self, text):
        """(question, kind) for a short follow-up to the previous live answer, or None."""
        last = self.last
        if not last or last.kind != "live" or time.time() - last.at > FOLLOW_UP_SECONDS:
            return None
        text = " ".join(str(text).split())
        if len(text.split()) > 6 or _CHATTER.match(text):
            return None
        lead = _LEAD.match(text)
        rest = text[lead.end():].strip(" ?!.,") if lead else text.strip(" ?!.,")
        if not rest or _CHATTER.match(rest):
            return None
        own, kind = live.live_kind(rest), last.meta.get("kind")
        if kind == "weather" and own in (None, "weather"):
            place, days = live.weather_request(rest)
            timed, words = bool(_TIME.search(rest)), place.split()
            if own == "weather":
                # "şemsiye almalı mıyım?" names no place: it asks about the same one. Only the place and
                # the days reach the geocoder, never the other words of the question.
                if _named_place(rest):
                    return None
                return f"{last.meta['query']} {days if timed else last.meta['days']} günlük hava durumu", "weather"
            if len(words) > 2 or any("." in word or _NOT_PLACE.match(word) for word in words):
                return None
            # A place is named with a capital or a locative ("İzmir", "Ankara'da"), or as the single
            # word after "peki"/"ya" ("peki ankara?"). "ya yarın?" keeps the previous place.
            single = lead and len(rest.split()) == 1 and len(place) >= 4
            if words and not (_named_place(rest) or single):
                return None
            if not (words or timed):
                return None
            return f"{place or last.meta['query']} {days if timed else last.meta['days']} günlük hava durumu", "weather"
        if kind == "fx" and own is None:
            currencies, amount = live._currencies(rest), _AMOUNT.search(rest)
            if not currencies and not (amount and lead):
                return None
            base = currencies[0] if currencies else last.meta["base"]
            quotes = currencies[1:] or [code for code in last.meta["quotes"] if code != base]
            if not quotes:
                quotes = [last.meta["base"]] if last.meta["base"] != base else ["USD" if base != "USD" else "EUR"]
            return f"{amount.group(0) if amount else 1} {base} {' '.join(quotes)} kaç", "fx"
        return None


def conversation(agent):
    """The session's conversation, created on first use and kept across model switches."""
    current = getattr(agent, "conversation", None)
    if not isinstance(current, Conversation):
        current = Conversation()
        agent.conversation = current
    return current
