"""The end of a run separates what MODAI checked from what the model claims."""
from modai.core.closing import closing

TASK = ("Build a booking page with a form and a list. Bookings are shown in the order of their time. "
        "An empty name is never accepted and is refused with a message. The list must survive a reload.")


def checks(*names):
    return {"verdict": "PASS", "checks": [{"name": n, "verdict": "PASS", "errors": [], "details": {"cases": 12}} for n in names]}


def test_page_checks_do_not_prove_the_task():
    text = closing(TASK, checks("browser_quality", "static_site"))
    assert text.startswith("Checked by MODAI: the page opens without errors in four screen sizes.")
    assert "model's own claim" in text and "An empty name is never accepted" in text and "survive a reload" in text


def test_turkish_and_number_of_wrong_inputs():
    text = closing(TASK, checks("pytest", "wrong_inputs"), turkish=True)
    assert "projenin testleri geçti; 12 yanlış girdi denendi" in text and "kendi iddiasıdır" in text


def test_short_tasks_acceptance_tests_and_missing_checks_stay_short():
    assert "\n" not in closing("Change the title of the page to Hello.", checks("browser_quality"))
    assert "\n" not in closing(TASK, checks("acceptance", "browser_quality"))
    assert closing(TASK, checks("artifact_contract")) == closing(TASK, {}) == closing(TASK, None) == ""
    failed = {"checks": [{"name": "pytest", "verdict": "FAIL"}]}
    assert closing(TASK, failed) == ""
