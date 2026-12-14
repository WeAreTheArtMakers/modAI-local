import hashlib
import json
import time
from copy import deepcopy

import pytest

from config import Settings
from modai.orchestration import consult
from orchestrator import build_parser
from providers import CloudRequestError


@pytest.fixture
def case(tmp_path):
    root = tmp_path.resolve()
    (root / "a.py").write_text("fixed = True")
    settings = Settings(
        cloud_enabled=True,
        cloud_provider="openai",
        cloud_model="judge",
        cloud_input_usd_per_million=2,
        cloud_output_usd_per_million=4,
        cloud_usd_limit=1,
    )
    state = dict(
        model="local",
        mode="solo",
        task="Fix a.py",
        usage={},
        isolated=True,
        changed_paths=["a.py"],
        test_baseline={},
        verification={"verdict": "PASS", "checks": []},
    )
    consult.bind(state, settings, local_first=True, review=True, permitted=True, resume=False)
    return root, state, settings


def invoke(case, calls, output="approve", patch=b"diff --git a/a.py b/a.py\n+fixed = True"):
    root, state, settings = case
    saved = []

    class Judge:
        def __init__(self, provider, model, timeout):
            assert (provider, model) == ("openai", "judge")

        def chat(self, **kwargs):
            assert saved[-1]["cloud_uncertain"]
            calls.append(kwargs)
            if output == "timeout":
                raise CloudRequestError("openai", "timeout")
            return dict(
                prompt_eval_count=90,
                eval_count=10,
                message=dict(
                    content=json.dumps(
                        dict(
                            decision=output.removeprefix("long_"),
                            note="Review result"
                            if output not in {"long_approve", "long_block"}
                            else "x" * 887,
                        )
                    )
                ),
            )

    return consult.ask(
        root,
        state,
        settings,
        "review",
        lambda: saved.append(deepcopy(state)),
        time.monotonic() + 60,
        patch=patch,
        transport=Judge,
    )


def test_review_is_billed_and_bound_to_exact_content(case):
    calls = []
    row = invoke(case, calls)
    assert (
        row["decision"] == "approve"
        and row["sha256"] == hashlib.sha256(b"diff --git a/a.py b/a.py\n+fixed = True").hexdigest()
    )
    assert case[1]["usage"]["cloud_tokens"] == 100
    assert case[1]["cloud_cost_usd_estimate"] == pytest.approx(0.00022)
    assert invoke(case, calls) == row
    assert not invoke(case, calls, patch=b"another")
    assert len(calls) == 1 and "tools" not in calls[0]


@pytest.mark.parametrize("issue", ["secret", "budget", "oversize", "test", "offline", "token", "change"])
def test_opinion_never_sends_on_invalid_scope(case, issue):
    root, state, settings = case
    patch = b"+regular"
    if issue == "secret":
        patch = b"+password=hello"
    if issue == "budget":
        state["opinion_limit"] = 0.000001
    if issue == "oversize":
        patch = b"x" * 3300
    if issue == "test":
        state["test_baseline"] = {"a.py": "sig"}
    if issue == "offline":
        settings.internet_enabled = False
    if issue == "token":
        state["cloud_token_budget"] = 2
    if issue == "change":
        settings.cloud_provider = "groq"
    calls = []
    assert invoke(case, calls, patch=patch) is None
    assert not calls


def test_unknown_charge_and_invalid_review_do_not_approve(case):
    calls = []
    assert invoke(case, calls, "timeout") is None
    assert case[1]["cloud_uncertain"]
    assert not invoke(case, calls)
    assert len(calls) == 1


def test_local_first_explicit_permissions_and_no_escalation_on_restart(case):
    _, state, settings = case
    parser = build_parser()
    args = parser.parse_args("--intelligent --local-first --cloud-review --trust-project-commands".split())
    with pytest.raises(ValueError):
        consult.configure(args, settings)
    args.internet = args.allow_cloud = True
    args.cloud_budget_usd = 2
    consult.configure(args, settings)
    assert args.auto_model and args.auto_mode and args.mode == "solo"
    assert settings.cloud_usd_limit == 1 and state["offline"] and not state["cloud_allowed"]
    with pytest.raises(ValueError):
        consult.bind(state, settings, local_first=True, review=False, permitted=True, resume=True)


def test_help_only_after_repeated_real_failure(case):
    _, state, settings = case
    state.update(
        status="needs_attention",
        phase="needs_attention",
        cycles_left=2,
        verification=dict(verdict="FAIL", sequence=1, checks=[dict(name="pytest", verdict="FAIL")]),
    )
    assert not consult.needs_help(state)
    state["verification"]["sequence"] = 2
    assert consult.needs_help(state)
    state["verification"]["checks"].append(dict(name="test_integrity", verdict="FAIL"))
    assert not consult.needs_help(state)


def test_verbose_objection_is_retained_but_never_weaken_the_approval_gate(case):
    row = invoke(case, [], "long_block")
    assert row["decision"] == "block" and len(row["note"]) == 600


def test_oversize_approval_remains_invalid(case):
    assert invoke(case, [], "long_approve") is None
    assert case[1]["opinions"]["review"]["decision"] == "invalid"


def test_partial_task_does_not_receive_review_approval(case):
    calls = []
    case[1]["task"] = "a" * 421
    assert invoke(case, calls) is None and not calls
