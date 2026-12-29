"""The writer must be able to read and edit code about passwords without ever seeing a real one."""
import pytest

from modai.security import redact, redact_code
from modai.tools.coding import CodingTools
from modai.tools.policy import Capabilities, ToolPolicy
from modai.tools.registry import ToolRegistry

LINE = 'self.db.execute("UPDATE users SET password = ? WHERE id = ?", (digest(str(body.get("password"))), row["user"]))'


@pytest.mark.parametrize("code", [
    LINE, 'password = request.form["password"]', 'api_key = os.environ["API_KEY"]', 'api_key = os.getenv("API_KEY")',
    'password == stored', 'secret => 1', 'password: string;', 'password = ""', 'password=self.password)',
    'secret = load_secret()', 'password = digest(body.get("password"))', 'SET password = %s, x = 1', 'password = :password',
])
def test_ordinary_code_stays_readable(code):
    assert redact_code(code) == code


@pytest.mark.parametrize("text,secret", [
    ('password = "hunter2"', "hunter2"), ("PASSWORD=abc123", "abc123"), ("password: correcthorse", "correcthorse"),
    ('api_key = "abcdef"', "abcdef"), ("db_password=self4ever", "self4ever"), ('password = str("hunter")', "hunter"),
    ('password="?x9"', "x9"), ('secret = f"k-{x}zz9"', "zz9"), ('api_key = os.getenv("API_KEY","real9")', "never shown"),
    ("API_KEY=top-secret", "top-secret"), ("Authorization: Bearer abcdefghijklmnop", "abcdefghijklmnop"),
    ('password = os.environ["hunter2"]', "hunter2"), ("password=my.pass.phrase", "phrase"),
])
def test_real_values_stay_hidden(text, secret):
    assert secret not in redact_code(text) and (secret == "never shown" or secret not in redact(text))


def test_cloud_masking_is_unchanged():
    assert "?" not in redact('password = ?') and "[REDACTED]" in redact('password = request.form["password"]')


def test_edit_copied_from_a_masked_view_keeps_the_value(tmp_path):
    from modai.security import restore_masked
    text = 'user = "a"\npassword = "hunter2"\nport = 1\n'
    old = redact_code(text)
    assert "hunter2" not in old
    a, b = restore_masked(text, old, old.replace("port = 1", "port = 2"))
    assert text.replace(a, b) == text.replace("port = 1", "port = 2")
    assert restore_masked(text + text, old, "x") == (old, "x")  # not unique: refused later as before


def test_page_check_ignores_folders_above_the_project(tmp_path, monkeypatch):
    import json
    from tools import static_site, web_assets
    root = tmp_path / ".cache" / "build" / "site"
    (root / "dist").mkdir(parents=True)
    page = '<!doctype html><html lang="en"><head><title>x</title><meta name="viewport" content="width=device-width"></head><body><h1>x</h1></body></html>'
    (root / "index.html").write_text(page)
    (root / "dist" / "index.html").write_text(page)
    monkeypatch.setattr(static_site, "get_workspace", lambda: root)
    monkeypatch.setattr(web_assets, "get_workspace", lambda: root)
    assert json.loads(static_site.validate_static_site("."))["verdict"] != "SKIP"
    assert len(static_site._source_files(root, ".html")) == 1


def test_tools_edit_and_refuse_with_hidden_values(tmp_path):
    file = tmp_path / "a.py"
    file.write_text('password = "hunter2"\nport = 1\n' + LINE + "\n")
    tools = CodingTools(tmp_path, ToolPolicy(Capabilities(write=True)), tmp_path / ".logs")
    registry = ToolRegistry(tools)
    shown = registry.model_result(registry.execute("read", {"path": "a.py"}), tool_name="read")
    assert "hunter2" not in shown and "SET password = ? WHERE" in shown
    registry.execute("edit", {"path": "a.py", "edits": [{"old": "password = [REDACTED]\nport = 1", "new": "password = [REDACTED]\nport = 2"}]})
    assert file.read_text().startswith('password = "hunter2"\nport = 2\n')
    assert registry.execute("write", {"path": "a.py", "content": "password = [REDACTED]\n"})["error_code"] == "MASKED_CONTENT"
    assert "hunter2" in file.read_text()


def test_a_complete_write_slightly_over_the_limit_is_kept(tmp_path):
    registry = ToolRegistry(CodingTools(tmp_path, ToolPolicy(Capabilities(write=True)), tmp_path / ".logs"), max_write_chars=5000)
    assert registry.execute("write", {"path": "a.txt", "content": "x\n" * 2970})["error_code"] == "CONTENT_TOO_LARGE"
    registry.write_slack = 1.5
    assert registry.execute("write", {"path": "a.txt", "content": "x\n" * 2970})["changed"]
    assert registry.execute("write", {"path": "b.txt", "content": "x\n" * 4000})["error_code"] == "CONTENT_TOO_LARGE"


def test_a_run_does_not_finish_right_after_a_refused_edit(tmp_path):
    from test_harness import ModelResponse, call, harness
    (tmp_path / "a.txt").write_text("one\n")
    agent = harness(tmp_path, [
        ModelResponse(tool_calls=[call(1, "read", path="a.txt")]),
        ModelResponse(tool_calls=[call(2, "edit", path="a.txt", edits=[{"old": "absent line", "new": "two"}])]),
        ModelResponse(content="I'm ready to help."),
        ModelResponse(tool_calls=[call(3, "edit", path="a.txt", edits=[{"old": "one", "new": "two"}])]),
        ModelResponse(content="Changed a.txt."),
        ModelResponse(content="Changed a.txt."),
    ], task="Change one to two in a.txt")
    agent.run()
    assert (tmp_path / "a.txt").read_text() == "two\n"
