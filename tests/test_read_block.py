"""Streamed Qwen4 models read long prompts in larger blocks. Others keep 512."""
import pytest

from modai.models.gguf_info import read_block


@pytest.mark.parametrize("architecture,route,context,block", [
    ("qwen4exp", 290979840, 8192, 2048),
    ("qwen4exp", 290979840, 32768, 2048),
    ("qwen4exp", 290979840, 2048, 512),   # the block would fill the whole context
    ("qwen4exp", 629669888, 8192, 2048),   # 4-bit
    ("qwen4exp", 1200000000, 32768, 512),  # 8-bit: not measured
    ("qwen3next", 290979840, 32768, 512),
    ("qwen4exp", 0, 32768, 512),          # unknown size
])
def test_block_size(architecture, route, context, block):
    assert read_block(dict(architecture=architecture, routed_bytes_per_token=route), context) == block


def test_index_without_sizes_keeps_the_old_block():
    assert read_block(dict(architecture="qwen4exp"), 32768) == 512
