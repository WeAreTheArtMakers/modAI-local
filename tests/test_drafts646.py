"""The drafting block inside a model: on only where the weights and the worker support it."""
import pytest

from modai.models import gguf_info as gguf

HELP = "--spec-type none,draft-mtp,ngram-simple --spec-draft-n-max N --spec-draft-n-ubatch N"
QWEN = dict(architecture="qwen4exp", draft_layers=1)


def test_drafts_need_the_block_and_a_worker_that_knows_it(monkeypatch):
    monkeypatch.delenv("MODAI_SSD_DRAFTS", raising=False)
    assert gguf.draft_tokens(QWEN, HELP) == gguf.DRAFT_TOKENS > 0
    assert gguf.draft_tokens(dict(QWEN, draft_layers=0), HELP) == 0
    assert gguf.draft_tokens(dict(QWEN, architecture="deepseek2"), HELP) == 0
    assert gguf.draft_tokens(QWEN, HELP.replace("draft-mtp,", "")) == 0


def test_drafts_can_be_turned_off(monkeypatch):
    monkeypatch.setenv("MODAI_SSD_DRAFTS", "0")
    assert gguf.draft_tokens(QWEN, HELP) == 0 and gguf.draft_flags(0) == ()
    monkeypatch.setenv("MODAI_SSD_DRAFTS", "12")
    with pytest.raises(ValueError, match="0 to 4"):
        gguf.draft_tokens(QWEN, HELP)


def test_flags_name_the_block_and_its_limit():
    flags = gguf.draft_flags(2)
    assert flags[:4] == ("--spec-type", "draft-mtp", "--spec-draft-n-max", "2")
