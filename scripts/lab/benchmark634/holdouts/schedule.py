import pytest
from schedule import Scheduler


@pytest.mark.parametrize("size", [1, 2, 5, 8])
@pytest.mark.parametrize("index", [0, -1])
def test_remove(size, index):
    scheduler = Scheduler()
    jobs = [scheduler.every(i + 1).minutes.do(int) for i in range(size)]
    removed = jobs.pop(index)
    scheduler.cancel_job(removed)
    scheduler.cancel_job(removed)
    assert scheduler.jobs == jobs
