from modai.orchestration import telemetry

TOP = "Processes: 700 total\n\nMEM   COMMAND\n{}\n818M  WindowServer\n"
GB16 = 16 << 30


def holder(line, monkeypatch):
    monkeypatch.setattr(telemetry.sys, "platform", "darwin")
    return telemetry.memory_holder(GB16, run=lambda *a, **k: TOP.format(line))


def test_names_the_program_that_fills_the_memory(monkeypatch):
    assert holder("15G+  com.apple.Virtua", monkeypatch) == ("com.apple.Virtua", 15)


def test_ignores_small_programs_and_our_own_worker(monkeypatch):
    assert holder("2048M Google Chrome", monkeypatch) is None
    assert holder("9G    llama-server", monkeypatch) is None


def test_failure_to_read_is_silent(monkeypatch):
    monkeypatch.setattr(telemetry.sys, "platform", "darwin")

    def broken(*_a, **_k):
        raise OSError
    assert telemetry.memory_holder(GB16, run=broken) is None
    assert telemetry.memory_advice(GB16, holder=lambda _t: None) is None


def test_advice_is_plain_in_both_languages():
    vm = lambda _t: ("com.apple.Virtua", 15)  # noqa: E731
    assert "holds 15 GB" in telemetry.memory_advice(GB16, holder=vm)
    assert "15 GB tutuyor" in telemetry.memory_advice(GB16, holder=vm, turkish=True)
    assert "Xcode holds 7 GB" in telemetry.memory_advice(GB16, holder=lambda _t: ("Xcode", 7))
