"""Instrument a fresh local llama.cpp b13513 source copy for MODAI. No downloads."""
import argparse
import hashlib
from pathlib import Path

SOURCE = "9b690f6462a11bbeb9bdf29648a56f5336d352da8d187fedf146f7d56df1ea4d"


MODEL = "217061debf48140480df2f9ae41089fbbc20dfbf39e746895a99188e228c056c"
CONTEXT = "e37c27682134ef42d6405522aff281a610603bd9aeaedefacfe849dbef16dd5f"
CONTEXT_H = "c63b27802e421303134d112ad6cc2f66edf4321ab1a9567fffd1b8c6a85e2477"


def live_cache(context):
    """Let the context change the size of its expert cache between two decode calls."""
    header = context.with_suffix(".h")
    for path, digest in ((context, CONTEXT), (header, CONTEXT_H)):
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Expected unmodified llama.cpp b13513 src/{path.name}")
    code, decode = context.read_text(), "int llama_context::decode(const llama_batch_ext & batch_inp) {\n"
    first = decode + """    if (!memory) {
        LLAMA_LOG_DEBUG("%s: cannot decode batches with this context (calling encode() instead)\\n", __func__);
        return encode(batch_inp);
    }
"""
    member = "    llm_graph_result * get_gf_res_prev();\n"
    text = header.read_text()
    if code.count(first) != 1 or text.count(member) != 1:
        raise ValueError("Unexpected context layout")
    resize = Path(__file__).with_name("resize.inc").read_text()
    context.write_text(code.replace(first, resize + first + "\n    modai_resize_cache();\n"))
    header.write_text(text.replace(member, member + "    void modai_resize_cache();\n"))


def instrument(path):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != SOURCE:
        raise ValueError("Expected unmodified llama.cpp b13513 src/llama-moe-cache.cpp")
    loader = path.with_name("llama-model.cpp")
    original = loader.read_bytes()
    if hashlib.sha256(original).hexdigest() != MODEL:
        raise ValueError("Expected unmodified llama.cpp b13513 src/llama-model.cpp")
    code = '#ifdef __APPLE__\n#include <compression.h>\n#include <zlib.h>\n#endif\n' + data.decode()
    header = Path(__file__).with_name("retention.h").read_text()
    header = header.replace('#include "graph.h"', Path(__file__).with_name("graph.h").read_text())
    header = Path(__file__).with_name("trace.h").read_text() + "\n" + header
    ahead = Path(__file__).with_name("advise.inc").read_text()
    # Keep selected-slot protection, free-slot preference and actual transfers intact.
    for needle, replacement in [
        ("struct moe_cache_reader {", Path(__file__).with_name("packed.h").read_text() +
            Path(__file__).with_name("hierarchy.h").read_text() +
            "\nstruct moe_cache_reader {\n#ifdef __APPLE__\n    modai_packed packed;\n    modai_ranges host_tier{size_t(tier_slots()) * slot_size};\n#endif"),
        ("            const bool res = read_piece(p);", """#ifdef __APPLE__
            const modai_ranges::range key{p.fd, p.offs, p.n_need};
            const bool bypass = !packed.enabled;
            bool res = bypass ? host_tier.get(key, p.buf) : packed.get(p.fd, p.offs, p.n_need, p.buf);
            if (!res) {
                res = read_piece(p);
                if (res && bypass) host_tier.put(key, p.buf);
                else if (res) packed.put(p.fd, p.offs, p.n_need, p.buf);
            }
#else
            const bool res = read_piece(p);
#endif"""),
        # Write a completed read into the shared bank from the reader thread. Only
        # copy() may do this: it has just synchronized the backend, so no GPU work
        # uses the bank until the next command buffer is committed. The other
        # caller, flush_uploads(), has to wait for the GPU itself first.
        ("        size_t          n;      // bytes uploaded\n", """        size_t          n;      // bytes uploaded
        uint8_t       * bank = nullptr; // CPU address of dst in shared memory, nullptr to use a transfer
"""),
        ("            lock.lock();\n            state[i] = res ? 1 : 2;", """            if (res && p.bank) {
                std::memcpy(p.bank, p.buf + p.skew, p.n);
            }
            lock.lock();
            state[i] = res ? 1 : 2;"""),
        ("    // the ranges outside of the mappings with direct I/O are uploaded from their source\n",
         Path(__file__).with_name("bank.h").read_text() +
         "    // the ranges outside of the mappings with direct I/O are uploaded from their source\n"),
        ("r.src + done, skew, n });", "r.src + done, skew, n, idle ? shared_bank(r.dst, r.offs + done) : nullptr });"),
        ("    void upload(ggml_backend_t backend, const std::vector<range> & ranges) {",
         "    void upload(ggml_backend_t backend, const std::vector<range> & ranges, bool idle = false) {"),
        ("            reader->upload(backend, uploads);\n", "            reader->upload(backend, uploads, true);\n"),
        # A prompt block computes whole layers on the GPU. Its tensors live in the
        # compute buffer, which earlier commands may still use.
        ("        pimpl->reader->upload(backend, pimpl->uploads);\n", """        const bool direct = moe_cache_reader::direct_bank();
        if (direct) {
            ggml_backend_synchronize(backend);
        }
        pimpl->reader->upload(backend, pimpl->uploads, direct);
"""),
        ("            if (p.buf != nullptr && state[i] == 1) {", """            if (p.bank != nullptr && p.buf != nullptr && state[i] == 1) {
                bytes += p.n; // already in place
            } else if (p.buf != nullptr && state[i] == 1) {"""),
        ("        if (!uploads.empty()) {", ahead + "\n        if (!uploads.empty()) {"),
        ("struct moe_cache_lru {", header + "\nstruct moe_cache_lru {\n    modai_predictor policy;\n    modai_trace routes;"),
        ("this->n_expert = n_expert;", "this->n_expert = n_expert;\n        policy.init(n_layer, n_expert);"),
        ("std::ldexp((double) age, -c);", "policy.eviction(key, crf[key], age, c);"),
        ("            const int32_t s = candidate(c, il);", """            int remaining = policy.window(il);
            for (int32_t s = candidate(c, il); s >= 0 && remaining > 0; s = next[s]) {
            --remaining;
            if (is_selected(il, key_of[s])) continue;"""),
        ("                res_score = score;", "                res_score = score;\n            }"),
        ("n_slots*slot_size + pad", "read_slots()*slot_size + pad"),
        ("i < n_slots; ++i) {\n                st.slots", "i < read_slots(); ++i) {\n                st.slots"),
        ("i < n_threads; ++i) {", "i < readers(); ++i) {"),
        ("n_threads, n_slots, slot_size/1024", "readers(), read_slots(), slot_size/1024"),
        ("static constexpr int32_t n_threads = 8;", """static constexpr int32_t n_threads = 8;
    static int32_t readers() {
        const char * count = std::getenv("MODAI_IO_READERS");
        if (!count) return n_threads;
        if (count[0] == '2' && !count[1]) return 2;
        if (count[0] == '4' && !count[1]) return 4;
        return n_threads;
    }
    static int32_t tier_slots() {
        return std::getenv("MODAI_HOST_TIER") ? readers()/2 : 0;
    }
    static int32_t read_slots() {
        return (std::getenv("MODAI_SMALL_IO") ? 2*readers() : 4*readers()) - tier_slots();
    }"""),
        ("            if (n < 0 && errno == EINTR)", """            if (n > 0 && modai_trace::enabled())
                modai_trace::reads().fetch_add(n, std::memory_order_relaxed);
            if (n < 0 && errno == EINTR)"""),
        ("g.lru.reset_slots(g.n_slots);", """g.lru.routes.record((int) g.lru.clock.size(), g.lru.n_expert, g.n_slots, -1, 0, 0, {});
        g.lru.reset_slots(g.n_slots);"""),
        ("        int32_t * slots = slot_map[il];", "        policy.begin(il, uniq, (int)n_tokens);\n        int32_t * slots = slot_map[il];"),
        ("this->n_slots = n_slots;", "policy.graph.boundary();\n        this->n_slots = n_slots;"),
        ("clock[il] += n_tokens;", "routes.record((int) clock.size(), n_expert, n_slots, il, (int) n_tokens, (int) n_hit, uniq);\n        policy.learn(il, uniq, (int) n_hit, (int) n_tokens);\n        clock[il] += n_tokens;"),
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
    cmake = path.with_name("CMakeLists.txt")
    if cmake.is_file():
        with cmake.open("a") as f:
            f.write('\nif(APPLE)\n    target_link_libraries(llama PRIVATE compression z)\nendif()\n')
    path.write_text(code)
    if path.with_name("llama-context.cpp").is_file():
        live_cache(path.with_name("llama-context.cpp"))
    # The standalone replay tool and the server use the same compiled eviction logic.
    path.with_name("modai-policy.h").write_text(
        code[code.index("struct modai_trace {"):code.index("using llama_moe_cache_scales =")]
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    instrument(parser.parse_args().source / "src/llama-moe-cache.cpp")
