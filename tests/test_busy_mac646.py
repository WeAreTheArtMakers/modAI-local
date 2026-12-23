"""A Mac on which other programs page all the time must still be able to work, and stay protected."""
import types

import pytest

from modai.models import metal
from modai.orchestration.scheduler import InferencePaused

GB16 = 16 << 30


def snap(free, rate):
    return types.SimpleNamespace(free_percent=free, swapout_pages_per_second=rate, total_bytes=GB16)


@pytest.fixture
def mac(monkeypatch):
    state = types.SimpleNamespace(now=0.0, heat="fair", rows=iter(()), last=snap(33, 0))
    monkeypatch.setattr(metal, "host_overload", lambda: None)
    monkeypatch.setattr(metal, "sample", lambda _s: {"thermal": state.heat})
    monkeypatch.setattr(metal, "memory_advice", lambda _t: None)
    monkeypatch.setattr(metal.os, "getloadavg", lambda: (3, 3, 3))
    state.probe = lambda **_k: next(state.rows)
    state.clock = lambda: state.now
    state.sleep = lambda s: setattr(state, "now", state.now + max(s, 1))
    return state


def wait(mac, rows, **extra):
    mac.rows = iter(rows)
    return metal.wait_for_room(500, clock=mac.clock, sleep=mac.sleep, probe=mac.probe, continuous=True,
                               wait_until_deadline=True, **extra)


def test_a_short_quiet_moment_starts_the_model_after_a_long_wait(mac):
    rows = [snap(33, 9000)] * 60 + [snap(33, 0)] + [snap(33, 9000)] * 9 + [snap(33, 0), snap(33, 80)] + [snap(33, 9000)] * 500
    assert 70 <= wait(mac, rows, between_waves=True) <= 73  # one quiet sample alone is not enough
    mac.now = 0
    with pytest.raises(InferencePaused):
        wait(mac, rows)


def test_the_share_of_free_memory_and_serious_heat_still_block(mac):
    with pytest.raises(InferencePaused):
        wait(mac, [snap(20, 0)] * 600, between_waves=True)
    mac.now, mac.heat = 0, "serious"
    with pytest.raises(InferencePaused):
        wait(mac, [snap(40, 0)] * 600, between_waves=True)


def freeze(mac, monkeypatch, rows, **extra):
    signals, rows = [], iter(rows)
    monkeypatch.setattr(metal, "mac_resource_snapshot", lambda **_k: next(rows))
    monkeypatch.setattr(metal.time, "monotonic", mac.clock)
    stop = types.SimpleNamespace(wait=lambda s: mac.sleep(s), is_set=lambda: False)
    proc = types.SimpleNamespace(send_signal=signals.append, poll=lambda: None)
    receipt = {}
    done = metal.cool_owned_server(proc, stop=stop, deadline=1000, receipt=receipt, stage="candidate", limit=24, window=60, **extra)
    assert signals == [metal.signal.SIGSTOP, metal.signal.SIGCONT]
    return done, receipt["cooldowns"][0]


def test_paging_that_goes_on_without_the_model_does_not_hold_it(mac, monkeypatch):
    done, row = freeze(mac, monkeypatch, [snap(33, 8000)] * 70, before=9000)
    assert done and row["others"] and row["seconds"] == 5


def test_paging_that_falls_with_the_pause_was_ours(mac, monkeypatch):
    done, row = freeze(mac, monkeypatch, [snap(33, 9000)] + [snap(33, 900)] * 9 + [snap(33, 0)], before=9000)
    assert done and "others" not in row and row["seconds"] == 11


def test_low_memory_still_ends_the_worker(mac, monkeypatch):
    done, _ = freeze(mac, monkeypatch, [snap(33, 9000)] * 2 + [snap(12, 9000)], before=9000)
    assert not done


def test_without_a_rate_from_before_the_old_rule_holds(mac, monkeypatch):
    done, _ = freeze(mac, monkeypatch, [snap(33, 8000)] * 90)
    assert not done


def test_a_freeze_before_the_first_pressure_sample_works(monkeypatch):
    session = object.__new__(metal.ResidentGGUF)
    session.receipt, session.stop, session.deadline, session.stage = {}, None, 0, "candidate"
    session.text_saved, seen = 0, []
    monkeypatch.setattr(session, "notice", lambda: None, raising=False)
    monkeypatch.setattr(metal, "cool_owned_server", lambda proc, **k: seen.append(k) or True)
    assert session._cool(types.SimpleNamespace()) and "before" not in seen[0]
