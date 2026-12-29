from modai.models import make_room as m


def run(target, *, room=2000, gives=1.0, out_step=0, level=1, free_disk=100 << 30, swap_step=0):
    state = dict(t=0.0, held=0, out=0.0, swap=0.0)

    def take():
        state["held"] += 1
        state["out"] += out_step
        state["swap"] += swap_step
        return object()

    def sleep(s):
        state["t"] += s

    row = m.make_room(target, numbers=lambda: (state["swap"], state["out"], level), clock=lambda: state["t"], sleep=sleep,
                      room=lambda: dict(room=room - state["held"] * m.STEP * (1 - gives)), take=take, disk=lambda: free_disk)
    return row[0]


def test_holds_until_the_target_is_reached():
    row = run(3000)
    assert row["reason"] == "enough" and row["before"] + row["held"] >= 3000 > row["before"] + row["held"] - m.STEP


def test_takes_nothing_when_there_is_room():
    assert run(1500)["held"] == 0


def test_stops_at_every_limit():
    assert run(6000, swap_step=100)["reason"] == "swap"
    assert run(6000, out_step=200)["reason"] == "swap"
    assert run(6000, level=4)["reason"] == "pressure" and run(6000, level=4)["held"] == 0
    assert run(6000, free_disk=1 << 30)["reason"] == "disk"
    assert run(6000, gives=0)["reason"] == "time"


def test_waits_while_pages_go_to_the_disk():
    assert run(3000, out_step=30)["seconds"] > run(3000)["seconds"] + 5
