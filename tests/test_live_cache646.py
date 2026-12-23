import types

from modai.models.live_cache import CALM, SETTLE, LiveCache

GIB16 = 16 << 30


def snap(free, rate):
    return types.SimpleNamespace(free_percent=free, swapout_pages_per_second=rate, total_bytes=GIB16)


def test_pressure_halves_the_cache_once_per_settling_time(tmp_path):
    cache = LiveCache(1024, tmp_path)
    assert cache.step(snap(40, 900), 0) == 512
    assert (tmp_path / "modai-cache").read_text() == "512\n"
    assert cache.step(snap(40, 900), SETTLE - 1) is None
    assert cache.step(snap(18, 0), SETTLE) == 256
    assert cache.step(snap(40, 900), 2 * SETTLE) == 128
    assert cache.step(snap(10, 9000), 9 * SETTLE) is None  # never below the floor


def test_it_grows_one_step_after_calm_and_waits_longer_after_a_setback(tmp_path):
    cache = LiveCache(256, tmp_path)
    assert cache.step(snap(60, 0), 0) is None
    assert cache.step(snap(60, 0), CALM) == 512
    assert cache.step(snap(60, 600), CALM + SETTLE) == 256
    start = CALM + 2 * SETTLE
    assert cache.step(snap(60, 0), start) is None
    assert cache.step(snap(60, 0), start + CALM) is None
    assert cache.step(snap(60, 0), start + 2 * CALM) == 512


def test_a_little_paging_restarts_the_calm_time(tmp_path):
    cache = LiveCache(256, tmp_path)
    cache.step(snap(60, 0), 0)
    cache.step(snap(60, 3), CALM - 1)
    assert cache.step(snap(60, 0), CALM) is None


def test_the_reserve_for_other_programs_is_kept(tmp_path):
    # 40% of 16 GiB is 6.4 GiB. The reserve is 6 GiB, so 512 more MiB do not fit.
    cache = LiveCache(512, tmp_path)
    cache.step(snap(40, 0), 0)
    assert cache.step(snap(40, 0), 10 * CALM) is None
    assert cache.step(snap(45, 0), 11 * CALM) == 1024


def test_missing_numbers_change_nothing_and_the_answer_is_read(tmp_path):
    cache = LiveCache(512, tmp_path)
    assert cache.step(snap(None, None), 0) is None
    assert cache.confirmed() is None
    (tmp_path / "modai-cache-size").write_text("256\n")
    assert cache.confirmed() == 256


def test_a_pinned_size_is_never_changed(tmp_path):
    from modai.models.metal import ResidentGGUF
    session = ResidentGGUF.__new__(ResidentGGUF)
    session.receipt = {}
    session.client = types.SimpleNamespace(live_cache_active=False, _directory=types.SimpleNamespace(name=str(tmp_path)))
    session._fit_cache(snap(5, 9000))
    assert not list(tmp_path.iterdir())
    session.client = types.SimpleNamespace(live_cache_active=True, expert_cache_mib=512,
                                           _directory=types.SimpleNamespace(name=str(tmp_path)))
    told = []
    session.resized = told.append
    session._fit_cache(snap(30, 9000))
    assert told == [256] and session.receipt["live_cache"][0]["new"] == 256
