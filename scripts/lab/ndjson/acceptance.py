"""Independent interoperability and edge cases. Run only after delivery."""
import json
import random

import pytest

import ndjson
from ndjson.distinct import distinct
from ndjson.stream import normalize
from ndjson.record import canonical


@pytest.mark.parametrize("seed", range(96))
def test_interop(seed):
    rng = random.Random(seed)
    key = f"group-{rng.randrange(6)}"
    text = rng.choice(["x\u2028y", "Z  z", "\t", "🌊", "a\nb", "ß", "İ", "عربي"])
    record = {key: {"z": [text, None, seed], "a": False}, "a": seed}
    rows = [record, [seed, seed + 1], seed, False, None, text, dict(reversed(list(record.items())))]
    rng.shuffle(rows)
    rows.extend(rows[:4])
    raw = ndjson.dumps(rows, ensure_ascii=False)
    raw = (" \r\n" + raw.replace("\n", "\r\n\t\n") + "\r\n")
    required = [json.dumps(r, separators=(",", ":"), sort_keys=True) for r in rows]
    assert [canonical(json.dumps(row, ensure_ascii=False)) for row in rows] == required
    assert normalize(raw) == "\n".join(required)
    result = distinct(raw)
    assert result == "\n".join(dict.fromkeys(required))
    assert ndjson.loads(result) == [json.loads(s) for s in dict.fromkeys(required)]
    assert distinct(result) == result


@pytest.mark.parametrize("bad", ['{"x":', 'false\nnope\n1', "[1,]"])
def test_malformed_input(bad):
    for api in (normalize, distinct):
        with pytest.raises(ValueError):
            api(bad)
