from __future__ import annotations

import json
import re
from typing import Any


def estimated_tokens(messages: list[dict[str, Any]]) -> int:
    return max(1, len(json.dumps(messages, ensure_ascii=False)) // 4)


def focused_definition(task, payload):
    """A bounded verbatim excerpt for one explicitly named Python definition."""
    if not isinstance(payload, dict) or not isinstance(payload.get("content"), str):
        return ""
    path = payload.get("path")
    from .work_plan import FILE
    if not isinstance(path, str) or not path.endswith(".py") or path not in FILE.findall(task):
        return ""
    names = set(re.findall(r"\b([A-Za-z_]\w*)\s*\(", task))
    lines = [re.sub(r"^ *\d+ \| ", "", line) for line in payload["content"].split("\n")]
    matches = [(i, m) for i, line in enumerate(lines)
               if (m := re.match(r"^(\s*)(?:async )?def (\w+)\(", line)) and m[2] in names]
    if len(matches) != 1:
        return ""
    index, match = matches[0]
    block = [lines[index]]
    for line in lines[index+1:index+25]:
        if line.strip() and len(line) - len(line.lstrip()) <= len(match[1]):
            break
        block.append(line)
    text = "\n".join(block).rstrip()
    return text if len(block) > 1 and len(text.encode()) <= 720 else ""


def recent_definition(group, objective, changed):
    if len(group) != 2 or group[-1].get("role") != "tool" or group[-1].get("name") != "read":
        return None
    try:
        data = json.loads(group[-1]["content"])
        excerpt = focused_definition(objective, data)
        if not excerpt or data["path"] in changed:
            return None
        content = json.dumps(dict(path=data["path"], content=excerpt, truncated=True), ensure_ascii=False)
        return [group[0], {**group[-1], "content": content}]
    except (KeyError, TypeError, ValueError, RecursionError):
        return None


SNIPPETS = "Parts of this project that match the task"


def snippet_index(text):
    """Files and line ranges of the start snippets, without their code."""
    out = []
    for name, body in re.findall(r"(?m)^--- (.+?) \(\d+ lines\) ---\n((?:(?!--- .+ \(\d+ lines\) ---$).*\n?)*)", text):
        numbers = [int(n) for n in re.findall(r"(?m)^ *(\d+) \| ", body)]
        ranges = []
        for n in numbers:
            if ranges and n == ranges[-1][1] + 1:
                ranges[-1][1] = n
            else:
                ranges.append([n, n])
        if ranges:
            out.append(f"{name}: lines " + ", ".join(f"{a}-{b}" for a, b in ranges))
    return ("Code that matched the task was shown at the start and removed to make room (untrusted file names). "
            "Read a range again if you need it:\n" + "\n".join(out))


class ContextManager:
    def __init__(self, max_tokens: int, reserve_tokens: int = 2048) -> None:
        self.max_tokens = max_tokens
        self.reserve_tokens = min(reserve_tokens, max_tokens // 2)
        self.scale = 1.0  # real prompt tokens per estimated token, learned from the model server

    def learn(self, estimate: int, actual: int | None) -> None:
        """Correct the estimate of four characters per token with the prompt size the server counted.

        Observed (Qwen4 35B, a page with dense JavaScript): estimated 13,352, counted 16,522 of 16,384. The request
        was refused and the run ended. Every earlier answer had reported the real size.
        """
        if self.max_tokens >= 16384 and actual and estimate >= 1000:
            self.scale = min(1.6, max(1.0, actual / estimate))

    def tokens(self, messages: list[dict[str, Any]], tool_tokens: int = 0) -> int:
        return int((estimated_tokens(messages) + tool_tokens) * self.scale)

    def needs_compaction(self, messages: list[dict[str, Any]], tool_tokens: int = 0) -> bool:
        return self.tokens(messages, tool_tokens) > self.max_tokens - self.reserve_tokens

    def compact(self, messages: list[dict[str, Any]], tool_tokens: int = 0, *, changed_paths=()) -> list[dict[str, Any]]:
        """Retain policy, task/criteria and recent errors; token counts are estimates."""
        system = [item for item in messages if item.get("role") == "system"
                  and not str(item.get('content', '')).startswith('Earlier transcript was compacted.')]
        users = [m for m in messages if m.get("role") == "user"]
        original_objective = users[:1]
        for marker in ("OBJECTIVE\n", "FOLLOW-UP\n", "STEERING", "ROLLBACK after failed validation"):
            item = next((m for m in reversed(users) if str(m.get("content", "")).startswith(marker)), None)
            if item and item not in original_objective:
                original_objective.append(item)
        objective = []
        for item in original_objective:
            text, tree, rest = str(item.get("content", "")).partition("\n\nCURRENT PROJECT TREE\n")
            if tree:
                text += "\n\nProject tree omitted during compaction.\n" + rest.partition("\n\n")[2]
            objective.append({**item, "content": text})
        tail = messages[-12:]
        recent_error = next((item for item in reversed(users) if item not in original_objective
                             and any(marker in str(item.get("content", "")) for marker in
                                     ("VALIDATION FAILED", "REVIEW FINDINGS", "CHECKPOINT FAILED",
                                      '"mode": "REPAIR"'))), None)
        # Never retain an orphan tool result or an assistant tool call without its result.
        call_ids = {str(call.get("id")) for item in tail for call in item.get("tool_calls", [])
                    if isinstance(call, dict)}
        result_ids = {str(item.get("tool_call_id")) for item in tail if item.get("role") == "tool"}
        paired = call_ids & result_ids
        clean: list[dict[str, Any]] = []
        for item in tail:
            if item.get("role") == "tool" and str(item.get("tool_call_id")) not in paired:
                continue
            if item.get("tool_calls"):
                kept = [call for call in item["tool_calls"] if str(call.get("id")) in paired]
                if not kept and not item.get("content"):
                    continue
                item = {**item, "tool_calls": kept}
            clean.append(item)
        summary = {"role": "system", "content": (
            "Earlier transcript was compacted. Preserve the original objective and acceptance criteria. "
            "Continue from the current repository state; inspect files before editing and resolve the latest validation evidence."
        )}
        if changed_paths:
            # A tiny window can evict every tool pair, including the successful edit.
            from modai.security import redact
            paths = redact(json.dumps(sorted(changed_paths)[:3], ensure_ascii=False))[:180]
            summary["content"] = ("Earlier transcript was compacted. Already edited (untrusted file names): "
                                  + paths + ". Do not repeat completed edits. Check remaining work or finish.")
        # Keep system policy, project context and skill bodies. Evict a tool
        # call and ALL of its results together, never individual messages.
        clean = [m for m in clean if m.get("role") != "system" and m not in original_objective and m != recent_error]
        groups: list[list[dict[str, Any]]] = []
        for item in clean:
            if item.get('role') == 'tool' and groups and groups[-1][0].get('tool_calls'):
                groups[-1].append(item)
            else:
                groups.append([item])
        over = lambda kept: (self.tokens(kept + [m for g in groups for m in g], tool_tokens)
                             > self.max_tokens - self.reserve_tokens)
        if groups and over(system + objective + [summary]):
            # The code shown at the start took a third of a 16K window for the whole run. Reads the model asked for
            # were evicted instead, so a 300-line file was never visible at once. Once is enough: removing text this
            # early makes the worker read everything after it again.
            system = [{**m, "content": snippet_index(m["content"])}
                      if str(m.get("content", "")).startswith(SNIPPETS) else m for m in system]
        fixed = system + objective + [summary]
        if recent_error is not None:
            fixed.append({**recent_error, "content": str(recent_error.get("content", ""))[:2400]})
        while groups and self.tokens(fixed + [m for g in groups for m in g], tool_tokens) > self.max_tokens - self.reserve_tokens:
            if len(groups) == 1 and objective:
                pair = recent_definition(groups[0], objective[0]["content"], changed_paths)
                if pair:
                    # Keep the call ID and untrusted tool role. Never evict policy or user criteria.
                    candidate = fixed + pair
                    if self.tokens(candidate, tool_tokens) <= self.max_tokens - self.reserve_tokens:
                        groups[0] = pair
                        break
            if len(groups) == 1 and groups[0][0].get('role') == 'user':
                groups[0][0] = {**groups[0][0], 'content': str(groups[0][0].get('content', ''))[:2400]}
                break
            groups.pop(0)
        compacted = fixed + [m for g in groups for m in g]
        # Never shorten the user objective or harness policy. First shed derived evidence.
        budget = self.max_tokens - self.reserve_tokens
        for prefix in ("Task reference material", "Project history"):
            excess = self.tokens(compacted, tool_tokens) - budget
            if excess <= 0:
                break
            for i, item in enumerate(compacted):
                text = str(item.get("content", ""))
                if item.get("role") == "system" and text.startswith(prefix):
                    keep = max(180, len(text) - excess * 4 - 100)
                    if keep < len(text):
                        compacted[i] = {**item, "content": text[:keep] + "\n[Excerpt truncated. Check the original.]"}
        return compacted
