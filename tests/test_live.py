"""Current-fact questions in the interactive terminal.

Observed on a 16 GB Mac: "bugün hava nasıl olacak istanbulda interneten bakıp 3 günlük
hava durumunu söyle istanbul kadıky için" started a coding run with write access. The
1.5B model ran pytest six times in a folder without tests, wrote an unrelated
index.html and stopped on "Repeated tool loop". These tests pin the replacement:
MODAI routes such questions to named sources, renders the numbers itself, asks
before using the network and never lets a model guess current data.
"""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

import orchestrator
from config import Settings
from modai import interactive, live
from modai.tools.coding import CodingTools
from modai.tools.policy import Capabilities, ToolPolicy
from modai.tools.registry import ToolRegistry
from runtime_context import internet_enabled, set_internet_enabled

@pytest.fixture(autouse=True)
def internet_switch():
    """Other tests build orchestrators with internet off; that switch is process-wide."""
    previous = internet_enabled()
    set_internet_enabled(True)
    yield
    set_internet_enabled(previous)


QUESTION = ("bugün hava nasıl olacak istanbulda interneten bakıp 3 günlük hava durumunu söyle "
            "istanbul kadıky için")


@pytest.mark.parametrize("text, kind", [
    (QUESTION, "weather"),
    ("Ankara'da yarın hava nasıl?", "weather"),
    ("will it rain in London tomorrow", "weather"),
    ("100 dolar kaç TL", "fx"),
    ("euro kuru ne", "fx"),
    ("saat kaç", "clock"),
    ("bugün günlerden ne", "clock"),
    ("son dakika haberleri", "web"),
    ("Python'un en son sürümü ne", "web"),
    ("merhaba", None),
    ("app.py ne işe yarar?", None),
    ("numpy kur", None),
])
def test_live_kind(text, kind):
    assert live.live_kind(text) == kind


@pytest.mark.parametrize("text, intent", [
    (QUESTION, "live"),
    ("internetten araştırma yap: en son Python sürümü", "live"),
    ("100 doları TL'ye çevir", "live"),
    ("haberleri özetle", "live"),
    ("hava durumu uygulaması oluştur", "change"),
    ("yağmur animasyonu ekle", "change"),
    ("README.md'ye bugünkü dolar kurunu ekle", "change"),
    ("bu projedeki en son değişiklik ne", "inspect"),
    ("internet sitesi nedir", "chat"),
    ("en iyi Python kitaplarını söyle", "chat"),
])
def test_current_fact_questions_never_start_a_coding_run(text, intent):
    assert interactive.request_intent(text) == intent


@pytest.mark.parametrize("text, query, days", [
    (QUESTION, "istanbul kadıky", 3),
    ("Ankara'da yarın hava nasıl?", "Ankara", 2),
    ("İzmir 5 günlük hava tahmini", "İzmir", 5),
    ("bu hafta Berlinde hava nasıl", "Berlin", 7),
    ("bugün hava nasıl", "", 1),
])
def test_weather_request_extracts_place_and_days(text, query, days):
    assert live.weather_request(text) == (query, days)


@pytest.mark.parametrize("text, expected", [
    ("100 dolar kaç TL", (100.0, "USD", ["TRY"])),
    ("1.250,50 euro kaç dolar", (1250.5, "EUR", ["USD"])),
    ("Kanada doları kaç TL", (1.0, "CAD", ["TRY"])),
    ("1000 TL kaç euro", (1000.0, "TRY", ["EUR"])),
    ("euro kuru ne", (1.0, "EUR", ["TRY"])),
])
def test_fx_request(text, expected):
    assert live.fx_request(text, "tr") == expected


FORECAST = {
    "current": {"time": "2026-12-16T17:15", "temperature_2m": 5.5, "weather_code": 2, "wind_speed_10m": 9.3},
    "daily": {"time": ["2026-12-16", "2026-12-17", "2026-12-18"], "weather_code": [61, 2, 3],
              "temperature_2m_max": [7.1, 8.4, 11.5], "temperature_2m_min": [0.7, 0.0, 1.1],
              "precipitation_probability_max": [85, 0, None], "precipitation_sum": [1.4, 0.0, 0.0],
              "wind_speed_10m_max": [25.2, 6.2, 45.0]},
}
KADIKOY = live.Place("Kadıköy, İstanbul, Türkiye", 40.9913, 29.0246)


def test_weather_is_rendered_by_modai_with_source_and_advice():
    text = live.render_weather(KADIKOY, FORECAST, "tr", datetime(2026, 12, 16, 17, 20))
    assert text.startswith("Kadıköy, İstanbul, Türkiye · 3 günlük tahmin")
    assert "Şu an 5,5 °C · parçalı bulutlu" in text
    assert "Bugün" in text and "Yarın" in text and "Cum 18 Ara" in text
    assert "0,7…7,1 °C" in text and "yağış %85 · 1,4 mm" in text
    assert "şemsiye" in text and "buzlanma" in text and "kuvvetli rüzgâr (45 km/sa)" in text
    assert "Kaynak: Open-Meteo" in text and "40.99, 29.02" in text and "17:20 alındı" in text
    english = live.render_weather(KADIKOY, FORECAST, "en", datetime(2026, 12, 16, 17, 20), unresolved=["kadıky"])
    assert "Today" in english and "light rain" in english and "Place not found: kadıky" in english


def test_exchange_rate_states_it_is_a_dated_reference_rate():
    data = {"amount": 1.0, "base": "USD", "date": "2026-12-15", "rates": {"TRY": 51.25}}
    text = live.render_fx(100.0, data, "tr", datetime(2026, 12, 16, 17, 30))
    assert "1 USD = 51,25 TRY" in text and "100 USD = 5.125,00 TRY" in text
    assert "Avrupa Merkez Bankası referans kuru" in text and "15 Aralık 2026 tarihli" in text
    assert "alış/satış fiyatları farklıdır" in text


def test_clock_comes_from_this_computer():
    now = datetime(2026, 12, 16, 17, 27, tzinfo=timezone(timedelta(hours=3)))
    assert live.render_clock(now).startswith("16 Aralık 2026 Çarşamba · 17:27 GMT+03:00")


def test_no_request_leaves_the_machine_when_internet_is_off(monkeypatch):
    monkeypatch.setattr(live, "internet_enabled", lambda: False)
    monkeypatch.setattr(live.httpx, "get", lambda *a, **k: pytest.fail("network used"))
    with pytest.raises(live.LiveError):
        live.geocode("Kadıköy")
    with pytest.raises(live.LiveError):
        live.gather("python", search=lambda *a: pytest.fail("search used"), fetch=lambda *a: "")


def test_web_answers_are_checked_against_fetched_sources():
    pages = {"https://a.example": "Menu\nPython 3.15.3 and 3.14.11 are out\nPython 3.16.0 alpha 3 is now available\n"
                                  "Grab PyCharm Pro for 30% off with every Python download today",
             "https://b.example": "Unrelated cooking recipes with 4 eggs and some flour for the cake"}
    results = [{"title": "Python.org", "url": "https://a.example", "snippet": "Welcome to Python.org Devamını oku"},
               {"title": "Recipes", "url": "https://b.example", "snippet": "Cake recipes"}]
    sources = live.gather("Python en son sürüm", search=lambda q, n: results, fetch=pages.__getitem__)
    assert "Devamını oku" not in sources[0].text and "3.15.3" in sources[0].text
    check = live.check_answer("En son kararlı sürüm 3.15.3 [1]. Python 3.99 ise [7].", sources, "Python en son sürüm")
    assert check == {"cited": [1], "invalid": [7], "unsupported": ["3.99"]}
    lines = live.evidence(sources, "Python'un en son kararlı sürümü ne?")
    assert lines[0] == "[1] Python 3.15.3 and 3.14.11 are out"
    assert all("cooking" not in line for line in lines)
    assert live.web_query("internetten bak: Python'un en son sürümü ne?") == "Python'un en son sürümü ne?"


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


class _Dashboard:
    def __init__(self, answer):
        self.answer, self.titles = answer, []

    def choose(self, title, options, **kwargs):
        self.titles.append(title)
        return self.answer

    def clear(self):
        pass


def _agent(internet=False):
    agent = SimpleNamespace(settings=Settings(model="fake-local", auto_model=False, internet_enabled=internet),
                            explicit_model=False, cloud_coder=None, runs=[])
    agent.run_task = lambda *a, **k: agent.runs.append(a) or "ok"
    # Mirrors Orchestrator.set_internet: the setting and the process-wide switch move together.
    agent.set_internet = lambda enabled: (setattr(agent.settings, "internet_enabled", enabled),
                                          set_internet_enabled(enabled))
    return agent


@pytest.fixture
def offline_sources(monkeypatch):
    monkeypatch.setattr(interactive, "interactive_terminal", lambda: True)
    monkeypatch.setattr(live, "locate", lambda query: (KADIKOY, []))
    monkeypatch.setattr(live, "forecast", lambda place, days: FORECAST)


def test_weather_question_is_answered_without_a_run_or_a_model(offline_sources, monkeypatch):
    agent, ui, dashboard = _agent(), _UI(), _Dashboard(0)
    monkeypatch.setattr(interactive, "_generate", lambda *a, **k: pytest.fail("model used"))
    orchestrator.interactive_request(agent, ui, dashboard, QUESTION, write_allowed=True)
    assert agent.runs == [] and dashboard.titles == ["GÜNCEL BİLGİ İÇİN İNTERNET GEREKİYOR"]
    text, status = ui.finals[-1]
    assert status == "completed" and text.startswith("Kadıköy, İstanbul, Türkiye")
    assert ("hint", "Canlı veri · model kullanılmadı") in ui.events
    assert not agent.settings.internet_enabled  # "this question only" leaves the session offline


def test_declining_the_network_gives_an_honest_answer(offline_sources):
    agent, ui = _agent(), _UI()
    orchestrator.interactive_request(agent, ui, _Dashboard(None), QUESTION, write_allowed=True)
    text, status = ui.finals[-1]
    assert status == "needs_attention" and "Yanıt uydurmuyorum" in text and agent.runs == []


def test_session_permission_is_asked_once(offline_sources):
    agent, ui, dashboard = _agent(), _UI(), _Dashboard(1)
    orchestrator.interactive_request(agent, ui, dashboard, QUESTION)
    orchestrator.interactive_request(agent, ui, dashboard, "Ankara'da yarın hava nasıl?")
    assert agent.settings.internet_enabled and len(dashboard.titles) == 1 and len(ui.finals) == 2


def test_one_time_permission_restores_the_switch(monkeypatch):
    monkeypatch.setattr(interactive, "interactive_terminal", lambda: True)
    set_internet_enabled(False)
    with interactive.network_scope(_agent(), _UI(), _Dashboard(0), "weather") as allowed:
        assert allowed and internet_enabled()
    assert not internet_enabled()


def test_without_a_terminal_the_network_stays_off(monkeypatch):
    monkeypatch.setattr(interactive, "interactive_terminal", lambda: False)
    with interactive.network_scope(_agent(), _UI(), None, "fx") as allowed:
        assert not allowed


def test_pytest_without_tests_is_not_rerun(tmp_path):
    tools = CodingTools(tmp_path, ToolPolicy(Capabilities(write=True)), tmp_path / ".logs")
    registry = ToolRegistry(tools)
    first = registry.execute("bash", {"argv": ["python3", "-m", "pytest", "-q"]})
    assert first["exit_code"] == 5 and first["error_code"] == "NO_TESTS_COLLECTED"
    second = registry.execute("bash", {"argv": ["pytest"]})
    assert second["error_code"] == "NO_TESTS_COLLECTED" and "exit_code" not in second
    assert registry.execute("bash", {"argv": ["ls"]})["exit_code"] == 0
    registry.execute("write", {"path": "test_app.py", "content": "def test_ok():\n    assert True\n"})
    assert registry.execute("bash", {"argv": ["python3", "-m", "pytest", "-q"]})["exit_code"] == 0


def test_same_name_prefers_the_district_over_a_village(monkeypatch):
    def feature(name, value, state, lon, lat):
        return {"properties": {"name": name, "osm_key": "place", "osm_value": value, "type": "district",
                               "state": state, "country": "Türkiye"},
                "geometry": {"coordinates": [lon, lat]}}
    monkeypatch.setattr(live, "_get", lambda url, params: {"features": [
        feature("Kadıköy", "village", "Ankara", 32.48, 39.47),
        feature("Kadıköy", "town", "İstanbul", 29.02, 40.99),
        feature("Kadıköy Rıhtım", "city", "İstanbul", 29.0, 41.0)]})
    assert live.geocode("Kadıköy") == live.Place("Kadıköy, İstanbul, Türkiye", 40.99, 29.02)
