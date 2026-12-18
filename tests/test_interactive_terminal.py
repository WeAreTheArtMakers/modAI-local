"""Interactive terminal regressions found on a 16 GB Mac with small LM Studio models.

Each case records an observed failure: a greeting started a coding run, a plain
question rewrote app.py, a site task overwrote the README it was asked to read,
and settings could only be changed by typing numbers without a way back.
"""

from types import SimpleNamespace

import pytest

import orchestrator
from config import Settings
from modai import interactive
from modai.core.contracts import infer_contract, source_files
from modai.core.harness import CodingHarness
from modai.models.base import ModelResponse, ToolCall
from modai.models.fake import ScriptedRuntime
from tui import Dashboard, command_matches, completion


@pytest.fixture(autouse=True)
def no_local_docs(monkeypatch):
    """These tests are about the conversation, not documentation answers (see test_docs.py)."""
    monkeypatch.setattr(orchestrator, "local_docs", lambda question: [])


@pytest.mark.parametrize("text, expected", [
    ("merhaba", "chat"),
    ("merhaba nasılsın", "chat"),
    ("Python'da liste nedir? Kısaca açıkla.", "chat"),
    ("How do I write a for loop in Python?", "chat"),
    ("kurulum nasıl yapılır?", "chat"),
    ("bu proje ne yapıyor?", "inspect"),
    ("app.py ne işe yarar?", "inspect"),
    ("bu uygulama ne işe yarar?", "inspect"),
    ("Summarize the repository", "inspect"),
    ("projeyi salt okunur incele", "inspect"),
    ("README.md dosyasını oku ve index.html oluştur", "change"),
    ("app.py içindeki hatayı düzelt", "change"),
    ("index.html oluşturur musun?", "change"),
    ("Can you fix the failing test?", "change"),
    ("kahve dükkanı için landing page", "change"),
    ("bilgem klasörünü araştır ne için kullanılıyor özetle ve amacını anlatan basit bir internet sitesi oluştur",
     "change"),
])
def test_only_explicit_change_requests_get_write_access(text, expected):
    assert interactive.request_intent(text) == expected


@pytest.mark.parametrize("task, targets, sources", [
    ("README.md dosyasını oku ve topluluğun amacını anlatan basit bir index.html oluştur.",
     ["index.html"], ["README.md"]),
    ("Read README.md, then create index.html", ["index.html"], ["README.md"]),
    ("notes.md dosyasına göre style.css ve index.html yaz", ["index.html", "style.css"], ["notes.md"]),
    ("README.md'yi oku ve güncelle", ["README.md"], []),
    ("Read README.md, then update it", ["README.md"], []),
    ("README.md'ye kurulum bölümü ekle", ["README.md"], []),
    ("app.py dosyasını incele ve hatayı düzelt", ["app.py"], []),
    ("Read app.py and fix the failing test in test_app.py", ["app.py", "test_app.py"], []),
    ("Fix a.py and lib/b.py. Do not touch c.py.bak", ["a.py", "lib/b.py"], []),
])
def test_contract_separates_reading_material_from_deliverables(task, targets, sources):
    contract = infer_contract(task)
    assert contract.files == targets
    assert contract.sources == sources


def test_turkish_internet_site_request_is_a_static_site():
    contract = infer_contract("amacını anlatan basit bir internet sitesi oluştur")
    assert contract.static_site and contract.files == ["index.html"]
    assert source_files("Update README.md and read config.json") == ["config.json"]


def test_small_model_cannot_replace_the_brief_and_sees_it_without_a_read(tmp_path):
    brief = "# Rota\nRota, gönüllülerin orman yürüyüşlerini planladığı bir topluluktur.\n"
    (tmp_path / "README.md").write_text(brief, encoding="utf-8")
    runtime = ScriptedRuntime([
        ModelResponse(tool_calls=[ToolCall("a", "write", {"path": "README.md", "content": "# Landing"})]),
        ModelResponse(tool_calls=[ToolCall("b", "write", {"path": "notes.txt", "content": "Rota"})]),
        ModelResponse("Done."),
    ])
    harness = CodingHarness(runtime=runtime, workspace=tmp_path, run_dir=tmp_path / ".run",
                            task="README.md dosyasını oku ve notes.txt oluştur.", max_auto_skills=0)
    harness.run()
    assert (tmp_path / "README.md").read_text(encoding="utf-8") == brief
    assert (tmp_path / "notes.txt").read_text(encoding="utf-8") == "Rota"
    first_prompt = "\n".join(str(m.get("content")) for m in runtime.requests[0]["messages"])
    assert "orman yürüyüşlerini" in first_prompt and "REFERENCE FILES" in first_prompt
    rejected = [m for m in runtime.requests[1]["messages"] if m.get("role") == "tool"]
    assert any("reference material" in str(m.get("content")) for m in rejected)


def test_repeated_skill_load_points_to_the_next_step(tmp_path):
    harness = CodingHarness(runtime=ScriptedRuntime([]), workspace=tmp_path, run_dir=tmp_path / ".run",
                            task="Create index.html", max_auto_skills=0)
    name = next(iter(harness.skills.skills))
    assert harness._load_skill(name)["loaded"]
    again = harness._load_skill(name)
    assert again["already_active"] and "Do not call load_skill again" in again["next"]


def test_project_answer_reads_named_file_and_skips_secrets(tmp_path):
    (tmp_path / "app.py").write_text("def total(prices):\n    return sum(prices)\n", encoding="utf-8")
    (tmp_path / ".env").write_text("TOKEN=sk-secret-value-123456789\n", encoding="utf-8")
    (tmp_path / "logo.png").write_bytes(b"\x89PNG")
    tree, excerpts, used = interactive.project_context(tmp_path, "app.py ne işe yarar?")
    assert used[0] == "app.py" and "def total" in excerpts
    assert ".env" not in used and "sk-secret" not in excerpts and "logo.png" not in used
    assert interactive.needs_execution("testleri incele, neden başarısız?")
    assert not interactive.needs_execution("app.py ne işe yarar?")


class _UI:
    language = "tr"

    def __init__(self):
        self.events, self.finals = [], []

    @staticmethod
    def t(tr, en):
        return tr

    def event(self, kind, message):
        self.events.append((kind, message))

    def final(self, text, status=None):
        self.finals.append((text, status))


def _agent():
    calls = []
    agent = SimpleNamespace(
        settings=Settings(model="fake-local", auto_model=False), explicit_model=False, cloud_coder=None,
        run_task=lambda task, write_allowed=None, allow_cloud=False: calls.append((task, write_allowed)) or "ok",
        _last_harness_status="completed")
    return agent, calls


def test_terminal_routes_questions_away_from_the_coding_run(monkeypatch):
    agent, calls = _agent()
    ui = _UI()
    monkeypatch.setattr(orchestrator, "ask_local",
                        lambda a, u, q, history=(): SimpleNamespace(content="Liste sıralı bir koleksiyondur."))
    monkeypatch.setattr(orchestrator, "ask_project",
                        lambda a, u, q, history=(): (SimpleNamespace(content="toplamı hesaplar"), ["app.py"]))
    orchestrator.interactive_request(agent, ui, None, "Python'da liste nedir?", write_allowed=True)
    orchestrator.interactive_request(agent, ui, None, "app.py ne işe yarar?", write_allowed=True)
    assert calls == [] and [text for text, _ in ui.finals] == ["Liste sıralı bir koleksiyondur.", "toplamı hesaplar"]
    assert any("dayanak: app.py" in message for _, message in ui.events)
    orchestrator.interactive_request(agent, ui, None, "testleri incele, neden başarısız?", write_allowed=True)
    orchestrator.interactive_request(agent, ui, None, "app.py içindeki hatayı düzelt", write_allowed=True)
    assert calls == [("testleri incele, neden başarısız?", False), ("app.py içindeki hatayı düzelt", True)]


def test_slash_commands_complete_from_help_text():
    hints = orchestrator.command_hints("tr")
    assert [usage.split()[0] for usage, _ in command_matches("/a", hints)] == ["/agents", "/ask", "/ağ"]
    assert completion("/ask SORU") == "/ask " and completion("/status") == "/status"
    assert command_matches("merhaba", hints) == []
    assert all(len(row) == 2 for row in orchestrator.command_hints("en"))


def test_numeric_settings_offer_presets_and_mark_the_current_value():
    rows = orchestrator.setting_presets("context_size", 8192, lambda tr, en: tr)
    assert [label for label, _ in rows] == ["4096", "8192", "16384", "32768", "65536"]
    assert "mevcut" in dict(rows)["8192"]
    custom = orchestrator.setting_presets("temperature", 0.33, lambda tr, en: tr)
    assert custom[0] == ("0.33", "mevcut")


def test_settings_editor_escape_discards_and_presets_apply_without_typing(monkeypatch, tmp_path):
    saved = []
    monkeypatch.setattr(orchestrator, "save_model_settings", saved.append)
    agent = SimpleNamespace(settings=Settings(model="fake-local", context_size=8192, temperature=0.25))
    ui = _UI()
    # Enter num_ctx → presets (cursor on 8192) → down → Enter 16384 → Esc discards the whole draft.
    keys = iter(["enter", "down", "enter", "escape"])
    orchestrator.edit_settings(agent, ui, Dashboard(color=False, key_reader=lambda: next(keys)), model=True)
    assert agent.settings.context_size == 8192 and saved == []
    # Same choice, then move to "Uygula" (after 7 fields for an Ollama model) and apply for this session only.
    keys = iter(["enter", "down", "enter", *["down"] * 7, "enter"])
    orchestrator.edit_settings(agent, ui, Dashboard(color=False, key_reader=lambda: next(keys)), model=True)
    assert agent.settings.context_size == 16384 and saved == []
