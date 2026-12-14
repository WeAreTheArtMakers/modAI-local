import pytest

from modai.orchestration.continuity import remaining, service_pause, wait_until_ready


def test_overnight_clock_cannot_be_reset_by_restart_or_sleep():
    state = {"retry_at": 35}
    now = [0]

    def wall():
        return now[0]

    assert remaining(state, 1, wall=wall) == 3600
    now[0] = 20
    assert remaining(state, 2, wall=wall) == 3580
    wait_until_ready(state, 100, wall=wall, clock=wall, sleep=lambda dt: now.__setitem__(0, now[0] + dt))
    assert now == [35] and "retry_at" not in state
    with pytest.raises(ValueError):
        remaining(state, 2, wall=lambda: 3900)


def test_service_retry_is_bounded_and_respects_provider_and_local_limits():
    state = dict(
        resume_automatically=True,
        auto_mode=True,
        isolated=True,
        write_allowed=True,
        status="needs_attention",
        phase="needs_attention",
        cycles_left=3,
        metrics=dict(handoff_reason="transport", service_error="rate_limit", retry_after=50),
    )
    assert service_pause(state, 100) == 50
    assert service_pause(state, 52) is None
    for delta in (
        dict(service_retries=4),
        dict(cloud_budget_pause=True),
        dict(cycles_left=0),
        dict(isolated=False),
        dict(phase="delivery_failed"),
        dict(resume_automatically=False),
        dict(verification=dict(checks=[dict(verdict="FAIL")])),
    ):
        assert service_pause({**state, **delta}, 500) is None
    for code in ("authentication", "authorization", "invalid_response", "quota"):
        state["metrics"]["service_error"] = code
        assert service_pause(state, 500) is None
