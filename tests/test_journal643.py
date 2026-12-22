import json
import threading
import time
from types import SimpleNamespace as NS

import httpx
import pytest

from modai.core import cli_continuity, cli_contract
from modai.models import cost_forecast, gguf_info, metal
from modai.models.inference_journal import InferenceJournal, WINDOW
from modai.orchestration.scheduler import InferencePaused
from test_verified641 import Generator, project641  # noqa: F401

ANSWER = list(range(100, 119)) + [2]  # 19 tokens, then the end token


class Worker:
    """A deterministic stand-in with the pinned server's slot semantics."""

    def __init__(self, folder, prompt=300, die_at=None):
        self.folder, self.prompt, self.die_at = folder, list(range(1000, 1000 + prompt)), die_at
        self.cache, self.evaluated, self.seeds, self.calls = [], 0, {}, 0

    def post(self, url, json, timeout=None):
        return NS(raise_for_status=lambda: None, json=lambda data=self.reply(url, json): data)

    def reply(self, url, body):
        path = self.folder / body.get("filename", "x")
        if url == "/apply-template":
            return {"prompt": body["messages"][0]["content"]}
        if url == "/tokenize":
            return {"tokens": self.prompt if body["content"] == "ask" else self.prompt[:-1] + [7]}
        if url == "/detokenize":
            return {"content": " ".join(map(str, body["tokens"]))}
        if "save" in url:
            path.write_text(json.dumps(self.cache))
            return dict(n_saved=len(self.cache), n_written=path.stat().st_size)
        if "restore" in url:
            self.cache = json.loads(path.read_text())
            return dict(n_restored=len(self.cache), n_read=path.stat().st_size)
        self.calls += 1
        if self.die_at == self.calls:
            raise httpx.RemoteProtocolError("worker stopped")
        ids, count = body["prompt"], body["n_predict"]
        kept = 0
        while kept < min(len(ids) - 1, len(self.cache)) and self.cache[kept] == ids[kept]:
            kept += 1
        pending = len(ids) - kept
        position = len(ids) - len(self.prompt)
        new = ANSWER[position:position + count] if count else []
        self.seeds[len(ids)] = body["seed"]
        self.cache = ids + new[:-1]
        self.evaluated += pending + len(new[:-1])
        return dict(tokens=new, stop_type="eos" if new[-1:] == [2] else "limit",
                    timings=dict(cache_n=kept, prompt_n=len(ids) - kept))


def make(tmp_path, name, *, resume=None, fresh=False, forecast=None, engine="e", commit="sha", **kw):
    folder = tmp_path / name
    folder.mkdir()
    worker = Worker(folder, **kw)
    client = NS(_directory=NS(name=str(folder)), http=worker, timeout=60, predictive_ubatch=128)
    session = NS(client=client, engine_key=engine, context=1024, deadline=time.monotonic() + 100,
                 receipt=dict(pressure=[]), stage="candidate", reason=None, stop=threading.Event())
    state = dict(workspace="w", base_commit=commit, cli_contract={"target": "p.py"}, resumed_from=resume)
    return InferenceJournal(session, state, root=tmp_path / "cache", fresh=fresh, forecast=forecast), worker


ASK = [{"role": "user", "content": "ask"}]


def test_uninterrupted_answer_and_cleanup(tmp_path):
    journal, worker = make(tmp_path, "one")
    reply = journal.ask(ASK, 64, 0.1)
    assert reply["message"]["content"] == " ".join(map(str, ANSWER[:-1]))
    assert (reply["done_reason"], reply["prompt_eval_count"], reply["eval_count"]) == ("stop", 300, 20)
    # Blocks and windows never evaluate a token twice.
    assert worker.evaluated == 300 + len(ANSWER) - 1
    assert not journal.meta.stat().st_mode & 0o077
    assert len(list(journal.root.glob("*.kv"))) == 1
    journal.finish(False)
    assert not list(journal.root.iterdir())


@pytest.mark.parametrize("die_at", range(2, 7))
def test_every_interruption_resumes_the_same_answer(tmp_path, die_at):
    whole, reference = make(tmp_path, "whole")
    expected = whole.ask(ASK, 64, 0.1)
    whole.finish(False)
    one, first = make(tmp_path, "one", die_at=die_at)
    with pytest.raises(httpx.RemoteProtocolError):
        one.ask(ASK, 64, 0.1)
    one.finish(True)
    assert one.row["retained"]
    two, second = make(tmp_path, "two", resume="one")
    assert two.ask(ASK, 64, 0.1) == expected
    assert two.row["cached_tokens"] > 0
    # Nothing saved is evaluated again and the sampled positions match.
    assert first.evaluated + second.evaluated <= reference.evaluated + 1
    assert {**first.seeds, **second.seeds}.items() <= reference.seeds.items()


def test_new_run_reuses_the_prompt_but_not_the_answer(tmp_path):
    one, _ = make(tmp_path, "one", die_at=5)
    with pytest.raises(httpx.RemoteProtocolError):
        one.ask(ASK, 64, 0.1)
    two, worker = make(tmp_path, "two")
    two.ask(ASK, 64, 0.1)
    assert two.row["resumed_tokens"] == 0 and two.row["restored_prompt"] == 300
    assert worker.evaluated == len(ANSWER)
    three, worker = make(tmp_path, "three", fresh=True)
    three.ask(ASK, 64, 0.1)
    assert worker.evaluated == 300 + len(ANSWER) - 1


@pytest.mark.parametrize("change", ["engine", "commit", "prompt", "state", "meta", "expired", "symlink"])
def test_records_cannot_cross_work_or_survive_damage(tmp_path, change):
    one, _ = make(tmp_path, "one", die_at=5)
    with pytest.raises(httpx.RemoteProtocolError):
        one.ask(ASK, 64, 0.1)
    state = next(one.root.glob("*.kv"))
    if change == "state":
        state.write_text("[]")
    elif change == "meta":
        one.meta.write_text("[1]")
    elif change == "expired":
        one.meta.write_text(json.dumps(dict(json.loads(one.meta.read_text()), time=0)))
    elif change == "symlink":
        moved = state.rename(tmp_path / "moved")
        state.symlink_to(moved)
    options = {change: "other"} if change in ("engine", "commit") else {}
    two, worker = make(tmp_path, "two", resume="one", **options)
    messages = [{"role": "user", "content": "changed"}] if change == "prompt" else ASK
    reply = two.ask(messages, 64, 0.1)
    assert reply["eval_count"] == 20 and two.row["resumed_tokens"] == 0
    assert worker.evaluated == 300 + len(ANSWER) - 1


def test_failed_save_never_stops_generation(tmp_path, monkeypatch):
    journal, _ = make(tmp_path, "one")
    monkeypatch.setattr("modai.models.inference_journal.shutil.disk_usage", lambda p: NS(free=0))
    assert journal.ask(ASK, 64, 0.1)["done_reason"] == "stop"
    assert journal.row["save_error"] == "ValueError" and journal.row["saves"] == 0


def test_length_limit_and_changed_feedback(tmp_path):
    journal, _ = make(tmp_path, "one")
    reply = journal.ask(ASK, WINDOW, 0.1)
    assert (reply["done_reason"], reply["eval_count"]) == ("length", WINDOW)
    old = journal.meta
    journal.ask([{"role": "user", "content": "feedback"}], 64, 0.2)
    assert not old.exists() and journal.meta.exists()


def test_hold_waits_for_quiet_host_and_releases_after_limit(tmp_path, monkeypatch):
    journal, _ = make(tmp_path, "one")
    session = journal.session
    samples = session.receipt["pressure"]
    samples.append(dict(swap_pages_s=9000))
    seen = []

    def quiet(seconds):
        seen.append(session.stage)
        samples.append(dict(swap_pages_s=0))

    session.stop = NS(wait=quiet)
    journal.hold()
    assert seen == ["hold"] and session.stage == "candidate"
    samples.append(dict(swap_pages_s=9000))
    session.stop = NS(wait=lambda s: False)
    monkeypatch.setattr("modai.models.inference_journal.HOLD", 0)
    with pytest.raises(InferencePaused, match="resource pressure"):
        journal.hold()
    assert session.stage == "candidate"


def session_for(limit=None, used=0):
    return NS(engine_key="e", client=NS(predictive_ubatch=128), receipt=dict(
        ssd=dict(expert_bytes_per_token_no_cache=900, tensor_bytes=dict(experts=9000)),
        io_governor=dict(limit_bytes=limit), io=dict(child_read_bytes=used)))


def record(runs, name, tokens, size, engine="e", complete=True):
    (runs / name).mkdir(parents=True)
    (runs / name / "state.json").write_text(json.dumps(dict(metal=dict(
        engine_key=engine, journal=dict(decode=dict(tokens=tokens, read_bytes=size)),
        calls=[dict(complete=complete, output=tokens)]))))


def test_forecast_uses_measured_windows_of_the_same_engine(tmp_path):
    runs = tmp_path / "runs"
    first = cost_forecast.predict(session_for(), 130, runs)
    assert first["source"] == "weight layout"
    assert first["prefill_max_bytes"] == 9000 + 1800
    record(runs, "1", 10, 5000)
    record(runs, "2", 20, 14000)
    record(runs, "3", 20, 99000000, engine="other")
    record(runs, "4", 20, None)
    found = cost_forecast.predict(session_for(), 100, runs)
    assert (found["decode_bytes_per_token"], found["output_tokens"], found["samples"]) == (600, 20, 2)
    assert found["total_bytes"] == 9000 + 600 * 20
    with pytest.raises(InferencePaused, match="read budget insufficient"):
        cost_forecast.predict(session_for(limit=10000, used=5000), 0, runs)


@pytest.mark.parametrize("expression", [True, False])
def test_resume_keeps_the_original_request_form(tmp_path, expression):
    name = "20261222-000000-000001"
    keys = dict(engine="cli-contract", workspace="w", model="m", base_commit="s", cli_spec_name="t", cli_contract={})
    (tmp_path / name).mkdir()
    (tmp_path / name / "state.json").write_text(json.dumps(dict(
        keys, offline=True, status="paused", reason="Metal paused under resource pressure",
        metal=dict(journal={}, io_governor=dict(expression=expression)))))
    state = dict(keys)
    cli_continuity.recover(tmp_path, name, state, [])
    assert state["resumed_expression"] == ("yes" if expression else "no")


def test_recovered_pauses_continue_only_with_a_journal():
    proc = NS(send_signal=lambda s: None, poll=lambda: 0)
    receipt = dict(cooldowns=[{}] * 2)
    options = dict(stop=threading.Event(), deadline=time.monotonic() + 5, receipt=receipt, stage="candidate")
    assert not metal.cool_owned_server(proc, **options)
    assert len(receipt["cooldowns"]) == 2
    options["stop"].set()
    metal.cool_owned_server(proc, limit=24, **options)
    assert len(receipt["cooldowns"]) == 3
    assert gguf_info.PASS_UBATCH == 128


@pytest.mark.parametrize("policy", ["layer_pass", "other"])
def test_auto_mode_journal_is_limited_to_the_measured_profile(project641, policy):
    args, runs = project641
    seen = []

    class Local(Generator):
        def __init__(self, stop):
            super().__init__()
            self.stop_now = stop
            self.receipt["ssd"]["prefill_policy"] = dict(policy=policy)
            self.client = NS()

        def ask(self, *call):
            seen.append(getattr(self, "journal", None))
            if self.stop_now:
                raise InferencePaused("Metal paused under resource pressure during candidate")
            return super().ask(*call)

    with pytest.raises(InferencePaused) as stopped:
        cli_contract.execute(args, runs, Local(True))
    assert cli_contract.execute(args, runs, Local(False), prior=stopped.value.cli_run) == 0
    if policy == "other":
        assert seen == [None, None]
    else:
        first, second = seen
        assert not first.resume and second.resume and first.identity == second.identity
        assert second.row["retained"] is False
