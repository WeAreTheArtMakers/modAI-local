import json

from modai.core.context import SNIPPETS, ContextManager, estimated_tokens, snippet_index


def code(first, last):
    return "\n".join(f"{n:4} | value_{n} = compute({n})  # a line of ordinary length" for n in range(first, last + 1))


def session(reads):
    shown = f"{SNIPPETS}, with line numbers:\n--- a.py (900 lines) ---\n{code(1, 160)}\n{code(300, 340)}\n--- b/c.py (50 lines) ---\n{code(5, 50)}"
    out = [{"role": "system", "content": "policy"}, {"role": "system", "content": shown}, {"role": "user", "content": "OBJECTIVE\nfix it"}]
    for i, (a, b) in enumerate(reads):
        out += [{"role": "assistant", "content": "", "tool_calls": [{"id": str(i), "function": {"name": "read"}}]},
                {"role": "tool", "name": "read", "tool_call_id": str(i),
                 "content": json.dumps({"path": "a.py", "start_line": a, "end_line": b, "content": code(a, b)})}]
    return out


def test_index_names_files_and_ranges_without_code():
    text = snippet_index(session([])[1]["content"])
    assert "a.py: lines 1-160, 300-340" in text and "b/c.py: lines 5-50" in text and "compute" not in text


def test_reads_stay_when_the_start_code_makes_room():
    messages = session([(400, 480), (480, 560)])
    room = estimated_tokens(messages) - 500
    out = ContextManager(room + 200, 200).compact(messages)
    assert sum(m["role"] == "tool" for m in out) == 2
    assert not any(str(m["content"]).startswith(SNIPPETS) for m in out)


def test_start_code_stays_while_there_is_room():
    messages = session([(400, 410)])
    out = ContextManager(estimated_tokens(messages) + 1000, 200).compact(messages)
    assert any(str(m["content"]).startswith(SNIPPETS) for m in out)
