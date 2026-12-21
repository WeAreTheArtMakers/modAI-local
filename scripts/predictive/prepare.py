"""Instrument a fresh local llama.cpp b13513 source copy for MODAI. No downloads."""
import argparse
import hashlib
from pathlib import Path

SOURCE = "9b690f6462a11bbeb9bdf29648a56f5336d352da8d187fedf146f7d56df1ea4d"


MODEL = "217061debf48140480df2f9ae41089fbbc20dfbf39e746895a99188e228c056c"


def instrument(path):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != SOURCE:
        raise ValueError("Expected unmodified llama.cpp b13513 src/llama-moe-cache.cpp")
    loader = path.with_name("llama-model.cpp")
    original = loader.read_bytes()
    if hashlib.sha256(original).hexdigest() != MODEL:
        raise ValueError("Expected unmodified llama.cpp b13513 src/llama-model.cpp")
    code = data.decode()
    header = Path(__file__).with_name("retention.h").read_text()
    ahead = Path(__file__).with_name("advise.inc").read_text()
    # Keep selected-slot protection, free-slot preference and actual transfers intact.
    for needle, replacement in [
        ("        if (!uploads.empty()) {", ahead + "\n        if (!uploads.empty()) {"),
        ("struct moe_cache_lru {", header + "\nstruct moe_cache_lru {\n    modai_predictor policy;"),
        ("this->n_expert = n_expert;", "this->n_expert = n_expert;\n        policy.init(n_layer, n_expert);"),
        ("std::ldexp((double) age, -c);", "std::ldexp((double) age + (policy.experts ? 1 : 0), -c) * policy.factor(key);"),
        ("            const int32_t s = candidate(c, il);", """            int remaining = policy.window(il);
            for (int32_t s = candidate(c, il); s >= 0 && remaining > 0; s = next[s]) {
            --remaining;
            if (is_selected(il, key_of[s])) continue;"""),
        ("                res_score = score;", "                res_score = score;\n            }"),
        ("clock[il] += n_tokens;", "policy.learn(il, uniq, (int) n_hit, (int) n_tokens);\n        clock[il] += n_tokens;"),
        ("bool in_graph = trace == nullptr", "bool in_graph = !modai_predictor::enabled() && trace == nullptr"),
    ]:
        if code.count(needle) != 1:
            raise ValueError("Unexpected source layout")
        code = code.replace(needle, replacement)
    # The engine bases eager file advice on total RAM, ignoring competing apps.
    # Under direct expert I/O avoid advising the entire ~10 GB of host experts.
    at = "    ml.init_mappings(prefetch,"
    guarded = """    if (ml.use_mmap && !use_mlock && getenv("MODAI_MOE_PREDICT") &&
            getenv("LLAMA_MOE_CACHE_DIRECT_IO")) {
        prefetch = false;
        LLAMA_LOG_INFO("MODAI: adaptive residency v1\\n");
        LLAMA_LOG_INFO("MODAI: demand-paged mmap with direct expert I/O requested\\n");
    }
"""
    text = original.decode()
    if text.count(at) != 1:
        raise ValueError("Unexpected model loader layout")
    loader.write_text(text.replace(at, guarded + at))
    path.write_text(code)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    instrument(parser.parse_args().source / "src/llama-moe-cache.cpp")
