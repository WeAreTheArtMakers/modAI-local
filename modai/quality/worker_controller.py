"""Standalone pytest controller for a trusted, disposable delivery.

Only the controller imports this file. Workers load the project's own code from
their assigned checkout. No installed MODAI sources are added to their path.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
import sys


def digest(text):
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()


def manifest(ids):
    return digest(json.dumps(sorted(ids), ensure_ascii=True, separators=(",", ":")))


def order_files(queue, weights, priorities):
    """Risk first, then expected duration. Never add, drop or split a file."""

    def estimate(path):
        key = digest(path)
        return priorities.get(key, 0), weights.get(key, len(queue[path]) * 0.08)

    for path in sorted(queue, key=estimate, reverse=True):
        queue.move_to_end(path)


class Ledger:
    def __init__(self, copies, weights, priorities=None):
        self.copies = {str(Path(path).resolve()) for path in copies}
        self.weights = weights
        self.priorities = priorities or {}
        self.started = {}
        self.collected = {}
        self.failed = False
        self.phases = defaultdict(Counter)
        self.work = defaultdict(float)
        self.counts = Counter()
        self.modules = defaultdict(float)
        self.owner = {}

    def pytest_xdist_setupnodes(self, config, specs):
        if len(specs) != len(self.copies):
            raise ValueError("Unexpected pytest process count")
        for spec, folder in zip(specs, sorted(self.copies)):
            if not spec.popen or spec.chdir:
                raise ValueError("Local pytest workers required")
            # execnet applies chdir before pytest imports any project modules.
            spec.execmodel = "main_thread_only"
            spec.chdir = folder

    def pytest_configure_node(self, node):
        location = str(Path(node.gateway._rinfo().cwd).resolve())
        if location not in self.copies or location in self.started.values():
            raise ValueError("Worker did not start in its assigned Git copy")
        self.started[node.gateway.id] = location

    def pytest_xdist_node_collection_finished(self, node, ids):
        self.collected[node.gateway.id] = tuple(ids)

    def pytest_testnodedown(self, node, error):
        if error:
            self.failed = True

    def pytest_runtest_logreport(self, report):
        worker = getattr(report, "worker_id", "")
        name = report.nodeid
        module = name.partition("::")[0]
        if worker not in self.started or self.owner.setdefault(module, worker) != worker:
            self.failed = True
        self.work[worker] += report.duration
        self.modules[digest(module)] += report.duration
        self.phases[report.when][name] += 1
        if report.when == "setup" and report.skipped:
            self.phases["skip_setup"][name] += 1
        if report.when == "teardown":
            self.counts[worker] += 1
        if report.failed:
            self.failed = True

    def pytest_xdist_make_scheduler(self, config, log):
        from xdist.scheduler.loadfile import LoadFileScheduling

        weights, priorities = self.weights, self.priorities

        class WeightedFiles(LoadFileScheduling):
            ordered = False

            def _assign_work_unit(self, node):
                # Change the order once. Keep xdist's group affinity and dynamic
                # refill without re-hashing the entire queue on each assignment.
                if (weights or priorities) and not self.ordered:
                    order_files(self.workqueue, weights, priorities)
                    self.ordered = True
                super()._assign_work_unit(node)

        return WeightedFiles(config, log)

    def summary(self):
        ids = next(iter(self.collected.values()), ())
        expected = Counter(ids)
        complete = bool(
            ids
            and not self.failed
            and set(self.started.values()) == self.copies
            and self.started.keys() == self.collected.keys()
            and all(seq == ids for seq in self.collected.values())
            and len(expected) == len(ids)
            and self.phases["setup"] == self.phases["teardown"] == expected
            and self.phases["call"] + self.phases["skip_setup"] == expected
        )
        return dict(
            complete=complete,
            collected=len(ids),
            manifest=manifest(ids),
            workers=[
                dict(tests=self.counts[w], seconds=round(self.work[w], 3)) for w in sorted(self.started)
            ],
            modules={k: round(v, 4) for k, v in self.modules.items()},
        )


def main():
    # Keep the project entry relative. xdist snapshots this list and passes
    # it to each child after the child has changed to its private checkout.
    sys.path[0] = ""
    import pytest

    plan = Path(sys.argv.pop(1))
    options = json.loads(plan.read_bytes())
    ledger = Ledger(options["copies"], options["weights"], options.get("priorities"))
    result = pytest.main(sys.argv[1:], plugins=[ledger])
    report = ledger.summary()
    with plan.with_suffix(".result").open("x", encoding="utf-8") as stream:
        json.dump(report, stream)
    if result == 0 and not report["complete"]:
        print("Incomplete or inconsistent distributed pytest manifest", file=sys.stderr)
        return 1
    return int(result)


if __name__ == "__main__":
    raise SystemExit(main())
