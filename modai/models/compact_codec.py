"""Isolated, one-shot codec. Run with Strata's Python so its packages stay private."""
import json
from pathlib import Path
import sys


def main():
    control, pack = map(Path, sys.argv[1:3])
    sys.path[:0] = [str(control), str(control / "tools")]
    import strata_tokenizer
    from serve.frontend import ChatTemplate

    def read(name):
        return json.loads((pack / name).read_text(encoding="utf8"))

    meta = read("tokenizer.json")
    if meta["pre"] != "qwen4" or meta["vocab_size"] != 248320:
        raise ValueError("Expected the Qwen4 tokenizer")
    vocab = read("vocab.json")
    tokens = [None] * len(vocab)
    for text, index in vocab.items():
        tokens[index] = text
    merges = [m for m in (pack / "merges.txt").read_text(encoding="utf8").split("\n") if m]
    codec = strata_tokenizer.Tokenizer(tokens, merges, read("token_type.json"), "qwen4",
                                       meta["special_ids"], normalizer=meta.get("normalizer"))
    data = json.load(sys.stdin)
    if "ids" in data:
        result = codec.decode(data["ids"], errors="replace" if data.get("preview") else "strict")
    else:
        template = ChatTemplate(pack / "chat_template.jinja")
        prompt = template.render(data["messages"], enable_thinking=False)
        result = codec.encode(prompt + data.get("prefix", ""), parse_special=True)
    print(json.dumps(result))


if __name__ == "__main__":
    main()
