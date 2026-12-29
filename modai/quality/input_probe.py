"""Wrong inputs that do not come from the model that wrote the code.

Observed (Qwen4 35B 4-bit, closing holes in an invoice service): the task said that wrong input gets a 4xx answer. The
model wrote 14 checks of its own, all for holes it had already thought of, and none with wrong input. A second pass in
a fresh session missed the same two holes.

The existing tests of the project are repeated in one disposable copy. At one call of a test into the project ONE field
of the data is replaced, the answer of that call is recorded and the test is stopped. So the state is always real, and
only calls that succeed unchanged are used. Nothing here executes text of the model.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

LIMIT_SECONDS = 45
_DEMAND = re.compile(
    r"\b(?:wrong|invalid|malformed|bad|incorrect|faulty|unexpected)\s+(?:\w+\s+)?(?:input|inputs|value|values|data|type|types|"
    r"request|requests|body|bodies|field|fields|number|numbers|amount|amounts)\b|"
    r"\b(?:validate|reject|refuse)\w*\b[^.]*\b(?:input|value|field|type|data|request|body|payload)|"
    r"\b(?:yanlış|geçersiz|hatalı|bozuk|eksik)\s+(?:\w+\s+)?(?:girdi|giriş|değer|veri|istek|alan|sayı|tutar)", re.I)

# Other wordings: a fault of the input and the way it is answered in one sentence. 401, 403 and 404 are about who asks and what
# exists, not about the kind of a value.
_FAULT = re.compile(r"\b(?:invalid|malformed|wrong|bad|incorrect\w*|missing|empty|unknown|impossible|unsupported|negative|non-?\w+|not an?|"
                    r"outside|out of range|geçersiz|yanlış|hatalı|bozuk|eksik|boş|negatif)\b", re.I)
_ANSWER = re.compile(r"\b(?:400|422|4xx|bad request|(?:Value|Type|Key)Error)\b|\b(?:reject|refus|rais)\w*|\breddedil\w*|"
                     r"\berror (?:message|response|answer|status)\b|\bhata (?:mesajı|kodu|döner|ver)", re.I)


def demand(task: str) -> str:
    """The sentence of the task that asks for wrong input to be refused, or an empty text."""
    for sentence in re.split(r"(?<=[.!?;])\s+|\n+", task):
        if _DEMAND.search(sentence) or _FAULT.search(sentence) and _ANSWER.search(sentence):
            return " ".join(sentence.split())[:240]
    return ""


def probe(workspace, task: str, seconds: int = LIMIT_SECONDS) -> dict:
    """{"failures": [...], "notes": [...], "cases": n} for a Python project with pytest tests; empty when it does not apply."""
    workspace = Path(workspace).resolve()
    empty = {"failures": [], "notes": [], "cases": 0}
    skip = {".git", ".venv", "venv", "node_modules", ".modai", ".run", "__pycache__", ".pytest_cache"}
    tests = [p for p in workspace.rglob("test_*.py") if not skip & set(p.relative_to(workspace).parts)]
    if not tests or len(tests) > 60:
        return empty
    with tempfile.TemporaryDirectory(prefix="modai-probe-") as folder:
        copy, report = Path(folder).resolve() / "project", Path(folder).resolve() / "report.json"
        try:
            shutil.copytree(workspace, copy, symlinks=True, ignore=shutil.ignore_patterns(*skip))
        except (OSError, shutil.Error):
            return empty
        env = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "TMPDIR", "LANG")}
        env.update(PYTHONDONTWRITEBYTECODE="1", MODAI_PROBE_REPORT=str(report), MODAI_PROBE_ROOT=str(copy),
                   MODAI_PROBE_SECONDS=str(max(5, seconds - 10)),
                   PYTHONPATH=os.pathsep.join([str(Path(__file__).resolve().parent), str(copy)]))
        try:
            subprocess.run([sys.executable, "-m", "pytest", "-q", "-x", "-p", "probe_plugin", "-p", "no:cacheprovider"],
                           cwd=copy, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=seconds)
        except subprocess.TimeoutExpired:
            pass
        try:
            found = json.loads(report.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return empty
    sentence, result = demand(task), {**empty, "cases": found["cases"]}
    for item in found["findings"]:
        if item["kind"] == "accepted" and not sentence:
            continue
        if any(re.search(rf"\b{name}\b", task) for name in item.get("names", ())):
            continue  # the task itself names this error as the answer
        what = (f"{item['error']} leaves the program at {item['place']}" if item["place"] else item["error"]
                ) if item["kind"] == "crash" else f"it is accepted with {item['status']}"
        text = f"{item['call']} with {item['field']}: {what}. Seen twice, starting from {item['test']}; the unchanged call succeeds."
        if item["more"]:
            text += f" The same happens for: {', '.join(item['more'])}."
        if sentence:
            text += f" The task says: \"{sentence}\""
        result["failures" if sentence else "notes"].append(text)
    return result
