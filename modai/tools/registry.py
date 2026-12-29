from __future__ import annotations

import json
import hashlib
import difflib
from pathlib import Path, PureWindowsPath
from typing import Any
from modai.security import redact_code, redact_data, writes_mask

from modai.core.evidence import SharedEvidenceCache
from .coding import MODEL_WRITE_MAX_CHARS, CodingTools


SCHEMAS = [
    {"type": "function", "function": {"name": "read", "description": "Read a targeted line range from a UTF-8 file.", "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "start_line": {"type": "integer"}, "end_line": {"type": "integer"}}, "required": ["path"]}}},
    {"type": "function", "function": {"name": "ls", "description": "List a bounded project tree.", "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "depth": {"type": "integer"}, "limit": {"type": "integer"}}}}},
    {"type": "function", "function": {"name": "find", "description": "Find files by glob.", "parameters": {"type": "object", "properties": {"pattern": {"type": "string"}, "path": {"type": "string"}, "limit": {"type": "integer"}}}}},
    {"type": "function", "function": {"name": "grep", "description": "Search project text with ripgrep.", "parameters": {"type": "object", "properties": {"pattern": {"type": "string"}, "path": {"type": "string"}, "glob": {"type": "string"}, "limit": {"type": "integer"}}, "required": ["pattern"]}}},
    {"type": "function", "function": {"name": "write", "description": "Create or fully replace a text file with ONE bounded chunk (max 4000 chars). USE THIS to create index.html, styles.css, app.js, or any new/changed file. Do NOT use bash to create files. For larger files, write a small valid scaffold first, then continue with append/edit.", "parameters": {"type": "object", "properties": {"path": {"type": "string", "description": "Relative path, e.g. 'index.html' or 'src/styles.css'"}, "content": {"type": "string", "maxLength": MODEL_WRITE_MAX_CHARS, "description": "File content. Maximum 4000 characters per model tool call. For larger files, create a valid scaffold and continue with additional bounded mutations."}}, "required": ["path", "content"]}}},
    {"type": "function", "function": {"name": "append", "description": "Append a small bounded text chunk (max 4000 chars) to the END of an EXISTING text file. Use write() first to create/scaffold a new file; use edit for precise replacements; use append only when extending end-of-file content is appropriate.", "parameters": {"type": "object", "properties": {"path": {"type": "string", "description": "Relative path of an existing file"}, "content": {"type": "string", "maxLength": MODEL_WRITE_MAX_CHARS, "description": "Continuation chunk, max 4000 characters. Never creates a missing file."}}, "required": ["path", "content"]}}},
    {"type": "function", "function": {"name": "edit", "description": "Read the file before editing. Replace a nonempty 'old' copied exactly from the file. For insertion include the existing anchor line in both 'old' and 'new'. Each 'old' must match exactly once.", "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "edits": {"type": "array", "items": {"type": "object", "properties": {"old": {"type": "string", "minLength": 1}, "new": {"type": "string"}}, "required": ["old", "new"]}}}, "required": ["path", "edits"]}}},
    {"type": "function", "function": {"name": "bash", "description": "Run ONE allowlisted program as an argument array (NOT a shell string). Allowed programs: python3 pytest node npm npx go cargo make rg grep find ls pwd cat head tail wc git. Do NOT pass 'bash', 'sh', 'touch', 'echo', 'curl', 'mv', 'cp' — they are blocked. To create files use the write tool instead.", "parameters": {"type": "object", "properties": {"argv": {"type": "array", "items": {"type": "string"}, "description": "e.g. [\"ls\", \".\"] or [\"python3\", \"-m\", \"pytest\"] — never ['bash','-c','...']"}, "timeout": {"type": "integer"}}, "required": ["argv"]}}},
    {"type": "function", "function": {"name": "git", "description": "Run a read-only git subcommand.", "parameters": {"type": "object", "properties": {"argv": {"type": "array", "items": {"type": "string"}}}, "required": ["argv"]}}},
    {"type": "function", "function": {"name": "delegate", "description": "Ask one bounded read-only specialist to gather independent evidence. Use only when independent inspection materially helps.", "parameters": {"type": "object", "properties": {"task": {"type": "string"}, "focus": {"type": "string"}}, "required": ["task"]}}},
    {"type": "function", "function": {"name": "web_search", "description": "Search the public web. Prefer primary sources and include URLs in the final evidence.", "parameters": {"type": "object", "properties": {"query": {"type": "string"}, "max_results": {"type": "integer"}}, "required": ["query"]}}},
    {"type": "function", "function": {"name": "fetch_url", "description": "Read one public HTTP(S) source with SSRF protections and bounded text.", "parameters": {"type": "object", "properties": {"url": {"type": "string"}, "max_chars": {"type": "integer"}}, "required": ["url"]}}},
]

ALIASES = {"write_file": "write", "read_file": "read",
           "list_files": "ls", "replace_in_file": "edit"}
EXAMPLES = {
    "write": {"path": "index.html", "content": "..."},
    "append": {"path": "index.html", "content": "..."},
    "edit": {"path": "index.html", "edits": [{"old": "before", "new": "after"}]},
    "read": {"path": "README.md"},
}


def _argument_issues(value: Any, schema: dict[str, Any], prefix: str = "") -> tuple[list[str], list[str]]:
    """Validate the advertised types/required fields without executing a tool."""
    kind = schema.get("type")
    if kind == "object":
        if not isinstance(value, dict):
            return [], [prefix or "arguments"]
        properties = schema.get("properties", {})
        missing = [prefix + key for key in schema.get("required", []) if key not in value]
        invalid: list[str] = []
        for key, item in value.items():
            label = prefix + key
            if key not in properties:
                invalid.append(label)
            else:
                nested_missing, nested_invalid = _argument_issues(item, properties[key], label + ".")
                missing.extend(nested_missing)
                invalid.extend(nested_invalid)
        return missing, invalid
    if kind == "array":
        if not isinstance(value, list):
            return [], [prefix.rstrip(".")]
        missing, invalid = [], []
        for index, item in enumerate(value[:32]):
            nested_missing, nested_invalid = _argument_issues(
                item, schema.get("items", {}), f"{prefix}[{index}].")
            missing.extend(nested_missing)
            invalid.extend(nested_invalid)
        if len(value) > 32:
            invalid.append(prefix.rstrip("."))
        return missing, invalid
    # JSON booleans are not integers, even though bool subclasses int in Python.
    valid = {"string": isinstance(value, str), "integer": isinstance(value, int) and not isinstance(value, bool),
             "number": isinstance(value, (int, float)) and not isinstance(value, bool),
             "boolean": isinstance(value, bool)}.get(kind, True)
    return ([], [] if valid else [prefix.rstrip(".")])


def _runs_pytest(argv: Any) -> bool:
    if not isinstance(argv, list) or not argv or not all(isinstance(item, str) for item in argv):
        return False
    program = Path(argv[0]).name
    return program in {"pytest", "py.test"} or (program.startswith("python") and argv[1:3] == ["-m", "pytest"])


def _test_file(path: Any) -> bool:
    name = Path(str(path or "")).name
    return name.endswith(".py") and (name.startswith("test") or name.endswith("_test.py") or name == "conftest.py")


class ToolRegistry:
    def __init__(self, tools: CodingTools, delegate: Any | None = None,
                 evidence: SharedEvidenceCache | None = None,
                 max_write_chars: int = MODEL_WRITE_MAX_CHARS,
                 load_skill: Any | None = None) -> None:
        self.tools = tools
        self._stale = None
        self.delegate = delegate
        self.evidence = evidence or SharedEvidenceCache()
        self.max_write_chars = max_write_chars
        self.write_slack = 1.0  # harness.py raises it for large local windows
        self.load_skill = load_skill
        self.verify = None
        self._no_tests = False  # pytest exited 5 ("no tests collected") earlier in this session
        # The one file the task names, set by the harness: an edit that leaves out its path means this file.
        self.default_path: str | None = None
        self._repeat_reads: dict[str, int] = {}

    def schemas(self, allowed_names: set[str] | None = None) -> list[dict[str, Any]]:
        """Return tool schemas filtered by policy.
        
        allowed_names: optional additional allowlist on top of policy — used by the
        harness to temporarily restrict the tool surface (exploration budget,
        repair-mode restriction, bash circuit-breaker).
        """
        import copy
        schemas = copy.deepcopy([
            schema for schema in SCHEMAS
            if self.tools.policy.allows(schema["function"]["name"])
            and (allowed_names is None or schema["function"]["name"] in allowed_names)
        ])
        for schema in schemas:
            fn = schema['function']
            if fn['name'] in {'write', 'append'}:
                fn['description'] = fn['description'].replace('4000', str(self.max_write_chars))
                prop = fn['parameters']['properties']['content']
                prop['maxLength'] = self.max_write_chars
                prop['description'] = prop['description'].replace('4000', str(self.max_write_chars))
        if self.load_skill and (allowed_names is None or 'load_skill' in allowed_names):
            schemas.append({'type': 'function', 'function': {'name': 'load_skill',
                'description': 'Activate domain instructions by skill name; optional reference is relative to that skill.',
                'parameters': {'type': 'object', 'properties': {'name': {'type': 'string'},
                    'reference': {'type': 'string'}}, 'required': ['name']}}})
        if self.verify and self.tools.policy.capabilities.test and (allowed_names is None or 'verify' in allowed_names):
            schemas.append({'type': 'function', 'function': {'name': 'verify',
                'description': 'Run project-configured tests and quality gates. No speculative commands or installations.',
                'parameters': {'type': 'object', 'properties': {}}}})
        return schemas

    def _validate_call(self, name: str, arguments: Any,
                       allowed_schemas: list[dict[str, Any]] | None,
                       argument_error: str | None) -> dict[str, Any] | None:
        canonical = ALIASES.get(name, name)
        available = {item["function"]["name"]: item["function"]
                     for item in (allowed_schemas if allowed_schemas is not None else self.schemas())}
        if (canonical == "make_directory" and allowed_schemas is None
                and self.tools.policy.capabilities.write and "write" in available):
            schema = {"parameters": {"type": "object", "properties": {"path": {"type": "string"}},
                                     "required": ["path"]}}
        else:
            schema = available.get(canonical)
        missing, invalid = [], []
        if argument_error or not isinstance(arguments, dict):
            invalid.append("arguments")
        elif schema is None:
            invalid.append("tool")
        else:
            missing, invalid = _argument_issues(arguments, schema.get("parameters", {}))
            if canonical == "edit" and isinstance(arguments.get("edits"), list) and not arguments["edits"]:
                invalid.append("edits")
            if canonical == "edit" and isinstance(arguments.get("edits"), list):
                for index, item in enumerate(arguments["edits"][:32]):
                    if isinstance(item, dict) and isinstance(item.get("old"), str) and not item["old"]:
                        invalid.append(f"edits[{index}].old")
            if canonical in {"bash", "git"} and isinstance(arguments.get("argv"), list) and not arguments["argv"]:
                invalid.append("argv")
            if "path" in arguments and isinstance(arguments["path"], str):
                path = arguments["path"]
                unsafe = (not path.strip() or "\x00" in path or Path(path).is_absolute()
                          or PureWindowsPath(path).is_absolute() or ".." in Path(path).parts
                          or (canonical in {"write", "append", "edit", "make_directory"}
                              and path in {".", "./"}))
                if not unsafe:
                    try:
                        self.tools._path(path)
                    except (PermissionError, ValueError, OSError):
                        unsafe = True
                if unsafe:
                    invalid.append("path")
        if not missing and not invalid:
            return None
        # Preserve direct-call permission semantics for existing callers; model
        # calls receive a bounded diagnostic with no private path values.
        if allowed_schemas is None and "path" in invalid:
            raise PermissionError("invalid or disallowed workspace-relative path")
        error = "Arguments do not match the granted tool schema; no operation was executed."
        if canonical == "edit" and any(field.endswith(".old") for field in invalid):
            error = ("No edits applied. Read the target file now. Copy a nonempty, unique line "
                     "verbatim into old. To insert text, include that line in new as well.")
        return {
            "error_code": "INVALID_TOOL_ARGUMENTS",
            "error": error,
            "tool": canonical if canonical in available or schema is not None else "<unavailable>",
            "missing_required": sorted(set(missing))[:8],
            "invalid_fields": sorted(set(invalid))[:8],
            "retryable": bool(schema is not None and "path" not in invalid and "tool" not in invalid),
            "example": EXAMPLES.get(canonical, {}),
        }

    def execute(self, name: str, arguments: dict[str, Any], *,
                allowed_schemas: list[dict[str, Any]] | None = None,
                argument_error: str | None = None) -> dict[str, Any]:
        if name == "verify" and (not self.tools.policy.capabilities.test or not callable(self.verify)):
            raise PermissionError("verification capability unavailable")
        if name == "make_directory" and not self.tools.policy.capabilities.write:
            raise PermissionError("tool capability denied: make_directory")
        canonical = ALIASES.get(name, name)
        if canonical not in {"verify", "load_skill", "make_directory"} and not self.tools.policy.allows(canonical):
            raise PermissionError(f"tool capability denied: {canonical}")
        if name == "replace_in_file" and isinstance(arguments, dict):
            arguments = {"path": arguments.get("path", ""), "edits": [{
                "old": arguments.get("old_text", arguments.get("old", "")),
                "new": arguments.get("new_text", arguments.get("new", "")),
            }]}
        if (canonical == "edit" and isinstance(arguments, dict) and not arguments.get("path") and self.default_path
                and isinstance(arguments.get("edits"), list) and not argument_error):
            # Observed (Gemma 4 E2B, "add a dark mode toggle button to index.html"): two edits without a path ended
            # the run as malformed. The edit still has to match the file's text exactly once.
            try:
                if self.tools._path(self.default_path, must_exist=True).is_file():
                    arguments = {**arguments, "path": self.default_path}
            except (PermissionError, ValueError, OSError):
                pass
        if canonical == "edit" and isinstance(arguments, dict) and isinstance(arguments.get("edits"), list):
            # Observed (Gemma 4 E2B): edits [{old, new}, {}]; the empty object made the whole call malformed and
            # ended the run. An empty edit changes nothing, so it is dropped when a real one remains.
            kept = [item for item in arguments["edits"] if not (isinstance(item, dict) and not item)]
            if kept and len(kept) < len(arguments["edits"]):
                arguments = {**arguments, "edits": kept}
        diagnostic = self._validate_call(name, arguments, allowed_schemas, argument_error)
        if diagnostic is not None:
            return diagnostic
        if name == 'verify':
            if not self.tools.policy.capabilities.test or not callable(self.verify):
                raise PermissionError('verification capability unavailable')
            report = self.verify()
            # Full evidence remains in the session/events; only actionable facts
            # enter model context, not four copies of screenshots/DOM metadata.
            compact = {key: report.get(key) for key in ('verdict', 'sequence', 'changed_paths')}
            compact['checks'] = [{'name': item['name'], 'verdict': item['verdict'],
                                  'errors': item.get('errors', [])[:16]} for item in report.get('checks', [])]
            if report.get('verdict') == 'FAIL':
                compact['error'] = 'Repair the listed failures. Preserve existing passing behavior.'
                if any(item['name'] == 'browser_quality' for item in compact['checks']):
                    compact['error'] += ' Preserve existing working navigation targets.'
            else:
                compact['instruction'] = 'Checks passed. Do not run verify again unless files change; finish remaining objective or return final.'
            return compact
        if name == 'load_skill' and self.load_skill:
            return self.load_skill(**arguments)
        # Accept persisted 4.x tool calls during session migration; new schemas
        # advertise only the compact 5.x names.
        if name == "make_directory":
            return self.tools.make_directory(**arguments)
        name = canonical
        if not self.tools.policy.allows(name):
            raise PermissionError(f"tool capability denied: {name}")
        # v4.1.3 model-tool boundary: a fully parsed write/append whose
        # content exceeds the advertised chunk size is rejected BEFORE any
        # filesystem mutation. Low-level CodingTools stay unbounded for
        # internal Python callers and fixtures.
        if name in {"write", "append"}:
            content = arguments.get("content", "")
            target = self.tools._path(str(arguments.get("path", "")))
            if (isinstance(content, str) and "[REDACTED" in content and target.is_file()
                    and target.stat().st_size <= 4_000_000
                    and writes_mask(target.read_text(encoding="utf-8", errors="replace"), content)):
                return {"error": "[REDACTED] stands for a hidden value and cannot be written. Change the other lines "
                                 "with edit.", "error_code": "MASKED_CONTENT", "retryable": False}
            # A complete call a little above the advertised size is kept. Observed: 5,941 of 5,000 characters were
            # refused twice, each after minutes of writing.
            if isinstance(content, str) and len(content) > self.max_write_chars * self.write_slack:
                return {
                    "error": (
                        "CONTENT_TOO_LARGE: model write chunk exceeds "
                        f"{self.max_write_chars} characters "
                        f"(actual {len(content)})."
                    ),
                    "error_code": "CONTENT_TOO_LARGE",
                    "retryable": False,
                    "path": str(arguments.get("path", "?")),
                    "max_chars": self.max_write_chars,
                    "actual_chars": len(content),
                    "instruction": (
                        "CONTENT_TOO_LARGE. Maximum model write chunk: "
                        f"{self.max_write_chars} characters. Create a smaller "
                        "valid scaffold or continuation chunk. Use append for "
                        "additional end-of-file content. Use edit for precise "
                        "replacements."
                    ),
                }
        cache_key = ""
        if name == "read":
            target = self.tools._path(str(arguments.get("path", "")), must_exist=True)
            if target.stat().st_size > 4_000_000:
                raise ValueError("targeted text reads are limited to 4 MB")
            # Equivalent spellings and omitted defaults must hit the same
            # evidence entry. Different ranges and changed bytes stay distinct.
            start = max(1, arguments.get("start_line", 1))
            end = max(start, arguments.get("end_line", 400))
            identity = [self.tools._relative(target), start, end]
            cache_key = "file:" + hashlib.sha256(target.read_bytes()).hexdigest() + ":" + json.dumps(identity)
        elif name in {"web_search", "fetch_url"}:
            cache_key = "web:" + name + ":" + json.dumps(arguments, sort_keys=True)
        if cache_key:
            cached = self.evidence.get(cache_key)
            # Asked for the same unchanged evidence twice: the earlier result has likely left the model's context
            # (compaction), so it gets the full result again instead of a stub. Observed with Claude: four stubs
            # for styles.css (a single-line file, so the stub preview was empty) and a run that hit its turn limit.
            repeats = self._repeat_reads.get(cache_key, 0) if cached is not None else 0
            if cached is not None and repeats >= 1:
                cached = None
            elif cached is not None:
                self._repeat_reads[cache_key] = repeats + 1
            if cached is not None:
                preview = {'cached': True, 'path': cached.get('path'),
                           'summary': 'Unchanged evidence already read in this session. Reuse previous result.',
                           'content': str(cached.get('content', ''))[:200]}
                if name == "read":
                    # Do not present a cut line as an exact edit anchor.
                    clipped = len(cached["content"]) > 200
                    if clipped:
                        preview["content"] = preview["content"].rpartition("\n")[0]
                    start = cached["start_line"]
                    preview.update(start_line=start,
                                   end_line=start + len(preview["content"].splitlines()) - 1,
                                   total_lines=cached["total_lines"],
                                   truncated=clipped or cached["truncated"])
                return preview
        if name == "delegate":
            if not callable(self.delegate):
                raise RuntimeError("delegate runtime is unavailable")
            result = self.delegate(**arguments)
            return result
        if name == "web_search":
            from modai import egress
            from tools.web import search_web
            with egress.purpose("web research"):
                result = {"content": search_web(**arguments)}
            self.evidence.put(cache_key, result)
            return result
        if name == "fetch_url":
            from modai import egress
            from tools.web import fetch_url
            with egress.purpose("web research"):
                result = {"content": fetch_url(**arguments)}
            self.evidence.put(cache_key, result)
            return result
        if name == "git":
            return self.tools.bash(["git", *list(arguments.get("argv", []))])
        # Normalise legacy or incorrect bash calls where the model passes a
        # plain string "command" key or wraps argv in a nested dict.
        if name == "bash":
            if "command" in arguments and "argv" not in arguments:
                # model passed {"command": "ls -la"} instead of {"argv": ["ls", "-la"]}
                cmd = str(arguments["command"]).strip()
                arguments = {"argv": cmd.split(), "timeout": arguments.get("timeout")}
            elif isinstance(arguments.get("argv"), str):
                # model passed {"argv": "ls -la"} as a string
                arguments = {"argv": arguments["argv"].split(), "timeout": arguments.get("timeout")}
            if self._no_tests and _runs_pytest(arguments.get("argv")):
                # Evidence, not a guess: this project already answered "no tests". Small models
                # otherwise rerun the same pytest until the no-progress limit ends the task.
                return {"error": "NO_TESTS_COLLECTED: pytest already found no tests in this project. "
                                 "Do not run pytest again; continue the objective or use verify.",
                        "error_code": "NO_TESTS_COLLECTED", "retryable": False}
        method = getattr(self.tools, name, None)
        if not callable(method):
            raise KeyError(f"unknown tool: {name}")
        if (name == "edit" and self._stale and arguments == self._stale[0]
                and self.tools.policy.allows("read") and allowed_schemas
                and any(s["function"]["name"] == "read" for s in allowed_schemas)):
            target = self.tools._path(arguments["path"], must_exist=True)
            if target.stat().st_size <= 4_000_000 and hashlib.sha256(target.read_bytes()).digest() == self._stale[1]:
                from modai.tools.coding import closest_lines
                text = target.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
                hint = "".join(closest_lines(text, str(edit.get("old", "")))
                               or self.tools._removed_here(target, text, str(edit.get("old", "")))
                               for edit in arguments.get("edits", [])[:1] if isinstance(edit, dict))
                return {"error": "Repeated stale edit blocked. Read the target lines and change old" + (hint or "."),
                        "error_code": "STALE_EDIT", "retryable": False}
        try:
            result = method(**arguments)
        except ValueError as exc:
            # A stale replacement can otherwise repeat until the no-progress limit.
            if (name != "edit" or "old text must match exactly once" not in str(exc)
                    or not allowed_schemas or not self.tools.policy.allows("read")
                    or not any(item["function"]["name"] == "read" for item in allowed_schemas)):
                raise
            snapshot = self.tools.read(arguments["path"], end_line=40)
            path = self.tools._path(arguments["path"], must_exist=True)
            self._stale = (arguments, hashlib.sha256(path.read_bytes()).digest())
            if snapshot["end_line"] < snapshot["total_lines"] or len(snapshot["content"]) > 1600:
                # Show a nearby anchor for correction. Never apply approximate matches.
                if path.stat().st_size > 256000:
                    raise
                lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
                anchor = max(arguments["edits"][0]["old"].splitlines(), key=len, default="").strip()
                choices = [s.strip() for s in lines if 4 <= len(s.strip()) <= 300]
                match = difflib.get_close_matches(anchor[:300], choices, n=1, cutoff=.62)
                if not match or choices.count(match[0]) != 1:
                    raise
                pos = next(i for i, s in enumerate(lines, 1) if s.strip() == match[0])
                snapshot = self.tools.read(arguments["path"], max(1, pos-2), pos+2)
                if len(snapshot["content"]) > 1600:
                    raise
            current = "\n".join(line.partition(" | ")[2] for line in snapshot["content"].split("\n"))
            return {"error": str(exc), "current_text": current,
                    "instruction": "No edit applied. Copy old exactly from current_text, including indentation."}
        if cache_key:
            self.evidence.put(cache_key, result)
        if (name == "bash" and isinstance(result, dict) and result.get("exit_code") == 5
                and _runs_pytest(arguments.get("argv"))):
            self._no_tests = True
            result = {**result, "error_code": "NO_TESTS_COLLECTED",
                      "instruction": "pytest found no tests here. Do not run pytest again in this task."}
        elif name in {"write", "append", "edit"} and _test_file(arguments.get("path")):
            self._no_tests = False  # a new test file is new evidence
        return result

    @staticmethod
    def model_result(result: dict[str, Any], limit: int = 8_000, *, tool_name: str = "") -> str:
        if ALIASES.get(tool_name, tool_name) == "read" and "content" in result:
            # Keep line coordinates as metadata while giving the writer exact source text.
            source_lines = [line.partition(" | ")[2] for line in result["content"].split("\n")]
            result = {**result, "content": "\n".join(source_lines)}
        value = json.dumps(redact_data(result, redact_code), ensure_ascii=False, separators=(",", ":"))
        if len(value) <= limit:
            return value
        return value[:limit] + '\n{"truncated":true,"hint":"Use a narrower read, grep, or line range."}'
