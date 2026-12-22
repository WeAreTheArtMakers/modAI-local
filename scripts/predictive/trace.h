// Private, bounded route samples. No prompt, token IDs, filenames or hidden states.
struct modai_trace {
    static std::atomic<long long> & reads() {
        static std::atomic<long long> bytes{0};
        return bytes;
    }
    static bool enabled() {
        static const bool on = std::getenv("MODAI_MOE_TRACE") != nullptr;
        return on;
    }
    int group = 0;
    void record(int layers, int width, int slots, int layer, int tokens, int hits,
                const std::vector<int32_t> & ids) {
        if (!enabled()) return;
        static std::mutex lock;
        static int groups = 0, rows = 0;
        std::lock_guard<std::mutex> scope(lock);
        if (rows >= 8192 || width > 512 || ids.size() > 64 || layers > 256) return;
        if (!group) group = ++groups;
        static FILE * out = std::fopen("modai-trace", "wb");
        if (!out) return;
        std::fprintf(out, "MTR1 %d %d %d %d %d %d %d %lld", group, layers, width, slots,
                     layer, tokens, hits, reads().load(std::memory_order_relaxed));
        for (auto e : ids) std::fprintf(out, " %d", e);
        std::fputc('\n', out);
        if (++rows % 32 == 0) std::fflush(out);
    }
};
