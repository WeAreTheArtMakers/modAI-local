"""Claude in the conversation: /model claude asks first, then questions and tasks go to Claude through the
user's Claude Code sign-in; MODAI keeps tools, checks, receipts and the connection record."""

import json
from types import SimpleNamespace

import pytest

import providers
from modai import egress, interactive
from config import Settings


class UI:
    language = "en"

    def __init__(self):
        self.events = []

    def t(self, tr, en):
        return en

    def event(self, kind, text):
        self.events.append((kind, text))


class Dashboard:
    def __init__(self, choice):
        self.choice, self.titles = choice, []

    def choose(self, title, rows, **kwargs):
        self.titles.append(title)
        return self.choice

    def clear(self):
        pass


def _agent():
    agent = SimpleNamespace(settings=Settings(model="lmstudio:qwen2.5-coder-1.5b-instruct", internet_enabled=False),
                            cloud_coder=False, explicit_model=False)
    agent.set_internet = lambda on: setattr(agent.settings, "internet_enabled", on)
    agent.select_model = lambda name: setattr(agent.settings, "model", name)
    return agent


@pytest.fixture
def signed_in(monkeypatch):
    import modai.models.logins as logins
    monkeypatch.setattr(logins, "native_session", lambda client, workspace: ("claude.ai", "/bin/claude", {}))
    monkeypatch.setattr(interactive, "interactive_terminal", lambda: True)
    monkeypatch.setattr(interactive, "conversation", lambda agent: SimpleNamespace(turns=[]))


def test_claude_needs_a_yes_and_then_answers(signed_in):
    agent, ui = _agent(), UI()
    assert interactive.use_claude(agent, ui, Dashboard(1)) is False and not interactive.claude_active(agent)
    assert interactive.use_claude(agent, ui, Dashboard(0)) is True and interactive.claude_active(agent)
    assert interactive.shown_model(agent) == "claude:sonnet" and agent.settings.internet_enabled
    assert agent.settings.model == "lmstudio:qwen2.5-coder-1.5b-instruct"  # the local model stays for later
    assert ("ok", "Active model · Claude sonnet (cloud · Claude Code sign-in)") in ui.events
    assert interactive.answer_source(agent)[0] == "Claude sonnet"


def test_without_a_sign_in_nothing_changes(monkeypatch):
    import modai.models.logins as logins
    monkeypatch.setattr(logins, "native_session", lambda client, workspace: ("signed_out", "/bin/claude", {}))
    agent = _agent()
    with pytest.raises(ValueError, match="claude auth login"):
        interactive.use_claude(agent, UI(), Dashboard(0))
    assert not interactive.claude_active(agent)


def test_switching_to_a_local_model_turns_claude_off(signed_in, monkeypatch):
    monkeypatch.setattr(interactive, "memory_models", lambda agent: [])
    agent, ui = _agent(), UI()
    interactive.use_claude(agent, ui, Dashboard(0))
    interactive.switch_model(agent, ui, None, "lmstudio:google/gemma-4-e2b")
    assert not interactive.claude_active(agent) and agent.settings.model == "lmstudio:google/gemma-4-e2b"


def test_the_cli_runs_as_a_plain_model_and_the_connection_is_recorded(monkeypatch):
    import modai.models.logins as logins
    seen = {}
    monkeypatch.setattr(logins, "native_session", lambda client, workspace: ("claude.ai", "/bin/claude", {"HOME": "/h"}))

    def run(argv, **kwargs):
        seen.update(argv=argv, input=kwargs["input"], cwd=kwargs["cwd"])
        seen["system"] = open(argv[argv.index("--system-prompt-file") + 1], encoding="utf-8").read()
        return SimpleNamespace(returncode=0, stdout=json.dumps({
            "type": "result", "subtype": "success", "is_error": False, "result": "An ordered, immutable sequence.",
            "usage": {"input_tokens": 3, "cache_creation_input_tokens": 600, "output_tokens": 9},
            "modelUsage": {"claude-sonnet-5-5": {}}}))

    monkeypatch.setattr(providers.subprocess, "run", run)
    position = egress.mark()
    data = providers.CloudClient("claude-code", "sonnet").chat(messages=[
        {"role": "system", "content": "Be brief."}, {"role": "user", "content": "What is a list?"},
        {"role": "assistant", "content": "A mutable sequence."}, {"role": "user", "content": "And a tuple?"}])
    assert data["message"]["content"] == "An ordered, immutable sequence."
    assert (data["prompt_eval_count"], data["eval_count"], data["model_verified"]) == (603, 9, True)
    argv = seen["argv"]
    assert argv[:4] == ["/bin/claude", "-p", "--output-format", "json"]
    assert argv[argv.index("--tools") + 1] == "" and "--no-session-persistence" in argv and "--strict-mcp-config" in argv
    assert argv[argv.index("--setting-sources") + 1] == "" and seen["system"] == "Be brief."
    assert "<user>\nWhat is a list?\n</user>" in seen["input"] and seen["input"].endswith("answer the last user message.")
    assert [(e["host"], e["purpose"]) for e in egress.since(position)] == [("api.anthropic.com", "cloud model · Claude")]


def test_a_failed_cli_answer_is_a_classified_error(monkeypatch):
    import modai.models.logins as logins
    monkeypatch.setattr(logins, "native_session", lambda client, workspace: ("claude.ai", "/bin/claude", {}))
    monkeypatch.setattr(providers.subprocess, "run", lambda argv, **k: SimpleNamespace(returncode=1, stdout=json.dumps(
        {"type": "result", "subtype": "success", "is_error": True, "result": "Usage limit reached"})))
    with pytest.raises(providers.CloudRequestError) as caught:
        providers.CloudClient("claude-code", "sonnet").chat(messages=[{"role": "user", "content": "hi"}])
    assert caught.value.code == "usage_limit"


def test_a_tool_call_wrapped_in_prose_is_asked_again_and_never_run_as_shown():
    """Observed (Claude Sonnet, "add a dark mode toggle button to index.html"): a sentence, then the JSON call."""
    from modai.models.cloud_coder import CloudCoder
    from modai.models.ollama import ToolCompatibilityError

    replies = iter([
        'I will add the toggle now.\n{"tool": "read", "args": {"path": "index.html"}}',
        '{"tool": "read", "args": {"path": "index.html"}}',
        'Sure.\n{"tool": "read", "args": {"path": "index.html"}}',
        'Again.\n{"tool": "read", "args": {"path": "index.html"}}',
        'And again.\n{"tool": "read", "args": {"path": "index.html"}}',
        '{"tool": "edit", "args": {"path": "index.html", "edits": [{"old": "a", "new": "b"]}',
        '{"tool": "read", "args": {"path": "index.html"}}',
    ])
    sent = []

    class Transport:
        def chat(self, **kwargs):
            sent.append(kwargs["messages"])
            return {"message": {"content": next(replies), "tool_calls": []}, "prompt_eval_count": 5, "eval_count": 5,
                    "done": True, "done_reason": "stop"}

    coder = CloudCoder.__new__(CloudCoder)
    coder.client, coder.model, coder.options, coder.keep_alive, coder.stream = Transport(), "sonnet", {}, None, False
    tools = [{"type": "function", "function": {"name": "read", "parameters": {
        "type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}}}]
    response = coder._compatibility([{"role": "user", "content": "add a toggle"}], tools, {}, False, None)
    assert [(call.name, call.arguments) for call in response.tool_calls] == [("read", {"path": "index.html"})]
    assert "no words before or after it" in sent[1][-2]["content"] or "no words before or after it" in str(sent[1])
    with pytest.raises(ToolCompatibilityError):  # prose three times: still nothing runs
        coder._compatibility([{"role": "user", "content": "add a toggle"}], tools, {}, False, None)
    # Broken JSON (observed mid-repair on a bakery site) is named and asked again, instead of ending the run.
    response = coder._compatibility([{"role": "user", "content": "fix it"}], tools, {}, False, None)
    assert [call.name for call in response.tool_calls] == ["read"]
    assert "was not one valid JSON tool call" in str(sent[-1])


def test_an_xml_tool_call_is_never_taken_for_the_final_answer():
    """Observed (Claude Sonnet, dark mode run): the last reply was `<invoke name="read">…` and the run "completed"."""
    from modai.models.base import ModelResponse
    from modai.models.ollama import OllamaRuntime, ToolCompatibilityError

    xml = '<invoke name="read">\n<parameter name="path">styles.css</parameter>\n</invoke>'
    with pytest.raises(ToolCompatibilityError, match="XML text"):
        OllamaRuntime._classify(ModelResponse(content=xml), fallback=True, schemas=[])
    plain = OllamaRuntime._classify(ModelResponse(content="The toggle is done; styles.css has the dark colours."),
                                    fallback=True, schemas=[])
    assert plain.error_code == "COMPATIBILITY_FINAL_TEXT"


def test_an_xml_tool_call_from_claude_is_asked_again_as_json():
    from modai.models.cloud_coder import CloudCoder

    replies = iter(['<invoke name="read">\n<parameter name="path">styles.css</parameter>\n</invoke>',
                    '{"tool": "read", "args": {"path": "styles.css"}}'])
    sent = []

    class Transport:
        def chat(self, **kwargs):
            sent.append(kwargs["messages"])
            return {"message": {"content": next(replies), "tool_calls": []}, "prompt_eval_count": 5, "eval_count": 5,
                    "done": True, "done_reason": "stop"}

    coder = CloudCoder.__new__(CloudCoder)
    coder.client, coder.model, coder.options, coder.keep_alive, coder.stream = Transport(), "sonnet", {}, None, False
    tools = [{"type": "function", "function": {"name": "read", "parameters": {
        "type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}}}]
    response = coder._compatibility([{"role": "user", "content": "add a toggle"}], tools, {}, False, None)
    assert [(call.name, call.arguments) for call in response.tool_calls] == [("read", {"path": "styles.css"})]
    assert "wrote the tool call as XML text" in str(sent[1])


def test_a_second_repeat_read_gets_the_full_file_again(tmp_path):
    """Observed (Claude, dark mode run): the stub preview of a one-line stylesheet was empty; four reads, no content."""
    from modai.tools.coding import CodingTools
    from modai.tools.policy import Capabilities, ToolPolicy
    from modai.tools.registry import ToolRegistry

    css = ":root{--cream:#fbf3e4;--terra:#c2593a}" + "body{margin:0}" * 40 + "\n"
    (tmp_path / "styles.css").write_text(css, encoding="utf-8")
    registry = ToolRegistry(CodingTools(tmp_path, ToolPolicy(Capabilities(read=True)), tmp_path / "logs"))
    first = registry.execute("read", {"path": "styles.css"})
    second = registry.execute("read", {"path": "styles.css"})
    third = registry.execute("read", {"path": "styles.css"})
    assert ":root" in first["content"] and second.get("cached") is True
    assert ":root" in third["content"] and not third.get("cached")


def test_a_cloud_run_is_budgeted_for_the_cloud_window():
    from providers import CLOUD_CONTEXT
    assert CLOUD_CONTEXT["claude-code"] >= 100_000


@pytest.mark.parametrize("provider, paused", [("claude-code", False), ("anthropic", True)])
def test_the_token_budget_guards_api_money_not_a_subscription(provider, paused):
    """Limits that keep this computer responsive are for local models; a budget only meters API keys."""
    import orchestrator
    from config import Settings

    settings = Settings(cloud_provider=provider, cloud_model="sonnet")
    settings.cloud_token_budget = 1000
    aborted = []
    host = SimpleNamespace(event=lambda *a: None, t=lambda tr, en: en, _save_state=lambda *a: None, settings=settings,
                           cloud_coder=True, cloud_budget_handler=None, _cloud_cost_usd=lambda data: None,
                           _active_harness=SimpleNamespace(session=SimpleNamespace(abort=lambda: aborted.append(1))),
                           _harness_visible_chars=0)
    state = {}
    usage = SimpleNamespace(kind="usage", data={"cloud_tokens": 190_000})
    orchestrator.Orchestrator._harness_event(host, None, state, usage)
    assert bool(state.get("cloud_budget_pause")) is paused and bool(aborted) is paused


def test_screenshots_reach_claude_inside_the_message_without_tools(monkeypatch, tmp_path):
    import modai.models.logins as logins
    monkeypatch.setattr(logins, "native_session", lambda client, workspace: ("claude.ai", "/bin/claude", {}))
    image = tmp_path / "desktop.png"
    image.write_bytes(b"\x89PNG fake")
    seen = {}

    def run(argv, **kwargs):
        seen.update(argv=argv, input=kwargs["input"])
        events = [{"type": "system"}, {"type": "result", "subtype": "success", "is_error": False,
                                       "result": '{"verdict":"PASS","score":8,"blocking_changes":[]}',
                                       "usage": {"input_tokens": 6600, "output_tokens": 28},
                                       "modelUsage": {"claude-sonnet-5-5": {}}}]
        return SimpleNamespace(returncode=0, stdout="\n".join(json.dumps(e) for e in events))

    monkeypatch.setattr(providers.subprocess, "run", run)
    data = providers.CloudClient("claude-code", "sonnet").chat(messages=[
        {"role": "system", "content": "Review."}, {"role": "user", "images": [str(image)], "content": "Task: bakery"}])
    assert data["message"]["content"].startswith('{"verdict":"PASS"')
    argv = seen["argv"]
    assert argv[argv.index("--input-format") + 1] == "stream-json" and argv[argv.index("--tools") + 1] == ""
    content = json.loads(seen["input"])["message"]["content"]
    assert content[0]["type"] == "image" and content[0]["source"]["media_type"] == "image/png"
    assert content[-1] == {"type": "text", "text": "Task: bakery"}


def test_the_visual_review_uses_claude_when_claude_writes(tmp_path):
    """Observed: with Claude selected every review said "Local vision capability not available"."""
    from modai.quality.visual import review

    browser = tmp_path / ".modai" / "browser"
    browser.mkdir(parents=True)
    for name in ("mobile", "desktop"):
        (browser / f"{name}.png").write_bytes(b"\x89PNG")
    sent = []

    class Transport:
        provider = "claude-code"

        def chat(self, **kwargs):
            sent.append(kwargs["messages"])
            return {"message": {"content": '{"verdict":"FAIL","score":4,"blocking_changes":["Hero text is cut off on phones"]}'},
                    "prompt_eval_count": 6600, "eval_count": 30}

    runtime = SimpleNamespace(provider="cloud", client=Transport())
    result, response = review(runtime, tmp_path, "build a bakery page")
    assert result == {"verdict": "FAIL", "score": 4, "blocking_changes": ["Hero text is cut off on phones"]}
    assert response.usage.input_tokens == 6600
    assert [p.rsplit("/", 1)[1] for p in sent[0][1]["images"]] == ["mobile.png", "desktop.png"]
    local_only = SimpleNamespace(provider="cloud", client=SimpleNamespace(provider="anthropic"))
    assert review(local_only, tmp_path, "x")[0]["verdict"] == "UNAVAILABLE"


@pytest.mark.parametrize("text, code", [
    ("API Error: 529 Overloaded", "transient"),
    ("API Error: 429 rate_limit_error", "rate_limit"),
    ("Claude usage limit reached. Your limit will reset at 5pm", "usage_limit"),
    ("Prompt is too long", "context_overflow"),
    ("Claude's response exceeded the 32000 output token maximum", "output_limit"),
    ("Please run /login · Invalid API key", "authentication"),
    # Observed during a long design benchmark: the spent allowance came back as "transient" and was retried.
    ("You've hit your limit · resets 11am (Europe/Istanbul)", "usage_limit"),
    ("5-hour limit reached", "usage_limit"),
])
def test_cli_failures_are_classified_without_keeping_the_text(text, code):
    assert providers.classify_claude_failure(text) == code


def test_a_busy_answer_is_asked_again_and_a_spent_quota_is_not(monkeypatch):
    """Observed: one transient failure while Claude wrote a stylesheet ended a whole website task."""
    import modai.models.logins as logins
    monkeypatch.setattr(logins, "native_session", lambda client, workspace: ("claude.ai", "/bin/claude", {}))
    monkeypatch.setattr(providers.CloudClient, "retry_scale", 0)
    ok = {"type": "result", "subtype": "success", "is_error": False, "result": "done",
          "usage": {"input_tokens": 5, "output_tokens": 1}, "modelUsage": {"claude-sonnet-5-5": {}}}
    busy = {"type": "result", "subtype": "success", "is_error": True, "result": "API Error: 529 Overloaded"}
    replies = iter([busy, busy, ok])
    monkeypatch.setattr(providers.subprocess, "run",
                        lambda argv, **k: SimpleNamespace(returncode=0, stdout=json.dumps(next(replies))))
    assert providers.CloudClient("claude-code", "sonnet").chat(messages=[{"role": "user", "content": "hi"}])[
        "message"]["content"] == "done"
    calls = []
    quota = {"type": "result", "subtype": "success", "is_error": True, "result": "Claude usage limit reached"}
    monkeypatch.setattr(providers.subprocess, "run",
                        lambda argv, **k: calls.append(1) or SimpleNamespace(returncode=1, stdout=json.dumps(quota)))
    with pytest.raises(providers.CloudRequestError) as caught:
        providers.CloudClient("claude-code", "sonnet").chat(messages=[{"role": "user", "content": "hi"}])
    assert caught.value.code == "usage_limit" and len(calls) == 1


def test_a_plain_text_cli_error_is_still_classified(monkeypatch):
    """A CLI that prints its own error instead of JSON: its words decide, not a blanket "transient"."""
    import modai.models.logins as logins
    monkeypatch.setattr(logins, "native_session", lambda client, workspace: ("claude.ai", "/bin/claude", {}))
    monkeypatch.setattr(providers.CloudClient, "retry_scale", 0)
    calls = []
    monkeypatch.setattr(providers.subprocess, "run", lambda argv, **k: calls.append(1) or SimpleNamespace(
        returncode=1, stdout="You've hit your limit · resets 11am", stderr=""))
    with pytest.raises(providers.CloudRequestError) as caught:
        providers.CloudClient("claude-code", "sonnet").chat(messages=[{"role": "user", "content": "hi"}])
    assert caught.value.code == "usage_limit" and len(calls) == 1


def test_two_complete_tool_calls_in_one_reply_run_in_order():
    """Observed (Claude after a design-jury defect): two edits as two JSON objects in one reply were read as
    "malformed" three times over, and the run ended."""
    from modai.models.cloud_coder import CloudCoder
    replies = iter([
        '{"tool": "read", "args": {"path": "index.html"}}\n{"tool": "read", "args": {"path": "styles.css"}}',
        '{"tool": "write", "args": {"path": "index.html", "content": "x"}}',
        '{"tool": "write", "args": {"path": "index.html", "content": "x"}}',
        '{"tool": "read", "args": {"path": "index.html"}}',
    ])
    sent = []

    class Transport:
        def chat(self, **kwargs):
            sent.append(kwargs["messages"])
            return {"message": {"content": next(replies), "tool_calls": []}, "prompt_eval_count": 5, "eval_count": 5,
                    "done": True, "done_reason": "stop"}

    coder = CloudCoder.__new__(CloudCoder)
    coder.client, coder.model, coder.options, coder.keep_alive, coder.stream = Transport(), "sonnet", {}, None, False
    tools = [{"type": "function", "function": {"name": "read", "parameters": {
        "type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}}}]
    response = coder._compatibility([{"role": "user", "content": "fix it"}], tools, {}, False, None)
    assert [call.arguments["path"] for call in response.tool_calls] == ["index.html", "styles.css"]
    # A tool that is not granted in this phase is named with the ones that are.
    response = coder._compatibility([{"role": "user", "content": "fix it"}], tools, {}, False, None)
    assert "called a tool that is not available now (available: read)" in str(sent[-1])
    assert [call.name for call in response.tool_calls] == ["read"]
