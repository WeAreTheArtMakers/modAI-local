"""A slash command typed with its argument runs as typed.

Observed (recording the Claude video): "/model claude" + Enter matched the help line "/model claude[:MODEL]" and the
line became "/model ", so the typed argument was lost and nothing ran.
"""

from contextlib import redirect_stdout
from io import StringIO

import pytest

from tui import Dashboard, completed_argument

COMMANDS = [("/model [MODEL]", "Change the model"), ("/model claude[:MODEL]", "Use Claude in the cloud"),
            ("/models", "Installed local models"), ("/keep on|off", "Remember this folder")]


def _type(events):
    events = iter(events)
    with redirect_stdout(StringIO()):
        return Dashboard(color=False, language="en").edit_task(lambda: next(events), prompt="you › ", commands=COMMANDS)


@pytest.mark.parametrize("typed, expected", [
    ("/model claude", "/model claude"),
    ("/model claude:opus", "/model claude:opus"),
    ("/keep on", "/keep on"),
    ("/model lmstudio:qwen2.5-coder-1.5b-instruct", "/model lmstudio:qwen2.5-coder-1.5b-instruct"),
])
def test_enter_runs_what_was_typed(typed, expected):
    assert _type([("text", typed), ("enter", "")]) == expected


def test_enter_on_a_bare_prefix_still_completes_the_command():
    assert _type([("text", "/mo"), ("enter", ""), ("enter", "")]) == "/model"


def test_tab_completes_a_literal_argument_only():
    assert _type([("text", "/model cl"), ("tab", ""), ("enter", "")]) == "/model claude"
    assert completed_argument("/model cl", "/model claude[:MODEL]") == "/model claude"
    assert completed_argument("/model x", "/model [MODEL]") == ""
    assert completed_argument("/keep o", "/keep on|off") == "/keep on"
