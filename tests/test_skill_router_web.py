"""Website tasks get the design skills.

Observed: "create index.html: a one-page website for Sunrise Bakery …" matched no skill, so Gemma built the page
without the landing-page and frontend guidance.
"""

import pytest

from modai.skills.router import SkillRouter


class Registry:
    skills = {name: object() for name in ("landing-page-design", "frontend-engineering", "repo-debugging",
                                          "python-engineering", "web-research")}


@pytest.mark.parametrize("task", [
    "create index.html: a one-page website for Sunrise Bakery with a warm header",
    "build a website for my bakery",
    "make a modern web page for a café",
    "add a dark mode toggle button to index.html",
    "fırın için bir web sitesi yap",
])
def test_website_tasks_get_the_design_skills(task):
    assert SkillRouter().select(task, Registry()) == ["landing-page-design", "frontend-engineering"]


@pytest.mark.parametrize("task, expected", [
    ("fix the bug in app.py", ["repo-debugging"]),
    ("write a python script that renames files", ["python-engineering"]),
])
def test_other_tasks_are_unchanged(task, expected):
    assert SkillRouter().select(task, Registry()) == expected
