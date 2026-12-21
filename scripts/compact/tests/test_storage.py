from page_count import blocks
from image_space import reserve
from free_space import remaining


def test_blocks():
    assert blocks(payload=1, block=1) == 1
    assert blocks(payload=2, block=1) == 2
    assert blocks(payload=4, block=1) == 4
    assert blocks(payload=5, block=3) == 2
    assert blocks(payload=11, block=5) == 3
    assert blocks(payload=0, block=7) == 0
    assert blocks(payload=3, block=5) == 1
    assert blocks(payload=7, block=7) == 1
    assert blocks(payload=24, block=6) == 4
    assert blocks(payload=22, block=4) == 6
    assert blocks(payload=63, block=9) == 7
    assert blocks(payload=8, block=3) == 3
    assert blocks(payload=9, block=2) == 5


def test_reserve():
    assert reserve(payload=1, block=1, copies=1) == 1
    assert reserve(payload=2, block=1, copies=1) == 2
    assert reserve(payload=4, block=1, copies=1) == 4
    assert reserve(payload=5, block=3, copies=2) == 4
    assert reserve(payload=11, block=5, copies=4) == 12
    assert reserve(payload=0, block=7, copies=2) == 0
    assert reserve(payload=3, block=5, copies=6) == 6
    assert reserve(payload=7, block=7, copies=3) == 3
    assert reserve(payload=24, block=6, copies=2) == 8
    assert reserve(payload=22, block=4, copies=1) == 6
    assert reserve(payload=63, block=9, copies=3) == 21
    assert reserve(payload=8, block=3, copies=5) == 15
    assert reserve(payload=9, block=2, copies=3) == 15


def test_remaining():
    assert remaining(payload=1, block=1, copies=1, budget=10) == 9
    assert remaining(payload=2, block=1, copies=1, budget=8) == 6
    assert remaining(payload=4, block=1, copies=1, budget=6) == 2
    assert remaining(payload=5, block=3, copies=2, budget=8) == 4
    assert remaining(payload=11, block=5, copies=4, budget=3) == -9
    assert remaining(payload=0, block=7, copies=2, budget=0) == 0
    assert remaining(payload=3, block=5, copies=6, budget=13) == 7
    assert remaining(payload=7, block=7, copies=3, budget=3) == 0
    assert remaining(payload=24, block=6, copies=2, budget=1) == -7
    assert remaining(payload=22, block=4, copies=1, budget=19) == 13
    assert remaining(payload=63, block=9, copies=3, budget=20) == -1
    assert remaining(payload=8, block=3, copies=5, budget=10) == -5
    assert remaining(payload=9, block=2, copies=3, budget=100) == 85


def test_planner(tmp_path, monkeypatch, capsys):
    import json
    from types import SimpleNamespace
    import space_plan

    for free, expected_exit, left in [(1000, 0, 805), (195, 0, 0), (194, 1, -1)]:
        monkeypatch.setattr(space_plan.shutil, "disk_usage", lambda _: SimpleNamespace(free=free << 20))
        assert space_plan.main([str(tmp_path), "--image-bytes", "67915964"]) == expected_exit
        assert json.loads(capsys.readouterr().out) == dict(image_mib=65, reserve_mib=195, free_mib=free,
                                                          remaining_mib=left, fits=expected_exit == 0)
    assert not list(tmp_path.iterdir())
