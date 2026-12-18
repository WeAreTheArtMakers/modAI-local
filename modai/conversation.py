"""What was said in this terminal session, so a follow-up keeps its context across answers and models.

The local model sees the recent turns within a character budget that fits its
window. A short follow-up to a live answer ("peki Ankara?", "ya yarın?",
"peki euro?") is rewritten into a full question MODAI can answer from sources,
and the rewrite is shown, so nothing is inferred silently. The history survives
a model switch: the next model continues the same conversation.

The conversation belongs to a folder. It lives in memory unless the user types
/hatırla aç (/keep on) in that folder; from then on it is kept, redacted, in
one owner-only file and restored when MODAI opens the folder again.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from modai import live
from modai.security import redact, secure_atomic_text

FOLLOW_UP_SECONDS = 1800  # a live answer older than this is no longer "the previous question"
KEEP_SECONDS = 30 * 86400  # a remembered conversation older than this is not restored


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


# "bu bilgileri modelden okumadın, neden?", "bu yanıt nereden geldi?", "why didn't you use the model?"
# MODAI knows where each answer came from; a model asked the same thing can only guess.
_SOURCE_NOUN = re.compile(r"\b(?:model\w*|llm|yapay\s+zek[aâ]\w*|kaynağ\w*|kaynak\w*|nere(?:den|dn)|nerden|"
                          r"source\w*|where\b.*\bfrom)\b", re.I)
_SOURCE_ASK = re.compile(r"\b(?:neden|niye|niçin|sebeb\w*|nedeni|nasıl|nere(?:den|dn)|nerden|why|how|where)\b"
                         r"|\b\w+m(?:[ae]d[ıi]\w*|[ıiuü]yor\w*)\b|\b(?:did\s+not|didn'?t|not\s+use)\b", re.I)
_SOURCE_REF = re.compile(r"\b(?:bu|bunu|bunun|bunlar\w*|şu|şunu|onu|onun|yanıt\w*|cevab?\w*|bilgi\w*|söyledi\w*|"
                         r"verdiğ\w*|this|that|it|answer|reply|info\w*)\b", re.I)
_CONTINUE = re.compile(r"^(?:devam(?:\s+et\w*)?|devamı(?:nı)?(?:\s+\w+)?|sürdür\w*|kaldığın\s+yerden(?:\s+devam\s+et\w*)?|"
                       r"continue|go\s+on|keep\s+going)\W*$", re.I)


def _named_place(text):
    """A place is named with a locative ("Ankara'da") or a capital letter ("İzmir"), not by any leftover word."""
    words = live._WEATHER.sub(" ", text).split()
    return bool(_LOCATIVE.search(text) or any(word[:1].isupper() and not _NOT_PLACE.match(word) for word in words))


class ConversationStore:
    """One owner-only file per folder, written only after the user turns remembering on there."""

    def __init__(self, root):
        self.root = Path(root)

    def path(self, workspace):
        key = hashlib.sha256(str(Path(workspace).resolve()).encode("utf-8")).hexdigest()[:24]
        return self.root / f"{key}.json"

    def enabled(self, workspace):
        path = self.path(workspace)
        return path.is_file() and not path.is_symlink()

    def load(self, workspace):
        """[Turn] saved for this folder, newest last; [] when nothing usable is stored."""
        if not self.enabled(workspace):
            return []
        try:
            data = json.loads(self.path(workspace).read_text(encoding="utf-8"))
            if data.get("workspace") != str(Path(workspace).resolve()):
                return []  # a hash collision or a moved file: never show another folder's talk
            turns = [Turn(**{key: row[key] for key in ("question", "answer", "kind", "model", "meta", "at")})
                     for row in data.get("turns", [])]
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return []
        return [turn for turn in turns if time.time() - turn.at < KEEP_SECONDS][-Conversation.LIMIT:]

    def save(self, workspace, turns):
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self.root, 0o700)
        path = self.path(workspace)
        if path.is_symlink():
            raise OSError(f"{path} is a link; the conversation was not saved")
        rows = [{**asdict(turn), "question": redact(turn.question), "answer": redact(turn.answer)}
                for turn in turns]
        secure_atomic_text(path, json.dumps({"workspace": str(Path(workspace).resolve()), "turns": rows},
                                            ensure_ascii=False))

    def forget(self, workspace):
        path = self.path(workspace)
        if path.is_file() or path.is_symlink():
            path.unlink()
            return True
        return False


class Conversation:
    LIMIT = 12

    def __init__(self, workspace=None, store=None):
        self.turns: list[Turn] = []
        self.workspace, self.store = workspace, store
        self.restored = 0  # turns brought back from an earlier session, announced once
        self.offered = False  # whether /hatırla aç was suggested in this session
        if store is not None and workspace is not None:
            self.turns = store.load(workspace)
            self.restored = len(self.turns)

    @property
    def remembering(self):
        return bool(self.store is not None and self.workspace is not None and self.store.enabled(self.workspace))

    def remember(self, enabled):
        """Turn remembering on (saving the current turns) or off (deleting the file). Returns the new state."""
        if self.store is None or self.workspace is None:
            return False
        if enabled:
            self.store.save(self.workspace, self.turns)
            return True
        self.store.forget(self.workspace)
        return False

    def _persist(self):
        if self.remembering:
            try:
                self.store.save(self.workspace, self.turns)
            except OSError:
                pass  # the conversation continues in memory; the next turn tries again

    def add(self, question, answer, kind, model="", meta=None):
        self.turns.append(Turn(" ".join(str(question).split()), str(answer).strip()[:4000], kind, model,
                               dict(meta or {})))
        del self.turns[:-self.LIMIT]
        self._persist()

    def clear(self):
        count = len(self.turns)
        self.turns.clear()
        self.restored = 0
        self._persist()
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
        # MODAI's own explanations of where an answer came from are not part of the subject.
        recent = [turn for turn in self.turns if turn.meta.get("kind") != "source"]
        for turn in reversed(recent[-turns:]):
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

    def asks_source(self, text):
        """The previous turn when `text` asks where its answer came from or why no model was used."""
        last, text = self.last, " ".join(str(text).split())
        if not last or time.time() - last.at > FOLLOW_UP_SECONDS or len(text.split()) > 14:
            return None
        if not (_SOURCE_NOUN.search(text) and _SOURCE_ASK.search(text)):
            return None
        # "neden model kullanılmadı?" right after an answer without a model refers to it; otherwise the
        # question must point at the answer ("bu bilgi", "this answer").
        return last if (_SOURCE_REF.search(text) or not last.model) else None

    def continues(self, text):
        """The previous turn when `text` only asks for the rest of an answer cut at its length limit."""
        last = self.last
        if last and last.meta.get("truncated") and _CONTINUE.match(" ".join(str(text).split())):
            return last
        return None

    def followup(self, text, language="tr"):
        """(question, kind) for a short follow-up to the previous live answer, or None.

        The rewrite is shown to the user, so it is phrased in the interface language."""
        forecast = (lambda place, days: f"{place} {days}-day weather forecast") if language == "en" else \
            (lambda place, days: f"{place} {days} günlük hava durumu")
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
        if not lead and own is None and len(rest.split()) > 3:
            # A whole question, not a fragment: "what is a list in Python?" after a forecast was read as a
            # place called "list Python". Follow-ups are short ("Ankara?", "ya yarın?") or start with a lead.
            return None
        if kind == "weather" and own in (None, "weather"):
            place, days = live.weather_request(rest)
            timed, words = bool(_TIME.search(rest)), place.split()
            if own == "weather":
                # "şemsiye almalı mıyım?" names no place: it asks about the same one. Only the place and
                # the days reach the geocoder, never the other words of the question.
                if _named_place(rest):
                    return None
                return forecast(last.meta['query'], days if timed else last.meta['days']), "weather"
            if len(words) > 2 or any("." in word or _NOT_PLACE.match(word) for word in words):
                return None
            # A place is named with a capital or a locative ("İzmir", "Ankara'da"), or as the single
            # word after "peki"/"ya" ("peki ankara?"). "ya yarın?" keeps the previous place.
            single = lead and len(rest.split()) == 1 and len(place) >= 4
            if words and not (_named_place(rest) or single):
                return None
            if not (words or timed):
                return None
            return forecast(place or last.meta['query'], days if timed else last.meta['days']), "weather"
        if kind == "fx" and own is None:
            currencies, amount = live._currencies(rest), _AMOUNT.search(rest)
            if not currencies and not (amount and lead):
                return None
            base = currencies[0] if currencies else last.meta["base"]
            quotes = currencies[1:] or [code for code in last.meta["quotes"] if code != base]
            if not quotes:
                quotes = [last.meta["base"]] if last.meta["base"] != base else ["USD" if base != "USD" else "EUR"]
            figure = amount.group(0) if amount else 1
            return (f"{figure} {base} in {' '.join(quotes)}" if language == "en"
                    else f"{figure} {base} {' '.join(quotes)} kaç"), "fx"
        return None


def conversation(agent):
    """This folder's conversation, created on first use and kept across model switches.

    Changing folders starts that folder's conversation (restored if remembered there)."""
    from runtime_context import get_workspace
    workspace = str(Path(get_workspace()).resolve())
    current = getattr(agent, "conversation", None)
    if not isinstance(current, Conversation) or (current.workspace not in (None, workspace)):
        root = getattr(agent, "conversation_root", None)
        if root is None:
            from config import DATA_ROOT
            root = DATA_ROOT / "memory" / "conversations"
        current = Conversation(workspace, ConversationStore(root))
        agent.conversation = current
    return current
