from __future__ import annotations

import re
import hashlib
import json
import os
import stat
from dataclasses import dataclass, field
from pathlib import Path

from modai.security import redact


FILE = re.compile(r"(?<![\w./-])((?:[\w.-]+/)*[\w.-]+\.(?:html?|css|m?js|cjs|jsx|tsx|py|json|md|svg|png|jpe?g|webp|ico|toml|ya?ml))(?![\w-]|\.[\w.-])", re.I)


@dataclass(slots=True)
class ArtifactContract:
    files: list[str] = field(default_factory=list)
    static_site: bool = False
    browser_quality: bool = False
    # Files the task only reads ("README.md dosyasını oku ve index.html oluştur").
    # They are evidence for the deliverable, never the deliverable itself.
    sources: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, object]:
        return {"files": self.files, "static_site": self.static_site,
                "browser_quality": self.browser_quality, "sources": self.sources}


_POSSESSIVE = re.compile(r"(?:[ıiuü]n[ıiuü]|s[ıiuü]n[ıiuü]|ler[ıi]n[ıi]|lar[ıi]n[ıi])$", re.I)
_SOURCE_TYPES = re.compile(r"\.(?:md|txt|json|ya?ml|toml|csv|svg|png|jpe?g|webp|ico)$", re.I)
_CLAUSE = re.compile(r"[.;:!?\n]|,\s|\s(?:ve|and|then|sonra|ardından)\s", re.I)
_READ_AFTER = re.compile(
    r"^(?:'?\w{0,4}\s+)?(?:dosyas[ıi]n[ıi]|dosyas[ıi]ndaki|içeriğini|metnini|bilgilerini|file|content)?\s*"
    r"(?:\w+\s+){0,2}?(?:oku(?:yarak|yup|n)?|incele(?:yerek|yip)?|baz\s+al|temel\s+al|kaynak\s+(?:olarak|al)|"
    r"göre|kullanarak|referans)\b", re.I)
_READ_BEFORE = re.compile(
    r"\b(?:read|reading|inspect|study|review|summari[sz]e|based\s+on|according\s+to|using|from|"
    r"described\s+in|in\s+the)\s+(?:the\s+)?(?:file\s+)?$", re.I)
_WRITE = re.compile(
    r"\b(?:güncelle|düzenle|değiştir|düzelt|ekle|oluştur|yeniden\s+yaz|yaz(?:ın|)\b|sil|"
    r"update|edit|modify|fix|change|append|rewrite|create|write|replace|add|overwrite|rename|delete)\w*", re.I)
_PRONOUN_WRITE = re.compile(
    r"\b(?:update|edit|modify|fix|change|rewrite|overwrite|improve)\s+(?:it|them|this|that)\b|"
    r"\b(?:onu|bunu|onları|ayrıca\s+onu)\s+(?:da\s+)?(?:güncelle|düzenle|değiştir|düzelt|iyileştir)", re.I)


def source_files(task: str) -> list[str]:
    """Return files mentioned only as reading material within their own clause.

    Conservative by design: any nearby write verb, or a pronoun that could refer
    back to the file ("read README.md, then update it"), keeps it a target.
    """
    if _PRONOUN_WRITE.search(task):
        return []
    matches = list(FILE.finditer(task))
    reading: set[str] = set()
    writing: set[str] = set()
    for index, match in enumerate(matches):
        path = match.group(1).lstrip("./")
        if not _SOURCE_TYPES.search(path):
            # Code the task asks to inspect is usually the code it must change.
            continue
        end = matches[index + 1].start() if index + 1 < len(matches) else len(task)
        after = task[match.end():end]
        cut = _CLAUSE.search(after)
        if cut:
            # "README.md'yi oku ve güncelle" / "... and fix its typos": a verb
            # opening the next clause, or a possessive object, still refers to
            # this file. In "read README.md, then create index.html" or "... ve
            # notes.txt oluştur" the verb has its own object.
            words = after[cut.end():].split()
            refers_back = bool(words) and (
                bool(_WRITE.match(words[0]))
                or ((words[0].casefold() in {"its", "their"} or _POSSESSIVE.search(words[0]))
                    and bool(_WRITE.search(" ".join(words[:3])))))
            if refers_back:
                writing.add(path)
                continue
            after = after[:cut.start()]
        start = matches[index - 1].end() if index else 0
        before = task[start:match.start()]
        clauses = list(_CLAUSE.finditer(before))
        before = before[clauses[-1].end():] if clauses else before
        if _WRITE.search(after) or _WRITE.search(before):
            writing.add(path)
        elif _READ_AFTER.search(after.strip()) or _READ_BEFORE.search(before):
            reading.add(path)
    return sorted(reading - writing)


@dataclass(slots=True)
class AcceptanceRequirement:
    id: str
    source: str
    statement: str
    count: int | None = None

    def as_dict(self) -> dict[str, object]:
        return {"id": self.id, "source": self.source, "statement": self.statement,
                "count": self.count}


@dataclass(slots=True)
class AcceptanceContract:
    requirements: list[AcceptanceRequirement] = field(default_factory=list)
    source_hash: str = ""

    def as_dict(self) -> dict[str, object]:
        return {"requirements": [item.as_dict() for item in self.requirements],
                "source_hash": self.source_hash}


_BUILD = re.compile(r"\b(?:build|create|implement|make|fix|repair|develop|write|oluştur|yap|uygula|düzelt|geliştir|yaz)\w*\b", re.I)
_README = re.compile(r"(?<![\w/])README\.md\b", re.I)
_SPECS: tuple[tuple[str, str], ...] = (
    ("semantic_html", r"semantic\s+html|semantik\s+html"),
    ("navigation", r"\bnavigat(?:ion|e)\b|\bnav\b|gezinme|menü"),
    ("hero", r"\bhero\b|kahraman\s+bölüm"),
    ("feature_cards", r"feature\s+cards?|özellik\s+kartlar[ıi]?"),
    ("cta", r"\bCTA\b|call.to.action|eylem\s+çağrıs[ıi]"),
    ("internal_css", r"internal\s+CSS|inline\s+CSS|dahili\s+CSS|iç\s+CSS"),
    ("no_external_assets", r"no\s+external\s+assets?|without\s+external\s+assets?|harici\s+(?:varlık|asset|kaynak)\s+(?:yok|kullanma)"),
    ("responsive", r"responsive|duyarlı\s+tasarım|mobil\s+uyumlu"),
    ("index_html", r"\bindex\.html\b"),
)


def acceptance_contract(task: str, workspace: Path | None = None) -> AcceptanceContract:
    """Extract only supported, testable requirements from an explicit task/source.

    README is untrusted task data, never policy. No arbitrary instructions or
    executable test commands are imported from it.
    """
    sources = [("task", task[:6000])]
    if workspace is not None and _README.search(task) and _BUILD.search(task):
        candidate = workspace / "README.md"
        try:
            if not candidate.is_symlink():
                descriptor = os.open(candidate, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
                try:
                    metadata = os.fstat(descriptor)
                    if stat.S_ISREG(metadata.st_mode) and metadata.st_size <= 65536:
                        sources.append(("README.md", os.read(descriptor, 16000).decode("utf-8", errors="replace")))
                finally:
                    os.close(descriptor)
        except (OSError, UnicodeError):
            pass
    found: dict[str, AcceptanceRequirement] = {}
    for source, content in sources:
        for line in content.splitlines()[:100]:
            statement = line.strip().lstrip("-*># ")[:240]
            if not statement:
                continue
            for identifier, expression in _SPECS:
                match_requirement = re.search(expression, statement, re.I)
                if identifier in found or match_requirement is None:
                    continue
                if identifier != "no_external_assets":
                    before = statement[max(0, match_requirement.start() - 45):match_requirement.start()]
                    after = statement[match_requirement.end():match_requirement.end() + 28]
                    if (re.search(r"(?:do not|don't|avoid|without|no|ekleme|kullanma)\s+(?:\w+\s+){0,3}$", before, re.I)
                            or re.search(r"\b(?:is not required|optional|gerekli değil)\b", after, re.I)):
                        continue
                count = None
                if identifier == "feature_cards":
                    match = re.search(r"\b(\d{1,2}|one|two|three|four|bir|iki|üç|dört)\s+(?:\w+\s+){0,2}(?:feature\s+cards?|özellik\s+kartlar[ıi]?)", statement, re.I)
                    if match:
                        count = {"one": 1, "two": 2, "three": 3, "four": 4,
                                 "bir": 1, "iki": 2, "üç": 3, "dört": 4}.get(match.group(1).casefold())
                        if count is None and match.group(1).isdigit():
                            count = int(match.group(1))
                found[identifier] = AcceptanceRequirement(identifier, source, redact(statement), count)
    # A generic mention of README is not an instruction to implement its entire content.
    if not _BUILD.search(task):
        found = {key: value for key, value in found.items() if value.source == "task"}
    requirements = list(found.values())
    digest = hashlib.sha256(json.dumps(
        [(item.id, item.source, item.statement, item.count) for item in requirements],
        ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    return AcceptanceContract(requirements, digest)


def infer_contract(task: str, workspace: Path | None = None) -> ArtifactContract:
    folded = task.casefold()
    sources = source_files(task)
    files = sorted({match.group(1).lstrip("./") for match in FILE.finditer(task)} - set(sources))
    static = any(marker in folded for marker in (
        "landing page", "landpage", "website", "web site", "web sitesi", "websitesi", "web sayfas",
        "internet sitesi", "internet sayfas", "tanıtım sitesi", "tanıtım sayfas", "html sayfa",
        "static site", "statik site", "responsive", "index.html",
    ))
    if static and not any(path.endswith((".html", ".htm")) for path in files):
        files.insert(0, "index.html")
    if workspace is not None:
        acceptance = acceptance_contract(task, workspace)
        if any(item.id in {"index_html", "semantic_html", "navigation", "hero", "feature_cards", "cta", "internal_css", "responsive"}
               and item.source == "README.md" for item in acceptance.requirements):
            static = True
            if "index.html" not in files:
                files.insert(0, "index.html")
    return ArtifactContract(files, static, static, [path for path in sources if path not in files])


# "Create hello.txt containing the line: Hello from MODAI" names one file and its exact text.
# MODAI can check that itself, so a small model that keeps working after the goal is met
# (observed: Qwen2.5-Coder 1.5B rewrote hello.txt twice, then tried to replace index.html)
# is stopped with the work verified instead of reported as a loop.
_Q = "[\"'“‘`]"
_LITERAL_GOALS = (
    # The text must be marked as literal: a noun such as "the line:", "that says", or quotes.
    re.compile(r"^(?:please\s+)?(?:create|write|make|add)\s+(?:a\s+|the\s+|new\s+)*(?:file\s+)?(?P<path>[\w./-]+\.\w{1,8})\s+"
               r"(?:(?:containing|with|that\s+contains)\s+(?:just\s+|only\s+|exactly\s+)?(?:the\s+|a\s+)?(?:single\s+)?"
               r"(?:text|line|content|contents|sentence|words?)\s*:?\s*|that\s+says\s*:?\s*|(?:containing|with)\s+(?=" + _Q + r"))"
               r"(?P<text>.+?)\s*$", re.I),
    re.compile(r"^(?P<path>[\w./-]+\.\w{1,8})\s+(?:adlı\s+|isimli\s+)?(?:bir\s+)?(?:dosya(?:sı|yı)?\s+)?(?:oluştur|yarat|yaz)\w*"
               r"(?:\s+ve)?\s+içine\s+(?:şu\s+(?:satırı|metni|yazıyı)\s*:?\s*|(?=" + _Q + r"))(?P<text>.+?)\s+(?:yaz|ekle)\w*\W*$",
               re.I),
    re.compile(r"^(?P<path>[\w./-]+\.\w{1,8})\s+(?:adlı\s+|isimli\s+)?(?:bir\s+)?(?:dosya(?:sı|yı)?\s+)?(?:oluştur|yarat)\w*"
               r"(?:\s+ve)?\s+içine\s+şu\s+(?:satırı|metni|yazıyı)\s+(?:yaz|ekle)\w*\s*:\s*(?P<text>.+?)\s*$", re.I),
    re.compile(r"^içeriği\s*:?\s*(?=" + _Q + r")(?P<text>.+?)\s+olan\s+(?:bir\s+)?(?P<path>[\w./-]+\.\w{1,8})\s+"
               r"(?:dosyası\s+)?(?:oluştur|yarat|yaz)\w*\W*$", re.I),
)


def literal_goal(task: str) -> tuple[str, str] | None:
    """(path, text) when the whole task is to create one named file holding an exact text, else None."""
    text = " ".join(str(task).split())
    if len(text) > 400 or "\n" in str(task).strip():
        return None
    for pattern in _LITERAL_GOALS:
        match = pattern.match(text)
        if match:
            path, literal = match.group("path").lstrip("./"), match.group("text").strip()
            literal = literal.rstrip(".") if literal.count(".") == 1 and literal.endswith(".") else literal
            if len(literal) >= 2 and literal[0] == literal[-1] and literal[0] in "\"'`“”‘’":
                literal = literal[1:-1]
            literal = literal.strip("“”‘’").strip()
            if literal and ".." not in path and not path.startswith("/"):
                return path, literal
    return None


def literal_goal_met(workspace: Path, goal: tuple[str, str] | None) -> bool:
    if not goal:
        return False
    path = (workspace / goal[0]).resolve()
    try:
        path.relative_to(workspace.resolve())
        return path.is_file() and goal[1] in path.read_text(encoding="utf-8", errors="replace")
    except (OSError, ValueError):
        return False

